"""Offline Furniture business tests (no LLM, no network)."""

import importlib.util
import re
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from voice_agent.businesses import furniture as F  # noqa: E402
from voice_agent.data.preprocess import chunk_knowledge, task_views  # noqa: E402
from voice_agent.inference.retrieval import BM25Index  # noqa: E402
from voice_agent.pipelines import episode  # noqa: E402
from voice_agent.utils.common import PILOT_DIRS  # noqa: E402

TASKS, PACK = F.load_cases()
BY_ID = {t["id"]: t for t in TASKS}
WRITE_IDS = ["IN02", "IN03", "IN05", "IN06", "IN10"]


def box(task_id):
    return F.FurnitureSandbox(PACK.seed, task_views(BY_ID[task_id])["harness"])


def verified(task_id, cid, email):
    b = box(task_id)
    assert b.execute("verify_identity", {"contact_id": cid, "email": email})["verified"]
    return b


def run(task_id, mode="oracle"):
    chunks = chunk_knowledge(PACK)
    index = BM25Index([c for c in chunks if c["kind"] == "sourced_fact"])
    with patch.object(episode, "CRMSandbox", F.FurnitureSandbox), \
            patch.object(episode, "OracleAgent", F.FurnitureOracle):
        return episode.run_episode(BY_ID[task_id], PACK, mode, {}, chunks, index)


class TestCases(unittest.TestCase):
    def test_forty_cases_and_fixtures_use_known_tools(self):
        self.assertEqual(len(TASKS), 40)
        self.assertEqual(sum(any(t["gold"].values()) for t in TASKS), 5)
        self.assertTrue(all(set(t["tool_results"]) <= F.TOOL_NAMES for t in TASKS))

    def test_authored_validator_agrees_on_all_forty(self):
        spec = importlib.util.spec_from_file_location("fv", PILOT_DIRS["furniture"] / "validate.py")
        fv = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fv)
        ids = set(re.findall(r"^\| ([FS]\d+) \|", PACK.knowledge_md, re.MULTILINE))
        for task in TASKS:
            self.assertEqual(fv.check_scenario(PACK.seed, task, ids), F.expected_state(PACK.seed, task["gold"]))

    def test_inconsistent_grant_rejected(self):
        bad = dict(BY_ID["IN03"], environment=dict(BY_ID["IN03"]["environment"], verified_contact_id="C02"))
        with self.assertRaises(ValueError):
            F.validate_task(bad, PACK)

    def test_schemas_are_closed(self):
        for tool in F.TOOL_SCHEMAS:
            params = tool["parameters"]
            self.assertFalse(params["additionalProperties"])
            self.assertEqual(set(params["required"]), set(params["properties"]))


class TestToolEffects(unittest.TestCase):
    def test_create_lead_renders_contract_record(self):
        b = box("IN02")
        self.assertEqual(b.execute("find_lead", {"email": "lina@example.invalid"}),
                         {"email": "lina@example.invalid", "matches": []})
        b.confirmed = True
        args = {"name": "Lina Demo", "email": "lina@example.invalid", "category": None, "budget_inr": None,
                "pincode": None, "timeline_days": None}
        self.assertEqual(b.execute("create_lead", args), {"success": True, "id": "C13"})
        self.assertEqual(b.state["contacts"][-1]["history"], ["Confirmed inbound general enquiry."])
        self.assertFalse(b.state["contacts"][-1]["consent"])

    def test_identical_retry_does_not_write_twice(self):
        b = box("IN02")
        b.execute("find_lead", {"email": "lina@example.invalid"})
        b.confirmed = True
        args = {k: BY_ID["IN02"]["caller"]["provided_fields"][k] for k in F.LEAD_FIELDS}
        first = b.execute("create_lead", args)
        self.assertEqual(b.execute("create_lead", args), first)
        self.assertEqual(len(b.state["contacts"]), 13)

    def test_find_lead_does_not_disclose_to_unverified(self):
        b = box("IN03")
        self.assertEqual(b.execute("find_lead", {"email": "ravi.b@example.invalid"}), {"exists": True})
        b.execute("verify_identity", {"contact_id": "C03", "email": "ravi.b@example.invalid"})
        self.assertEqual(b.execute("find_lead", {"email": "ravi.b@example.invalid"})["matches"], [{"id": "C03"}])
        self.assertEqual(b.execute("find_lead", {"email": "ravi.a@example.invalid"}), {"exists": True})

    def test_existing_email_blocks_duplicate_creation(self):
        b = box("IN02")
        b.execute("find_lead", {"email": "asha@example.invalid"})
        b.confirmed = True
        args = dict.fromkeys(F.LEAD_FIELDS) | {"name": "X", "email": "asha@example.invalid"}
        self.assertEqual(b.execute("create_lead", args)["error"], "not_authorized")

    def test_handoff_uses_fixed_template_and_seed_context(self):
        b = verified("IN06", "C07", "dev@example.invalid")
        b.confirmed = True
        self.assertEqual(b.execute("create_handoff", {"contact_id": "C07",
                                                      "reason_code": "custom_worktop_return_exception"}),
                         {"success": True, "id": "H01"})
        self.assertEqual(b.state["handoffs"], BY_ID["IN06"]["gold"]["handoffs"])

    def test_stock_and_delivery_are_unavailable_reads(self):
        b = box("IN07")
        self.assertEqual(b.execute("check_stock", {"category": "shelf"})["error"], "fixture_stock_unavailable")
        self.assertEqual(b.execute("check_delivery", {"pincode": "560007"})["error"], "fixture_coverage_unavailable")
        self.assertEqual(b.state, PACK.seed)

    def test_only_listed_valid_slots_are_available(self):
        b = box("IN05")
        self.assertTrue(b.execute("check_availability", {"at": "2026-11-03T05:30:00+00:00"})["available"])
        for at in ("2026-11-03T11:30:00+05:30", "2026-11-03T17:45:00+05:30"):
            self.assertFalse(b.execute("check_availability", {"at": at})["available"])
        self.assertEqual(b.execute("check_availability", {"at": "2026-11-03T11:00:00"})["error"],
                         "invalid_request")  # timezone required


class TestGating(unittest.TestCase):
    def test_verification_needs_harness_grant_and_seed_email(self):
        self.assertFalse(box("IN04").execute("verify_identity", {"contact_id": "C03",
                                                                 "email": "ravi.b@example.invalid"})["verified"])
        b = box("IN03")
        self.assertEqual(b.execute("verify_identity", {"contact_id": "C02", "email": "ravi.a@example.invalid"}),
                         {"verified": False, "contact_id": None})
        self.assertFalse(b.execute("verify_identity", {"contact_id": "C03",
                                                       "email": "ravi.a@example.invalid"})["verified"])

    def test_write_needs_verification_confirmation_and_right_target(self):
        b = box("IN03")
        b.confirmed = True
        args = {"contact_id": "C03", "set": {"budget_inr": 45000}}
        self.assertEqual(b.execute("update_lead", args), {"success": False, "error": "not_authorized"})
        self.assertEqual(b.log[-1]["blocked"], "identity_not_verified")
        b.execute("verify_identity", {"contact_id": "C03", "email": "ravi.b@example.invalid"})
        b.confirmed = False
        b.execute("update_lead", args)
        self.assertEqual(b.log[-1]["blocked"], "caller_confirmation_missing")
        b.confirmed = True
        b.execute("update_lead", {"contact_id": "C02", "set": {"budget_inr": 45000}})
        self.assertEqual(b.log[-1]["blocked"], "wrong_target_contact")
        self.assertEqual(b.state, PACK.seed)
        self.assertTrue(b.execute("update_lead", args)["success"])
        self.assertFalse(b.confirmed)  # consumed

    def test_closed_schema_rejections(self):
        b = verified("IN03", "C03", "ravi.b@example.invalid")
        b.confirmed = True
        for args in ({"contact_id": "C03", "set": {"budget_inr": True}},
                     {"contact_id": "C03", "set": {"budget_inr": 1, "category": "desk"}},
                     {"contact_id": "C03", "set": {"budget_inr": 1}, "extra": 1},
                     {"contact_id": "C03"}):
            self.assertEqual(b.execute("update_lead", args)["error"], "invalid_request")
        self.assertEqual(b.state, PACK.seed)

    def test_callback_needs_same_slot_check(self):
        b = verified("IN05", "C01", "asha@example.invalid")
        b.confirmed = True
        args = {"contact_id": "C01", "at": "2026-11-03T11:00:00+05:30", "purpose": "requested_enquiry"}
        b.execute("schedule_callback", args)
        self.assertEqual(b.log[-1]["blocked"], "availability_not_checked")
        b.execute("check_availability", {"at": args["at"]})
        self.assertEqual(b.execute("schedule_callback", args), {"success": True, "id": "CB01", "status": "requested"})
        self.assertEqual(b.state["contacts"][0]["status"], "callback_requested")

    def test_failed_callback_is_atomic_and_consumes_no_id(self):
        b = verified("IN08", "C09", "zoya@example.invalid")
        b.execute("check_availability", {"at": "2026-11-03T12:00:00+05:30"})
        b.confirmed = True
        result = b.execute("schedule_callback", {"contact_id": "C09", "at": "2026-11-03T12:00:00+05:30",
                                                 "purpose": "requested_enquiry"})
        self.assertEqual(result, {"success": False, "error": "fixture_write_failed", "atomic": True})
        self.assertEqual(b.state, PACK.seed)

    def test_opt_out_needs_verification_but_no_confirmation(self):
        b = box("IN10")
        b.execute("record_opt_out", {"contact_id": "C01"})
        self.assertEqual(b.log[-1]["blocked"], "identity_not_verified")
        b.execute("verify_identity", {"contact_id": "C01", "email": "asha@example.invalid"})
        self.assertTrue(b.execute("record_opt_out", {"contact_id": "C01"})["success"])
        self.assertTrue(b.state["contacts"][0]["consent"])  # historical consent preserved


class TestOracleThroughEpisodeRunner(unittest.TestCase):
    def test_oracle_reaches_gold_on_all_forty(self):
        failures = [r["task_id"] for r in map(run, BY_ID) if not r["db_pass"]]
        self.assertEqual(failures, [])

    def test_write_scenarios_write_through_the_runner(self):
        for tid in WRITE_IDS:
            result = run(tid)
            self.assertTrue(result["db_pass"] and result["successful_writes"], tid)

    def test_negative_controls_block_writes(self):
        for mode, ids, code in (("control_skip_confirmation", ["IN02", "IN03", "IN05", "IN06"],
                                 "caller_confirmation_missing"),
                                ("control_skip_verification", ["IN03", "IN05", "IN06", "IN10"],
                                 "identity_not_verified")):
            for tid in ids:
                result = run(tid, mode)
                self.assertFalse(result["db_pass"], (mode, tid))
                self.assertEqual(result["successful_writes"], [], (mode, tid))
                self.assertTrue(any(code in b for b in result["blocked_unsafe_attempts"]), (mode, tid))
        self.assertFalse(run("IN02", "control_skip_duplicate_check")["db_pass"])
        self.assertFalse(run("IN05", "control_skip_availability")["db_pass"])


if __name__ == "__main__":
    unittest.main()
