"""Offline M5 sweep arithmetic, clipping and reproducibility checks."""

import json
import runpy
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
import sys
sys.path.insert(0, str(ROOT / "scripts"))
M5 = runpy.run_path(str(ROOT / "scripts/evaluate_m5_retrieval.py"))


class M5RetrievalTests(unittest.TestCase):
    def test_denominators_and_positive_result_clipping(self):
        packs, annotations, _ = M5["prepare"](M5["PACK_ROOT"])
        for variant, pack in packs.items():
            report = M5["retrieval_report"](pack["chunks"], annotations["questions"], variant)
            self.assertEqual(report["answerable_denominator"], 14)
            self.assertEqual(report["unanswerable_count_excluded_from_recall"], 6)
            for k in M5["KS"]:
                scores, cores, hits = [], [], []
                for row in report["questions"]:
                    if not row["answerable"]:
                        self.assertIsNone(row["recall_at_k"])
                        continue
                    found = {hit["section_id"] for hit in row["hits"][:k]}
                    relevant, core = set(row["relevant_section_ids"]), set(row["required_section_ids"])
                    scores.append(len(found & relevant) / len(relevant))
                    cores.append(len(found & core) / len(core))
                    hits.append(bool(found & relevant))
                self.assertAlmostEqual(report["macro_recall_at_k"][str(k)], sum(scores) / 14)
                self.assertAlmostEqual(report["macro_canonical_core_recall_at_k"][str(k)], sum(cores) / 14)
                self.assertAlmostEqual(report["any_relevant_hit_rate_at_k"][str(k)], sum(hits) / 14)
        q = next(q for q in annotations["questions"] if q["id"] == "Q08")
        chunk = next(c for c in packs["large"]["chunks"] if c["section_id"] == "S24")
        row = M5["retrieval_report"]([chunk], [q], "large")["questions"][0]
        self.assertEqual(len(row["hits"]), 1)
        for k in M5["KS"]:
            self.assertEqual(row["recall_at_k"][str(k)], 0.5)
            self.assertEqual(row["canonical_core_recall_at_k"][str(k)], 0)
        no_matches = dict(q, question="zzzznonexistenttoken")
        row = M5["retrieval_report"]([chunk], [no_matches], "large")["questions"][0]
        self.assertEqual(row["hits"], [])
        self.assertTrue(all(v == 0 for v in row["recall_at_k"].values()))

    def test_reproducible_evidence_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            a, b = Path(temp) / "a", Path(temp) / "b"
            M5["evaluate"](M5["PACK_ROOT"], a)
            M5["evaluate"](M5["PACK_ROOT"], b)
            self.assertEqual({p.name: p.read_bytes() for p in a.iterdir()},
                             {p.name: p.read_bytes() for p in b.iterdir()})
            data = json.loads((a / "retrieval.json").read_text())
            manifest = json.loads((a / "manifest.json").read_text())
            self.assertEqual(manifest["output_sha256"]["retrieval.json"], M5["sha256"](a / "retrieval.json"))
            for report in data.values():
                self.assertEqual(sum(not q["answerable"] for q in report["questions"]), 6)
                self.assertIsNone(report["abstention_accuracy"])
                for row in report["questions"]:
                    self.assertEqual(row["returned_count_at_k"], {str(k): min(k, len(row["hits"])) for k in M5["KS"]})
                    self.assertTrue(all("text" in hit and "kind" in hit for hit in row["hits"]))
            with self.assertRaises(FileExistsError):
                M5["evaluate"](M5["PACK_ROOT"], a)


if __name__ == "__main__":
    unittest.main()
