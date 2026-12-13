"""Held-out v3.3 final scores: human overrides on top of the gpt-6-luna j5 grades (offline, committed data)."""

import json
import runpy
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class HeldoutOverrides(unittest.TestCase):
    def test_scores_and_that_crm_is_never_overridden(self):
        runpy.run_path(str(ROOT / "scripts/score_heldout_with_overrides.py"), run_name="__main__")
        out = json.loads((ROOT / "milestones/M6_deployment/grader_review/heldout_v3_3_final_scores.json").read_text())
        g = out["groups"]
        self.assertEqual(g["m5_realtime_rt21_v3_3_heldout"]["full_pass"], 8)
        self.assertEqual(g["m5_realtime_rt21-mini_v3_3_heldout"]["full_pass"], 6)
        self.assertEqual(g["m5_realtime_rt21-mini_v3_3_idv3_heldout"]["full_pass"], 6)
        for row in out["calls"]:
            if not row["crm_exact"]:
                self.assertFalse(row["full_pass"])  # solar_IN02 on both models stays a failure

    def test_every_label_points_at_a_regraded_call(self):
        labels = json.loads((ROOT / "milestones/M6_deployment/grader_review/heldout_v3_3_labels.json").read_text())
        self.assertEqual(len(labels["items"]), 21)
        for x in labels["items"]:
            self.assertTrue((ROOT / "experiments/runs" / x["run"] / x["call"] / "results_luna_j5.json").exists(), x)


if __name__ == "__main__":
    unittest.main()
