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


def features(sound, count):
    import numpy as np

    mfcc = sound.to_mfcc(number_of_coefficients=count, time_step=0.010)
    array = mfcc.to_array()[1:].T
    return mfcc.xs(), (array - array.mean(0)) / np.maximum(array.std(0), 1e-6)


def project(reference, candidate, bounds, count, band):
    """Aligner les timbres normalisés avec un chemin monotone contraint."""
    import numpy as np
    from scipy.spatial.distance import cdist

    rt, r = features(reference, count)
    ct, c = features(candidate, count)
    cost = cdist(r, c, "euclidean")
    n, m = cost.shape
    if min(n, m) < 2:
        raise ValueError("Signal trop court pour l’alignement.")
    acc = np.full((n + 1, m + 1), np.inf)
    acc[0, 0] = 0
    back = np.zeros((n, m), dtype=np.int8)
    for i, row in enumerate(cost):
        for j in np.flatnonzero(abs(np.arange(m) / (m - 1) - i / (n - 1)) <= band):
            options = [acc[i, j], acc[i, j + 1], acc[i + 1, j]]
            step = np.argmin(options)
            acc[i + 1, j + 1] = row[j] + options[step]
            back[i, j] = step
    if not np.isfinite(acc[n, m]):
        raise ValueError("Aucun chemin DTW réalisable.")
    i, j = n - 1, m - 1
    path = []
    while i >= 0 and j >= 0:
        path.append((i, j))
        step = back[i, j]
        i -= int(step != 2)
        j -= int(step != 1)
    path = np.array(path)
    return [float(np.median(ct[path[path[:, 0] == np.abs(rt - t).argmin(), 1]])) for t in bounds]


def summary(sound, bounds):
    import numpy as np

    pitch = sound.to_pitch(time_step=0.005, pitch_floor=65, pitch_ceiling=420)
    f = pitch.selected_array["frequency"]
    ts = pitch.xs()
    inside = (ts >= bounds[0]) & (ts <= bounds[1])
    f = f[inside & (f > 0)]
    fraction = float(len(f) / max(1, sum(inside)))
    delta = None
    if len(f) >= 8:
        k = max(3, len(f) // 4)
        delta = round(float(12 * np.log2(np.median(f[-k:]) / np.median(f[:k]))), 2)
    return {
        "total_s": round(sound.duration, 3),
        "fenetre_s": np.round(bounds, 3).tolist(),
        "window_duration_s": round(bounds[1] - bounds[0], 3),
        "voiced_duration_s": round(0.005 * len(f), 3),
        "fraction_voisee": round(fraction, 3),
        "delta_st": delta,
    }


def rhythm(sound):
    import numpy as np

    samples = sound.values.mean(axis=0)
    width = round(sound.sampling_frequency * 0.01)
    frames = samples[: len(samples) // width * width].reshape(-1, width)
    result = {"duration_s": round(sound.duration, 3), "pauses_s": {}}
    if not frames.size:
        return result
    db = 10 * np.log10(np.maximum(np.mean(frames**2, axis=1), 1e-15))
    if np.max(db) < -65:
        return result
    for ratio in (25, 30, 35):
        active = db >= np.percentile(db, 95) - ratio
        indices = np.flatnonzero(active)
        lo, hi = indices[0], indices[-1] + 1
        edges = np.flatnonzero(np.diff(np.r_[False, ~active[lo:hi], False].astype(int))).reshape(-1, 2) + lo
        result["pauses_s"][str(ratio)] = [
            [round(a * 0.01, 3), round(b * 0.01, 3)] for a, b in edges if b - a >= 15
        ]
    return result


def evaluate_acoustics(reference: Path, candidate: Path, bounds: tuple[float, float] | None = None):
    """Mesurer les fenêtres homologues ; exposer la distance de sélection uniquement si stable."""
    import numpy as np
    import parselmouth as pm

    ref, cand = pm.Sound(str(reference)), pm.Sound(str(candidate))
    result = dict(
        status="incertain",
        reason=None,
        delta_error_st=None,
        reference=rhythm(ref),
        candidate=rhythm(cand),
        sensitivity=[],
    )
    if bounds is None:
        result["reason"] = "Frontières lexicales non annotées ; durées et silences descriptifs."
        return result
    if not 0 <= bounds[0] < bounds[1] <= ref.duration:
        raise ValueError("Fenêtre de référence hors de l’audio.")
    reference_window = summary(ref, bounds)
    result["reference"].update(reference_window)
    if min(ref.duration, cand.duration) < 0.1:
        result["reason"] = "Signal trop court."
        return result
    for count, band in [(12, 0.30), (8, 0.40), (16, 0.25)]:
        try:
            window = project(ref, cand, bounds, count, band)
            observation = summary(cand, window)
        except (RuntimeError, ValueError):
            result["reason"] = "Alignement impossible."
            return result
        result["sensitivity"].append(dict(mfcc=count, band=band, **observation))
    measurements = result["sensitivity"]
    result["candidate"].update(measurements[0])
    if any(m["delta_st"] is None or m["fraction_voisee"] < 0.4 for m in [reference_window, *measurements]):
        result["reason"] = "Voisement insuffisant."
        return result
    edges = np.asarray([m["fenetre_s"] for m in measurements])
    deltas = np.asarray([m["delta_st"] for m in measurements])
    if np.ptp(edges, axis=0).max() > 0.10 or np.ptp(deltas) > 3:
        result["reason"] = "Alignement ou mesure instable selon les réglages."
        return result
    result.update(status="ok", delta_error_st=round(abs(reference_window["delta_st"] - deltas[0]), 2))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    asr = sub.add_parser("asr")
    asr.add_argument("--wav", type=Path, required=True)
    asr.add_argument("--expected", required=True)
    asr.add_argument("--cache-dir", type=Path, required=True)
    acoustic = sub.add_parser("acoustique")
    acoustic.add_argument("--reference", type=Path, required=True)
    acoustic.add_argument("--candidate", type=Path, required=True)
    acoustic.add_argument("--bounds", type=float, nargs=2)
    args = parser.parse_args()
    if args.command == "asr":
        result = asyncio.run(evaluate_asr(args.wav, args.expected, args.cache_dir))
    else:
        result = evaluate_acoustics(args.reference, args.candidate, args.bounds)
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
