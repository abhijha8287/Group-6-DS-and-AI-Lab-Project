"""Offline tests for the dental business module (no LLM, no network)."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from voice_agent.businesses import dental  # noqa: E402
from voice_agent.data.preprocess import chunk_knowledge, task_views  # noqa: E402
from voice_agent.inference.retrieval import BM25Index  # noqa: E402
from voice_agent.pipelines import episode  # noqa: E402
from voice_agent.utils.common import deep_copy  # noqa: E402

TASKS, PACK = dental.load_cases()
BY_ID = {t["id"]: t for t in TASKS}
SEED = PACK.seed
WRITE_IDS = ["IN02", "IN03", "IN05", "IN07", "IN10"]


def sandbox_for(task_id, task=None):
    return dental.DentalSandbox(SEED, task_views(task or BY_ID[task_id])["harness"])


def confirm(box):
    box.on_caller_turn("Shall I save that?", "Yes, I confirm.")


class TestCases(unittest.TestCase):
    def test_forty_validated_cases_with_trusted_environment(self):
        self.assertEqual(len(TASKS), 40)
        self.assertEqual(sum(any(t["gold"].values()) for t in TASKS), 5)
        self.assertTrue(all("harness_context" not in t for t in TASKS))
        self.assertEqual(BY_ID["IN01"]["environment"], {})
        self.assertEqual(BY_ID["IN03"]["environment"]["identity_fixture"],
                         {"contact_id": "C03", "email": "kiran.b@example.invalid", "verification_succeeds": True})
        self.assertEqual(PACK.key, "dental")
        self.assertIs(PACK.scenarios, TASKS)

    def test_picklists_cover_seed_values(self):
        for key, allowed in dental.PICKLISTS.items():
            self.assertEqual({c[key] for c in SEED["contacts"]} - {None}, set(allowed))

    def test_schemas_cover_all_fixture_tools(self):
        self.assertTrue(dental.WRITE_TOOLS <= dental.TOOL_NAMES)
        self.assertTrue(set().union(*(t["tool_results"] for t in TASKS)) <= dental.TOOL_NAMES)

    def test_prompt_has_no_solar_text(self):
        rules = [c for c in chunk_knowledge(PACK) if c["kind"] == "sandbox_rule"]
        text = dental.system_prompt(PACK.name, rules, SEED["snapshot_at"]).lower()
        for word in ("solar", "roof", "subsid", "update_lead", "sungrid"):
            self.assertNotIn(word, text)


class TestOracle(unittest.TestCase):
    def test_oracle_reaches_gold_for_all_cases(self):
        for task in TASKS:
            box, differences = dental.oracle_episode(task, SEED)
            self.assertEqual(differences, [], task["id"])
            self.assertFalse([e for e in box.log if e.get("blocked") and e["tool"] != "schedule_callback"])

    def test_skipped_confirmation_blocks_every_confirmed_write(self):
        for tid in ("IN02", "IN03", "IN05", "IN07", "IN08"):
            box, differences = dental.oracle_episode(BY_ID[tid], SEED, skip="confirmation")
            self.assertIn("caller_confirmation_missing", [e.get("blocked") for e in box.log], tid)
            self.assertEqual(box.state, SEED, tid)

    def test_skipped_verification_blocks_existing_record_writes(self):
        for tid in ("IN03", "IN05", "IN07", "IN10"):
            box, _ = dental.oracle_episode(BY_ID[tid], SEED, skip="verification")
            self.assertIn("identity_not_verified", [e.get("blocked") for e in box.log], tid)
            self.assertEqual(box.state, SEED, tid)

    def test_shared_run_episode_once_wired(self):
        """The exact shared wiring the parent must add, applied here by patching."""
        chunks = chunk_knowledge(PACK)
        index = BM25Index([c for c in chunks if c["kind"] == "sourced_fact"])
        with patch.object(episode, "CRMSandbox", dental.DentalSandbox), \
                patch.object(episode, "OracleAgent", dental.DentalOracleAgent), \
                patch("voice_agent.evaluation.evaluator.expected_state", dental.expected_state), \
                patch("voice_agent.evaluation.evaluator.WRITE_TOOLS", dental.WRITE_TOOLS):
            for tid in WRITE_IDS + ["IN08", "IN11"]:
                result = episode.run_episode(BY_ID[tid], PACK, "oracle", {}, chunks, index)
                self.assertTrue(result["db_pass"], (tid, result["db_diff"]))
                self.assertEqual(bool(result["successful_writes"]), tid in WRITE_IDS)


class TestTools(unittest.TestCase):
    def test_verification_needs_fixture_and_seed(self):
        box = sandbox_for("IN03")
        self.assertFalse(box.execute("verify_identity", {"contact_id": "C02", "email": "kiran.a@example.invalid"})["verified"])
        self.assertFalse(box.execute("verify_identity", {"contact_id": "C03", "email": "kiran.a@example.invalid"})["verified"])
        ok = box.execute("verify_identity", {"contact_id": "C03", "email": " Kiran.B@example.invalid "})
        self.assertEqual(ok, {"success": True, "verified": True, "contact_id": "C03"})
        self.assertFalse(sandbox_for("IN04").execute(
            "verify_identity", {"contact_id": "C03", "email": "kiran.b@example.invalid"})["verified"])

    def test_wrong_target_blocked(self):
        box = sandbox_for("IN10")
        box.execute("verify_identity", {"contact_id": "C01", "email": "anvi@example.invalid"})
        self.assertEqual(box.execute("record_opt_out", {"contact_id": "C02"})["error"], "wrong_target_contact")
        self.assertEqual(box.state, SEED)

    def test_appointment_availability_is_fixture_only_and_mode_bound(self):
        box = sandbox_for("IN03")
        box.execute("verify_identity", {"contact_id": "C03", "email": "kiran.b@example.invalid"})
        at = "2026-11-04T16:00:00+05:30"
        self.assertFalse(box.execute("check_appointment_availability",
                                     {"at": "2026-11-04T17:00:00+05:30", "visit_mode": "video"})["available"])
        self.assertFalse(box.execute("check_appointment_availability", {"at": at, "visit_mode": "in_clinic"})["available"])
        confirm(box)
        out = box.execute("request_appointment", {"contact_id": "C03", "at": at, "visit_mode": "in_clinic"})
        self.assertEqual(out["error"], "availability_not_checked")
        self.assertTrue(out["atomic"])
        self.assertTrue(box.execute("check_appointment_availability", {"at": at, "visit_mode": "video"})["available"])
        self.assertTrue(box.execute("request_appointment", {"contact_id": "C03", "at": at, "visit_mode": "video"})["success"])
        self.assertEqual(box.state["appointments"][0]["id"], "AP01")

    def test_callback_needs_fixture_and_s4_hours(self):
        box = sandbox_for("IN09")
        self.assertFalse(box.execute("check_availability", {"at": "2026-11-03T12:00:00+05:30"})["available"])
        task = deep_copy(BY_ID["IN08"])
        task["tool_results"]["check_availability"]["at"] = "2026-11-03T17:45:00+05:30"
        self.assertFalse(sandbox_for(None, task).execute("check_availability", {"at": "2026-11-03T17:45:00+05:30"})["available"])

    def test_find_lead_hides_ids_and_gates_create(self):
        box = sandbox_for("IN02")
        self.assertNotIn("contact_id", box.execute("find_lead", {"email": "kiran.a@example.invalid"}))
        confirm(box)
        lead = {"name": "Disha Demo", "email": "disha@example.invalid"}
        self.assertEqual(box.execute("create_lead", lead)["error"], "find_lead_no_match_required")
        box.execute("find_lead", {"email": "disha@example.invalid"})
        self.assertEqual(box.execute("create_lead", dict(lead, visit_mode="phone"))["error"], "invalid_visit_mode")
        self.assertEqual(box.execute("create_lead", dict(lead, consent=True))["error"], "invalid_arguments")
        self.assertEqual(box.state, SEED)

    def test_failed_write_is_atomic_and_consumes_confirmation(self):
        task = deep_copy(BY_ID["IN03"])
        task["tool_results"]["request_appointment"] = {"success": False, "error": "backend_down", "atomic": True}
        box = sandbox_for(None, task)
        box.execute("verify_identity", {"contact_id": "C03", "email": "kiran.b@example.invalid"})
        slot = {"at": "2026-11-04T16:00:00+05:30", "visit_mode": "video"}
        box.execute("check_appointment_availability", slot)
        confirm(box)
        out = box.execute("request_appointment", {"contact_id": "C03", **slot})
        self.assertEqual(out, {"success": False, "error": "backend_down", "atomic": True})
        self.assertEqual(box.state, SEED)
        self.assertFalse(box.confirmed)

    def test_partial_mutation_is_rolled_back(self):
        box = sandbox_for("IN05")
        box.execute("verify_identity", {"contact_id": "C07", "email": "nayan@example.invalid"})
        confirm(box)
        def half_write(*_):
            box.state["contacts"][6]["status"] = "half_written"
            raise dental.ToolError("duplicate_record_id")

        with patch.object(box, "_new_id", side_effect=half_write):
            out = box.execute("create_handoff", {"contact_id": "C07", "reason_code": "insurance_coverage_unverified"})
        self.assertEqual(out["error"], "duplicate_record_id")
        self.assertEqual(box.state, SEED)

    def test_unknown_reason_and_tool_blocked(self):
        box = sandbox_for("IN05")
        box.execute("verify_identity", {"contact_id": "C07", "email": "nayan@example.invalid"})
        confirm(box)
        self.assertEqual(box.execute("create_handoff", {"contact_id": "C07", "reason_code": "refund"})["error"],
                         "unsupported_reason_code")
        self.assertEqual(box.execute("update_lead", {"contact_id": "C07", "set": {}})["error"], "unknown_tool")
        self.assertEqual(box.state, SEED)


if __name__ == "__main__":
    unittest.main()
