import io
import json
from zipfile import ZipFile

from fastapi import APIRouter, FastAPI, HTTPException
from fastapi.testclient import TestClient

from bot_wumtaaba import dev_tts_pilot


def test_pilot_reviews_survive_reopen_and_export_only_hand_approved_clips(monkeypatch, tmp_path):
    monkeypatch.setattr(dev_tts_pilot, "PILOT", tmp_path)
    clips = [
        {"id": name, "filename": f"{name}.wav", "start": i * 5, "end": i * 5 + 5,
         "carbon": "Carbon", "carbon_note": "Correspondance partielle", "neon": "Neon"}
        for i, name in enumerate(("first", "second", "third"))
    ]
    for clip in clips:
        (tmp_path / clip["filename"]).write_bytes(b"RIFF" + clip["id"].encode())
    manifest = {"source": "test", "clips": clips}
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))

    def client():
        app = FastAPI()
        router = APIRouter(prefix="/admin")

        def authorized(request):
            if request.headers.get("x-user") != "test":
                raise HTTPException(401)

        def same_origin(request):
            if request.headers.get("origin") != "http://testserver":
                raise HTTPException(403)

        dev_tts_pilot.install_pilot(router, authorized, same_origin)
        app.include_router(router)
        return TestClient(app)

    endpoint = "/admin/api/tts/pilote"
    with client() as user:
        assert user.get("/admin/tts/pilote", follow_redirects=False).status_code == 303
        for suffix in ("", "/audio/first", "/export"):
            assert user.get(endpoint + suffix).status_code == 401
        user.headers["x-user"] = "test"
        assert "text/html" in user.get("/admin/tts/pilote").headers["content-type"]
        assert user.get(endpoint + "/audio/first").content == b"RIFFfirst"
        assert user.get(endpoint + "/audio/absent").status_code == 404
        assert user.get(endpoint + "/export").status_code == 409
        assert all(c["review"]["status"] == "pending" for c in user.get(endpoint).json()["clips"])
        first = endpoint + "/review/first"
        value = {"status": "approved", "text": "Texte vérifié.", "revision": 0}
        assert user.post(first, json=value).status_code == 403
        user.headers["origin"] = "http://testserver"
        assert user.post(first, json={**value, "text": "  "}).status_code == 422
        assert user.post(first, json=value).json()["revision"] == 1
        assert user.post(first, json=value).status_code == 409
        for name, status in (("second", "rejected"), ("third", "pending")):
            assert user.post(endpoint + "/review/" + name, json={**value, "status": status}).is_success

    with client() as user:
        user.headers.update({"x-user": "test", "origin": "http://testserver"})
        states = [c["review"]["status"] for c in user.get(endpoint).json()["clips"]]
        assert states == ["approved", "rejected", "pending"]
        with ZipFile(io.BytesIO(user.get(endpoint + "/export").content)) as z:
            assert z.namelist() == ["audio/first.wav", "metadata.jsonl"]
            assert json.loads(z.read("metadata.jsonl")) == {"text": "Texte vérifié.", "file_name": "audio/first.wav"}
        assert user.post(first, json={**value, "revision": 1, "status": "rejected"}).is_success
        assert user.get(endpoint + "/export").status_code == 409
        clips[0]["filename"] = "../private.wav"
        (tmp_path / "manifest.json").write_text(json.dumps(manifest))
        assert user.get(endpoint + "/audio/first").status_code == 404
