"""ResumableSandbox: harness-bound identity, store-backed case/callback tools and fixtures (offline)."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from voice_agent.cases.sandbox import ResumableSandbox  # noqa: E402
from voice_agent.cases.store import CaseStore  # noqa: E402
from voice_agent.cases.tools import RESUMABLE_TOOL_SCHEMAS  # noqa: E402
from voice_agent.utils.common import read_json  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SEED = read_json(ROOT / "milestones/M6_deployment/resumable/crm_seed.json")
NOW = "2026-11-02T11:00:00+05:30"
FRI_3PM, FRI_4PM, THU_11 = "2026-11-06T15:00:00+05:30", "2026-11-06T16:00:00+05:30", "2026-11-05T11:00:00+05:30"
REASON = "bill_in_other_name_documents"
FACTS = {"bill_holder_relationship": "spouse", "property_owner": "joint", "application_type": "net_metering"}
EMAILS = {"C13": "meera@example.invalid", "C14": "arjun@example.invalid", "C01": None}


def harness(contact="C13", ok=True, tool_results=None, now=NOW):
    email = EMAILS.get(contact) or next(c["email"] for c in SEED["contacts"] if c["id"] == contact)
    return {"environment": {"identity_fixture": {"contact_id": contact, "email": email, "verification_succeeds": ok}},
            "tool_results": tool_results or {}, "now": now}


class SandboxCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = CaseStore.open(Path(self.tmp.name) / "s.sqlite")
        self.store.init_from_seed(SEED)
        self.n = 0

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def session(self, contact="C13", **kw):
        self.n += 1
        return ResumableSandbox(SEED, harness(contact, **kw), store=self.store, session_id=f"S{self.n}")

    @staticmethod
    def confirm(sb, agent_text, caller="Yes, please."):
        sb.on_caller_turn(agent_text, caller)

    def booked(self, sb, at=FRI_4PM, readback="Friday 6 November at 4 pm, shall I save that?"):
        self.assertTrue(sb.execute("check_availability", {"at": at})["available"])
        self.confirm(sb, readback)
        return sb.execute("schedule_callback", {"at": at})

    def active(self):
        return [c for c in self.store.export()["callbacks"] if c["status"] == "active"]


class Identity(SandboxCase):
    def test_schemas_never_take_contact_id(self):
        names = {t["name"] for t in RESUMABLE_TOOL_SCHEMAS}
        self.assertNotIn("verify_identity", names)
        for tool in RESUMABLE_TOOL_SCHEMAS:
            self.assertNotIn("contact_id", tool["parameters"]["properties"], tool["name"])

    def test_bound_contact_and_unverified(self):
        sb = self.session()
        self.assertEqual(sb.session_contact_id, "C13")
        self.assertEqual(sb.execute("get_case", {}), {"success": True, "case": None})
        self.assertEqual(sb.execute("get_case", {"contact_id": "C12"})["error"], "invalid_arguments")
        anon = self.session(ok=False)
        self.assertIsNone(anon.session_contact_id)
        self.assertEqual(anon.execute("get_case", {})["error"], "identity_not_verified")
        self.confirm(anon, "Shall I save?")
        self.assertEqual(anon.execute("record_case_details", {"reason_code": REASON, "details": FACTS})["error"],
                         "identity_not_verified")
        self.assertEqual(self.store.export()["sessions"][-1]["contact_id"], None)

    def test_cannot_touch_another_contacts_callback(self):
        sb = self.session()  # C12 owns the seed's CB00
        self.confirm(sb, "Cancel the 11 am callback on Tuesday?")
        self.assertEqual(sb.execute("cancel_callback", {"callback_id": "CB00"})["error"], "unknown_callback")
        self.assertEqual(self.store.get_callback("CB00")["status"], "active")


class CaseFlow(SandboxCase):
    def test_details_handoff_and_resume_across_sessions(self):
        sb = self.session()
        self.assertEqual(sb.execute("record_case_details", {"reason_code": REASON, "details": FACTS})["error"],
                         "caller_confirmation_missing")
        self.assertEqual(sb.execute("record_case_details", {"reason_code": REASON,
                                                            "details": {"property_owner": "landlord"}})["error"],
                         "invalid_property_owner")
        self.confirm(sb, "Bill in your spouse's name, owned jointly, for net metering. Shall I save that?")
        out = sb.execute("record_case_details", {"reason_code": REASON, "details": FACTS})
        self.assertEqual((out["case_id"], out["step"]), ("K01", "ready_for_handoff"))
        self.assertEqual(sb.execute("create_handoff", {"reason_code": REASON})["error"], "caller_confirmation_missing")
        self.confirm(sb, "Shall I send this to our staff for review?")
        out = sb.execute("create_handoff", {"reason_code": REASON})
        self.assertEqual((out["id"], out["duplicate"]), ("H01", False))
        context = self.store.get_handoff("H01")["context"]
        self.assertEqual(context["caller_confirmed"], FACTS)
        self.assertEqual(context["seed_not_reconfirmed"]["location"], "Pune")
        self.assertEqual(sb.execute("create_handoff", {"reason_code": REASON})["duplicate"], True)
        sb.end("dropped")

        self.store.resolve_handoff("H01", "ST01", {"text": "Bring these.", "documents": ["Latest bill"],
                                                   "callback_recommended": True}, None, NOW)
        later = self.session(now="2026-11-03T10:00:00+05:30")
        case = later.execute("get_case", {})["case"]
        self.assertEqual(case["step"], "decision_ready")
        self.assertEqual(case["facts"]["property_owner"]["source"], "caller_confirmed")
        self.assertEqual(case["decision"]["documents"], ["Latest bill"])
        other = self.session("C01")
        self.assertIsNone(other.execute("get_case", {})["case"])  # no disclosure of C13's case

    def test_correction_needs_confirmation_and_is_logged(self):
        sb = self.session()
        self.confirm(sb, "Shall I save that?")
        sb.execute("record_case_details", {"reason_code": REASON, "details": FACTS})
        self.confirm(sb, "Change the owner to you alone?", "Yes, but wait")
        self.assertEqual(sb.execute("record_case_details", {"reason_code": REASON,
                                                            "details": {"property_owner": "self"}})["error"],
                         "caller_confirmation_missing")
        self.confirm(sb, "Change the owner to you alone?")
        out = sb.execute("record_case_details", {"reason_code": REASON, "details": {"property_owner": "self"}})
        self.assertEqual(out["corrected"], ["property_owner"])

    def test_update_lead_persists_to_next_session(self):
        sb = self.session()
        self.confirm(sb, "Change your shading to morning shade?")
        self.assertTrue(sb.execute("update_lead", {"set": {"shading": "morning_neighbour_shadow"}})["success"])
        self.assertEqual(self.session()._contact("C13")["shading"], "morning_neighbour_shadow")


class Callbacks(SandboxCase):
    def test_time_bound_confirmation(self):
        sb = self.session()
        self.assertTrue(sb.execute("check_availability", {"at": FRI_3PM})["available"])
        self.assertTrue(sb.execute("check_availability", {"at": FRI_4PM})["available"])
        self.confirm(sb, "Friday at 3 pm, shall I save?", "Yes, actually make it 4")
        self.assertEqual(sb.execute("schedule_callback", {"at": FRI_4PM})["error"], "caller_confirmation_missing")
        self.confirm(sb, "Friday 6 November at 4 pm, shall I save that?", "Yes")
        self.assertEqual(sb.execute("schedule_callback", {"at": FRI_3PM})["error"], "confirmed_time_mismatch")
        out = sb.execute("schedule_callback", {"at": FRI_4PM})
        self.assertEqual((out["success"], out["duplicate"]), (True, False))
        self.assertEqual(len([c for c in self.active() if c["contact_id"] == "C13"]), 1)
        self.assertEqual(sb.execute("get_case", {})["case"]["step"], "callback_active")

    def test_shared_calendar_conflict_across_contacts(self):
        self.assertTrue(self.booked(self.session("C14"))["success"])
        sb = self.session()
        self.assertFalse(sb.execute("check_availability", {"at": FRI_4PM})["available"])
        self.confirm(sb, "Friday 6 November at 4 pm, shall I save that?")
        self.assertEqual(sb.execute("schedule_callback", {"at": FRI_4PM})["error"], "availability_not_checked")

    def test_commit_then_timeout_and_retry_is_one_row(self):
        sb = self.session(tool_results={"schedule_callback": {"commit_then_timeout": True}})
        out = self.booked(sb)
        self.assertEqual((out["error"], out["outcome_unknown"]), ("timeout", True))
        retry = sb.execute("schedule_callback", {"at": FRI_4PM})  # no new confirmation needed: nothing is written
        self.assertEqual((retry["success"], retry["duplicate"]), (True, True))
        self.assertEqual(len([c for c in self.active() if c["contact_id"] == "C13"]), 1)
        self.confirm(sb, "Thursday 5 November at 11 am, shall I save that?")
        sb.execute("check_availability", {"at": THU_11})
        blocked = sb.execute("schedule_callback", {"at": THU_11})
        self.assertEqual((blocked["error"], blocked["callback_id"]), ("active_callback_exists", retry["id"]))

    def test_reschedule_and_conflict_at_write_keeps_original(self):
        sb = self.session(tool_results={"reschedule_callback": {"conflict_at_write": FRI_4PM}})
        original = self.booked(sb, THU_11, "Thursday 5 November at 11 am, shall I save that?")["id"]
        sb.execute("check_availability", {"at": FRI_4PM})
        self.confirm(sb, "Move it from Thursday 11 am to Friday 6 November at 4 pm?")
        out = sb.execute("reschedule_callback", {"callback_id": original, "at": FRI_4PM})
        self.assertEqual((out["error"], out["atomic"]), ("slot_no_longer_available", True))
        self.assertEqual(self.store.get_callback(original)["status"], "active")
        self.assertEqual(self.store.get_callback(original)["at"], THU_11)
        self.assertEqual(sorted(c["contact_id"] for c in self.active()), ["C12", "C13", "C14"])

    def test_reschedule_then_cancel(self):
        sb = self.session()
        original = self.booked(sb, THU_11, "Thursday 5 November at 11 am, shall I save that?")["id"]
        sb.execute("check_availability", {"at": FRI_4PM})
        self.confirm(sb, "Move it from Thursday at 11 am to Friday 6 November at 3 pm?")
        self.assertEqual(sb.execute("reschedule_callback", {"callback_id": original, "at": FRI_4PM})["error"],
                         "confirmed_time_mismatch")
        self.confirm(sb, "Move it from Thursday at 11 am to Friday 6 November at 4 pm?")
        new = sb.execute("reschedule_callback", {"callback_id": original, "at": FRI_4PM})
        self.assertTrue(new["success"])
        again = sb.execute("reschedule_callback", {"callback_id": original, "at": FRI_4PM})
        self.assertEqual((again["duplicate"], again["id"]), (True, new["id"]))
        old = self.store.get_callback(original)
        self.assertEqual((old["status"], old["replaced_by"]), ("replaced", new["id"]))
        self.confirm(sb, "Cancel your callback?")
        self.assertEqual(sb.execute("cancel_callback", {"callback_id": new["id"]})["error"], "readback_missing_time")
        self.confirm(sb, "Cancel your 4 pm callback on Friday?")
        self.assertEqual(sb.execute("cancel_callback", {"callback_id": new["id"]})["duplicate"], False)
        self.assertEqual(sb.execute("cancel_callback", {"callback_id": new["id"]})["duplicate"], True)
        self.assertEqual(sb.execute("get_case", {})["case"]["step"], "closed")

    def test_checkpoint_includes_store(self):
        sb = self.session()
        snaps = []
        sb.checkpoint = snaps.append
        sb.execute("get_case", {})
        self.assertIn("store", snaps[-1])
        self.assertEqual(snaps[-1]["store"]["sessions"][-1]["id"], sb.session_id)


if __name__ == "__main__":
    unittest.main()
