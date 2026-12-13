"""Prompt version v3_2 (v3.2): offline checks, no model calls."""

import hashlib
import runpy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from voice_agent.data.preprocess import chunk_knowledge, task_views  # noqa: E402
from voice_agent.inference.prompt_v3_1 import FORBIDDEN  # noqa: E402
from voice_agent.inference.retrieval import BM25Index  # noqa: E402

try:
    import audioop  # noqa: F401
    RT = runpy.run_path(str(ROOT / "scripts/run_m5_realtime.py"), run_name="test")
except ImportError:  # needs the voice venv
    RT = None


@unittest.skipIf(RT is None, "needs the voice venv (audioop, aiohttp)")
class PromptV32(unittest.TestCase):
    def setups(self, version):
        for scope in ("writes", "identity_v3"):
            for business, task, pack in RT["load_scope"](scope):
                chunks = chunk_knowledge(pack)
                index = BM25Index([c for c in chunks if c["kind"] == "sourced_fact"])
                sandbox, tools, prompt, _ = RT["agent_setup"](pack, task_views(task), index, chunks, version)
                yield business, task, sandbox.session_contact_id is not None, [RT["tool_name"](t) for t in tools], prompt

    def test_verified_sessions_have_no_new_enquiry_path(self):
        for business, task, verified, names, prompt in self.setups("v3_2"):
            self.assertIsNone(FORBIDDEN.search(prompt), task["id"])
            for section in ("# Caller", "# Unclear audio", "# Length", "# Business rules"):
                self.assertIn(section, prompt)
            if verified:
                self.assertNotIn("find_lead", names, (business, task["id"]))
                self.assertNotIn("create_lead", names)
                self.assertNotIn("New enquiry", prompt)
                self.assertIn("You can always record a review request", prompt)
                if business in ("solar", "furniture"):
                    self.assertIn("update_lead", names)
                    self.assertIn("Updates to their own record", prompt)
                # every gold write for a verified caller uses a tool that is still offered
                self.assertFalse(task["gold"].get("new_contacts"), task["id"])
            else:
                self.assertIn("create_lead", names)
                self.assertIn("New enquiry", prompt)

    def test_v3_1_unchanged(self):
        for business, task, verified, names, prompt in self.setups("v3_1"):
            if verified:
                self.assertIn("find_lead", names)
                self.assertIn("New enquiry", prompt)

    def test_runner_wiring(self):
        self.assertEqual(RT["JUDGE_VERSION"]["v3_2"], "j3")
        self.assertIn("v3_2", RT["HARNESS_VERSIONS"])


if __name__ == "__main__":
    unittest.main()


@unittest.skipIf(RT is None, "needs the voice venv (audioop, aiohttp)")
class PromptV33(PromptV32):
    """v3_3: if-then rules and short pattern examples; same tools as v3_2."""

    def test_verified_sessions_have_no_new_enquiry_path(self):
        for business, task, verified, names, prompt in self.setups("v3_3"):
            self.assertIsNone(FORBIDDEN.search(prompt), task["id"])
            for section in ("# Caller", "# What to do", "# Example", "Example (pattern only", "# Business rules"):
                self.assertIn(section, prompt)
            self.assertGreaterEqual(prompt.count(" → "), 8)
            if verified:
                self.assertNotIn("find_lead", names)
                self.assertNotIn("create_lead", names)
                self.assertNotIn("create_lead", prompt)
            else:
                self.assertIn("create_lead", names)

    def test_examples_are_not_evaluation_tasks(self):
        from voice_agent.inference.prompt_v3_3 import _EXAMPLE_UNVERIFIED, _EXAMPLES_VERIFIED
        examples = " ".join(_EXAMPLES_VERIFIED.values()) + _EXAMPLE_UNVERIFIED
        for word in ("landlord", "tenant", "Kiran", "Asha", "Ira", "budget", "callback", "opt"):
            self.assertNotIn(word, examples)

    def test_runner_wiring(self):
        self.assertEqual(RT["JUDGE_VERSION"]["v3_3"], "j3")
