"""Offline development fixture and speech metric checks; no model calls."""
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from voice_agent.voice.metrics import corpus_wer, field_accuracy, latency_summary, normalize, word_error_rate


class VoiceMetricsTests(unittest.TestCase):
    def test_normalization(self):
        self.assertEqual(normalize("  Ｃ０１—Hello,  WORLD!  "), "c01 hello world")
        self.assertNotEqual(normalize("twenty"), normalize("20"))

    def test_alignment_and_empty_reference(self):
        result = word_error_rate("a b c", "a x c d")
        self.assertEqual((result["substitutions"], result["deletions"], result["insertions"]), (1, 0, 1))
        self.assertEqual(result["wer"], 2 / 3)
        self.assertEqual(word_error_rate("a b", "a")["deletions"], 1)
        self.assertIsNone(word_error_rate("", "")["wer"])
        self.assertEqual(word_error_rate("", "extra")["insertions"], 1)
        self.assertEqual(word_error_rate("a b", "b a"), word_error_rate("a b", "b a"))

    def test_corpus_weighting_and_fields(self):
        result = corpus_wer([("a b c", "a b c"), ("d", "x"), ("", "extra")])
        self.assertEqual((result["errors"], result["reference_words"], result["wer"]), (2, 4, .5))
        self.assertIsNone(corpus_wer([])["wer"])
        self.assertEqual(field_accuracy(["C01", "anika@example.invalid"], "C01, ANIKA@example.invalid"),
                         {"count": 2, "matches": 2, "accuracy": 1})
        self.assertIsNone(field_accuracy([], "anything")["accuracy"])
        with self.assertRaises(ValueError):
            field_accuracy(["..."], "anything")

    def test_latency(self):
        self.assertEqual(latency_summary(range(1, 21)), {"count": 20, "p50": 10, "p95": 19})
        self.assertEqual(latency_summary([]), {"count": 0, "p50": None, "p95": None})
        with self.assertRaises(ValueError):
            latency_summary([float("nan")])

    def test_fixture_pairs_and_plan_only(self):
        data = json.loads((ROOT / "milestones/M4_training/voice/development.json").read_text())
        ids = {u["id"] for u in data["utterances"]}
        self.assertEqual(len(ids), 12)
        self.assertEqual({v["condition"] for v in data["clip_variants"]}, {"clean", "noisy"})
        for variant in data["clip_variants"]:
            self.assertEqual(len(variant["source_ids"]), 12)
            self.assertEqual(set(variant["source_ids"]), ids)
        for utterance in data["utterances"]:
            self.assertEqual(field_accuracy(utterance["fields"], utterance["reference"])["accuracy"], 1)
        self.assertEqual(len(data["conversations"]), 5)
        script = ROOT / "scripts/compare_speech.py"
        plan = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(plan.stdout)["clip_count_per_voice"], 24)
        result = subprocess.run([sys.executable, str(script), "--execute"], capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(result.stdout)

    @unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg (voice tooling); see README troubleshooting")
    def test_mocked_execution_and_partial_failure(self):
        spec = importlib.util.spec_from_file_location("compare_speech", ROOT / "scripts/compare_speech.py")
        compare = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(compare)
        fixture = json.loads((ROOT / "milestones/M4_training/voice/development.json").read_text())
        fixture["utterances"] = fixture["utterances"][:1]
        for variant in fixture["clip_variants"]:
            variant["source_ids"] = ["U01"]

        class FakeClient:
            def __init__(self, fail=False):
                self.calls = []
                self.fail = fail

            def synthesize(self, text, voice):
                self.calls.append(("tts", voice))
                return b"\x00\x10" * 2400, {"started_ns": 1, "first_byte_ns": 2, "completed_ns": 3}

            def transcribe(self, audio, prompt=None):
                self.calls.append(("stt", prompt))
                if self.fail and len(self.calls) == 4:
                    raise RuntimeError("secret must not be recorded")
                return fixture["utterances"][0]["reference"], {"started_ns": 1, "first_byte_ns": 2, "completed_ns": 3}

        snapshot = {"group": "test", "conservative_usd": "0.01", "batches": {}}
        with tempfile.TemporaryDirectory() as tmp, patch.object(compare, "ledger_snapshot", return_value=snapshot):
            output = Path(tmp) / "run"
            client = FakeClient()
            compare.execute(fixture, compare.FIXTURE, output, "test", compare.LEDGER, client)
            result = json.loads((output / "results.json").read_text())
            self.assertEqual(result["status"], "comparison_recorded")
            self.assertEqual(len(client.calls), 6)
            self.assertEqual(len(result["transcriptions"]), 4)
            self.assertEqual(client.calls[2][1], None)
            self.assertEqual(client.calls[3][1], fixture["audio_plan"]["stt"]["prompt"])
            self.assertEqual(result["aggregates"]["tts"]["alloy"]["ttfa_seconds"]["count"], 1)
            with self.assertRaises(FileExistsError):
                compare.execute(fixture, compare.FIXTURE, output, "test", compare.LEDGER, client)
            failed = Path(tmp) / "failed"
            client = FakeClient(fail=True)
            with self.assertRaises(RuntimeError):
                compare.execute(fixture, compare.FIXTURE, failed, "test", compare.LEDGER, client)
            text = (failed / "results.json").read_text()
            partial = json.loads(text)
            self.assertEqual(partial["status"], "failed")
            self.assertEqual(len(partial["transcriptions"]), 1)
            self.assertEqual(len(client.calls), 4)
            self.assertNotIn("secret", text)

    def test_noise_deterministic_and_bounded(self):
        spec = importlib.util.spec_from_file_location("compare_noise", ROOT / "scripts/compare_speech.py")
        compare = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(compare)
        clean = compare.wav_bytes(b"\x00\x10" * 2000, 16000)
        first, snr = compare.noisy_wav(clean, 1601)
        self.assertEqual((first, snr), compare.noisy_wav(clean, 1601))
        self.assertAlmostEqual(snr, 20, places=1)
        with self.assertRaises(ValueError):
            compare.noisy_wav(compare.wav_bytes(b"\x00\x00" * 100, 16000), 1)


if __name__ == "__main__":
    unittest.main()
