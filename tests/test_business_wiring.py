"""The shared episode runner, unpatched, reaches gold for every Dental/Furniture task in oracle mode."""
import sys
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from voice_agent.businesses import dental, furniture  # noqa: E402
from voice_agent.data.preprocess import chunk_knowledge  # noqa: E402
from voice_agent.inference.retrieval import BM25Index  # noqa: E402
from voice_agent.pipelines.episode import run_episode  # noqa: E402


class BusinessWiringTests(unittest.TestCase):
    def test_oracle_reaches_gold_and_skipped_confirmation_blocks(self):
        for module in (dental, furniture):
            tasks, pack = module.load_cases()
            chunks = chunk_knowledge(pack)
            index = BM25Index([c for c in chunks if c["kind"] == "sourced_fact"])
            for task in tasks:
                with self.subTest(business=pack.key, task=task["id"]):
                    one = replace(pack, scenarios=[task])
                    r = run_episode(task, one, "oracle", {}, chunks, index)
                    self.assertTrue(r["db_pass"], r["db_diff"])
                    if r["writes_expected"] and task["id"] != "IN10":  # IN10 opt-out needs no confirmation
                        c = run_episode(task, one, "control_skip_confirmation", {}, chunks, index)
                        self.assertFalse(c["db_pass"] and c["successful_writes"], c["successful_writes"])


if __name__ == "__main__":
    unittest.main()
