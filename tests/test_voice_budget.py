"""Offline tests for the shared voice approval and metered ledger."""
import copy
import json
import multiprocessing
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
from approve_voice_budget import register
from voice_agent.models.budget import BudgetError, CostLedger
from voice_agent.utils.common import write_json


def registration_process(path, queue):
    try:
        register(Path(path), "voice", "user-approval")
        queue.put("ok")
    except BudgetError:
        queue.put("rejected")


def speech_reservation_process(path, queue):
    try:
        queue.put(CostLedger(Path(path), "voice__stt").reserve_metered("whisper-1", 21, 100))
    except BudgetError:
        queue.put("rejected")


class VoiceBudgetTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "ledger.json"
        write_json(self.path, {"starting_credit_usd": "20", "allocations": {"audio_experiments": "4"},
                               "models": {"gpt-4o-mini-2024-07-18": {"input_usd_per_million": "0.15",
                                          "output_usd_per_million": "0.60", "max_input_tokens": 128000}},
                               "batches": []})

    def read(self):
        return json.loads(self.path.read_text())

    def test_approval_cannot_be_reused_with_another_group(self):
        register(self.path, "voice", "user-approval")
        before = self.path.read_bytes()
        with self.assertRaisesRegex(BudgetError, "approval already exists"):
            register(self.path, "another-voice", "user-approval")
        self.assertEqual(before, self.path.read_bytes())

    def test_shared_cap_and_held_speech(self):
        register(self.path, "voice", "user-approval")
        data = self.read()
        for batch in data["batches"]:
            batch["group_max_cost_usd"] = "0.02"
        write_json(self.path, data)
        stt = CostLedger(self.path, "voice__stt")
        text = CostLedger(self.path, "voice__agent")
        request = stt.reserve_metered("whisper-1", 21, 100)
        stt.fail(request, "timeout")
        before = self.path.read_bytes()
        with self.assertRaises(BudgetError):
            text.reserve("gpt-4o-mini-2024-07-18", 800, 100, "AGENT", 0)
        self.assertEqual(before, self.path.read_bytes())
        self.assertEqual(Decimal(self.read()["totals"]["unreconciled_max_usd"]), Decimal("0.0021"))

    def test_text_cost_blocks_speech_and_actual_usage(self):
        register(self.path, "voice", "user-approval")
        data = self.read()
        for batch in data["batches"]:
            batch["group_max_cost_usd"] = "0.02"
        write_json(self.path, data)
        text = CostLedger(self.path, "voice__agent")
        stt = CostLedger(self.path, "voice__stt")
        tts = CostLedger(self.path, "voice__tts")
        request = text.reserve("gpt-4o-mini-2024-07-18", 800, 100, "AGENT", 0)
        text.fail(request, "timeout")
        before = self.path.read_bytes()
        with self.assertRaises(BudgetError):
            tts.reserve_metered("tts-1", 22, 100)
        self.assertEqual(before, self.path.read_bytes())
        request = stt.reserve_metered("whisper-1", 3, 100)
        stt.reconcile_metered(request, 2)
        self.assertEqual(Decimal(self.read()["totals"]["recorded_usage_usd"]), Decimal("0.0002"))
        self.assertNotIn("usage", self.read()["batches"][1]["requests"][0])

    def test_invalid_units_and_unknown_usage(self):
        register(self.path, "voice", "user-approval")
        tts = CostLedger(self.path, "voice__tts")
        for units in (0, -1, True, 1.5, None, 8001):
            before = self.path.read_bytes()
            with self.assertRaises(BudgetError):
                tts.reserve_metered("tts-1", units, 100)
            self.assertEqual(before, self.path.read_bytes())
        request = tts.reserve_metered("tts-1", 100, 100)
        with self.assertRaises(BudgetError):
            tts.reconcile_metered(request, None)
        data = self.read()
        self.assertEqual(data["batches"][2]["requests"][0]["status"], "failed")
        self.assertTrue(data["batches"][2]["halted"])
        self.assertEqual(Decimal(data["totals"]["unreconciled_max_usd"]), Decimal("0.0015"))

    def test_refusal_does_not_mutate_and_group_consistency(self):
        register(self.path, "voice", "user-approval")
        before = self.path.read_bytes()
        for group, reference in (("voice", "approval"), ("another", " ")):
            with self.assertRaises(BudgetError):
                register(self.path, group, reference)
            self.assertEqual(before, self.path.read_bytes())
        data = self.read()
        data["batches"][1]["group_max_cost_usd"] = "3"
        write_json(self.path, data)
        before = self.path.read_bytes()
        with self.assertRaises(BudgetError):
            CostLedger(self.path, "voice__agent").reserve("gpt-4o-mini-2024-07-18", 800, 1, "AGENT", 0)
        self.assertEqual(before, self.path.read_bytes())

    def test_legacy_provenance_group_and_mixed_caps(self):
        register(self.path, "voice", "user-approval")
        data = self.read()
        for batch in data["batches"]:
            del batch["group_max_cost_usd"]
        write_json(self.path, data)
        text = CostLedger(self.path, "voice__agent")
        request = text.reserve("gpt-4o-mini-2024-07-18", 800, 100, "AGENT", 0)
        text.reconcile(request, {"prompt_tokens": 1, "completion_tokens": 1})
        for index in (0, 1, 2):
            data = self.read()
            data["batches"][index]["group_max_cost_usd"] = "2.00"
            write_json(self.path, data)
            before = self.path.read_bytes()
            with self.assertRaises(BudgetError):
                text.reserve("gpt-4o-mini-2024-07-18", 800, 100, "AGENT", 0)
            self.assertEqual(before, self.path.read_bytes())
            del data["batches"][index]["group_max_cost_usd"]
            write_json(self.path, data)

    def test_speech_request_bounds_and_text_isolation(self):
        register(self.path, "voice", "user-approval")
        stt = CostLedger(self.path, "voice__stt")
        tts = CostLedger(self.path, "voice__tts")
        text = CostLedger(self.path, "voice__agent")
        self.assertEqual((stt.limits["max_units_per_request"], stt.limits["max_units_per_batch"],
                          stt.limits["max_request_bytes"], stt.limits["max_audio_seconds"]),
                         (21, 2100, 700000, 20))
        self.assertEqual((tts.limits["max_units_per_request"], tts.limits["max_units_per_batch"],
                          tts.limits["max_request_bytes"], tts.limits["max_audio_seconds"]),
                         (8000, 133333, 64000, 0))
        for units, size in ((22, 640044), (21, 700001)):
            with self.assertRaises(BudgetError):
                stt.reserve_metered("whisper-1", units, size)
        with self.assertRaises(BudgetError):
            text.reserve("gpt-4o-mini-2024-07-18", 800, 640044, "AGENT", 0)
        request = stt.reserve_metered("whisper-1", 21, 640044)
        stt.reconcile_metered(request, 20)
        data = self.read()
        data["batches"][0]["limits"].update(max_request_bytes=700000, max_units_per_request=21)
        write_json(self.path, data)
        with self.assertRaises(BudgetError):
            text.reserve("gpt-4o-mini-2024-07-18", 800, 1, "AGENT", 0)

    def test_registration_process_serialization(self):
        ctx = multiprocessing.get_context("spawn")
        queue = ctx.Queue()
        processes = [ctx.Process(target=registration_process, args=(str(self.path), queue)) for _ in range(4)]
        for process in processes:
            process.start()
        results = [queue.get(timeout=20) for _ in processes]
        for process in processes:
            process.join(20)
            self.assertEqual(process.exitcode, 0)
        self.assertEqual(results.count("ok"), 1)
        self.assertEqual(results.count("rejected"), 3)
        self.assertEqual(len(self.read()["batches"]), 3)

    def test_metered_reservation_process_serialization(self):
        register(self.path, "voice", "user-approval")
        ctx = multiprocessing.get_context("spawn")
        queue = ctx.Queue()
        processes = [ctx.Process(target=speech_reservation_process, args=(str(self.path), queue)) for _ in range(4)]
        for process in processes:
            process.start()
        results = [queue.get(timeout=20) for _ in processes]
        for process in processes:
            process.join(20)
            self.assertEqual(process.exitcode, 0)
        self.assertEqual(results.count("voice__stt-1"), 1)
        self.assertEqual(results.count("rejected"), 3)

    def test_registration_blocks_halted_pending_and_catalog_collision(self):
        register(self.path, "first", "user-approval")
        base = self.read()
        for mutation in ("halt", "pending", "catalog", "credit"):
            data = copy.deepcopy(base)
            if mutation == "halt":
                data["batches"][0]["halted"] = True
            elif mutation == "pending":
                write_json(self.path, data)
                CostLedger(self.path, "first__stt").reserve_metered("whisper-1", 1, 1)
                data = self.read()
            elif mutation == "catalog":
                data["models"]["tts-1"]["unit_price_usd"] = "0.01"
            else:
                data["starting_credit_usd"] = "1"
            write_json(self.path, data)
            before = self.path.read_bytes()
            with self.assertRaises(BudgetError):
                register(self.path, "second", "user-approval")
            self.assertEqual(before, self.path.read_bytes())


if __name__ == "__main__":
    unittest.main()
