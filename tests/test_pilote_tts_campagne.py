import io
import json
import struct
import sys
import wave
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import pilote_tts_campagne as camp
import pilote_tts_spark as spark


def tone(seed=0):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as out:
        out.setparams((1, 2, 16000, 0, "NONE", ""))
        out.writeframes(struct.pack("<hh", 4000 + seed, -6000) * 8000)
    return buf.getvalue()


def test_reprise_budget_et_integrite(tmp_path, monkeypatch):
    root = tmp_path / "bot"
    pilot = root / "data"
    q = pilot / "juge-questions/q1"
    (q / "prive").mkdir(parents=True)
    (q / "stimuli").mkdir()
    (q / "stimuli/reference.wav").write_bytes(tone(10))
    (q / "prive/verite.json").write_text(
        json.dumps(
            {"reference_sha256": camp.sha(tone(10)), "transcript": "Tɩ bõe", "voiced_core": [0.2, 0.5]}
        )
    )
    for name in ("charly-03", "charly-05"):
        (pilot / f"{name}.wav").write_bytes(tone(20))
    with zipfile.ZipFile(pilot / "pilote-tts-valide.zip", "w") as z:
        z.writestr("audio/charly-05.wav", tone(20))
        z.writestr("metadata.jsonl", json.dumps({"file_name": "audio/charly-05.wav", "text": "Mooré"}))
    voices = tmp_path / "inference_endpoints/speech/src/audio_samples"
    voices.mkdir(parents=True)
    for name in ("female", "male"):
        (voices / f"{name}.wav").write_bytes(tone(30))
    monkeypatch.setattr(camp, "ROOT", root)
    monkeypatch.setattr(camp, "PILOT", pilot)
    run = root / "run"
    renders, calls = [], []

    def render(text, ref, seed):
        renders.append(seed)
        return tone(seed)

    def decision(context, mode):
        calls.append(mode)
        if mode == "choisir":
            action = {"ref": "female", "seed": camp.SEEDS[context["slot"] - 1]}
        else:
            action = {"slot": 2}
        return {"reason": "test", "protocol": "wuumtaaba-spark-neon-v1", **action}, {
            "model": "gemini-4-neon-low",
            "read_files": ["SKILL.md"],
        }

    monkeypatch.setattr(spark, "render", render)
    monkeypatch.setattr(spark, "_read_skill", decision)

    async def asr(path, expected, cache):
        return {
            "transcript": expected,
            "wer": 0.0,
            "cer": 0.0,
            "verified_read": True,
            "wav_sha256": camp.sha(path.read_bytes()),
            "model": "gemini-4-neon-low",
        }

    monkeypatch.setitem(
        sys.modules,
        "pilote_tts_mesures",
        SimpleNamespace(
            evaluate_asr=asr,
            evaluate_acoustics=lambda *args: {
                "status": "incertain",
                "reason": "test",
                "delta_error_st": None,
            },
        ),
    )
    camp.run_campaign(run)
    first = (run / "listening.json").read_bytes()
    camp.run_campaign(run)
    assert (run / "listening.json").read_bytes() == first
    assert len(renders) == 14 and len(calls) == 8
    assert camp.audit(run)["selected"] == 6
    forbidden = run / "spark/q1/rules/4/audio.wav"
    forbidden.parent.mkdir()
    forbidden.write_bytes(tone(1))
    with pytest.raises(ValueError, match="Budget"):
        camp.audit(run)
    forbidden.unlink()
    text = camp.read(run / "spark.json")
    text["phrases"]["q1"]["text"] = "modifié"
    camp.atomic(run / "spark.json", text)
    with pytest.raises(ValueError, match="figé"):
        camp.run_campaign(run)


def test_departage_tonal_uniquement_si_les_fenetres_sont_fiables():
    items = [{"slot": i, "cer": 0, "wer": 0, "delta_error_st": v} for i, v in [(1, 9), (2, 2)]]
    assert camp.rule_winner("q1", items) == 2
    assert camp.rule_winner("charly-05", items) == 1
    items[0]["delta_error_st"] = None
    assert camp.rule_winner("q1", items) == 1


def test_echec_pilotage_borne_et_tracable(tmp_path):
    calls = []

    def failure(*args):
        calls.append(args)
        raise RuntimeError("réponse invalide")

    for _ in range(2):
        with pytest.raises(RuntimeError):
            camp.pilot_action(tmp_path, "q1", "choisir-1", failure, 1, [])
    with pytest.raises(ValueError, match="Limite"):
        camp.pilot_action(tmp_path, "q1", "choisir-1", failure, 1, [])
    assert len(calls) == 2
    assert camp.read(tmp_path / "pilot-attempts/q1/choisir-1/2.json")["state"] == "failed"
