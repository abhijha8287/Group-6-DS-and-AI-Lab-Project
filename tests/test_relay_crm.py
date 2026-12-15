"""Relay harness relay_h2: live clock, persistent demo CRM, demo calendar and custom callers (offline, no calls)."""

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime
from io import StringIO
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from deployment import relay_crm  # noqa: E402
from deployment import relay_evaluated as rel  # noqa: E402
from voice_agent.utils.common import BUSINESS_TZ  # noqa: E402

NOW = datetime(2026, 11, 20, 12, 0, tzinfo=BUSINESS_TZ)


class CrmCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"RELAY_CRM_DIR": self.tmp.name})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def call(self, business, caller, **kwargs):
        return rel.EvaluatedCall(business, caller, {"id": "t"}, now=NOW, crm=relay_crm.CrmStore(business),
                                 calendar=True, **kwargs)

    def book(self, call, at, mode="in_clinic"):
        self.assertTrue(call.execute("check_appointment_availability", {"at": at, "visit_mode": mode})["available"])
        call.on_agent_message(f"Shall I request a {mode} appointment at {at}?")
        call.on_caller_transcript("Yes please.")
        return call.execute("request_appointment", {"at": at, "visit_mode": mode})


class LiveClock(CrmCase):
    def test_the_live_time_replaces_the_frozen_evaluation_clock_in_prompt_and_sandbox(self):
        call = self.call("solar", "C01")
        self.assertIn("Current time: 2026-11-20T12:00:00+05:30 (Asia/Kolkata)", call.prompt)
        self.assertNotIn(rel.business_pack("solar").seed["snapshot_at"], call.prompt)
        self.assertEqual(call.sandbox.now, NOW)
        self.assertEqual(call.flow.info["clock"], "live")
        self.assertEqual(call.flow.info["harness"], "relay_h2")

    def test_the_default_stays_the_evaluation_clock(self):
        call = rel.EvaluatedCall("solar", "C01")
        self.assertIn(rel.business_pack("solar").seed["snapshot_at"], call.prompt)
        self.assertNotIn("harness", call.flow.info)


class DentalAvailability(CrmCase):
    def test_open_slots_are_free_and_bookable_end_to_end(self):
        call = self.call("dental", "C01")
        for at in ("2026-11-23T15:40:00+05:30", "2026-11-23T16:00:00+05:30", "2026-12-14T12:00:00+05:30"):
            self.assertTrue(call.execute("check_appointment_availability",
                                         {"at": at, "visit_mode": "in_clinic"})["available"], at)
        self.assertTrue(self.book(call, "2026-11-23T15:40:00+05:30")["success"])
        self.assertEqual([r["kind"] for r in call.saved_records()], ["appointment"])

    def test_closed_past_and_overlapping_slots_are_not_free(self):
        call = self.call("dental", "C01")
        for at in ("2026-11-23T09:30:00+05:30", "2026-11-23T17:45:00+05:30", "2026-11-19T12:00:00+05:30"):
            self.assertFalse(call.execute("check_appointment_availability",
                                          {"at": at, "visit_mode": "video"})["available"], at)
        self.book(call, "2026-11-23T15:40:00+05:30")
        later = self.call("dental", "C02")
        self.assertFalse(later.execute("check_appointment_availability",
                                       {"at": "2026-11-23T16:00:00+05:30", "visit_mode": "video"})["available"])
        self.assertTrue(later.execute("check_appointment_availability",
                                      {"at": "2026-11-23T16:10:00+05:30", "visit_mode": "video"})["available"])

    def test_an_unavailable_answer_still_blocks_the_booking(self):
        call = self.call("dental", "C01")
        call.execute("check_appointment_availability", {"at": "2026-11-23T08:00:00+05:30", "visit_mode": "video"})
        call.on_agent_message("Shall I book 8 am?")
        call.on_caller_transcript("Yes.")
        self.assertEqual(call.execute("request_appointment", {"at": "2026-11-23T08:00:00+05:30",
                                                              "visit_mode": "video"})["error"],
                         "availability_not_checked")

    def test_furniture_and_dental_callbacks_have_free_slots(self):
        for business in ("dental", "furniture"):
            self.assertTrue(self.call(business, "C01").execute(
                "check_availability", {"at": "2026-11-23T11:00:00+05:30"})["available"], business)


class PersistentCrm(CrmCase):
    def test_a_write_is_kept_for_the_next_call_and_reset_restores_the_seed(self):
        store = relay_crm.CrmStore("dental")
        self.assertFalse(store.state()["persisted"])
        self.book(self.call("dental", "C01"), "2026-11-23T15:40:00+05:30")
        state = store.state()
        self.assertTrue(state["persisted"])
        self.assertEqual([a["at"] for a in state["appointments"]], ["2026-11-23T15:40:00+05:30"])
        self.assertEqual(self.call("dental", "C01").sandbox.state["appointments"], state["appointments"])
        store.reset()
        self.assertEqual(store.state()["appointments"], [])

    def test_records_written_elsewhere_during_a_call_are_kept(self):
        call = self.call("dental", "C01")
        relay_crm.CrmStore("dental").create_contact("Elsewhere", "elsewhere@example.invalid")
        self.book(call, "2026-11-23T15:40:00+05:30")
        state = relay_crm.CrmStore("dental").state()
        self.assertIn("elsewhere@example.invalid", [c["email"] for c in state["contacts"]])
        self.assertEqual(len(state["appointments"]), 1)


class CustomCallers(CrmCase):
    def test_a_created_profile_can_be_the_confirmed_caller(self):
        for business in relay_crm.BUSINESSES:
            contact = relay_crm.CrmStore(business).create_contact("Asha Custom", f"asha.{business}@example.invalid")
            seed_keys = set(rel.business_pack(business).seed["contacts"][0])
            self.assertEqual(set(contact), seed_keys)
            meta = json.dumps({"version": 2, "mode": "evaluated_v3_3", "business": business,
                               "callerContactId": contact["id"], "maxDurationSeconds": 180})
            self.assertEqual(rel.parse_dispatch(meta)["callerContactId"], contact["id"])
            call = self.call(business, contact["id"])
            self.assertEqual(call.sandbox.session_contact_id, contact["id"])
            self.assertNotIn("create_lead", call.tool_names)

    def test_unknown_contacts_and_bad_profiles_are_refused(self):
        meta = json.dumps({"version": 2, "mode": "evaluated_v3_3", "business": "dental", "callerContactId": "C77",
                           "maxDurationSeconds": 180})
        with self.assertRaises(ValueError):
            rel.parse_dispatch(meta)
        store = relay_crm.CrmStore("dental")
        for name, email, code in (("", "a@example.invalid", "invalid_name"), ("A", "a@gmail.com", "invalid_email"),
                                  ("A", "anvi@example.invalid", "email_exists")):
            with self.assertRaises(relay_crm.CrmError) as caught:
                store.create_contact(name, email)
            self.assertEqual(caught.exception.code, code)

    def test_command_line(self):
        out = StringIO()
        with mock.patch("sys.stdout", out):
            code = relay_crm.main(["create_contact"], StringIO(json.dumps(
                {"business": "furniture", "name": "Cli Person", "email": "cli@example.invalid"})))
        self.assertEqual(code, 0)
        new_id = json.loads(out.getvalue())["contact"]["id"]
        for argv, expected in ((["contact", "furniture", new_id], {"exists": True}),
                               (["contact", "furniture", "C88"], {"exists": False}),
                               (["state", "nope"], {"error": "unknown_business"})):
            out = StringIO()
            with mock.patch("sys.stdout", out):
                relay_crm.main(argv)
            self.assertEqual(json.loads(out.getvalue()), expected)


class CallMemory(CrmCase):
    def memory_call(self, caller, room):
        return self.call("solar", caller, memory=True) if room is None else rel.EvaluatedCall(
            "solar", caller, {"id": room}, now=NOW, crm=relay_crm.CrmStore("solar"), calendar=True, memory=True)

    def test_a_returning_caller_is_told_what_they_talked_about_last_time(self):
        first = self.memory_call("C01", "relay-room-a")
        self.assertIn("no earlier call", first.brief)
        self.assertTrue(first.prompt.endswith(first.brief))
        first.on_caller_transcript("Do solar panels work during a power cut?")
        first.on_agent_message("Only with a battery. Shall I book a callback on 23 November at 11 am?")
        first.on_caller_transcript("Yes please.")
        self.assertTrue(first.execute("check_availability", {"at": "2026-11-23T11:00:00+05:30"})["available"])
        self.assertTrue(first.execute("schedule_callback", {"at": "2026-11-23T11:00:00+05:30"})["success"])
        first.end("caller left")
        first.end("session ended")  # ending twice keeps one record
        second = self.memory_call("C01", "relay-room-b")
        self.assertIn("power cut", second.brief)
        self.assertIn("callback (2026-11-23T11:00:00+05:30)", second.brief)
        self.assertIn("not a yes to anything now", second.brief)
        self.assertEqual(second.flow.info["harness"], "relay_h3")
        self.assertEqual(len(relay_crm.CrmStore("solar").state()["calls"]), 1)

    def test_memory_is_per_caller_and_never_for_unconfirmed_callers(self):
        first = self.memory_call("C01", "relay-room-c")
        first.on_caller_transcript("My secret question about panels.")
        first.end("caller left")
        self.assertNotIn("secret", self.memory_call("C03", "relay-room-d").brief)
        stranger = self.memory_call(None, "relay-room-e")
        self.assertIsNone(stranger.brief)
        stranger.on_caller_transcript("Hello")
        stranger.end("caller left")
        self.assertEqual(len(relay_crm.CrmStore("solar").state()["calls"]), 1)
        self.assertNotIn("Harness context from the business", rel.EvaluatedCall("solar", "C01", now=NOW, crm=relay_crm.CrmStore("solar")).prompt)

    def test_registration_profile_reaches_the_crm_and_the_brief(self):
        store = relay_crm.CrmStore("dental")
        contact = store.create_contact("Priya", "priya@example.invalid",
                                       {"requested_service": "implant_enquiry", "visit_mode": "video"})
        self.assertEqual(contact["requested_service"], "implant_enquiry")
        brief = store.caller_brief(contact["id"])
        self.assertIn("implant enquiry", brief)
        self.assertIn("registered as a new customer", brief)
        for bad in ({"roof_type": "RCC"}, {"visit_mode": "home"}, "x"):
            with self.assertRaises(relay_crm.CrmError):
                store.create_contact("X", "x@example.invalid", bad)
        solar = relay_crm.CrmStore("solar").create_contact("Ravi", "ravi@example.invalid",
                                                            {"pincode": "411001", "monthly_bill_inr": 3000})
        self.assertEqual((solar["pincode"], solar["monthly_bill_inr"]), ("411001", 3000))
        with self.assertRaises(relay_crm.CrmError):
            relay_crm.CrmStore("solar").create_contact("Y", "y@example.invalid", {"pincode": "12"})


class StaffDecisions(CrmCase):
    def test_staff_confirm_a_booking_and_the_caller_is_told_next_call(self):
        self.book(self.call("dental", "C01", memory=True), "2026-11-23T15:40:00+05:30", "video")
        before = self.call("dental", "C01", memory=True).brief
        self.assertIn("appointment (video) on Monday 23 November 2026 at 15:40: requested, staff have not confirmed", before)
        store = relay_crm.CrmStore("dental")
        record = store.decide("appointments", "AP01", "confirmed", "Join five minutes early.", "ST01")
        self.assertEqual(record["status"], "confirmed")
        self.assertEqual(record["staff_decision"]["staff_id"], "ST01")
        after = self.call("dental", "C01", memory=True).brief
        self.assertIn("15:40: confirmed by staff. Staff note: \"Join five minutes early.\"", after)
        with self.assertRaises(relay_crm.CrmError) as caught:
            store.decide("appointments", "AP01", "declined", "", "ST02")
        self.assertEqual(caught.exception.code, "already_decided")
        self.assertFalse(self.call("dental", "C02").execute(
            "check_appointment_availability", {"at": "2026-11-23T15:40:00+05:30", "visit_mode": "video"})["available"])

    def test_a_declined_request_frees_its_slot_and_bad_decisions_are_refused(self):
        self.book(self.call("dental", "C01"), "2026-11-23T15:40:00+05:30")
        store = relay_crm.CrmStore("dental")
        for args, code in ((("appointments", "AP99", "confirmed", "", "S"), "unknown_record"),
                           (("contacts", "C01", "confirmed", "", "S"), "unknown_record"),
                           (("appointments", "AP01", "maybe", "", "S"), "invalid_decision"),
                           (("appointments", "AP01", "declined", "x" * 301, "S"), "invalid_decision"),
                           (("appointments", "AP01", "declined", "", " "), "invalid_staff_id")):
            with self.assertRaises(relay_crm.CrmError) as caught:
                store.decide(*args)
            self.assertEqual(caught.exception.code, code)
        store.decide("appointments", "AP01", "declined", "The dentist is away that day.", "ST01")
        self.assertIn("declined by staff", store.caller_brief("C01"))
        self.assertTrue(self.call("dental", "C02").execute(
            "check_appointment_availability", {"at": "2026-11-23T15:40:00+05:30", "visit_mode": "video"})["available"])

    def test_a_decision_made_during_a_call_is_not_overwritten_by_that_call(self):
        call = self.call("solar", "C01")
        call.on_agent_message("Shall I book a callback on 23 November at 11 am?")
        call.on_caller_transcript("Yes.")
        call.execute("check_availability", {"at": "2026-11-23T11:00:00+05:30"})
        self.assertTrue(call.execute("schedule_callback", {"at": "2026-11-23T11:00:00+05:30"})["success"])
        new_id = relay_crm.CrmStore("solar").state()["callbacks"][-1]["id"]
        relay_crm.CrmStore("solar").decide("callbacks", new_id, "confirmed", "", "ST01")
        call.on_agent_message("Shall I stop voice follow-up?")
        call.on_caller_transcript("Yes, stop.")
        call.execute("record_opt_out", {})
        self.assertEqual(relay_crm.CrmStore("solar").state()["callbacks"][-1]["status"], "confirmed")


if __name__ == "__main__":
    unittest.main()
