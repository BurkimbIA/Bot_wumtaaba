"""Campagne locale de sélection SparkTTS sur deux énoncés.

Depuis Bot_wumtaaba :
  uv run --offline --project ../inference_endpoints/mac --with praat-parselmouth python scripts/pilote_tts_campagne.py run
  uv run python scripts/pilote_tts_campagne.py audit
"""

import argparse
import asyncio
import fcntl
import hashlib
import json
import logging
import os
import sys
import tempfile
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PILOT = ROOT / "data/dev/tts-pilot"
DEFAULT_RUN = PILOT / "neon-sparktts/phase-01"
sys.path.insert(0, str(ROOT / "src"))
ARMS = {"baseline": 1, "rules": 3, "neon": 3}
SEEDS = [2813, 2814, 2815]
RULE_ACTIONS = [("female", 2813), ("male", 2814), ("charly03", 2815)]
QUESTIONS = {"charly-05": "Charly — extrait 05", "q1": "Question courte"}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_text())


def atomic(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False).encode() + b"\n"
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(data)
    os.replace(tmp.name, path)


def frozen(path, value):
    if path.exists():
        if read(path) != value:
            raise ValueError(f"Le manifeste figé a changé : {path.name}")
    else:
        atomic(path, value)


def prepare(run):
    run.mkdir(parents=True, exist_ok=True)
    assets = run / "assets"
    assets.mkdir(exist_ok=True)

    def copy(source, name):
        raw = source.read_bytes()
        target = assets / name
        if target.exists() and target.read_bytes() != raw:
            raise ValueError(f"Empreinte différente : {name}")
        if not target.exists():
            with tempfile.NamedTemporaryFile(dir=assets, delete=False) as tmp:
                tmp.write(raw)
            os.replace(tmp.name, target)
        return {"file": str(target.relative_to(run)), "sha256": sha(raw)}

    voices = ROOT.parent / "inference_endpoints/speech/src/audio_samples"
    refs = {name: copy(voices / f"{name}.wav", f"{name}.wav") for name in ("female", "male")}
    refs["charly03"] = copy(PILOT / "charly-03.wav", "voix-charly-03.wav")
    with zipfile.ZipFile(PILOT / "pilote-tts-valide.zip") as z:
        text = next(
            r["text"]
            for line in z.read("metadata.jsonl").splitlines()
            if (r := json.loads(line))["file_name"] == "audio/charly-05.wav"
        )
        assert z.read("audio/charly-05.wav") == (PILOT / "charly-05.wav").read_bytes()
    q1 = PILOT / "juge-questions/q1"
    truth = read(q1 / "prive/verite.json")
    originals = {
        "charly-05": copy(PILOT / "charly-05.wav", "original-charly.wav"),
        "q1": copy(q1 / "stimuli/reference.wav", "original-question.wav"),
    }
    if originals["q1"]["sha256"] != truth["reference_sha256"]:
        raise ValueError("Référence humaine inattendue pour la question")
    phrases = {
        k: {"text": t, "sha256": sha(t.encode())}
        for k, t in (("charly-05", text), ("q1", truth["transcript"]))
    }
    spark = {"phrases": phrases, "references": refs, "seeds": SEEDS}
    frozen(run / "spark.json", spark)
    config = {
        "protocol": 1,
        "originals": originals,
        "bounds": {"q1": truth["voiced_core"], "charly-05": None},
        "arms": ARMS,
        "spark": spark,
        "rules": [list(a) for a in RULE_ACTIONS],
        "baseline": ["female", SEEDS[0]],
        "selection": {
            "charly-05": ["cer", "wer", "slot"],
            "q1": ["cer", "wer", "delta_error_st_if_all_tied_candidates_reliable", "slot"],
        },
        "pilot_calls_per_phrase": 4,
        "asr_unique_inputs_max": 16,
    }
    frozen(run / "protocol.json", config)
    return config


def rule_winner(phrase, candidates):
    best_text = min((c["cer"], c["wer"]) for c in candidates)
    tied = [c for c in candidates if (c["cer"], c["wer"]) == best_text]
    if phrase == "q1" and all(c["delta_error_st"] is not None for c in tied):
        return min(tied, key=lambda c: (abs(c["delta_error_st"]), c["slot"]))["slot"]
    return min(c["slot"] for c in tied)


def asset(run, name):
    path = (run / name).resolve()
    if not path.is_relative_to(run.resolve()) or not path.is_file():
        raise ValueError(f"Fichier de campagne indisponible : {name}")
    return path


def transcribe(run, wav, expected, measurements):
    cache = run / "cache-asr"
    digest = sha(wav.read_bytes())
    failures = [
        entry
        for p in (cache / "events").glob("*.json")
        if (entry := read(p))["wav_sha256"] == digest and entry["error"]
    ]
    if len(failures) >= 2:
        raise ValueError("Limite de deux tentatives ASR échouées pour ce WAV")
    return asyncio.run(measurements.evaluate_asr(wav, expected, cache))


def pilot_action(run, phrase, key, action, *args):
    """Un seul résultat validé par décision ; au maximum une nouvelle tentative après échec."""
    trace = run / "agy-spark" / phrase / f"{key}.json"
    if trace.exists():
        return action(run, phrase, *args)
    attempts = run / "pilot-attempts" / phrase / key
    prior = list(attempts.glob("*.json"))
    if len(prior) >= 2:
        raise ValueError(f"Limite des tentatives de pilotage atteinte : {phrase}/{key}")
    entry = attempts / f"{len(prior) + 1}.json"
    record = {"state": "running", "model": "gemini-4-neon-low", "cost": None}
    atomic(entry, record)
    started = time.monotonic()
    try:
        decision = action(run, phrase, *args)
    except Exception as exc:
        atomic(
            entry,
            {
                **record,
                "state": "failed",
                "reason": type(exc).__name__,
                "latency_s": round(time.monotonic() - started, 3),
            },
        )
        raise
    atomic(entry, {**record, "state": "complete", "latency_s": round(time.monotonic() - started, 3)})
    return decision


def get_measure(run, phrase, arm, slot, receipt, config, measurements):
    out = run / "metrics" / phrase / arm / f"{slot}.json"
    audio = asset(run, receipt["wav"])
    if sha(audio.read_bytes()) != receipt["sha256"]:
        raise ValueError("WAV différent du reçu")
    if out.exists():
        saved = read(out)
        if saved["sha256"] != receipt["sha256"]:
            raise ValueError("Mesure associée à un autre WAV")
        return saved
    expected = config["spark"]["phrases"][phrase]["text"]
    reference = asset(run, config["originals"][phrase]["file"])
    asr = transcribe(run, audio, expected, measurements)
    bounds = config["bounds"][phrase]
    acoustics = measurements.evaluate_acoustics(reference, audio, tuple(bounds) if bounds else None)
    item = {"sha256": receipt["sha256"], "asr": asr, "acoustics": acoustics}
    atomic(out, item)
    return item


def observation(slot, ref, seed, measures):
    asr, acoust = measures["asr"], measures["acoustics"]
    return {
        "slot": slot,
        "ref": ref,
        "seed": seed,
        "transcript": asr["transcript"],
        "cer": asr["cer"],
        "wer": asr["wer"],
        "acoustic_status": acoust["status"],
        "delta_error_st": acoust["delta_error_st"],
        "acoustic_reason": acoust["reason"],
    }


def run_campaign(run):
    import pilote_tts_mesures as measurements
    import pilote_tts_spark as spark

    cfg = prepare(run)
    completed = []
    for phrase, title in QUESTIONS.items():
        original = cfg["originals"][phrase]
        human_path = run / "metrics" / phrase / "human.json"
        if not human_path.exists():
            human = transcribe(
                run, asset(run, original["file"]), cfg["spark"]["phrases"][phrase]["text"], measurements
            )
            atomic(human_path, human)
        selected = {}
        for arm, count in ARMS.items():
            observations, choices = [], []
            for slot in range(1, count + 1):
                job = run / "actions" / phrase / arm / f"{slot}.json"
                if job.exists():
                    action = read(job)
                elif arm == "neon":
                    action = pilot_action(run, phrase, f"choisir-{slot}", spark.choisir, slot, observations)
                    frozen(job, action)
                else:
                    ref, seed = cfg["baseline"] if arm == "baseline" else cfg["rules"][slot - 1]
                    action = {"ref": ref, "seed": seed, "reason": "politique préenregistrée"}
                    frozen(job, action)
                receipt = spark.generate(run, phrase, arm, slot, action["ref"], action["seed"])
                metrics = get_measure(run, phrase, arm, slot, receipt, cfg, measurements)
                observations.append(observation(slot, action["ref"], action["seed"], metrics))
                choices.append(
                    {"file": receipt["wav"], "metrics": {**metrics, "slot": slot, "synthesis": receipt}}
                )
                print(f"{phrase} {arm} {slot}/{count} mesuré", flush=True)
            decision_path = run / "selections" / phrase / f"{arm}.json"
            if decision_path.exists():
                decision = read(decision_path)
            elif arm == "neon":
                decision = pilot_action(run, phrase, "retenir", spark.retenir, observations)
            else:
                decision = {"slot": rule_winner(phrase, observations), "reason": "politique préenregistrée"}
            if type(decision["slot"]) is not int or not 1 <= decision["slot"] <= count:
                raise ValueError("Choix de candidat invalide")
            frozen(decision_path, decision)
            choice = choices[decision["slot"] - 1]
            choice["metrics"]["decision"] = decision
            choice["metrics"]["candidates"] = observations
            if arm == "neon":
                traces = sorted((run / "agy-spark" / phrase).glob("*.json"))
                choice["metrics"]["pilot_traces"] = [read(p) for p in traces]
            selected[arm] = choice
        completed.append(
            {
                "id": phrase,
                "title": title,
                "original": original["file"],
                "expected": cfg["spark"]["phrases"][phrase]["text"],
                "human_asr": read(human_path),
                "selected": selected,
            }
        )
    listening = {"phrases": completed}
    audit(run, listening)
    frozen(run / "listening.json", listening)


def audit(run, listening=None):
    cfg = read(run / "protocol.json")
    if cfg["arms"] != ARMS or cfg["spark"] != read(run / "spark.json"):
        raise ValueError("Protocole invalide")
    view = listening if listening is not None else read(run / "listening.json")
    if [p["id"] for p in view["phrases"]] != list(QUESTIONS):
        raise ValueError("Campagne incomplète")
    audio_hashes = set()
    renders_s = 0.0
    pilot_s = 0.0
    for phrase in view["phrases"]:
        pid = phrase["id"]
        if set(phrase["selected"]) != set(ARMS):
            raise ValueError("Condition absente")
        if sha(asset(run, phrase["original"]).read_bytes()) != cfg["originals"][pid]["sha256"]:
            raise ValueError("Original modifié")
        if sha(phrase["expected"].encode()) != cfg["spark"]["phrases"][pid]["sha256"]:
            raise ValueError("Texte modifié")
        require_asr(phrase["human_asr"], cfg["originals"][pid]["sha256"])
        for arm, count in ARMS.items():
            selected = phrase["selected"][arm]
            slot = read(run / "selections" / pid / f"{arm}.json")["slot"]
            paths = list((run / "spark" / pid / arm).glob("*/audio.wav"))
            if len(paths) != count:
                raise ValueError("Budget ou couverture invalide")
            for n in range(1, count + 1):
                audio = run / "spark" / pid / arm / str(n) / "audio.wav"
                measured = read(run / "metrics" / pid / arm / f"{n}.json")
                receipt = read(audio.with_name("receipt.json"))
                action = read(run / "actions" / pid / arm / f"{n}.json")
                if (
                    sha(audio.read_bytes()) != measured["sha256"]
                    or receipt["sha256"] != measured["sha256"]
                    or receipt["text_sha256"] != cfg["spark"]["phrases"][pid]["sha256"]
                    or receipt["seed"] != action["seed"]
                    or receipt["ref"] != action["ref"]
                    or receipt["ref_sha256"] != cfg["spark"]["references"][action["ref"]]["sha256"]
                ):
                    raise ValueError("Mesure sans WAV correspondant")
                require_asr(measured["asr"], measured["sha256"])
                audio_hashes.add(measured["sha256"])
                renders_s += receipt["seconds"]
                if n == slot and (
                    asset(run, selected["file"]) != audio.resolve()
                    or selected["metrics"]["sha256"] != measured["sha256"]
                ):
                    raise ValueError("Décodage de sélection incohérent")
            if not 1 <= slot <= count:
                raise ValueError("Emplacement sélectionné hors budget")
        traces = phrase["selected"]["neon"]["metrics"]["pilot_traces"]
        expected_decisions = [read(run / "actions" / pid / "neon" / f"{n}.json") for n in range(1, 4)]
        expected_decisions.append(read(run / "selections" / pid / "neon.json"))
        if (
            len(traces) != 4
            or [t["action"] for t in traces] != expected_decisions
            or any(t["model"] != "gemini-4-neon-low" or not t["read_files"] for t in traces)
        ):
            raise ValueError("Trace de pilotage incomplète")
        pilot_s += sum(t["seconds"] for t in traces)
    asr_events = [read(p) for p in (run / "cache-asr/events").glob("*.json")]
    return {
        "status": "complete",
        "phrases": 2,
        "slots": 14,
        "distinct_generated_wavs": len(audio_hashes),
        "selected": 6,
        "conditions": ARMS,
        "synthesis_s": round(renders_s, 2),
        "verified_pilot_calls": 8,
        "pilot_s": round(pilot_s, 2),
        "asr_calls": sum(e["calls"] for e in asr_events),
        "asr_cache_hits": sum(e["cache_hit"] for e in asr_events),
        "asr_errors": sum(bool(e["error"]) for e in asr_events),
        "asr_s": round(sum(e["latency_s"] for e in asr_events), 2),
        "monetary_cost": None,
        "human_votes": "à consulter séparément dans le laboratoire",
    }


def require_asr(record, expected_sha):
    if (
        record.get("wav_sha256") != expected_sha
        or record.get("model") != "gemini-4-neon-low"
        or record.get("verified_read") is not True
        or not record.get("transcript")
    ):
        raise ValueError("Lecture ASR non vérifiée")


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", choices=["run", "audit"])
    parser.add_argument("--run-dir", type=Path, default=DEFAULT_RUN)
    args = parser.parse_args()
    run = args.run_dir.resolve()
    if args.command == "run":
        run.mkdir(parents=True, exist_ok=True)
        with (run / ".campaign.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            try:
                run_campaign(run)
            except Exception as exc:
                atomic(
                    run / "campaign-state.json",
                    {
                        "status": "incomplete",
                        "error": type(exc).__name__,
                        "generated": len(list((run / "spark").glob("*/*/*/audio.wav"))),
                    },
                )
                raise
            atomic(run / "campaign-state.json", audit(run))
    print(json.dumps(audit(run), ensure_ascii=False))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
