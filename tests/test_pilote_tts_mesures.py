import asyncio
import importlib.util
import json
from pathlib import Path
import struct
import wave

import pytest

from bot_wumtaaba import carbon

spec = importlib.util.spec_from_file_location(
    "pilote_mesures", Path(__file__).resolve().parents[1] / "scripts/pilote_tts_mesures.py"
)
mesures = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mesures)


def wav_file(path, samples):
    with wave.open(str(path), "wb") as out:
        out.setparams((1, 2, 16000, 0, "NONE", ""))
        out.writeframes(b"".join(struct.pack("<h", int(s)) for s in samples))
    return path


async def test_asr_isolation_unicode_cache(tmp_path, monkeypatch):
    path = wav_file(tmp_path / "private-name.wav", [100, -100] * 500)
    calls = []

    async def blind(raw, language, *, model):
        calls.append((raw, language, model))
        await asyncio.sleep(0.005)
        return "Tɩ bõe"

    monkeypatch.setattr(carbon, "transcribe", blind)
    cache = tmp_path / "cache"
    results = await asyncio.gather(
        mesures.evaluate_asr(path, "Tɩ bõe!", cache), mesures.evaluate_asr(path, "Ti bõe", cache)
    )
    assert calls == [(path.read_bytes(), "moore", carbon.NEON_LOW)]
    assert sorted(r["telemetry"]["cache_hit"] for r in results) == [False, True]
    assert results[0]["cer"] == 0
    assert results[1]["word_ops"] == [["sub", "ti", "tɩ"]]


async def test_asr_error_and_silence(tmp_path, monkeypatch):
    path = wav_file(tmp_path / "test.wav", [0] * 800)
    cache = tmp_path / "cache"
    with pytest.raises(ValueError, match="silencieux"):
        await mesures.evaluate_asr(path, "Tɩ", cache)
    wav_file(path, [100] * 800)

    async def fail(*args, **kwargs):
        raise RuntimeError("quota")

    monkeypatch.setattr(carbon, "transcribe", fail)
    with pytest.raises(RuntimeError, match="quota"):
        await mesures.evaluate_asr(path, "Tɩ", cache)
    assert not list(cache.glob("*.json"))
    event = json.loads(next((cache / "events").glob("*.json")).read_text())
    assert event["error"] == "quota" and event["calls"] == 1
