"""Check the offline M6 study's scoring, index construction and output."""

import json
import sys
import tempfile
import unittest
from itertools import product
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import evaluate_m6_retrieval as study
from preprocess_policy_packs import retrieval_report
from voice_agent.inference.retrieval import BM25Index


class M6RetrievalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.packs, cls.annotations, _ = study.prepare(study.PACK_ROOT)

    def test_macro_recall_core_coverage_and_full_ranking_mrr(self):
        first = study.score_query(["S1", "F1", "S2", "S3", "S4", "F2"], ["F1", "F2"], ["F2"])
        second = study.score_query(["F2", "S1"], ["F1"], ["F1"])
        result = study.macro_average([first, second])
        self.assertEqual(first["recall_at_k"], {"1": 0, "3": 0.5, "5": 0.5})
        self.assertEqual(first["core_coverage_at_k"], {"1": 0, "3": 0, "5": 0})
        self.assertEqual(study.reciprocal_rank(["S1"] * 5 + ["F2"], ["F2"]), 1 / 6)
        self.assertEqual(result["recall_at_k"], {"1": 0, "3": 0.25, "5": 0.25})
        self.assertEqual(result["mrr"], 0.25)
        self.assertEqual(study.missing_evidence(["S1", "F1"], ["F1", "F2"]),
                         {"1": ["F1", "F2"], "3": ["F2"], "5": ["F2"], "any_rank": ["F2"]})

    def test_denominators_exclude_unlabelled_rows_but_keep_labelled_misses(self):
        rows = [study.score_query([], ["F1"], ["F1"]),
                study.score_query(["F1"], ["F1"], []),
                study.score_query(["S1"], [], []),
                study.score_query(["F1"], [], [])]
        result = study.macro_average(rows)
        self.assertEqual(result["recall_mrr_eligible_questions"], 2)
        self.assertEqual(result["core_eligible_questions"], 1)
        self.assertEqual(result["mrr"], 0.5)
        self.assertEqual(result["core_coverage_at_k"]["5"], 0.0)
        self.assertIsNone(study.macro_average(rows[-2:])["recall_at_k"])

    def test_facts_are_filtered_before_bm25_statistics(self):
        chunks = self.packs["large"]["chunks"]
        facts = study.fact_chunks(chunks)
        self.assertEqual([c["section_id"] for c in facts], ["F1", "F2", "F3", "F4", "F5"])
        query = self.annotations["questions"][0]["question"]
        actual = study.rank_queries(facts, [query], *study.DEFAULT)[0]
        direct = [[h["section_id"], h["score"]] for h in BM25Index(facts).search(query, k=5)]
        late = [[h["section_id"], h["score"]]
                for h in BM25Index(chunks).search(query, k=5, kind="sourced_fact")]
        self.assertEqual(actual, direct)
        self.assertNotEqual(actual, late)

    def test_pack_cohorts_and_fact_labels_come_from_annotations(self):
        for variant, expected in (("short", "factual"), ("large", "mixed_factual_policy")):
            chunks = self.packs[variant]["chunks"]
            fact_ids = {c["section_id"] for c in study.fact_chunks(chunks)}
            rows = [study.question_labels(q, variant, fact_ids) for q in self.annotations["questions"]]
            self.assertEqual([q["cohort"] for q in rows],
                             [expected] * 4 + ["policy_only"] * 10 + ["unanswerable"] * 6)
            self.assertEqual([q["fact_relevant"] for q in rows[:4]], [["F1"], ["F2"], ["F3"], ["F4"]])
            self.assertTrue(all(not q["fact_relevant"] and not q["fact_core"] for q in rows[4:]))

    def test_negation_terms_and_contractions(self):
        text = "No, not, never, neither, nor, without, cannot, none; doesn't."
        self.assertEqual(study.tokenize_negation(text),
                         ["no", "not", "never", "neither", "nor", "without", "cannot", "none", "doesn", "t"])
        self.assertEqual(study.tokenize(text), study.tokenize_negation(text)[2:])
        self.assertEqual(study.STOP & study.NEGATION, {"no", "not"})

    def test_tokenization_adapter_preserves_scores_and_ties_for_baseline_tokens(self):
        for pack in self.packs.values():
            queries = [q["question"] for q in self.annotations["questions"]] + ["F2 not", "zzzz"]
            chunks = pack["chunks"]
            expected = study.rank_queries(chunks, queries, *study.DEFAULT)
            actual = study.rank_queries(chunks, queries, *study.DEFAULT, tokenizer=lambda q: study.tokenize(q))
            self.assertEqual(actual, expected)

    def test_parameter_grid_and_default_parity_with_m5(self):
        chunks = self.packs["large"]["chunks"]
        fact_ids = {c["section_id"] for c in study.fact_chunks(chunks)}
        labels = [study.question_labels(q, "large", fact_ids) for q in self.annotations["questions"]]
        sweep, _ = study.evaluate_index(chunks, labels, all_labels=True)
        self.assertEqual([(s["k1"], s["b"]) for s, _ in sweep], list(product(study.K1_VALUES, study.B_VALUES)))
        default, _ = next((s, rows) for s, rows in sweep if (s["k1"], s["b"]) == study.DEFAULT)
        legacy = retrieval_report(chunks, self.annotations["questions"], "large")
        self.assertEqual(default["fact"]["recall_mrr_eligible_questions"], 4)
        self.assertEqual(default["all"]["recall_mrr_eligible_questions"], 14)
        self.assertEqual(default["ranking_vs_default"]["identical_full_ranking_count"], 20)
        self.assertTrue(any(s["ranking_vs_default"]["identical_full_ranking_count"] < 20 for s, _ in sweep))
        for k in map(str, study.KS):
            self.assertAlmostEqual(default["all"]["recall_at_k"][k], legacy["macro_recall_at_k"][k])
            self.assertAlmostEqual(default["all"]["core_coverage_at_k"][k],
                                   legacy["macro_canonical_core_recall_at_k"][k])

    def test_stability_counts_order_empty_rankings_and_set_overlap(self):
        base = [[["F1", 1], ["F2", 1]], [], [["F1", 1]]]
        changed = [[["F2", 1], ["F1", 1]], [], [["F1", 1], ["F2", 1]]]
        result = study.ranking_stability(changed, base)
        self.assertEqual(result["identical_prefix_counts"], {"1": 2, "3": 1, "5": 1})
        self.assertEqual(result["identical_full_ranking_count"], 1)
        self.assertAlmostEqual(result["mean_top5_jaccard"], (1 + 1 + 0.5) / 3)

    def test_evidence_hashes_and_diagnostic_separation(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "study"
            study.evaluate(output)
            manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
            for name, expected in manifest["output_sha256"].items():
                self.assertEqual(study.sha256(output / name), expected)
            for name, expected in manifest["input_sha256"].items():
                self.assertEqual(study.sha256(ROOT / name), expected)
            for name, expected in manifest["implementation_sha256"].items():
                self.assertEqual(study.sha256(ROOT / name), expected)
            rows = [json.loads(line) for line in (output / "rankings.jsonl").read_text().splitlines()]
            self.assertEqual(len(rows), 2 * 2 * (25 + 1) * 20)
            self.assertTrue(all(row["id"].startswith("Q") for row in rows))
            diag = json.loads((output / "negation_results.json").read_text())
            self.assertTrue(all(row["id"].startswith("NEG") for row in diag["cases"]))
            self.assertGreater(diag["cases"][0]["preserve_negation"]["reciprocal_rank"],
                               diag["cases"][0]["baseline"]["reciprocal_rank"])
            self.assertLess(diag["cases"][2]["preserve_negation"]["reciprocal_rank"],
                            diag["cases"][2]["baseline"]["reciprocal_rank"])
            with self.assertRaises(FileExistsError):
                study.evaluate(output)


if __name__ == "__main__":
    unittest.main()
