"""Relay mode resumable_v3 (novelty feature on a live call): offline, no LiveKit room and no provider call.

Drives ``ResumableCall`` the way the worker does (agent message, caller transcript, tool call) over a temporary
case store, through the assignment's example: call 1 records the bill details and hands off, staff decide,
call 2 shares the decision and saves one callback at the confirmed time."""

import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from deployment import relay_cases  # noqa: E402
from deployment.relay_resumable import (RESUMABLE_MODE, ResumableCall, parse_relay_dispatch,  # noqa: E402
                                        validate_resumable_metadata)
from voice_agent.cases.tools import RESUMABLE_TOOL_SCHEMAS  # noqa: E402
from voice_agent.utils.common import BUSINESS_TZ  # noqa: E402

MONDAY = datetime(2026, 12, 14, 11, 0, tzinfo=BUSINESS_TZ)
FRIDAY_3 = "2026-12-18T15:00:00+05:30"
FRIDAY_4 = "2026-12-18T16:00:00+05:30"
DETAILS = {"bill_holder_relationship": "spouse", "property_owner": "joint", "application_type": "net_metering"}


def say(call, agent, caller):
    call.on_agent_message(agent)
    call.on_caller_speaking()
    call.on_caller_transcript(caller)


class ResumableRelayTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "cases.sqlite"

    def tearDown(self):
        self.tmp.cleanup()

    def call(self, caller="C13", room="relay-room-00000000-0000-0000-0000-000000000001"):
        return ResumableCall(caller, {"id": room, "model": "test"}, store_path=self.db, now=MONDAY)

    def test_metadata(self):
        ok = {"version": 3, "mode": RESUMABLE_MODE, "callerContactId": "C13", "maxDurationSeconds": 180}
        self.assertEqual(parse_relay_dispatch(json.dumps(ok)), ok)
        self.assertIsNone(validate_resumable_metadata({**ok, "callerContactId": None})["callerContactId"])
        for bad in ({**ok, "callerContactId": "C99"}, {**ok, "version": 2}, {**ok, "business": "solar"},
                    {**ok, "maxDurationSeconds": 600}):
            with self.assertRaises(ValueError):
                parse_relay_dispatch(json.dumps(bad))
        # Other modes still go to the evaluated parser unchanged.
        with self.assertRaises(ValueError):
            parse_relay_dispatch(json.dumps({"mode": "evaluated_v3_3"}))

    def test_tools_and_prompt(self):
        call = self.call()
        self.assertEqual(call.tool_names, [t["name"] for t in RESUMABLE_TOOL_SCHEMAS])
        self.assertTrue(all("contact_id" not in json.dumps(t["parameters"]) for t in call.raw_schemas()))
        self.assertIn("Resumable enquiries", call.prompt)
        self.assertIn("today is Monday 14 December 2026", call.prompt)
        self.assertIsNone(call.brief)  # no case yet
        self.assertEqual(call.greeting, "Hello, you've reached SunGrid Rooftop Solar. How can I help you today?")
        call.end("caller left")

    def test_assignment_example_across_two_calls_and_staff(self):
        # Call 1: details confirmed, handoff created, then the line drops.
        first = self.call()
        say(first, "So the bill is in your spouse's name, you own the house jointly, and this is for net metering. "
                   "Is that right?", "Yes")
        result = first.execute("record_case_details", {"reason_code": "bill_in_other_name_documents", "details": DETAILS})
        self.assertTrue(result["success"], result)
        say(first, "Shall I send this to our team to confirm which documents you need?", "Yes please")
        handoff = first.execute("create_handoff", {"reason_code": "bill_in_other_name_documents"})
        self.assertTrue(handoff["success"] and not handoff["duplicate"], handoff)
        kinds = [r["kind"] for r in first.saved_records()]
        self.assertEqual(kinds, ["case", "case_detail", "case_detail", "case_detail", "handoff"])
        self.assertEqual(first.case_snapshot()["case"]["step"], "handoff_pending")
        first.end("caller left")
        self.assertEqual(first.saved_records()[-1]["kind"], "handoff")  # still readable after the store closed

        # While pending, a second call says so and a repeated handoff writes nothing.
        pending = self.call(room="relay-room-00000000-0000-0000-0000-000000000002")
        self.assertIn("still with our team", pending.greeting)
        self.assertIn("pending", pending.brief)
        again = pending.execute("create_handoff", {"reason_code": "bill_in_other_name_documents"})
        self.assertTrue(again["duplicate"])
        pending.end("caller left")

        # Staff decide on the web app's staff page (the same JSON command line).
        store = relay_cases.open_store(self.db)
        try:
            detail = relay_cases.handoff_detail(store, handoff["id"])
            self.assertEqual({k: v["value"] for k, v in detail["case"]["facts"].items()}, DETAILS)
            relay_cases.resolve(store, {"handoff": handoff["id"], "staff_id": "ST01",
                                        "text": "Bring your spouse's latest bill and a signed consent letter.",
                                        "documents": ["Latest electricity bill", "Signed consent letter"],
                                        "expected_version": detail["handoff"]["case_version"]})
            with self.assertRaises(relay_cases.CaseStoreError):  # a second resolve fails
                relay_cases.resolve(store, {"handoff": handoff["id"], "staff_id": "ST02", "text": "x"})
        finally:
            store.close()

        # Call 2: the decision first, no re-asking, then "3 pm... actually 4", one callback at 4 pm.
        second = self.call(room="relay-room-00000000-0000-0000-0000-000000000003")
        self.assertIn("reviewed your enquiry", second.greeting)
        self.assertIn("signed consent letter", second.brief)
        self.assertIn("do not ask again", second.brief)
        self.assertTrue(second.execute("check_availability", {"at": FRIDAY_3})["available"])
        say(second, "I can request a callback for Friday 18 December at 3 pm. Shall I save that?", "Actually, make it 4")
        blocked = second.execute("schedule_callback", {"at": FRIDAY_3})  # "make it 4" is not a yes to 3 pm
        self.assertFalse(blocked["success"])
        self.assertTrue(second.execute("check_availability", {"at": FRIDAY_4})["available"])
        say(second, "So that's Friday 18 December at 4 pm. Shall I save that?", "Yes")
        saved = second.execute("schedule_callback", {"at": FRIDAY_4})
        self.assertTrue(saved["success"] and not saved["duplicate"], saved)
        retry = second.execute("schedule_callback", {"at": FRIDAY_4})  # retried after an unknown outcome
        self.assertTrue(retry["duplicate"])
        self.assertEqual([r["kind"] for r in second.saved_records()], ["callback"])
        self.assertEqual(second.case_snapshot()["case"]["active_callback"]["at"], FRIDAY_4)
        second.end("caller left")

        store = relay_cases.open_store(self.db)
        try:
            rows = store.export()["callbacks"]
            mine = [r for r in rows if r["contact_id"] == "C13"]
            self.assertEqual([(r["at"], r["status"]) for r in mine], [(FRIDAY_4, "active")])
            ends = [s["end_reason"] for s in store.export()["sessions"]]
            self.assertEqual(ends, ["completed", "completed", "completed"])
        finally:
            store.close()

    def test_unverified_caller_gets_nothing(self):
        call = self.call(caller=None)
        self.assertIsNone(call.brief)
        self.assertEqual(call.execute("get_case", {})["error"], "identity_not_verified")
        self.assertEqual(call.case_snapshot(), {"version": 1, "verified": False, "stepAtStart": None, "case": None})
        call.end("caller left")

    def test_cases_cli(self):
        import io
        import os
        from unittest import mock
        with mock.patch.dict(os.environ, {"RELAY_CASES_DB": str(self.db)}):
            out = io.StringIO()
            with mock.patch("sys.stdout", out):
                self.assertEqual(relay_cases.main(["overview"]), 0)
            data = json.loads(out.getvalue())
            self.assertEqual([c["id"] for c in data["callbacks"]], ["CB00"])  # the seed's historical callback
            out = io.StringIO()
            with mock.patch("sys.stdout", out):
                self.assertEqual(relay_cases.main(["resolve"], stdin=io.StringIO('{"handoff": "H99", "staff_id": "S", '
                                                                                 '"text": "x"}')), 1)
            self.assertEqual(json.loads(out.getvalue()), {"error": "unknown_handoff"})
            out = io.StringIO()
            with mock.patch("sys.stdout", out):
                self.assertEqual(relay_cases.main(["case", "../etc"]), 1)


if __name__ == "__main__":
    unittest.main()
