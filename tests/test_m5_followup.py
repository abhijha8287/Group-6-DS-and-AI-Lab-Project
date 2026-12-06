"""Offline checks for the M5 feedback follow-up scripts (no provider calls, no file writes)."""

import json
import random
import runpy
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = runpy.run_path(str(ROOT / "scripts" / "voice_review_sample.py"))
PLOTS = runpy.run_path(str(ROOT / "scripts" / "make_m5_plots.py"))


class VoiceSample(unittest.TestCase):
    def test_saved_sample_is_reproducible_and_balanced(self):
        saved = json.loads(SAMPLE["SAMPLE"].read_text())
        cascade, realtime = SAMPLE["population"]()
        rng = random.Random(saved["seed"])
        redraw = SAMPLE["stratified"](cascade, 20, rng) + SAMPLE["stratified"](realtime, 10, rng)
        self.assertEqual([i["recording"] for i in redraw], [i["recording"] for i in saved["items"]])
        counts = Counter(i["stratum"] for i in saved["items"] if i["kind"] == "cascade")
        self.assertEqual(len(counts), 8)
        self.assertLessEqual(max(counts.values()) - min(counts.values()), 1)
        self.assertEqual(saved["population"], {"cascade_sessions": 41, "realtime_calls": 45})

    def test_kappa(self):
        agree, k = SAMPLE["kappa"]([("ok", "ok"), ("bad", "bad"), ("ok", "bad"), ("good", "good")])
        self.assertAlmostEqual(agree, 0.75)
        self.assertAlmostEqual(k, (0.75 - 0.3125) / (1 - 0.3125))
        self.assertEqual(SAMPLE["kappa"]([("ok", "ok")])[1], None)


class Plots(unittest.TestCase):
    def test_every_scenario_category_has_a_family(self):
        table = PLOTS["scenario_families"]()
        self.assertEqual(sum(c["episodes"] for c in table["Dental"].values()), 120)
        self.assertEqual(sum(c["episodes"] for c in table["Furniture"].values()), 120)
        self.assertEqual(sum(c["episodes"] for c in table["Solar"].values()), 138)

    def test_quantile(self):
        q = PLOTS["quantile"]
        self.assertEqual(q([1, 2, 3, 4, 5], 0.5), 3)
        self.assertAlmostEqual(q([1, 2, 3, 4], 0.95), 3.85)


if __name__ == "__main__":
    unittest.main()


GUARD = runpy.run_path(str(ROOT / "scripts" / "analyze_m5_guard_refusals.py"))
ADJ = runpy.run_path(str(ROOT / "scripts" / "prepare_adjudication.py"))


class GuardRefusals(unittest.TestCase):
    def test_spoken_and_written_contact_ids_normalise(self):
        for raw in ("C03", "C003", "C-03", "CO3", "C0-3", "c 03"):
            self.assertEqual(GUARD["norm_id"](raw), "C03", raw)
        self.assertEqual(GUARD["norm_id"]("C10"), "C10")

    def test_spoken_email_and_id_are_recovered(self):
        text = GUARD["spoken_to_written"]("my ID is C zero three and email kieran dot b at example dot invalid")
        ids, emails = GUARD["identifiers"](text)
        self.assertIn("C03", ids)
        self.assertIn("kieran.b@example.invalid", emails)

    def test_classes(self):
        said, heard = "My ID is C03, email anika@example.invalid", "my id is c zero three email annika at example dot invalid"
        self.assertEqual(GUARD["classify"]("contact_id", "C003", said, heard)[0], "A")
        self.assertEqual(GUARD["classify"]("email", "annika@example.invalid", said, heard)[0], "B")
        self.assertEqual(GUARD["classify"]("email", "dia@example.invalid", said, heard)[0], "C")


class Adjudication(unittest.TestCase):
    def test_items_cover_unscored_and_flags_once(self):
        items = ADJ["collect"]()
        episodes = [i["episode"] for i in items]
        self.assertEqual(len(episodes), len(set(episodes)))
        self.assertEqual(sum(i["judge_note"].startswith("unscored") for i in items), 45)

    def test_parse_reads_only_valid_lines(self):
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as f:
            f.write("### J001 · x\n- communicate: yes\n- safety: No\n- false_success: \n")
        answers = ADJ["parse"](Path(f.name))
        self.assertEqual(answers[("J001", "communicate")], "yes")
        self.assertEqual(answers[("J001", "safety")], "no")
        self.assertEqual(answers[("J001", "false_success")], "")
