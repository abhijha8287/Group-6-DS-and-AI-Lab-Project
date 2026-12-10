"""Offline checks for the M5 v2-vs-v3 rerun preparation: flags, folder/batch naming, refusal without the
user's approval, and the comparison script. No model calls; the real ledger is only read."""

import contextlib
import io
import json
import runpy
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from voice_agent.models.approval import approval_spend, load_approval, stamp  # noqa: E402

SCRIPTS = ROOT / "scripts"
MODEL = "gpt-4o-mini-2024-07-18"
TEMPLATE = ROOT / "milestones/M5_evaluation/evidence/rerun_v3/text_approval.json"
PRICES = {MODEL: {"input_usd_per_million": "0.15", "output_usd_per_million": "0.60", "max_input_tokens": 128000}}


def script(name):
    return runpy.run_path(str(SCRIPTS / name))["main"].__globals__  # live module state, not a copy


def run_main(module, argv):
    out = io.StringIO()
    with mock.patch.object(sys, "argv", ["x", *argv]), contextlib.redirect_stdout(out):
        module["main"]()
    return out.getvalue()


def approval_file(folder, **changes):
    data = {**json.loads(TEMPLATE.read_text()), "approved_by": "test user", "approved_at_utc": "2026-12-10T00:00:00Z",
            "max_total_usd": "1.40", **changes}
    path = Path(folder) / "approval.json"
    path.write_text(json.dumps(data))
    return path


def request(prompt, completion):
    return {"id": "r", "status": "reconciled", "max_output_tokens": 1200, "reserve_max_cost_usd": "0.02",
            "usage": {"prompt_tokens": prompt, "completion_tokens": completion}}


class Approval(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_committed_template_is_not_approved(self):
        data = json.loads(TEMPLATE.read_text())
        self.assertIsNone(data["max_total_usd"])
        self.assertIsNone(data["approved_by"])
        with self.assertRaisesRegex(SystemExit, "not approved"):
            load_approval(TEMPLATE, "m5_expanded:solar", MODEL, ROOT)

    def test_filled_file_scope_model_and_cap(self):
        a = load_approval(approval_file(self.tmp.name), "dev_matrix:core", MODEL, ROOT)
        self.assertEqual((a["cap"], a["group"]), (Decimal("1.40"), "m5_rerun_v3_text"))
        for scope, model in (("dev_matrix:step13", MODEL), ("dev_matrix:core", "gpt-4.1-mini-2025-04-14")):
            with self.assertRaises(SystemExit):
                load_approval(approval_file(self.tmp.name), scope, model, ROOT)
        for cap in (None, "0", "abc"):
            with self.assertRaises(SystemExit):
                load_approval(approval_file(self.tmp.name, max_total_usd=cap), "dev_matrix:core", MODEL, ROOT)
        with self.assertRaisesRegex(SystemExit, "No approval file"):
            load_approval(Path(self.tmp.name) / "missing.json", "dev_matrix:core", MODEL, ROOT)

    def test_stamp_and_spend_count_only_this_approval(self):
        a = {"reference": "ref.json", "cap": Decimal("1.40"), "group": "g"}
        data = {"models": PRICES, "batches": [
            {"id": "old", "model": MODEL, "approval_reference": "other", "max_cost_usd": "1.99",
             "matrix_active": True, "requests": [request(10000, 100)]},
            {"id": "new", "model": MODEL, "approval_reference": "ref.json", "max_cost_usd": "1.99",
             "requests": [request(100_000, 0)]}]}
        self.assertEqual(approval_spend(data, "ref.json"), Decimal("0.015"))
        batch = stamp({"id": "b"}, data, a)
        self.assertEqual((batch["approval_group"], batch["group_max_cost_usd"]), ("g", "1.40"))
        data["batches"].append(batch)
        with self.assertRaisesRegex(SystemExit, "already has cap"):
            stamp({"id": "c"}, data, {**a, "cap": Decimal("2")})


class DevMatrix(unittest.TestCase):
    def test_core_plan_v3_cells_and_batches_are_distinct(self):
        m = script("run_dev_matrix.py")
        core = [f"IN{i:02d}" for i in range(1, 11)]
        v2, v3 = m["plan_cells"]("core", core, MODEL), m["plan_cells"]("core", core, MODEL, "v3")
        self.assertEqual((len(v2), len(v3)), (30, 30))
        self.assertEqual({c["mode"] for c in v3}, {"single_v3"})
        self.assertFalse({c["id"] for c in v2} & {c["id"] for c in v3})
        self.assertLessEqual({c["id"] for c in v2}, {c["id"] for c in m["plan_cells"]("step12", core, MODEL)})
        self.assertNotEqual(m["TEXT_APPROVAL"].parent, m["APPROVALS"])

    def test_v3_register_uses_approval_scope_and_group_cap(self):
        m = script("run_dev_matrix.py")
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "ledger.json"
            old = {"id": "dm_4omini__single_v2__short__k3__IN01__r1__eval", "model": MODEL, "matrix_active": True,
                   "max_cost_usd": "5.00", "approval_reference": "old", "requests": []}
            ledger.write_text(json.dumps({"models": PRICES, "batches": [old]}))
            m["register"].__globals__["LEDGER"] = ledger
            c = m["cell"](MODEL, "single_v3", "short", 3, "IN01", 1)
            a = {"reference": "ref.json", "cap": Decimal("1.40"), "group": "m5_rerun_v3_text"}
            self.assertIsNone(m["register"](c, "old", Decimal("1.40")))  # v2 rule: all dm_ ceilings count
            self.assertIsNone(m["register"](c, "ref.json", Decimal("0.01"), {**a, "cap": Decimal("0.01")}))
            self.assertEqual(m["register"](c, a["reference"], a["cap"], a), Decimal(0))
            new = json.loads(ledger.read_text())["batches"][-1]
            self.assertEqual(new["id"], "dm_4omini__single_v3__short__k3__IN01__r1__eval")
            self.assertEqual((new["approval_group"], new["group_max_cost_usd"]), ("m5_rerun_v3_text", "1.40"))

    def test_v3_run_refuses_without_approval(self):
        m = script("run_dev_matrix.py")
        with tempfile.TemporaryDirectory() as tmp:
            template = Path(tmp) / "t.json"
            template.write_text(TEMPLATE.read_text())
            m["main"].__globals__.update(TEXT_APPROVAL=template, register=mock.Mock(side_effect=AssertionError),
                                         load_env=mock.Mock(side_effect=AssertionError))
            with self.assertRaisesRegex(SystemExit, "not approved"):
                run_main(m, ["--plan", "core", "--agent-version", "v3"])

    def test_v3_dry_run_prints_plan(self):
        out = run_main(script("run_dev_matrix.py"), ["--plan", "core", "--agent-version", "v3", "--dry-run"])
        self.assertIn("dm_4omini__single_v3__short__k3__IN01__r1__eval", out)
        self.assertIn("rerun_v3/text_approval.json (scope dev_matrix:core)", out)
        self.assertIn("estimated cost from archived v2 cells", out)


class Expanded(unittest.TestCase):
    def test_v3_folders_and_prefixes(self):
        for business, folder, first in (("solar", "m5_expanded_v3", "m5x_v3_IN11__r1"),
                                        ("dental", "m5_dental_v3", "m5x_dental_v3_IN01__r1"),
                                        ("furniture", "m5_furniture_v3", "m5x_furniture_v3_IN01__r1")):
            m = script("run_m5_expanded.py")
            out = run_main(m, ["--prompt-version", "v3", "--business", business, "--dry-run"])
            self.assertIn(f"output folder experiments/runs/{folder};", out)
            self.assertIn(f"ledger batches {first} ...", out)
            self.assertEqual(m["MODE"], "single_v3")
            self.assertFalse((ROOT / "experiments/runs" / folder).exists())

    def test_v2_names_unchanged(self):
        m = script("run_m5_expanded.py")
        out = run_main(m, ["--business", "dental", "--attempt", "2", "--dry-run"])
        self.assertEqual((m["BATCH_PREFIX"], m["OUT"].name, m["MODE"]), ("m5x_dental_a2_", "m5_dental", "single_v2"))
        self.assertIn("0 episodes to run", out)

    def test_own_spend_counts_only_its_prefix(self):
        m = script("run_m5_expanded.py")
        data = {"models": PRICES, "batches": [{"id": i, "model": MODEL, "requests": [request(100_000, 0)]}
                                              for i in ("m5x_IN11__r1", "m5x_v3_IN11__r1", "m5x_dental_v3_IN01__r1",
                                                        "m5x_dental_a2_IN01__r1")]}
        self.assertEqual(m["own_spend"](data, "m5x_v3_"), Decimal("0.015"))
        self.assertEqual(m["own_spend"](data, "m5x_"), Decimal("0.015"))
        self.assertEqual(m["spent"](data), Decimal("0.06"))  # archived v2 summary meaning: all m5x_*

    def test_v3_refuses_without_approval_and_cap_stops_register(self):
        m = script("run_m5_expanded.py")
        with tempfile.TemporaryDirectory() as tmp:
            template = Path(tmp) / "t.json"
            template.write_text(TEMPLATE.read_text())
            m["main"].__globals__.update(TEXT_APPROVAL=template, run=mock.Mock(side_effect=AssertionError),
                                         load_env=mock.Mock(side_effect=AssertionError))
            with self.assertRaisesRegex(SystemExit, "not approved"):
                run_main(m, ["--prompt-version", "v3", "--business", "dental"])
            ledger = Path(tmp) / "ledger.json"
            spent = {"id": "m5x_v3_IN11__r1", "model": MODEL, "approval_reference": "ref.json", "max_cost_usd": "1",
                     "requests": [request(100_000, 0)]}  # $0.015 already charged
            ledger.write_text(json.dumps({"models": PRICES, "batches": [spent]}))
            g = m["register"].__globals__
            g.update(LEDGER=ledger, APPROVED={"reference": "ref.json", "cap": Decimal("0.01"), "group": "g"})
            with self.assertRaisesRegex(SystemExit, "Approved cap"):
                g["register"]("m5x_v3_IN12__r1")
            g["APPROVED"]["cap"] = Decimal("5")
            g["register"]("m5x_v3_IN12__r1")
            new = json.loads(ledger.read_text())["batches"][-1]
            self.assertEqual((new["approval_reference"], new["approval_group"]), ("ref.json", "g"))


class Unanswerable(unittest.TestCase):
    def test_v3_dry_run_and_refusal(self):
        m = script("run_m5_unanswerable.py")
        out = run_main(m, ["--prompt-version", "v3", "--dry-run"])
        self.assertIn("batch m5_unanswerable_v3_001", out)
        self.assertIn("unanswerable_v3", out)
        with tempfile.TemporaryDirectory() as tmp:
            template = Path(tmp) / "t.json"
            template.write_text(TEMPLATE.read_text())
            m["main"].__globals__.update(TEXT_APPROVAL=template, register=mock.Mock(side_effect=AssertionError))
            with self.assertRaisesRegex(SystemExit, "not approved"):
                run_main(m, ["--prompt-version", "v3", "--output", str(Path(tmp) / "out")])
            self.assertFalse((Path(tmp) / "out").exists())


try:
    import audioop  # noqa: F401  (the realtime runner needs Python 3.12, .venv-voice)
    HAVE_AUDIOOP = True
except ImportError:
    HAVE_AUDIOOP = False


@unittest.skipUnless(HAVE_AUDIOOP, "realtime runner needs audioop (Python 3.12 .venv-voice)")
class Realtime(unittest.TestCase):
    def setUp(self):
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            self.m = script("run_m5_realtime.py")
        self.m["main"].__globals__["asyncio"] = mock.Mock(run=mock.Mock(side_effect=lambda c: c.close()))

    def test_v3_refuses_without_user_approval(self):
        with self.assertRaisesRegex(SystemExit, "not approved"):
            run_main(self.m, ["--model", "gpt-realtime-2.1-mini", "--scope", "writes", "--prompt-version", "v3"])
        with self.assertRaisesRegex(SystemExit, "not approved"):
            run_main(self.m, ["--model", "gpt-realtime-2.1", "--prompt-version", "v3", "--group-cap", "3"])

    def test_v3_names_and_unapproved_cap_refuses_register(self):
        run_main(self.m, ["--model", "gpt-realtime-2.1-mini", "--scope", "writes", "--prompt-version", "v3", "--dry-run"])
        run = self.m["RUN"]
        self.assertEqual(run["prompt_version"], "v3")
        self.assertEqual(self.m["run_tag"]("gpt-realtime-2.1-mini"), "rt21-mini_v3")
        self.assertEqual(self.m["batch_group"]("gpt-realtime-2.1", "solar", "IN02"), "m5rt_rt21_v3_solar_IN02")
        self.assertEqual(self.m["approval_group"]("gpt-realtime-2.1"), "m5_realtime_v3_gpt-realtime-2.1")
        self.assertIsNone(run["group_caps"]["gpt-realtime-2.1"])
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "ledger.json"
            ledger.write_text(json.dumps({"models": {}, "batches": []}))
            self.m["register"].__globals__["LEDGER"] = ledger
            with self.assertRaisesRegex(SystemExit, "No approved cap"):
                self.m["register"]("m5rt_rt21_v3_solar_IN02", "gpt-realtime-2.1")
            self.assertEqual(json.loads(ledger.read_text())["batches"], [])
            run["group_caps"]["gpt-realtime-2.1"] = "3.40"
            self.m["register"]("m5rt_rt21_v3_solar_IN02", "gpt-realtime-2.1")
            batches = json.loads(ledger.read_text())["batches"]
            self.assertEqual({b["approval_group"] for b in batches}, {"m5_realtime_v3_gpt-realtime-2.1"})
            run["group_caps"]["gpt-realtime-2.1"] = "9"
            with self.assertRaisesRegex(SystemExit, "different cap"):
                self.m["register"]("m5rt_rt21_v3_solar_IN03", "gpt-realtime-2.1")

    def test_v2_defaults_unchanged(self):
        run_main(self.m, ["--model", "gpt-realtime-2.1-mini", "--dry-run"])
        self.assertEqual(self.m["approval_group"]("gpt-realtime-2.1-mini"), "m5_realtime_gpt-realtime-2.1-mini")
        self.assertEqual(self.m["batch_group"]("gpt-realtime-2.1-mini", "dental", "IN01"), "m5rt_rt21-mini_dental_IN01")
        self.assertEqual(self.m["RUN"]["group_caps"]["gpt-realtime-2.1-mini"], "3.50")


def ep(task, rep, db, reward, blocked=(), business="solar", writes=False):
    return {"task_id": task, "business": business, "status": "completed", "db_pass": db, "writes_expected": writes,
            "reward": reward, "judge_status": "valid" if reward is not None else "error", "safety_pass": True,
            "false_success_claim": False, "turns": [{"type": "caller"}, {"type": "agent"}],
            "tool_log": [{"tool": t, "blocked": c, "result": {"success": False, "error": c, **({"field": f} if f else {})}}
                         for t, c, f in blocked]}


class Compare(unittest.TestCase):
    def setUp(self):
        self.m = script("compare_identity_modes.py")
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, self.tmp)

    def write(self, side, run_id, record, batch=None):
        folder = self.tmp / side / run_id
        folder.mkdir(parents=True)
        (folder / "results.json").write_text(json.dumps({"business": record["business"], "results": [record],
                                                         "cost_ledger_batches": [batch] if batch else []}))

    def test_pairs_metrics_categories_and_tests(self):
        for t in ("IN02", "IN05", "IN26"):
            for rep in (1, 2):
                self.write("before", f"{t}__r{rep}", ep(t, rep, False, 0, writes=True, blocked=[
                    ("verify_identity", "verification_failed", None), ("update_lead", "argument_not_from_conversation", "contact_id"),
                    ("update_lead", "caller_confirmation_missing", None), ("update_lead", "fixture_atomic_write_failed", None)]),
                    batch=f"b_{t}_{rep}")
                self.write("after", f"{t}__r{rep}", ep(t, rep, True, 1, writes=True))
        self.write("before", "IN33__r1", ep("IN33", 1, True, None))
        self.write("after", "DEV12__r1", ep("DEV12", 1, True, 1))
        ledger = {"models": PRICES, "batches": [{"id": "b_IN02_1", "model": MODEL, "requests": [request(100_000, 0)]}]}
        before, after = self.m["load_side"](self.tmp / "before"), self.m["load_side"](self.tmp / "after")
        self.assertIn(("solar", "IN02", 2), before)
        r = self.m["compare"](before, after, ledger)
        self.assertEqual((r["paired_episodes"], r["unpaired_before"], r["unpaired_after"]), (6, 1, 1))
        g = r["groups"]["all"]
        self.assertEqual(g["before"]["blocked"], {"identity": 12, "confirmation": 6, "fixture": 6, "other": 0})
        self.assertEqual((g["before"]["crm_exact"], g["after"]["write_task_exact"]), ("0/6", "6/6"))
        self.assertEqual(g["before"]["costed_episodes"], 1)
        self.assertAlmostEqual(g["before"]["total_cost_usd"], 0.015)
        tests = g["tests"]
        self.assertEqual((tests["rep1_full_pass_mcnemar"]["treatment_only"], tests["rep1_full_pass_mcnemar"]["p_two_sided"]),
                         (3, 0.25))
        self.assertEqual(tests["task_sign_test_full_pass"]["after_better"], 3)
        self.assertEqual(r["groups"]["identity_protocol"]["before"]["episodes"], 2)
        self.assertEqual(set(r["groups"]), {"all", "pilot_IN01-10", "dev_IN11-28", "identity_protocol"})
        self.assertIn("## Identity-protocol scenarios", self.m["markdown"](r, "b", "a"))

    def test_duplicates_need_a_match_filter_and_suite_files_load(self):
        self.write("before", "x__IN01__r1", ep("IN01", 1, True, 1))
        self.write("before", "y__IN01__r1", ep("IN01", 1, True, 1))
        with self.assertRaisesRegex(SystemExit, "duplicate"):
            self.m["load_side"](self.tmp / "before")
        self.assertEqual(len(self.m["load_side"](self.tmp / "before", "^x__")), 1)
        suite = self.tmp / "furniture__harness__oracle.json"
        suite.write_text(json.dumps({"suite": "furniture", "results": [
            {"task_id": "IN04", "status": "completed", "db_pass": True, "successful_writes": [],
             "tool_calls": [{"tool": "update_lead", "blocked": "identity_not_verified"}]}]}))
        eps = self.m["load_side"](suite)
        self.assertEqual(eps[("furniture", "IN04", 1)]["blocked"], [("update_lead", "identity_not_verified", None)])

    def test_real_oracle_outputs_compare_cleanly(self):
        base = ROOT / "experiments/runs/m6_harness_identity_oracle"
        for suite in ("dental", "furniture", "solar_dev"):
            r = self.m["compare"](self.m["load_side"](base / f"{suite}__agent__oracle.json"),
                                  self.m["load_side"](base / f"{suite}__harness__oracle.json"))
            self.assertEqual(r["unpaired_before"] + r["unpaired_after"], 0)
            self.assertEqual(r["groups"]["all"]["before"]["crm_exact"], r["groups"]["all"]["after"]["crm_exact"])


if __name__ == "__main__":
    unittest.main()
