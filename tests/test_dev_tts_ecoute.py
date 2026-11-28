import json

from fastapi import APIRouter, FastAPI, HTTPException
from fastapi.testclient import TestClient

from bot_wumtaaba import dev_tts_ecoute


def test_campaign_stays_blind_until_explicit_close(monkeypatch, tmp_path):
    monkeypatch.setattr(dev_tts_ecoute, "RUN", tmp_path)
    router = APIRouter(prefix="/admin")

    def auth(request):
        if request.headers.get("x-session") != "dev":
            raise HTTPException(401)

    def origin(request):
        if request.headers.get("origin") != "http://testserver":
            raise HTTPException(403)

    dev_tts_ecoute.install_ecoute(router, auth, origin)
    app = FastAPI()
    app.include_router(router)
    api = "/admin/api/tts/ecoute"
    phrases = []
    for name in ("q1", "charly-05"):
        phrase = {"id": name, "title": name, "original": name + ".wav", "selected": {}}
        (tmp_path / phrase["original"]).write_bytes(b"original")
        for arm in dev_tts_ecoute.ARMS:
            path = f"{name}-{arm}.wav"
            (tmp_path / path).write_bytes(b"sample")
            phrase["selected"][arm] = {"file": path, "metrics": {"private_measure": 12}}
        phrases.append(phrase)
    with TestClient(app) as c:
        assert c.get(api).status_code == 401
        c.headers["x-session"] = "dev"
        assert c.get(api).status_code == 404
        (tmp_path / "listening.json").write_text(json.dumps({"phrases": phrases}))
        state = c.get(api).json()
        assert state == c.get(api).json() and not state["closed"]
        assert all(term not in str(state) for term in (*dev_tts_ecoute.ARMS, ".wav", "private_measure"))
        audio = c.get(api + "/audio/" + state["phrases"][0]["tracks"]["A"])
        assert audio.content == b"sample" and "content-disposition" not in audio.headers
        assert (
            c.get(
                api + "/audio/" + state["phrases"][0]["tracks"]["B"], headers={"Range": "bytes=1-3"}
            ).status_code
            == 206
        )
        assert c.get(api + "/audio/unknown").status_code == 404
        close = {"campaign": state["campaign"]}
        vote = {**close, "vote": "B", "note": "fin", "revision": 0}
        assert c.post(api + "/votes/q1", json=vote).status_code == 403
        c.headers["origin"] = "http://testserver"
        for i, phrase in enumerate(phrases):
            assert c.post(api + "/cloture", json=close).status_code == 409
            assert c.get(api + "/export").status_code == c.get(api + "/resultats").status_code == 409
            url = api + "/votes/" + phrase["id"]
            assert c.post(url, json={**vote, "campaign": "old"}).status_code == 409
            assert c.post(url, json=vote).json() == {"revision": 1}
            assert c.post(url, json=vote).status_code == 409
            assert c.get(api).json()["phrases"][i]["vote"] == "B"
        assert c.get(api + "/export").status_code == 409
        assert c.get(api + "/resultats").status_code == 409
        assert c.post(api + "/cloture", json=close).is_success
        result = c.get(api + "/export")
        assert result.is_success and result.json() == c.get(api + "/resultats").json()
        for row in result.json()["ecoutes"]:
            assert row["preference"] == row["lectures"]["B"]["condition"]
            assert row["lectures"]["A"]["mesures"] == {"private_measure": 12}
        assert c.post(api + "/votes/q1", json={**vote, "revision": 1}).status_code == 409
