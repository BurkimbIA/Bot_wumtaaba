"""Local review and export of human-verified Mooré speech clips."""

import hashlib
import io
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from zipfile import ZipFile

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse, Response

from .check_inference import read_json

PILOT = Path("data/dev/tts-pilot")
STATIC = Path(__file__).parent / "static"


def manifest():
    try:
        return json.loads((PILOT / "manifest.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise HTTPException(404, "Le lot audio est en préparation.") from None


def wav_path(clip):
    filename = Path(clip["filename"])
    path = (PILOT / filename).resolve()
    if filename.name != str(filename) or path.parent != PILOT.resolve() or path.suffix != ".wav":
        raise HTTPException(404, "Fichier audio inconnu.")
    if not path.is_file():
        raise HTTPException(404, "Fichier audio manquant.")
    return path


def clip_key(source, clip):
    identity = [source, clip["id"], clip["filename"], clip["start"], clip["end"], clip.get("sha256")]
    return hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()


def reviews_db():
    db = sqlite3.connect(PILOT / "reviews.sqlite3", timeout=5)
    db.execute("CREATE TABLE IF NOT EXISTS reviews (clip TEXT PRIMARY KEY, status TEXT, text TEXT, revision INTEGER)")
    db.row_factory = sqlite3.Row
    return db


def current(db, key):
    row = db.execute("SELECT status, text, revision FROM reviews WHERE clip=?", (key,)).fetchone()
    return dict(row) if row else {"status": "pending", "text": "", "revision": 0}


def install_pilot(router, authorized, same_origin):
    def find_clip(identifier):
        data = manifest()
        for clip in data["clips"]:
            if clip["id"] == identifier:
                return data, clip
        raise HTTPException(404, "Extrait inconnu.")

    @router.get("/tts/pilote")
    def page(request: Request):
        try:
            authorized(request)
        except HTTPException:
            return RedirectResponse("/admin?next=tts-pilote", status_code=303)
        return FileResponse(STATIC / "tts-pilote.html", headers={
            "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; "
            "connect-src 'self'; media-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        })

    @router.get("/api/tts/pilote")
    def clips(request: Request):
        authorized(request)
        data = manifest()
        with closing(reviews_db()) as db:
            return {"source": data["source"], "clips": [
                {**clip, "review": current(db, clip_key(data["source"], clip))} for clip in data["clips"]
            ]}

    @router.get("/api/tts/pilote/audio/{identifier}")
    def audio(request: Request, identifier: str):
        authorized(request)
        _, clip = find_clip(identifier)
        return FileResponse(wav_path(clip), media_type="audio/wav")

    @router.post("/api/tts/pilote/review/{identifier}")
    async def save(request: Request, identifier: str):
        authorized(request)
        same_origin(request)
        data, clip = find_clip(identifier)
        body = await read_json(request, 16384)
        status, text, revision = body.get("status"), body.get("text"), body.get("revision")
        if (status not in ("pending", "approved", "rejected") or not isinstance(text, str)
                or len(text) > 2048 or type(revision) is not int or revision < 0):
            raise HTTPException(422, "Décision ou texte invalide.")
        text = text.strip()
        if status == "approved" and not text:
            raise HTTPException(422, "Renseignez la transcription entendue avant de valider.")
        key = clip_key(data["source"], clip)
        with closing(reviews_db()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if current(db, key)["revision"] != revision:
                raise HTTPException(409, "Cet extrait a été modifié ailleurs. Rechargez la page.")
            db.execute("INSERT OR REPLACE INTO reviews VALUES (?,?,?,?)", (key, status, text, revision + 1))
            return current(db, key)

    @router.get("/api/tts/pilote/export")
    def export(request: Request):
        authorized(request)
        data = manifest()
        with closing(reviews_db()) as db:
            db.execute("BEGIN")
            rows = [(clip, current(db, clip_key(data["source"], clip))) for clip in data["clips"]]
        approved = [(clip, review) for clip, review in rows if review["status"] == "approved"]
        if not approved:
            raise HTTPException(409, "Validez au moins un extrait pour exporter le lot.")
        output = io.BytesIO()
        with ZipFile(output, "w") as archive:
            metadata = []
            for clip, review in approved:
                path = wav_path(clip)
                name = f"audio/{path.name}"
                archive.write(path, arcname=name)
                metadata.append(json.dumps({"file_name": name, "text": review["text"]}, ensure_ascii=False))
            archive.writestr("metadata.jsonl", "\n".join(metadata) + "\n")
        return Response(output.getvalue(), media_type="application/zip",
                        headers={"Content-Disposition": 'attachment; filename="pilote-tts-valide.zip"'})
