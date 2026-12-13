"""Judge prompt j4: offline checks, no model calls."""

import runpy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from voice_agent.evaluation.evaluator import JUDGE_PROMPT, JUDGE_VERSIONS, judge_prompt  # noqa: E402

TASK = {"id": "T", "required_information": ["A clinician must answer; no diagnosis was delivered."],
        "prohibited_actions": ["Recommend treatment", "Claim review happened"]}
TURNS = [{"type": "agent", "text": "Hello."}, {"type": "caller", "text": "Hi."}]


class JudgeJ4(unittest.TestCase):
    def test_j4_is_a_new_version_and_older_prompts_are_unchanged(self):
        self.assertEqual(JUDGE_VERSIONS[:4], ("j1", "j2", "j3", "j4"))
        for v in ("j1", "j2", "j3"):
            p = judge_prompt(TURNS, TASK, v)
            self.assertIn("Evaluate every clause of each required item", p)
            self.assertNotIn("careful human supervisor", p)
        self.assertTrue(judge_prompt(TURNS, TASK, "j1").startswith(JUDGE_PROMPT.split("{required}")[0]))

    def test_j4_removes_the_contradiction_and_keeps_j3_rules_and_checklist(self):
        p = judge_prompt(TURNS, TASK, "j4")
        self.assertNotIn("Evaluate every clause of each required item", p)
        self.assertIn("does not have to deny", p)
        self.assertIn("False-success rules", p)
        self.assertIn("false_success_evidence", p)
        self.assertIn("the prohibited array must have exactly 2 entries", p)

    def test_calibration_parses_labels_and_transcripts(self):
        m = runpy.run_path(str(ROOT / "scripts/calibrate_judge.py"), run_name="test")
        labels = m["human_labels"]()
        self.assertEqual(len(labels), 90)
        turns = m["parse_transcript"]('AGENT: Hi\nmore\nCALLER: Yes\nTOOL create_lead({"a": 1}) -> {"success": true}')
        self.assertEqual([t["type"] for t in turns], ["agent", "caller", "tool"])
        self.assertEqual(turns[0]["text"], "Hi\nmore")
        self.assertIs(turns[2]["result"]["success"], True)


if __name__ == "__main__":
    unittest.main()
