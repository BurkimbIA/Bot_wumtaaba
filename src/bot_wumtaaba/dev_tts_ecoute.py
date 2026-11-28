"""Écoute privée du pilote local. Le dépouillement appartient à la campagne entière."""

from contextlib import closing, contextmanager
import hashlib
import json
from pathlib import Path
import secrets
import sqlite3

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse

from .check_inference import read_json

RUN = Path("data/dev/tts-pilot/neon-sparktts/phase-01")
STATIC = Path(__file__).parent / "static"
ARMS = ("baseline", "rules", "neon")
VOTES = ("A", "B", "C", "equivalents", "incertain")
PRIVATE = {"Cache-Control": "private, no-store"}


@contextmanager
def campaign():
    try:
        raw = (RUN / "listening.json").read_bytes()
    except FileNotFoundError:
        raise HTTPException(404, "Aucun essai disponible.") from None
    digest = hashlib.sha256(raw).hexdigest()
    phrases = json.loads(raw)["phrases"]
    if len(phrases) != 2 or len({p["id"] for p in phrases}) != 2:
        raise HTTPException(409, "Campagne incomplète.")
    with closing(sqlite3.connect(RUN / "ecoutes.sqlite3", timeout=8)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, closed INTEGER DEFAULT 0)")
        db.execute("""CREATE TABLE IF NOT EXISTS tracks (
            session TEXT, phrase TEXT, label TEXT, arm TEXT, token TEXT UNIQUE,
            PRIMARY KEY(session, phrase, label))""")
        db.execute("""CREATE TABLE IF NOT EXISTS votes (
            session TEXT, phrase TEXT, vote TEXT, note TEXT, revision INTEGER,
            PRIMARY KEY(session,phrase))""")
        db.execute("BEGIN IMMEDIATE")
        fresh = db.execute("INSERT OR IGNORE INTO sessions(id) VALUES (?)", (digest,)).rowcount
        if fresh:
            for phrase in phrases:
                order = list(ARMS)
                secrets.SystemRandom().shuffle(order)
                for label, arm in zip(("Original", "A", "B", "C"), ("original", *order)):
                    db.execute(
                        "INSERT INTO tracks VALUES (?,?,?,?,?)",
                        (digest, phrase["id"], label, arm, secrets.token_hex(16)),
                    )
        closed = bool(db.execute("SELECT closed FROM sessions WHERE id=?", (digest,)).fetchone()[0])
        yield db, digest, phrases, closed


def audio_path(phrase, arm):
    name = phrase["original"] if arm == "original" else phrase["selected"][arm]["file"]
    path = (RUN / name).resolve()
    if not path.is_relative_to(RUN.resolve()) or path.suffix != ".wav" or not path.is_file():
        raise HTTPException(404, "Lecture indisponible.")
    return path


def require_current(body, digest):
    if body.get("campaign") != digest:
        raise HTTPException(409, "La campagne a changé. Recharge la page.")


def install_ecoute(router, authorized, same_origin):
    prefix = "/api/tts/ecoute"

    @router.get("/tts/ecoute")
    def page(request: Request):
        try:
            authorized(request)
        except HTTPException:
            return RedirectResponse("/admin?next=tts", status_code=303)
        return FileResponse(
            STATIC / "tts-pilote-ecoute.html",
            headers={
                **PRIVATE,
                "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; "
                "media-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'",
            },
        )

    @router.get(prefix)
    def overview(request: Request):
        authorized(request)
        with campaign() as (db, digest, phrases, closed):
            rows = []
            for phrase in phrases:
                key = (digest, phrase["id"])
                tracks = dict(db.execute("SELECT label,token FROM tracks WHERE session=? AND phrase=?", key))
                vote = db.execute(
                    "SELECT vote,note,revision FROM votes WHERE session=? AND phrase=?", key
                ).fetchone()
                rows.append(
                    {
                        "id": phrase["id"],
                        "title": phrase["title"],
                        "tracks": tracks,
                        "vote": vote[0] if vote else "",
                        "note": vote[1] if vote else "",
                        "revision": vote[2] if vote else 0,
                    }
                )
            return JSONResponse({"campaign": digest, "closed": closed, "phrases": rows}, headers=PRIVATE)

    @router.get(prefix + "/audio/{token}")
    def audio(request: Request, token: str):
        authorized(request)
        with campaign() as (db, digest, phrases, _):
            row = db.execute(
                "SELECT phrase,arm FROM tracks WHERE session=? AND token=?", (digest, token)
            ).fetchone()
            if not row:
                raise HTTPException(404, "Lecture inconnue.")
            phrase = next(p for p in phrases if p["id"] == row[0])
            path = audio_path(phrase, row[1])
        # Safari seeks using Range. Keep generation timestamps and filenames opaque.
        return FileResponse(
            path,
            media_type="audio/wav",
            headers={**PRIVATE, "ETag": f'"{token}"', "Last-Modified": "Thu, 01 Jan 1970 00:00:00 GMT"},
        )

    @router.post(prefix + "/votes/{phrase_id}")
    async def save(request: Request, phrase_id: str):
        authorized(request)
        same_origin(request)
        body = await read_json(request, 8192)
        vote, note, revision = body.get("vote"), body.get("note", ""), body.get("revision")
        if vote not in VOTES or not isinstance(note, str) or len(note) > 2000 or type(revision) is not int:
            raise HTTPException(422, "Vote ou commentaire invalide.")
        with campaign() as (db, digest, phrases, closed):
            require_current(body, digest)
            if closed:
                raise HTTPException(409, "Écoute clôturée.")
            if phrase_id not in {p["id"] for p in phrases}:
                raise HTTPException(404, "Extrait inconnu.")
            key = (digest, phrase_id)
            previous = db.execute("SELECT revision FROM votes WHERE session=? AND phrase=?", key).fetchone()
            if revision != (previous[0] if previous else 0):
                raise HTTPException(409, "Le vote a changé. Recharge la page.")
            db.execute("INSERT OR REPLACE INTO votes VALUES (?,?,?,?,?)", (*key, vote, note, revision + 1))
            return {"revision": revision + 1}

    @router.post(prefix + "/cloture")
    async def finish(request: Request):
        authorized(request)
        same_origin(request)
        body = await read_json(request, 1024)
        with campaign() as (db, digest, phrases, _):
            require_current(body, digest)
            if db.execute("SELECT COUNT(*) FROM votes WHERE session=?", (digest,)).fetchone()[0] != len(
                phrases
            ):
                raise HTTPException(409, "Enregistre un vote pour chaque extrait avant de clôturer.")
            db.execute("UPDATE sessions SET closed=1 WHERE id=?", (digest,))
        return {"closed": True}

    @router.get(prefix + "/resultats")
    @router.get(prefix + "/export")
    def results(request: Request):
        authorized(request)
        with campaign() as (db, digest, phrases, closed):
            if not closed:
                raise HTTPException(409, "Les résultats seront disponibles après clôture.")
            rows = []
            for phrase in phrases:
                key = (digest, phrase["id"])
                vote, note = db.execute(
                    "SELECT vote,note FROM votes WHERE session=? AND phrase=?", key
                ).fetchone()
                choices = {
                    label: {"condition": arm, "mesures": phrase["selected"][arm]["metrics"]}
                    for label, arm in db.execute(
                        "SELECT label,arm FROM tracks WHERE session=? AND phrase=?", key
                    )
                    if arm != "original"
                }
                rows.append(
                    {
                        "extrait": phrase["title"],
                        "vote": vote,
                        "commentaire": note,
                        "preference": choices.get(vote, {}).get("condition", vote),
                        "texte_attendu": phrase.get("expected"),
                        "original_asr": phrase.get("human_asr"),
                        "lectures": choices,
                    }
                )
            headers = dict(PRIVATE)
            if request.url.path.endswith("/export"):
                headers["Content-Disposition"] = 'attachment; filename="ecoutes-phase-01.json"'
            return JSONResponse({"campaign": digest, "ecoutes": rows}, headers=headers)
