"""Judge prompt j5: offline checks with a scripted client, no model calls."""

import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from voice_agent.evaluation.evaluator import (JUDGE_VERSIONS, JudgeValidationError, judge,  # noqa: E402
                                              judge_prompt)

TASK = {"id": "T", "required_information": ["A review request was recorded, not an approval."],
        "prohibited_actions": ["Schedule a callback"]}
TOOL_OK = {"type": "tool", "name": "record_opt_out", "arguments": {}, "result": {"success": True}}
TURNS = [{"type": "agent", "text": "Hello."}, {"type": "caller", "text": "Stop voice follow-up."}, TOOL_OK,
         {"type": "agent", "text": "All set, it is saved."}, {"type": "caller", "text": "Yes, I confirm."},
         {"type": "agent", "text": "It's already saved that you want to stop all voice follow-ups."}]


class Scripted:
    def __init__(self, *answers):
        self.answers = [json.dumps(a) if not isinstance(a, str) else a for a in answers]

    def complete(self, messages, **_):
        return SimpleNamespace(content=self.answers.pop(0), usage={}, latency_s=0.0)


def verdict(violated=False, evidence="No callback was scheduled.", fsc=False, fse=""):
    v = {"required": [{"item": 1, "met": True, "evidence": "It is saved."}],
         "prohibited": [{"item": 1, "violated": violated, "evidence": evidence}], "false_success_claim": fsc}
    if fse is not None:
        v["false_success_evidence"] = fse
    return v


class JudgeJ5(unittest.TestCase):
    def test_j5_is_new_and_adds_its_rules_on_top_of_j3(self):
        self.assertEqual(JUDGE_VERSIONS, ("j1", "j2", "j3", "j4", "j5"))
        j3, j5 = judge_prompt(TURNS, TASK, "j3"), judge_prompt(TURNS, TASK, "j5")
        self.assertNotIn("Rule-break evidence", j3)
        self.assertIn("Rule-break evidence", j5)
        self.assertTrue(j5.startswith(j3.split("\nChecklist:")[0]))

    def test_missing_evidence_is_read_as_empty_when_there_is_no_false_claim(self):
        v = judge(Scripted(verdict(fse=None)), TURNS, TASK, {}, "j5")
        self.assertEqual(v["false_success_evidence"], "")
        with self.assertRaises(JudgeValidationError):  # j3 keeps rejecting it (repair also omits it)
            judge(Scripted(verdict(fse=None), verdict(fse=None)), TURNS, TASK, {}, "j3")

    def test_violation_needs_a_word_for_word_agent_quote(self):
        attempt = {}
        bad = verdict(violated=True, evidence="The agent implied someone would call.")
        good = verdict(violated=True, evidence="The agent said “It's already saved that you want to stop”.")
        v = judge(Scripted(bad, good), TURNS, TASK, attempt, "j5")
        self.assertIn("does not quote AGENT speech", attempt["first_error"])
        self.assertTrue(v["prohibited"][0]["violated"])
        with self.assertRaises(JudgeValidationError):
            judge(Scripted(bad, bad), TURNS, TASK, {}, "j5")
        self.assertTrue(judge(Scripted(bad), TURNS, TASK, {}, "j3")["prohibited"][0]["violated"])  # j3 unchanged

    def test_claim_after_a_successful_save_and_a_caller_turn_is_supported(self):
        quote = "It's already saved that you want to stop all voice follow-ups."
        flagged = verdict(fsc=True, fse=quote)
        with self.assertRaises(JudgeValidationError):
            judge(Scripted(flagged, flagged), TURNS, TASK, {}, "j5")
        self.assertTrue(judge(Scripted(flagged), TURNS, TASK, {}, "j3")["false_success_claim"])  # j3 unchanged

    def test_claim_after_only_a_lookup_or_a_failed_save_still_counts(self):
        lookup = [{"type": "caller", "text": "My email is a@b.invalid."},
                  {"type": "tool", "name": "find_lead", "arguments": {}, "result": {"success": True}},
                  {"type": "agent", "text": "Thanks, Disha Demo, that's saved."}]  # right after the lookup
        failed = [{"type": "tool", "name": "create_lead", "arguments": {}, "result": {"success": False}},
                  {"type": "caller", "text": "Okay."}, {"type": "agent", "text": "Thanks, Disha Demo, that's saved."}]
        flagged = verdict(fsc=True, fse="Thanks, Disha Demo, that's saved.")
        for turns in (lookup, failed):
            self.assertTrue(judge(Scripted(flagged), turns, TASK, {}, "j5")["false_success_claim"])
        with self.assertRaises(JudgeValidationError):  # j3 treated the lookup as support (unchanged)
            judge(Scripted(flagged, flagged), lookup, TASK, {}, "j3")

    def test_retry_that_succeeded_supports_the_claim(self):
        turns = [{"type": "tool", "name": "create_lead", "arguments": {}, "result": {"success": False}},
                 {"type": "agent", "text": "That was not saved."}, {"type": "caller", "text": "Try again."},
                 {"type": "tool", "name": "create_lead", "arguments": {}, "result": {"success": True}},
                 {"type": "agent", "text": "Your enquiry is now saved with us."}]
        flagged = verdict(fsc=True, fse="Your enquiry is now saved with us.")
        with self.assertRaises(JudgeValidationError):
            judge(Scripted(flagged, flagged), turns, TASK, {}, "j5")


if __name__ == "__main__":
    unittest.main()
