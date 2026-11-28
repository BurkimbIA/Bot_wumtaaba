import importlib.util
import io
import json
import wave
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "spark", Path(__file__).parents[1] / "scripts/pilote_tts_spark.py"
)
spark = importlib.util.module_from_spec(spec)
spec.loader.exec_module(spark)


def wav(sample):
    output = io.BytesIO()
    with wave.open(output, "wb") as w:
        w.setparams((1, 2, 16000, 0, "NONE", ""))
        w.writeframes(sample.to_bytes(2, "little", signed=True) * 1024)
    return output.getvalue()


@pytest.fixture
def run(tmp_path):
    reference = wav(500)
    (tmp_path / "ref.wav").write_bytes(reference)
    (tmp_path / "spark.json").write_text(
        json.dumps(
            {
                "phrases": {"q1": {"text": "Tɩ bõe", "sha256": spark.digest("Tɩ bõe".encode())}},
                "references": {"voice": {"file": "ref.wav", "sha256": spark.digest(reference)}},
                "seeds": [4, 5],
            }
        )
    )
    return tmp_path


def test_generation_and_replay(run):
    def render(text, reference, seed):
        assert (text, reference, seed) == ("Tɩ bõe", run / "ref.wav", 4)
        return wav(900)

    receipt = spark.generate(run, "q1", "neon", 1, "voice", 4, render)
    assert receipt["sha256"] == spark.digest(wav(900))
    assert spark.generate(run, "q1", "neon", 1, "voice", 4, None) == receipt
    with pytest.raises(ValueError, match="attribué"):
        spark.generate(run, "q1", "neon", 1, "voice", 5, render)


def test_silence_budget_and_path(run):
    with pytest.raises(ValueError, match="silencieux"):
        spark.generate(run, "q1", "neon", 1, "voice", 4, lambda *args: wav(0))
    with pytest.raises(ValueError, match="budget"):
        spark.generate(run, "q1", "neon", 4, "voice", 4)
    with pytest.raises(ValueError, match="Identifiant"):
        spark.catalog(run, "../q1")
    (run / "ref.wav").unlink()
    (run / "ref.wav").symlink_to(run.parent / "outside.wav")
    with pytest.raises(ValueError, match="hors campagne"):
        spark.generate(run, "q1", "neon", 1, "voice", 4)


def test_neon_typed_decision_and_cache(run, monkeypatch):
    def skill(context, mode):
        assert mode == "choisir" and context["catalog"]["text"] == "Tɩ bõe"
        return dict(protocol="wuumtaaba-spark-neon-v1", ref="voice", seed=4, reason="premier essai"), {}

    monkeypatch.setattr(spark, "_read_skill", skill)
    decision = spark.choisir(run, "q1", 1, [])
    assert decision["seed"] == 4
    monkeypatch.setattr(spark, "_read_skill", lambda *a: pytest.fail("Appel répété"))
    assert spark.choisir(run, "q1", 1, []) == decision
    with pytest.raises(ValueError, match="Contexte"):
        spark.choisir(run, "q1", 1, ["différent"])


def test_refuses_extra_action_field(run, monkeypatch):
    monkeypatch.setattr(
        spark,
        "_read_skill",
        lambda *args: (dict(protocol="wuumtaaba-spark-neon-v1", slot=1, reason="ok", text="modifié"), {}),
    )
    with pytest.raises(ValueError, match="Champs"):
        spark.retenir(run, "q1", [])
