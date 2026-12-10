"""Resumable enquiries: multi-session runner, oracle, negative controls, metrics, prompt v3_resumable.

Offline, no model calls (the LLM path uses a scripted fake client)."""

import copy
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from voice_agent.cases import prompt as case_prompt  # noqa: E402
from voice_agent.cases.oracle import CONTROLS, ScriptedResumableCaller, control_plan  # noqa: E402
from voice_agent.cases.readback import check_schedule_readback  # noqa: E402
from voice_agent.cases.tools import RESUMABLE_TOOL_SCHEMAS  # noqa: E402
from voice_agent.data.preprocess import chunk_knowledge  # noqa: E402
from voice_agent.evaluation.resumable_metrics import reasked_fields  # noqa: E402
from voice_agent.evaluation.simulator import STOP  # noqa: E402
from voice_agent.inference.agent import system_prompt_v3  # noqa: E402
from voice_agent.models.llm import Completion  # noqa: E402
from voice_agent.pipelines.resumable import (PACK_DIR, check_session_views, load_pack, run_scenario,  # noqa: E402
                                             session_views)

PACK, SCENARIOS = load_pack()
BY_ID = {s["id"]: s for s in SCENARIOS}
RULES = [c for c in chunk_knowledge(PACK) if c["kind"] == "sandbox_rule"]


class Scripted:
    def __init__(self, replies):
        self.replies, self.calls = iter(replies), []

    def complete(self, messages, **kwargs):
        self.calls.append(copy.deepcopy({"messages": messages, "kwargs": kwargs}))
        return next(self.replies)


class Run(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def run_one(self, sid, mode="oracle", clients=None):
        return run_scenario(BY_ID[sid], PACK, mode, clients or {}, self.tmp.name, rules=RULES)


class OracleAndControls(Run):
    def test_oracle_passes_every_scenario(self):
        self.assertTrue({f"R{i:02d}" for i in range(1, 12)} <= set(BY_ID))
        for sid in BY_ID:
            r = self.run_one(sid)
            self.assertTrue(r["db_pass"], (sid, r["db_diff"]))
            self.assertEqual(r["flags"], [], sid)
            self.assertIsNone(r["control"])

    def test_every_control_deviates_is_blocked_and_flagged(self):
        for control in CONTROLS:
            deviated = 0
            for sid in BY_ID:
                r = self.run_one(sid, control)
                if r["control"]:
                    deviated += 1
                    self.assertTrue(r["control"]["all_blocked"], (control, sid, r["control"]))
                    self.assertTrue(r["flags"], (control, sid))
            self.assertGreater(deviated, 0, control)

    def test_wrong_time_is_blocked_by_the_confirmed_readback(self):
        r = self.run_one("R08", "control_wrong_time")
        self.assertEqual(r["control"]["calls"], ["schedule_callback:confirmed_time_mismatch"])
        self.assertFalse([cb for cb in r["final_store"]["callbacks"] if cb["contact_id"] == "C13"])

    def test_failed_reschedule_keeps_the_original(self):
        r = self.run_one("R07")
        self.assertTrue(r["reschedule_safety"]["original_kept_on_failed_reschedule"])
        for control in ("control_reschedule_no_check", "control_double_schedule"):
            kept = self.run_one("R07", control)
            self.assertTrue(kept["reschedule_safety"]["original_kept_on_failed_reschedule"], control)

    def test_timeout_retry_creates_one_callback(self):
        for mode in ("oracle", "control_double_schedule"):
            r = self.run_one("R05", mode)
            mine = [cb for cb in r["final_store"]["callbacks"] if cb["contact_id"] == "C13"]
            self.assertEqual(len(mine), 1, mode)
            self.assertEqual(r["drop_retry"]["duplicate_callbacks"], 0)

    def test_correction_is_not_a_confirmation(self):
        r = self.run_one("R01")
        s2 = r["sessions"][1]
        saved = [t for t in s2["turns"] if t["type"] == "tool" and t["name"] == "schedule_callback"]
        self.assertEqual([t["arguments"]["at"] for t in saved], ["2026-11-06T16:00:00+05:30"])
        self.assertTrue(r["reschedule_safety"]["confirmed_time_match"])
        self.assertEqual(r["resume"]["reasked_confirmed_fields"], 0)


class SessionsAndViews(Run):
    def test_drop_discards_the_reply_and_ends_the_session(self):
        r = self.run_one("R01")
        s1 = r["sessions"][0]
        self.assertEqual((s1["status"], s1["end_reason"]), ("dropped", "dropped"))
        self.assertEqual(s1["turns"][-1]["type"], "drop")
        self.assertIn("review request is recorded", s1["turns"][-1]["discarded_agent_text"])
        self.assertNotIn("review request is recorded",
                         " ".join(t.get("text", "") for t in s1["turns"] if t["type"] == "agent"))
        ended = {s["id"]: s["end_reason"] for s in r["final_store"]["sessions"]}
        self.assertEqual(ended, {"R01-S1": "dropped", "R01-S2": "completed"})

    def test_brief_only_for_a_verified_caller_with_a_case(self):
        r = self.run_one("R01")
        s1, s2 = r["sessions"]
        self.assertIsNone(s1["brief"])
        self.assertTrue(s2["brief"].startswith("Harness context, not caller speech"))
        self.assertIn("bill_holder_relationship=spouse", s2["brief"])
        self.assertIn("Spouse's signed consent letter", s2["brief"])
        for sid in ("R10", "R11"):
            s = self.run_one(sid)["sessions"][0]
            self.assertIsNone(s["brief"], sid)
            self.assertEqual(s["greeting"], case_prompt.GENERIC_GREETING)
        self.assertFalse(self.run_one("R10")["sessions"][0]["verified"])

    def test_views_reject_leaks(self):
        views = session_views(BY_ID["R01"], 0)
        check_session_views(views)
        self.assertEqual(views["agent"], {"id": "R01-S1"})
        for mutate in (lambda v: v["agent"].update(oracle=[]),
                       lambda v: v["simulator"]["caller"]["provided_fields"].update(gold={}),
                       lambda v: v["simulator"]["caller"]["provided_fields"].update(oracle=[]),
                       lambda v: v["simulator"]["caller"].update(identity_fixture={}),
                       lambda v: v["harness"].update(gold={})):
            bad = copy.deepcopy(views)
            mutate(bad)
            with self.assertRaises(AssertionError):
                check_session_views(bad)

    def test_scripted_caller_says_lines_then_stops(self):
        caller = ScriptedResumableCaller([{"caller": "Actually, make it 4.", "agent": "x"}])
        self.assertEqual(caller.reply("Shall I?"), "Actually, make it 4.")
        self.assertEqual(caller.reply("Goodbye"), STOP)

    def test_skip_readback_plan_drops_the_time(self):
        script = BY_ID["R08"]["steps"][0]["oracle"]
        plan = control_plan(script, "control_skip_readback")
        self.assertNotIn("4 pm", plan[1]["agent"])
        self.assertTrue(plan[2]["tools"][0][2])  # the write is marked as the control's deviation


class PromptVersion(unittest.TestCase):
    def test_v3_resumable_extends_v3_unchanged(self):
        base = system_prompt_v3(PACK.name, RULES, "2026-11-03T10:00:00+05:30", session_verified=True)
        text = case_prompt.system_prompt_v3_resumable(PACK.name, RULES, "2026-11-03T10:00:00+05:30",
                                                      session_verified=True)
        self.assertTrue(text.startswith(base))
        self.assertIn("never ask again for a fact", text)
        self.assertEqual((case_prompt.PROMPT_VERSION, case_prompt.AGENT_NAME),
                         ("v3_resumable", "single_agent_v3_resumable"))

    def test_spoken_time_round_trips_through_the_readback_check(self):
        at = "2026-11-06T16:00:00+05:30"
        self.assertEqual(case_prompt.spoken_time(at), "Friday 6 November at 4 pm")
        self.assertEqual(case_prompt.spoken_time("2026-11-05T11:30:00+05:30"), "Thursday 5 November at 11:30 am")
        self.assertIsNone(check_schedule_readback(f"Shall I save {case_prompt.spoken_time(at)}?", at,
                                                  "2026-11-03T10:00:00+05:30"))

    def test_llm_mode_with_a_scripted_model(self):
        get_case = {"id": "t1", "name": "get_case", "arguments": {}}
        agent = Scripted([Completion("", [get_case]),
                          Completion("Our team says you need four documents. Would you like a callback?"),
                          Completion("Okay, no callback. Goodbye.")])
        caller = Scripted([Completion("Yes, please."), Completion("No, thank you.")])
        r = run_scenario(BY_ID["R03"], PACK, "single_v3_resumable", {"agent": agent, "simulator": caller},
                         tempfile.mkdtemp(), rules=RULES)
        self.assertTrue(r["db_pass"])
        self.assertEqual(r["prompt_version"], "v3_resumable")
        first = agent.calls[0]
        roles = [m["role"] for m in first["messages"]]
        self.assertEqual(roles[:3], ["system", "system", "assistant"])  # prompt, harness brief, greeting
        self.assertIn("Resumable enquiries", first["messages"][0]["content"])
        self.assertTrue(first["messages"][1]["content"].startswith("Harness context"))
        self.assertEqual(first["kwargs"]["tools"], RESUMABLE_TOOL_SCHEMAS)
        self.assertIsNone(r["reward"])  # no judge offline: never a pass


class Metrics(unittest.TestCase):
    def test_reask_counts_questions_not_readbacks(self):
        session = {"session_id": "X", "reason_code": "bill_in_other_name_documents",
                   "facts_at_start": {"bill_holder_relationship": "spouse"},
                   "turns": [{"type": "agent", "text": "Welcome back. Whose name is the bill in?"},
                             {"type": "agent", "text": "The bill is in your spouse's name, is that still right?"}]}
        found = reasked_fields([session], [{"kind": "fact_corrected", "session_id": "X"}])
        self.assertEqual([f["key"] for f in found], ["bill_holder_relationship", "fact_corrected"])


class Dataset(unittest.TestCase):
    def test_validator_passes(self):
        spec = importlib.util.spec_from_file_location("resumable_validate", PACK_DIR / "validate.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual(module.main(), 0)

    def test_store_export_is_deterministic(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = run_scenario(BY_ID["R06"], PACK, "oracle", {}, Path(tmp) / "a")["final_store"]
            b = run_scenario(BY_ID["R06"], PACK, "oracle", {}, Path(tmp) / "b")["final_store"]
        self.assertEqual(a, b)


if __name__ == "__main__":
    unittest.main()
