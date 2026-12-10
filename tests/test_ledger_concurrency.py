"""Offline tests for opt-in concurrent reservations in the cost ledger (synthetic prices, temp files only)."""
import json
import sys
import tempfile
import threading
import time
import unittest
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from voice_agent.models.budget import BudgetError, CostLedger
from voice_agent.utils.common import write_json

COST = Decimal("0.019920")  # synthetic worst case for 1200 output tokens over the full 128k context
FULL_USAGE = {"prompt_tokens": 128000, "completion_tokens": 1200}  # reconciles at exactly COST
LIMITS = {"max_requests": 10, "max_output_tokens": 1200, "max_request_bytes": 256000, "max_retries": 1,
          "max_caller_turns": 12, "max_tool_steps": 8, "max_audio_seconds": 0}


def batch(batch_id, group=None, group_cap=None, cap="1.00"):
    entry = {"id": batch_id, "allocation": "test", "approved": True, "approval_reference": "offline-test",
             "max_cost_usd": cap, "model": "synthetic", "limits": dict(LIMITS), "requests": []}
    if group is not None:
        entry.update(approval_group=group, group_max_cost_usd=group_cap)
    return entry


class LedgerConcurrencyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "ledger.json"

    def write(self, *batches):
        write_json(self.path, {
            "starting_credit_usd": "1.00",
            "models": {"synthetic": {"input_usd_per_million": "0.15", "output_usd_per_million": "0.60",
                                     "max_input_tokens": 128000}},
            "allocations": {"test": "1.00"}, "batches": list(batches)})

    def ledger(self, batch_id="a", **kwargs):
        kwargs.setdefault("wait_timeout_s", 0.3)
        kwargs.setdefault("poll_interval_s", 0.02)
        return CostLedger(self.path, batch_id, **kwargs)

    @staticmethod
    def reserve(ledger):
        return ledger.reserve("synthetic", 1200, 100, "AGENT", 0)

    def group_spend(self, group):
        data = json.loads(self.path.read_text())
        return sum((Decimal(r["reserve_max_cost_usd"]) for b in data["batches"] if b.get("approval_group") == group
                    for r in b["requests"]), Decimal(0))

    def test_default_refuses_second_pending_at_once(self):
        self.write(batch("a"))
        ledger = CostLedger(self.path, "a")
        self.assertEqual(ledger.max_concurrent, 1)
        self.reserve(ledger)
        start = time.monotonic()
        with self.assertRaisesRegex(BudgetError, "^Pending request requires reconciliation before further paid calls$"):
            self.reserve(ledger)
        self.assertLess(time.monotonic() - start, 0.2)  # no waiting in the default mode

    def test_invalid_max_concurrent_rejected(self):
        for bad in (0, 9, 2.0, "2", True):
            with self.assertRaises(BudgetError):
                CostLedger(self.path, "a", max_concurrent=bad)

    def test_two_allowed_third_waits_then_refuses(self):
        self.write(batch("a"))
        ledger = self.ledger(max_concurrent=2)
        self.reserve(ledger)
        self.reserve(ledger)
        start = time.monotonic()
        with self.assertRaisesRegex(BudgetError, "Pending request"):
            self.reserve(ledger)
        self.assertGreaterEqual(time.monotonic() - start, 0.25)  # it waited before refusing
        self.assertEqual(len(json.loads(self.path.read_text())["batches"][0]["requests"]), 2)

    def test_metered_reservations_share_the_in_flight_limit(self):
        self.write(batch("a"))
        data = json.loads(self.path.read_text())
        data["models"]["meter"] = {"billing_unit": "audio_second", "unit_price_usd": "0.0001"}
        data["batches"].append({**batch("m"), "model": "meter", "limits": dict(
            LIMITS, max_request_bytes=700000, max_audio_seconds=20, max_units_per_request=60,
            max_units_per_batch=1200)})
        write_json(self.path, data)
        self.reserve(self.ledger("a", max_concurrent=2))
        meter = self.ledger("m", max_concurrent=2)
        meter.reserve_metered("meter", 10, 100)
        with self.assertRaisesRegex(BudgetError, "Pending request"):
            meter.reserve_metered("meter", 10, 100)

    def test_combined_pending_reservations_respect_group_cap(self):
        cap = "0.05"  # two worst-case reservations fit (0.03984), a third (0.05976) does not
        self.write(batch("a", "g", cap), batch("b", "g", cap))
        a, b = self.ledger("a", max_concurrent=3), self.ledger("b", max_concurrent=3)
        self.reserve(a)
        self.reserve(b)
        with self.assertRaisesRegex(BudgetError, "Pending reservations leave too little budget"):
            self.reserve(a)  # fewer than 3 in flight, but all pending together would break the group cap
        self.assertLessEqual(self.group_spend("g"), Decimal(cap))

    def test_refusal_that_happens_with_nothing_pending_fails_immediately(self):
        self.write(batch("a", "g", "0.035"), batch("b"))
        a = self.ledger("a", max_concurrent=2, wait_timeout_s=10)
        rid = self.reserve(a)
        a.reconcile(rid, FULL_USAGE)  # 0.01992 recorded; another 0.01992 can never fit under 0.035
        self.reserve(self.ledger("b", max_concurrent=2))  # unrelated request in flight
        start = time.monotonic()
        with self.assertRaisesRegex(BudgetError, "^Budget exceeded$"):
            self.reserve(a)
        self.assertLess(time.monotonic() - start, 1)

    def test_waits_then_succeeds_after_reconcile(self):
        self.write(batch("a"))
        ledger = self.ledger(max_concurrent=2, wait_timeout_s=10)
        first = self.reserve(ledger)
        self.reserve(ledger)
        out = {}

        def third():
            out["start"] = time.monotonic()
            out["id"] = self.reserve(ledger)
            out["end"] = time.monotonic()

        worker = threading.Thread(target=third)
        worker.start()
        time.sleep(0.3)
        self.assertNotIn("id", out)  # still waiting
        ledger.reconcile(first, FULL_USAGE)
        worker.join(5)
        self.assertEqual(out["id"], "a-3")
        self.assertGreaterEqual(out["end"] - out["start"], 0.25)

    def test_halted_batch_blocks_without_waiting(self):
        self.write(batch("a"), batch("b"))
        a = self.ledger("a", max_concurrent=3, wait_timeout_s=10)
        self.reserve(a)
        self.ledger("b", max_concurrent=3).halt("manual_review")
        start = time.monotonic()
        with self.assertRaisesRegex(BudgetError, "halted"):
            self.reserve(a)
        self.assertLess(time.monotonic() - start, 1)

    def test_thread_race_never_overruns_caps(self):
        cap = "0.10"  # exactly five worst-case reservations fit (0.0996)
        self.write(batch("a", "g", cap), batch("b", "g", cap))
        n = 3
        lock = threading.Lock()
        granted, violations = [], []
        go = threading.Barrier(8)

        def worker(batch_id):
            ledger = self.ledger(batch_id, max_concurrent=n, wait_timeout_s=10, poll_interval_s=0.005)
            go.wait()
            while True:
                try:
                    rid = self.reserve(ledger)
                except BudgetError as err:
                    if "Pending" in str(err):
                        violations.append(f"timed out waiting: {err}")
                    return
                with ledger._locked():  # observe the committed state atomically
                    data = json.loads(self.path.read_text())
                    pending = sum(r["status"] == "pending" for b in data["batches"] for r in b["requests"])
                    spend = sum(Decimal(r["reserve_max_cost_usd"]) for b in data["batches"] for r in b["requests"])
                if pending > n or spend > Decimal(cap):
                    violations.append((pending, spend))
                with lock:
                    granted.append(rid)
                time.sleep(0.01)
                ledger.reconcile(rid, FULL_USAGE)

        threads = [threading.Thread(target=worker, args=("ab"[i % 2],)) for i in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
        self.assertFalse(any(t.is_alive() for t in threads))
        self.assertEqual(violations, [])
        self.assertEqual(len(granted), 5)
        self.assertEqual(len(set(granted)), 5)
        self.assertLessEqual(self.group_spend("g"), Decimal(cap))
        data = json.loads(self.path.read_text())
        self.assertTrue(all(r["status"] == "reconciled" for b in data["batches"] for r in b["requests"]))


if __name__ == "__main__":
    unittest.main()
