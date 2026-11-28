"""Commandes locales et bornées pour piloter le moteur SparkTTS V4 sur le Mac."""

import argparse
import array
import fcntl
import hashlib
import io
import json
import math
import os
import random
import re
import sys
import tempfile
import time
import wave
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAC = ROOT.parent / "inference_endpoints/mac"
REVISION = "38dc4b620394077a56574d42e671d6edb1c1ea31"
ARMS = {"baseline": 1, "rules": 3, "neon": 3}
MODEL = "gemini-4-neon-low"
SKILL_NAME = "piloter-sparktts-moore"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def contained(run, relative):
    root = Path(run).resolve(strict=True)
    path = (root / relative).resolve()
    if not path.is_relative_to(root):
        raise ValueError("Chemin hors campagne")
    return path


def catalog(run, phrase):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", phrase):
        raise ValueError("Identifiant de phrase invalide")
    data = json.loads(contained(run, "spark.json").read_bytes())
    item = data["phrases"][phrase]
    if digest(item["text"].encode()) != item["sha256"]:
        raise ValueError("Le texte a changé")
    return {
        "phrase": phrase,
        "text": item["text"],
        "sha256": item["sha256"],
        "references": list(data["references"]),
        "seeds": data["seeds"],
    }


def audio_info(raw):
    with wave.open(io.BytesIO(raw)) as wav:
        if wav.getnchannels() != 1 or wav.getsampwidth() != 2 or wav.getframerate() <= 0:
            raise ValueError("PCM16 mono attendu")
        count, rate = wav.getnframes(), wav.getframerate()
        pcm = wav.readframes(count)
    if not count or len(pcm) != count * 2:
        raise ValueError("WAV vide ou tronqué")
    samples = array.array("h")
    samples.frombytes(pcm)
    if sys.byteorder != "little":
        samples.byteswap()
    rms = math.sqrt(sum(float(x) * x for x in samples) / count)
    if rms < 10:
        raise ValueError("WAV silencieux")
    return {
        "sha256": digest(raw),
        "duration": count / rate,
        "sample_rate": rate,
        "rms_dbfs": round(20 * math.log10(rms / 32768), 2),
    }


@lru_cache(maxsize=1)
def load_engine():
    os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")
    sys.path.insert(0, str(MAC))
    from burkimbia_mac.speech import SpeechEngine

    model = Path.home() / ".cache/huggingface/hub/models--burkimbia--BIA-SPARKTTS-V4/snapshots" / REVISION
    return SpeechEngine(model, "mps")._load()


def render(text, reference, seed):
    import numpy as np
    import soundfile as sf
    import torch

    model = load_engine()
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.mps.manual_seed(seed)
    with torch.inference_mode():
        signal = model.inference(
            text=text,
            prompt_speech_path=reference,
            do_sample=True,
            temperature=0.8,
            top_k=50,
            top_p=1.0,
            max_new_tokens=2048,
        )
    if isinstance(signal, torch.Tensor):
        signal = signal.detach().float().cpu().numpy()
    signal = np.asarray(signal, dtype=np.float32).reshape(-1)
    if not signal.size or not np.isfinite(signal).all():
        raise ValueError("Sortie SparkTTS non finie")
    output = io.BytesIO()
    sf.write(output, signal, model.sample_rate, format="WAV", subtype="PCM_16")
    return output.getvalue()


def slot_path(run, phrase, arm, slot):
    if arm not in ARMS or type(slot) is not int or not 1 <= slot <= ARMS[arm]:
        raise ValueError("Emplacement hors budget")
    return contained(run, Path("spark") / phrase / arm / str(slot))


def inspect(run, phrase, arm, slot):
    config = catalog(run, phrase)
    target = slot_path(run, phrase, arm, slot)
    receipt = json.loads(contained(run, target / "receipt.json").read_bytes())
    raw = contained(run, target / "audio.wav").read_bytes()
    if receipt["sha256"] != digest(raw) or receipt["text_sha256"] != config["sha256"]:
        raise ValueError("Empreinte du reçu invalide")
    return receipt


def generate(run, phrase, arm, slot, ref, seed, renderer=None):
    config = catalog(run, phrase)
    target = slot_path(run, phrase, arm, slot)
    if ref not in config["references"] or type(seed) is not int or seed not in config["seeds"]:
        raise ValueError("Référence ou graine hors catalogue")
    source = json.loads(contained(run, "spark.json").read_bytes())["references"][ref]
    reference = contained(run, source["file"])
    if digest(reference.read_bytes()) != source["sha256"]:
        raise ValueError("Empreinte du WAV de référence invalide")
    target.parent.mkdir(parents=True, exist_ok=True)
    with contained(run, target.parent / f".{slot}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if target.exists():
            receipt = inspect(run, phrase, arm, slot)
            if (receipt["ref"], receipt["seed"], receipt["ref_sha256"]) != (ref, seed, source["sha256"]):
                raise ValueError("Emplacement déjà attribué")
            return receipt
        started = time.monotonic()
        raw = (renderer or render)(config["text"], reference, seed)
        receipt = dict(
            audio_info(raw),
            phrase=phrase,
            arm=arm,
            slot=slot,
            ref=ref,
            seed=seed,
            ref_sha256=source["sha256"],
            text_sha256=config["sha256"],
            revision=REVISION,
            seconds=round(time.monotonic() - started, 3),
            wav=str((target / "audio.wav").relative_to(Path(run).resolve())),
        )
        with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
            stage = Path(tmp) / "ready"
            stage.mkdir()
            (stage / "audio.wav").write_bytes(raw)
            (stage / "receipt.json").write_text(json.dumps(receipt, indent=2))
            stage.rename(target)
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("catalog", "generate", "inspect"))
    parser.add_argument("--run", required=True, type=Path)
    parser.add_argument("--phrase", required=True)
    parser.add_argument("--arm", choices=ARMS)
    parser.add_argument("--slot", type=int)
    parser.add_argument("--ref")
    parser.add_argument("--seed", type=int)
    args = parser.parse_args()
    if args.action == "catalog":
        result = catalog(args.run, args.phrase)
    elif args.action == "generate":
        result = generate(args.run, args.phrase, args.arm, args.slot, args.ref, args.seed)
    else:
        result = inspect(args.run, args.phrase, args.arm, args.slot)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
