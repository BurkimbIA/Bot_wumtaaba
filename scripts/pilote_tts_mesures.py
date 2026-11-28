"""Évaluation indépendante des mots et du signal des synthèses du laboratoire."""

import argparse
import asyncio
import fcntl
import hashlib
import inspect
import json
import os
from pathlib import Path
import tempfile
import time
import unicodedata
import wave


def normalize_words(text):
    text = unicodedata.normalize("NFC", text.casefold())
    return "".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in text).split()


def alignment(reference, hypothesis):
    """Alignement de Levenshtein, avec substitutions privilégiées en cas d'égalité."""
    rows = [list(range(len(hypothesis) + 1))]
    for i, expected in enumerate(reference, 1):
        row = [i]
        for j, heard in enumerate(hypothesis, 1):
            row.append(min(rows[-1][j] + 1, row[-1] + 1, rows[-1][j - 1] + (expected != heard)))
        rows.append(row)
    i, j = len(reference), len(hypothesis)
    operations = []
    while i or j:
        if i and j and rows[i][j] == rows[i - 1][j - 1] + (reference[i - 1] != hypothesis[j - 1]):
            i -= 1
            j -= 1
            if reference[i] != hypothesis[j]:
                operations.append(["sub", reference[i], hypothesis[j]])
        elif i and rows[i][j] == rows[i - 1][j] + 1:
            i -= 1
            operations.append(["del", reference[i], None])
        else:
            j -= 1
            operations.append(["ins", None, hypothesis[j]])
    return operations[::-1]


def write_atomic(path, result):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False, encoding="utf-8") as out:
        tmp = Path(out.name)
        try:
            json.dump(result, out, ensure_ascii=False, allow_nan=False)
            out.flush()
            os.fsync(out.fileno())
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
    os.replace(tmp, path)


def word_scores(expected, heard):
    ref, hyp = normalize_words(expected), normalize_words(heard)
    if not ref:
        raise ValueError("La transcription de référence est vide.")
    operations = alignment(ref, hyp)
    ref_chars, hyp_chars = " ".join(ref), " ".join(hyp)
    char_edits = len(alignment(ref_chars, hyp_chars))
    return dict(
        word_ops=operations,
        word_edits=len(operations),
        words=len(ref),
        wer=len(operations) / len(ref),
        char_edits=char_edits,
        chars=len(ref_chars),
        cer=char_edits / len(ref_chars),
    )


def _check_audio(wav):
    with wave.open(str(wav)) as stream:
        width = stream.getsampwidth()
        if width not in (2, 3, 4) or not 0 < stream.getnframes() <= stream.getframerate() * 60:
            raise ValueError("Le pilote attend un WAV PCM signé de 60 secondes maximum.")
        frames = stream.readframes(stream.getnframes())
        if not frames or not any(frames):
            raise ValueError("Le WAV est vide ou silencieux.")


async def evaluate_asr(wav: Path, expected: str, cache_dir: Path):
    """L'ASR ne reçoit que les octets du WAV, indépendamment du texte comparé ensuite."""
    from bot_wumtaaba import carbon

    wav = Path(wav)
    cache_dir = Path(cache_dir)
    _check_audio(wav)
    raw = wav.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    # Include the prompt, model validator and permissions policy in the cache identity.
    signature = hashlib.sha256(inspect.getsource(carbon).encode()).hexdigest()
    identity = dict(model=carbon.NEON_LOW, wav_sha256=digest, protocol_sha256=signature)
    key = f"{carbon.NEON_LOW}-{signature[:16]}-{digest}"
    cache_dir.mkdir(parents=True, exist_ok=True)
    entry = cache_dir / (key + ".json")
    telemetry = dict(calls=0, attempts=0, cache_hit=False, error=None, cost=None, latency_s=0.0)
    start = time.monotonic()
    try:
        with (cache_dir / (key + ".lock")).open("a") as lock:
            while True:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    await asyncio.sleep(0.1)
            record = {}
            if entry.is_file():
                try:
                    record = json.loads(entry.read_text())
                except (UnicodeError, ValueError):
                    pass
            if (
                isinstance(record, dict)
                and all(record.get(k) == v for k, v in identity.items())
                and record.get("verified_read") is True
                and isinstance(record.get("transcript"), str)
                and 0 < len(record["transcript"].strip()) <= 20000
            ):
                telemetry["cache_hit"] = True
            else:
                telemetry.update(calls=1, attempts=1)
                transcript = await carbon.transcribe(raw, "moore", model=carbon.NEON_LOW)
                record = dict(**identity, verified_read=True, transcript=transcript)
                write_atomic(entry, record)
        return dict(**record, **word_scores(expected, record["transcript"]), telemetry=telemetry)
    except Exception as exc:
        telemetry["error"] = str(exc)
        raise
    finally:
        telemetry["latency_s"] = round(time.monotonic() - start, 4)
        write_atomic(cache_dir / "events" / f"{time.time_ns()}-{os.getpid()}.json", identity | telemetry)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    asr = sub.add_parser("asr")
    asr.add_argument("--wav", type=Path, required=True)
    asr.add_argument("--expected", required=True)
    asr.add_argument("--cache-dir", type=Path, required=True)
    args = parser.parse_args()
    result = asyncio.run(evaluate_asr(args.wav, args.expected, args.cache_dir))
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
