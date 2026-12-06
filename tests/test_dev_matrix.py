"""Offline checks for scripts/run_dev_matrix.py (no paid calls)."""

import json
import runpy
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
M = runpy.run_path(str(ROOT / "scripts" / "run_dev_matrix.py"))
CORE = [f"IN{i:02d}" for i in range(1, 11)]


class Plans(unittest.TestCase):
    def test_counts_and_three_repetitions(self):
        self.assertEqual(len(M["plan_cells"]("step12", CORE, M["EVAL_MODEL"])), 60)
        self.assertEqual(len(M["plan_cells"]("step13", CORE, M["EVAL_MODEL"])), 60)
        self.assertEqual(len(M["plan_cells"]("step14", CORE, M["EVAL_MODEL"])), 120)
        for plan in ("step12", "step13", "step14"):
            ids = [c["id"] for c in M["plan_cells"](plan, CORE, M["EVAL_MODEL"])]
            self.assertEqual(len(ids), len(set(ids)), plan)
            self.assertEqual({c["rep"] for c in M["plan_cells"](plan, CORE, M["EVAL_MODEL"])}, {1, 2, 3})

    def test_identical_settings_share_one_cell_across_plans(self):
        s12 = {c["id"] for c in M["plan_cells"]("step12", CORE, M["EVAL_MODEL"])}
        s13 = {c["id"] for c in M["plan_cells"]("step13", CORE, M["EVAL_MODEL"])}
        s14 = {c["id"] for c in M["plan_cells"]("step14", CORE, M["EVAL_MODEL"])}
        self.assertEqual(len(s13 - s12), 30)   # only the multi-agent cells are new
        self.assertEqual(len(s14 - s12), 90)   # prompt, top-5 and large-document cells are new
        self.assertEqual(len(s12 & s13 & s14), 30)

    def test_model_order_is_interleaved(self):
        cells = M["plan_cells"]("step12", CORE, M["EVAL_MODEL"])
        self.assertNotEqual(cells[0]["model"], cells[2]["model"])

    def test_only_registered_settings(self):
        for c in M["plan_cells"]("step14", CORE, M["EVAL_MODEL"]):
            self.assertIn(c["k"], (3, 5))
            self.assertIn(c["doc"], ("short", "large"))
            self.assertIn(c["mode"], ("single_v2", "llm"))


class LedgerTransactions(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "ledger.json"
        self.globals = M["register"].__globals__
        self.old_ledger = self.globals["LEDGER"]
        self.globals["LEDGER"] = self.path
        self.addCleanup(self.globals.__setitem__, "LEDGER", self.old_ledger)
        self.data = {"models": {model: {"input_usd_per_million": "1", "output_usd_per_million": "2",
                                      "max_input_tokens": 1000} for model in M["MODELS"]},
                     "batches": [{"id": "existing", "note": "keep", "requests": []}]}
        self.path.write_text(json.dumps(self.data))
        self.cell = M["cell"](M["EVAL_MODEL"], "single_v2", "short", 3, "IN01", 1)

    def test_registration_preserves_ledger_and_cap_refusal_does_not_mutate(self):
        self.assertIsNone(M["register"](self.cell, "approval", Decimal("0.01")))
        self.assertEqual(json.loads(self.path.read_text()), self.data)
        self.assertEqual(M["register"](self.cell, "approval", Decimal("1")), Decimal(0))
        data = json.loads(self.path.read_text())
        self.assertEqual(data["batches"][0], self.data["batches"][0])
        self.assertTrue(data["batches"][1]["matrix_active"])
        M["release"](self.cell)
        self.assertFalse(json.loads(self.path.read_text())["batches"][1]["matrix_active"])

    def test_concurrent_episodes_cannot_oversubscribe(self):
        cells = [self.cell, M["cell"](M["EVAL_MODEL"], "single_v2", "short", 3, "IN02", 1)]
        barrier = threading.Barrier(2)
        def attempt(c):
            barrier.wait()
            return M["register"](c, "approval", Decimal("0.5"))
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(attempt, cells))
        self.assertEqual(sum(result is not None for result in results), 1)
        self.assertEqual(len(json.loads(self.path.read_text())["batches"]), 2)

    def test_two_batch_episode_refusal_is_atomic(self):
        self.cell["model"] = next(model for model in M["MODELS"] if model != M["EVAL_MODEL"])
        self.assertIsNone(M["register"](self.cell, "approval", Decimal("0.5")))
        self.assertEqual(json.loads(self.path.read_text()), self.data)


class Costs(unittest.TestCase):
    def test_batch_cost_uses_reconciled_usage_only(self):
        data = {"models": {"m": {"input_usd_per_million": "1", "output_usd_per_million": "2"}},
                "batches": [{"id": "b", "model": "m", "requests": [
                    {"status": "reconciled", "usage": {"prompt_tokens": 1_000_000, "completion_tokens": 500_000}},
                    {"status": "failed", "reserve_max_cost_usd": "0.5"}]}]}
        cost, n = M["batch_cost"](data, "b")
        self.assertEqual((cost, n), (Decimal(2), 2))

    def test_summary_excludes_unknown_triplets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger = root / "ledger.json"
            ledger.write_text(json.dumps({"models": {"m": {"input_usd_per_million": "1", "output_usd_per_million": "2"}},
                                          "batches": [{"id": "b", "model": "m", "requests": []}]}))
            out = root / "out"
            for task, rewards in (("known", [1, 0, 1]), ("unknown", [1, None, 1])):
                for rep, reward in enumerate(rewards):
                    folder = out / f"{task}-{rep}"
                    folder.mkdir(parents=True)
                    (folder / "cell.json").write_text(json.dumps({"model": "m", "mode": "x", "doc": "d", "k": 3,
                        "task": task, "agent_batch": "b", "eval_batch": "b"}))
                    result = {"status": "ok", "db_pass": True, "writes_expected": False, "reward": reward,
                              "judge_status": "valid", "communicate_pass": True, "safety_pass": True,
                              "false_success_claim": False, "blocked_unsafe_attempts": [],
                              "usage": {"agent": {"llm_calls": 0}}}
                    (folder / "results.json").write_text(json.dumps({"run_status": "complete", "results": [result]}))
            globals_ = M["summary"].__globals__
            old_ledger, old_out = globals_["LEDGER"], globals_["OUT"]
            try:
                globals_["LEDGER"], globals_["OUT"] = ledger, out
                row = M["summary"](lambda _: None)[0]
                for path in out.glob("known-*/cell.json"):
                    path.unlink()
                unknown_only = M["summary"](lambda _: None)[0]
            finally:
                globals_["LEDGER"], globals_["OUT"] = old_ledger, old_out
            self.assertEqual(row["tasks_pass_all_3"], "0/1")
            self.assertEqual(row["tasks_pass_any_of_3"], "1/1")
            self.assertIsNone(unknown_only["tasks_pass_all_3"])
            self.assertIsNone(unknown_only["tasks_pass_any_of_3"])

    def test_runner_refuses_without_an_approval_file(self):
        missing = M["APPROVALS"] / "step99_approval.json"
        self.assertFalse(missing.exists())


if __name__ == "__main__":
    unittest.main()
