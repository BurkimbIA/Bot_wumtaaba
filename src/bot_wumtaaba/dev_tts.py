"""Private loopback-only listening page for SparkTTS."""
import base64
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse, Response

from .check_inference import read_json
from .clients import MediaError
from .dev_tts_pilot import install_pilot
from .dev_tts_ecoute import install_ecoute

STATIC = Path(__file__).parent / "static"


def install_tts(router, authorized, same_origin):
    install_pilot(router, authorized, same_origin)
    install_ecoute(router, authorized, same_origin)

    @router.get("/tts")
    def page(request: Request):
        try:
            authorized(request)
        except HTTPException:
            return RedirectResponse("/admin?next=tts", status_code=303)
        return FileResponse(STATIC / "tts.html", headers={
            "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; "
            "connect-src 'self'; media-src blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        })

    @router.get("/tts/assets/{asset}")
    def asset(request: Request, asset: str):
        authorized(request)
        if asset not in {"tts.js", "tts.css", "tts-pilote.js", "tts-pilote.css", "tts-pilote-ecoute.js", "tts-pilote-ecoute.css"}:
            raise HTTPException(404)
        return FileResponse(STATIC / asset)

    @router.post("/api/tts")
    async def synthesize(request: Request):
        authorized(request)
        same_origin(request)
        body = await read_json(request, 8192)
        text = body.get("text")
        if not isinstance(text, str) or not text.strip() or len(text) > 512:
            raise HTTPException(422, "Saisissez entre 1 et 512 caractères en mooré.")
        try:
            result = await request.app.state.model_bridge.submit(
                "/tts", {"text": text.strip(), "model": "bia-tts-v1", "voice_cloning": False}
            )
            audio = base64.b64decode(result["wav"], validate=True)
            if audio[:4] != b"RIFF" or audio[8:12] != b"WAVE":
                raise ValueError
        except MediaError as error:
            raise HTTPException(503, str(error)) from None
        except (ValueError, TypeError, KeyError):
            raise HTTPException(502, "SparkTTS a renvoyé un fichier audio invalide.") from None
        return Response(audio, media_type="audio/wav")
