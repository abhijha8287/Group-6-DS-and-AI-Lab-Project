#!/usr/bin/env python3
"""Plan or explicitly execute the bounded synthetic speech comparison."""
import argparse
import hashlib
import io
import json
import math
import os
import platform
import random
import struct
import subprocess
import sys
import wave
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from voice_agent.models.budget import CostLedger
from voice_agent.utils.common import load_env, write_json
from voice_agent.voice.metrics import corpus_wer, field_accuracy, latency_summary, word_error_rate
from voice_agent.voice.speech import SpeechClient

FIXTURE = ROOT / "milestones/M4_training/voice/development.json"
LEDGER = ROOT / "experiments/cost_ledger.json"


def ledger_snapshot(path, group):
    ledger = CostLedger(path, "")
    with ledger._locked():
        data, _, credit, _ = ledger._load(require_target=False)
        costs, _, _ = ledger._totals(data, credit)
        batches = [b for b in data["batches"] if b.get("approval_group") == group]
        if not batches or any(not any(b["id"] == group + suffix and b["model"] == model
                                     and b.get("approved") is True and b.get("approval_reference", "").strip()
                                     for b in batches)
                              for suffix, model in (("__tts", "tts-1"), ("__stt", "whisper-1"))):
            raise ValueError("Approved speech budget group required")
        return {"group": group, "conservative_usd": str(sum((costs[b["id"]] for b in batches), Decimal(0))),
                "batches": {b["id"]: str(costs[b["id"]]) for b in batches}}


def wav_bytes(pcm, rate):
    if not pcm or len(pcm) % 2 or len(pcm) > rate * 2 * 20:
        raise ValueError("Invalid PCM length or duration")
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as audio:
        audio.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        audio.writeframes(pcm)
    return buffer.getvalue()


def noisy_wav(clean, seed):
    with wave.open(io.BytesIO(clean), "rb") as audio:
        if (audio.getnchannels(), audio.getsampwidth(), audio.getframerate(), audio.getcomptype()) != (1, 2, 16000, "NONE"):
            raise ValueError("Expected 16 kHz mono PCM16 WAV")
        count = audio.getnframes()
        if not 0 < count <= 320000:
            raise ValueError("Invalid audio duration")
        raw = audio.readframes(count)
        if len(raw) != count * 2:
            raise ValueError("Truncated WAV")
    samples = struct.unpack("<%dh" % count, raw)
    rms = math.sqrt(sum(s * s for s in samples) / count)
    if not rms:
        raise ValueError("Cannot add noise to silence")
    rng = random.Random(seed)
    noise = [rng.gauss(0, 1) for _ in samples]
    noise_rms = math.sqrt(sum(n * n for n in noise) / count)
    scale = rms / (10 * noise_rms)
    mixed = [max(-32768, min(32767, round(s + n * scale))) for s, n in zip(samples, noise)]
    actual_noise = math.sqrt(sum((m - s) ** 2 for m, s in zip(mixed, samples)) / count)
    snr = 20 * math.log10(rms / actual_noise) if actual_noise else None
    return wav_bytes(struct.pack("<%dh" % count, *mixed), 16000), snr


def resample(wav):
    result = subprocess.run(["ffmpeg", "-v", "error", "-f", "wav", "-i", "pipe:0", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", "-f", "wav", "pipe:1"],
                            input=wav, capture_output=True, check=True)
    # ffmpeg streaming WAV uses an unknown frame count; rewrite a canonical bounded header.
    with wave.open(io.BytesIO(result.stdout), "rb") as audio:
        return wav_bytes(audio.readframes(320001), 16000)


def validate_fixture(fixture):
    utterances = fixture["utterances"]
    ids = [item["id"] for item in utterances]
    if not 1 <= len(ids) <= 12 or len(set(ids)) != len(ids):
        raise ValueError("Invalid fixture size or IDs")
    for item in utterances:
        if not isinstance(item["id"], str) or len(item["id"]) != 3 or item["id"][0] != "U" or not item["id"][1:].isascii() or not item["id"][1:].isdigit():
            raise ValueError("Invalid fixture ID")
        if not isinstance(item["reference"], str) or not 1 <= len(item["reference"]) <= 2000:
            raise ValueError("Invalid reference")
        field_accuracy(item["fields"], item["reference"])
    prompt = fixture["audio_plan"]["stt"]["prompt"]
    if not isinstance(prompt, str) or not prompt or len(prompt) > 2000:
        raise ValueError("Invalid vocabulary prompt")
    variants = fixture["clip_variants"]
    if len(variants) != 2 or {v["condition"] for v in variants} != {"clean", "noisy"} or any(v["source_ids"] != ids for v in variants):
        raise ValueError("Invalid paired clip plan")


def execute(fixture, fixture_path, output, group, ledger_path, client):
    """Execute sequentially, preserving a checkpoint after every completed request."""
    validate_fixture(fixture)
    output.mkdir(exist_ok=False)
    sources = [fixture_path, Path(__file__), ROOT / "src/voice_agent/voice/metrics.py", ROOT / "src/voice_agent/voice/speech.py", ROOT / "src/voice_agent/models/budget.py"]
    before = ledger_snapshot(ledger_path, group)
    report = {"status": "in_progress", "group": group, "ledger_before": before,
              "provenance": {"sha256": {str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sources},
                             "python": sys.version, "platform": platform.platform(),
                             "ffmpeg": subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True, check=True).stdout.splitlines()[0],
                             "audio_plan": fixture["audio_plan"], "normalization": "NFKC, casefold, punctuation to spaces, whitespace collapse; no number expansion",
                             "tts_format": "tts-1 PCM16 mono 24000 Hz", "stt_format": "whisper-1 WAV PCM16 mono 16000 Hz"},
              "limitations": "Synthetic English single-speaker development only; human listening pending. TTFA is first response byte, not live conversational latency. No naturalness or task-success claim.",
              "tts": [], "transcriptions": []}
    checkpoint = lambda: write_json(output / "results.json", report)
    checkpoint()
    try:
        for voice in ("alloy", "nova"):
            for item in fixture["utterances"]:
                pcm, timing = client.synthesize(item["reference"], voice=voice)
                row = {"id": item["id"], "voice": voice, "reference": item["reference"], "timing": timing}
                report["tts"].append(row)
                checkpoint()
                wav = wav_bytes(pcm, 24000)
                row.update(duration_seconds=len(pcm) / 48000, audio=f"{item['id']}_{voice}_24000.wav")
                with (output / row["audio"]).open("xb") as handle:
                    handle.write(wav)
                checkpoint()
        for item in fixture["utterances"]:
            source = next(row for row in report["tts"] if row["voice"] == "alloy" and row["id"] == item["id"])
            clean = resample((output / source["audio"]).read_bytes())
            noisy, snr = noisy_wav(clean, 1600 + int(item["id"][1:]))
            for condition, audio in (("clean", clean), ("noisy", noisy)):
                name = f"{item['id']}_{condition}_16000.wav"
                with (output / name).open("xb") as handle:
                    handle.write(audio)
                for setting, prompt in (("empty", None), ("vocabulary", fixture["audio_plan"]["stt"]["prompt"])):
                    text, timing = client.transcribe(audio, prompt=prompt)
                    row = {"id": item["id"], "condition": condition, "setting": setting, "audio": name,
                           "reference": item["reference"], "hypothesis": text, "reference_fields": item["fields"],
                           "timing": timing, "actual_snr_db": snr if condition == "noisy" else None}
                    report["transcriptions"].append(row)
                    checkpoint()
                    row.update(alignment=word_error_rate(item["reference"], text),
                               fields=field_accuracy(item["fields"], text),
                               field_matches=[{"reference": field, "match": bool(field_accuracy([field], text)["matches"])}
                                              for field in item["fields"]])
                    checkpoint()
        report["aggregates"] = {"tts": {}, "stt": {}}
        for voice in ("alloy", "nova"):
            rows = [r for r in report["tts"] if r["voice"] == voice]
            report["aggregates"]["tts"][voice] = {"ttfa_seconds": latency_summary((r["timing"]["first_byte_ns"] - r["timing"]["started_ns"]) / 1e9 for r in rows),
                                                   "duration_seconds": latency_summary(r["duration_seconds"] for r in rows)}
        for condition in ("clean", "noisy"):
            for setting in ("empty", "vocabulary"):
                rows = [r for r in report["transcriptions"] if r["condition"] == condition and r["setting"] == setting]
                count = sum(r["fields"]["count"] for r in rows)
                matches = sum(r["fields"]["matches"] for r in rows)
                report["aggregates"]["stt"][condition + "_" + setting] = {"wer": corpus_wer((r["reference"], r["hypothesis"]) for r in rows),
                    "fields": {"count": count, "matches": matches, "accuracy": matches / count if count else None},
                    "latency_seconds": latency_summary((r["timing"]["completed_ns"] - r["timing"]["started_ns"]) / 1e9 for r in rows)}
        report["status"] = "comparison_recorded"
    except Exception:
        report["status"] = "failed"
        raise
    finally:
        try:
            after = ledger_snapshot(ledger_path, group)
            report["ledger_after"] = after
            report["conservative_cost_delta_usd"] = str(Decimal(after["conservative_usd"]) - Decimal(before["conservative_usd"]))
        except Exception:
            report["status"] = "failed"
            raise
        finally:
            checkpoint()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--group", help="approved canonical ledger group")
    parser.add_argument("--output-dir", help="new directory beneath recordings/")
    args = parser.parse_args()
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    if not args.execute:
        print(json.dumps({"mode": "plan_only", "execution_available": True, "audio_plan": fixture["audio_plan"],
                          "utterance_count": len(fixture["utterances"]),
                          "clip_count_per_voice": sum(len(v["source_ids"]) for v in fixture["clip_variants"]),
                          "review": fixture["review"]}, indent=2))
        return
    if not args.group or not args.group.strip():
        parser.error("--execute requires a nonempty --group reference")
    try:
        recordings = ROOT / "recordings"
        if recordings.is_symlink():
            raise ValueError("recordings must not be a symlink")
        recordings.mkdir(exist_ok=True)
        output = Path(args.output_dir) if args.output_dir else recordings / ("step16_" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
        output = output.absolute()
        if output.parent.resolve() != recordings.resolve() or output.exists() or output.is_symlink():
            raise ValueError("output must be a new direct child of recordings")
        validate_fixture(fixture)
        load_env()
        client = SpeechClient(os.environ.get("OPENAI_API_KEY"), LEDGER, args.group)
        execute(fixture, FIXTURE, output, args.group, LEDGER, client)
        print("Comparison evidence saved to " + str(output))
    except Exception:
        print("Speech comparison stopped; inspect partial evidence and the canonical ledger before any further action.", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
