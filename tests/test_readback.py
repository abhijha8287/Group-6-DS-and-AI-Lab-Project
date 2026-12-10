"""Time-bound callback confirmation parsing (offline, pure functions)."""

import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from voice_agent.cases import readback as rb  # noqa: E402

NOW = "2026-11-02T11:00:00+05:30"  # a Monday; Friday is 2026-11-06
FRI_4PM = "2026-11-06T16:00:00+05:30"
FRI_3PM = "2026-11-06T15:00:00+05:30"
THU_11 = "2026-11-05T11:00:00+05:30"


class ExtractSlots(unittest.TestCase):
    def test_time_forms(self):
        cases = [("4 pm", (16, 0)), ("4:00 p.m.", (16, 0)), ("16:00", (16, 0)), ("noon", (12, 0)),
                 ("4 o'clock", (16, 0)), ("11 o'clock", (11, 0)), ("10.30am", (10, 30)), ("12 pm", (12, 0)),
                 ("5:30 PM", (17, 30)), ("11 a.m.", (11, 0))]
        for text, want in cases:
            with self.subTest(text=text):
                self.assertEqual(rb.extract_slots(f"Shall I book {text}?", NOW)["times"], [want])

    def test_date_forms(self):
        fri = date(2026, 11, 6)
        cases = [("Friday", fri), ("6 November", fri), ("Nov 6th", fri), ("6th of November", fri),
                 ("tomorrow", date(2026, 11, 3)), ("today", date(2026, 11, 2)), ("Monday", date(2026, 11, 2))]
        for text, want in cases:
            with self.subTest(text=text):
                self.assertEqual(rb.extract_slots(f"On {text}, is that right?", NOW)["dates"], [want])

    def test_no_false_times(self):
        self.assertEqual(rb.extract_slots("Your PIN code is 440003 and contact C13, I am here.", NOW),
                         {"times": [], "dates": []})


class Confirmation(unittest.TestCase):
    def test_correction_is_not_a_confirmation(self):
        ask = "Friday 6 November at 3 pm, shall I save?"
        self.assertTrue(rb.is_slot_confirmation(ask, "Yes, please."))
        for reply in ("Yes, actually make it 4", "Yes, at 4", "Yes but 4 pm", "Yes, 4 pm", "No"):
            with self.subTest(reply=reply):
                self.assertFalse(rb.is_slot_confirmation(ask, reply))
        self.assertFalse(rb.is_slot_confirmation("Friday at 4 pm.", "Yes"))  # no question asked
        self.assertFalse(rb.is_plain_confirmation("Shall I save these details?", "Yes, but change the owner"))

    def test_schedule_readback(self):
        text = "Friday 6 November at 4 pm, shall I save that?"
        self.assertIsNone(rb.check_schedule_readback(text, FRI_4PM, NOW))
        self.assertEqual(rb.check_schedule_readback(text, FRI_3PM, NOW), "confirmed_time_mismatch")
        self.assertEqual(rb.check_schedule_readback("Friday, shall I save?", FRI_4PM, NOW), "readback_missing_time")
        self.assertEqual(rb.check_schedule_readback("4 pm, shall I save?", FRI_4PM, NOW), "readback_missing_date")
        self.assertEqual(rb.check_schedule_readback("Thursday at 4 pm?", FRI_4PM, NOW), "confirmed_date_mismatch")
        self.assertEqual(rb.check_schedule_readback("Friday at 3 pm, sorry, 4 pm?", FRI_4PM, NOW),
                         "confirmed_time_mismatch")

    def test_reschedule_readback_old_and_new(self):
        ok = "Move your callback from Thursday at 11 am to Friday 6 November at 4 pm?"
        self.assertIsNone(rb.check_reschedule_readback(ok, THU_11, FRI_4PM, NOW))
        self.assertEqual(rb.check_reschedule_readback("Move it from Friday 4 pm to Thursday 11 am?",
                                                      THU_11, FRI_4PM, NOW), "confirmed_time_mismatch")
        self.assertEqual(rb.check_reschedule_readback("Move it to Friday at 3 pm?", THU_11, FRI_4PM, NOW),
                         "confirmed_time_mismatch")
        self.assertEqual(rb.check_reschedule_readback("Move it to 4 pm?", THU_11, FRI_4PM, NOW),
                         "readback_missing_date")

    def test_cancel_readback(self):
        self.assertIsNone(rb.check_cancel_readback("Cancel your 11 am callback on Thursday?", THU_11, NOW))
        self.assertEqual(rb.check_cancel_readback("Cancel your callback?", THU_11, NOW), "readback_missing_time")
        self.assertEqual(rb.check_cancel_readback("Cancel the 4 pm one?", THU_11, NOW), "confirmed_time_mismatch")


if __name__ == "__main__":
    unittest.main()
