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
