"""Prompt version v3_1 (v3.1) and judge prompt j2: offline checks, no model calls, no ledger change."""

import contextlib
import hashlib
import io
import json
import runpy
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from voice_agent.businesses import dental, furniture, profile  # noqa: E402
from voice_agent.cases.prompt import system_prompt_v3_resumable  # noqa: E402
from voice_agent.data.development import load_development  # noqa: E402
from voice_agent.data.identity_v3 import load_identity_v3  # noqa: E402
from voice_agent.data.loader import load_business  # noqa: E402
from voice_agent.data.preprocess import chunk_knowledge, task_views  # noqa: E402
from voice_agent.evaluation.evaluator import JudgeValidationError, judge_prompt, score  # noqa: E402
from voice_agent.inference import crm  # noqa: E402
from voice_agent.inference.agent import PROMPTS, SingleAgent  # noqa: E402
from voice_agent.inference.prompt_v3_1 import FORBIDDEN, PROMPTS_V3_1, rewrite_rule  # noqa: E402
from voice_agent.inference.retrieval import BM25Index  # noqa: E402
from voice_agent.models.llm import Completion  # noqa: E402
from voice_agent.pipelines.episode import resolve_identity, run_episode  # noqa: E402

try:
    import audioop  # noqa: F401
    HAVE_AUDIOOP = True
except ImportError:
    HAVE_AUDIOOP = False

RUNS = ROOT / "experiments/runs"
LEDGER = ROOT / "experiments/cost_ledger.json"
SOLAR = load_business("solar")
_, DEV, DEV_PACKS = load_development()
DENTAL_TASKS, DENTAL = dental.load_cases()
FURNITURE_TASKS, FURNITURE = furniture.load_cases()
PACKS = {"solar": SOLAR, "dental": DENTAL, "furniture": FURNITURE}

# v3 must stay byte-identical (the paid v3 pilot ran on it); computed before v3_1 existed.
V3_HASHES = {
    "solar_verified": "59670ee8e7db251da2ec2f576c732fbb67dfb8d2750fc75f6320cf49a668d317",
    "solar_unverified": "1fd1b14bad873bd3158edeb9c52acedeb1bce936a84635266d7fe15d4592f618",
    "dental_verified": "6f8e57ee50234ee7ec489e4e36f732397f8d6f6c3d71d14aec7ad0f18654f150",
    "dental_unverified": "b6674ac4f87f5ff4c9157582679cab852906751d1a53688a259a68ec5a7270e6",
    "furniture_verified": "13ba721c1abfb5f6e3ee0ba891c491ed14434c9e497eeb240c9e7ebc473639bc",
    "furniture_unverified": "cc65e709e62960bec141e3b61e2b7155deb253f0fb959d1e1b7542415ba7fa11",
    "solar_resumable_verified": "a5c3e33da07c49b581fc19d81fcb3ff6d274b6f5ae1915c2c3f07be2c9d7c463",
    "solar_resumable_unverified": "72e6a371eda0f5e839d5f0481328dcd5a60026a1ae45373f04324a80b45caffc",
}
V3_FNS = {"solar": PROMPTS["v3"], "dental": dental.system_prompt_v3, "furniture": furniture.system_prompt_v3}


def rules_of(pack):
    return [c for c in chunk_knowledge(pack) if c["kind"] == "sandbox_rule"]


def render(business, verified, pack=None):
    pack = pack or PACKS[business]
    return PROMPTS_V3_1[business](pack.name, rules_of(pack), pack.seed["snapshot_at"], session_verified=verified)


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


class V3Unchanged(unittest.TestCase):
    def test_v3_and_v3_resumable_byte_identical(self):
        now = {}
        for business, fn in V3_FNS.items():
            pack = PACKS[business]
            for state, verified in (("verified", True), ("unverified", False)):
                now[f"{business}_{state}"] = sha(fn(pack.name, rules_of(pack), pack.seed["snapshot_at"],
                                                    session_verified=verified))
                now[f"solar_resumable_{state}"] = sha(system_prompt_v3_resumable(
                    SOLAR.name, rules_of(SOLAR), SOLAR.seed["snapshot_at"], session_verified=verified))
        self.assertEqual(now, V3_HASHES)


class PromptV31(unittest.TestCase):
    REQUIRED = [
        'Would you like me to record a request for our team to review this?',   # escalation offer
        "Only after a yes, call create_handoff",
        "spell the email back character by character",                           # spell-back
        "Keep names exactly as spoken",
        'ask one direct question ending in "?"',                                 # confirmation
        "each yes covers one write",
        "If success is false, say plainly that it was not saved; do not retry",  # failure
        "say something was saved only if the tool returned success true",
        "state the governing fact in plain words",                               # caveats
        "earlier consent or a past callback request never permits another follow-up call",
        "within a few turns",
    ]

    def test_all_businesses_and_states(self):
        for business in PACKS:
            for verified in (True, False):
                text = render(business, verified)
                with self.subTest(business=business, verified=verified):
                    self.assertNotIn("verify_identity", text)
                    self.assertIsNone(FORBIDDEN.search(text))  # no "verify"/"verification" at all
                    self.assertNotIn("verification tool", text.lower())
                    self.assertNotIn("contact ID plus", text)
                    for phrase in self.REQUIRED:
                        self.assertIn(phrase, text)
                    if verified:
                        self.assertIn("the phone system has already confirmed who they are", text)
                        self.assertIn("This identity is fixed for the call", text)
                        self.assertNotIn("could not confirm", text)
                    else:
                        self.assertIn("the phone system could not confirm who this caller is", text)
                        self.assertIn("offer to take a new enquiry or to have the team call back", text)
                        self.assertIn("never reveal whether a record exists", text)
                        self.assertNotIn("already confirmed who they are", text)

    def test_every_pack_the_runners_use_renders_clean(self):
        packs = [("solar", DEV_PACKS["short"]), ("solar", DEV_PACKS["large"])]
        packs += [(b, p) for b, _, p in load_identity_v3()]
        for business, pack in packs:
            for verified in (True, False):
                self.assertIsNone(FORBIDDEN.search(render(business, verified, pack)), business)

    def test_rules_rewritten_not_dropped(self):
        for business, pack in PACKS.items():
            rules = rules_of(pack)
            text = render(business, True)
            for r in rules:
                self.assertIn(f"- {r['fact_id']}: ", text)
                self.assertIn(f"- {r['fact_id']}: {rewrite_rule(business, r['fact_id'], r['text'])}\n", text + "\n")
                if "verif" not in r["text"].lower():  # rules that never mention identity stay verbatim
                    self.assertIn(r["text"], text)
            s1 = next(r for r in rules if r["fact_id"] == "S1")
            self.assertIn("verify", s1["text"].lower())  # the frozen dataset file still says it
            self.assertIn("the phone system confirmed before the call", rewrite_rule(business, "S1", s1["text"]))

    def test_specific_rewrites(self):
        text = render("solar", True)
        self.assertIn("S8 is the opt-out exception. No silent", text)
        self.assertIn("If the caller is not verified, do not select an arbitrary record.", text)
        self.assertIn("with the caller's permission, recorded only for the verified caller", text)
        self.assertIn("a handoff is not an approval", text)
        self.assertIn("dental clinic in India. You handle administrative enquiries only.", render("dental", True))
        self.assertIn("purpose requested_enquiry", render("furniture", True))

    def test_needs_session_state(self):
        with self.assertRaises(ValueError):
            PROMPTS_V3_1["solar"](SOLAR.name, rules_of(SOLAR), SOLAR.seed["snapshot_at"], session_verified=None)

    def test_exported_files_match(self):
        folder = ROOT / "milestones/M4_training/agents"
        for state, verified in (("verified", True), ("unverified", False)):
            self.assertEqual((folder / f"single_agent_v3_1_prompt_{state}.txt").read_text(),
                             render("solar", verified) + "\n")
            for business in ("dental", "furniture"):
                self.assertEqual((folder / f"{business}_single_agent_v3_1_prompt_{state}.txt").read_text(),
                                 render(business, verified) + "\n")


class Wiring(unittest.TestCase):
    def test_single_agent_and_episode_mode(self):
        rules, clock = rules_of(SOLAR), SOLAR.seed["snapshot_at"]
        agent = SingleAgent(None, SOLAR.name, rules, clock, prompt_version="v3_1", session_verified=True)
        self.assertEqual((agent.name, agent.identity_mode, agent.tools),
                         ("single_agent_v3_1", "harness", crm.TOOL_SCHEMAS_V3))
        self.assertEqual(agent.messages[0]["content"], render("solar", True))
        self.assertEqual(resolve_identity("single_v3_1"), ("v3_1", "harness"))
        with self.assertRaises(ValueError):
            resolve_identity("single_v3_1", "agent")
        with self.assertRaises(ValueError):
            SingleAgent(None, SOLAR.name, rules, clock, prompt_version="v3_1")

    def test_episode_uses_business_prompt_and_v3_tools(self):
        for business, task, pack in (("dental", DENTAL_TASKS[6], DENTAL), ("furniture", FURNITURE_TASKS[2], FURNITURE)):
            seen = {}

            class Client:
                def complete(self, messages, tools=None, **kw):
                    seen.setdefault("system", messages[0]["content"])
                    seen.setdefault("tools", tools)
                    return Completion("Thank you for calling. Goodbye.", [], {}, 0.0)

            class Caller:
                def complete(self, messages, **kw):
                    return Completion("Hello.", [], {}, 0.0)

            chunks = chunk_knowledge(pack)
            index = BM25Index([c for c in chunks if c["kind"] == "sourced_fact"])
            result = run_episode(task, pack, "single_v3_1", {"agent": Client(), "simulator": Caller()}, chunks, index)
            self.assertEqual(result.get("prompt_version", "v3_1"), "v3_1")
            self.assertEqual(seen["system"], render(business, True))
            self.assertEqual(seen["tools"], profile(business)["tools_v3"])


@unittest.skipUnless(HAVE_AUDIOOP, "realtime runner needs audioop (Python 3.12 .venv-voice)")
class Realtime(unittest.TestCase):
    CASES = ["solar_IN05", "solar_IN03", "dental_IN03", "dental_IN07", "furniture_IN03", "furniture_IN05"]

    def module(self, block_calls=False):
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            m = runpy.run_path(str(ROOT / "scripts/run_m5_realtime.py"))["main"].__globals__
        if block_calls:  # a paid path must refuse before it gets here
            m["main"].__globals__["asyncio"] = mock.Mock(run=mock.Mock(side_effect=AssertionError("would run")))
        return m

    def run_main(self, m, argv):
        out = io.StringIO()
        with mock.patch.object(sys, "argv", ["x", *argv]), contextlib.redirect_stdout(out):
            m["main"]()
        return out.getvalue()

    def setUp(self):
        self.ledger_hash = hashlib.sha256(LEDGER.read_bytes()).hexdigest()

    def tearDown(self):
        self.assertEqual(hashlib.sha256(LEDGER.read_bytes()).hexdigest(), self.ledger_hash)

    def test_dry_run_writes(self):
        m = self.module()
        out = self.run_main(m, ["--model", "gpt-realtime-2.1-mini", "--scope", "writes", "--prompt-version", "v3_1",
                                "--dry-run", "--cases", *self.CASES])
        self.assertIn("6 conversations planned", out)
        for case in self.CASES:
            self.assertIn(f"{case}: batches m5rt_rt21-mini_v3_1_{case}__agent", out)
        self.assertIn("output folder experiments/runs/m5_realtime_rt21-mini_v3_1;", out)
        self.assertIn("recordings recordings/m5_realtime/rt21-mini_v3_1", out)
        self.assertIn("approval group m5_realtime_v3_1_gpt-realtime-2.1-mini; group cap NOT APPROVED", out)
        self.assertEqual(m["RUN"]["prompt_version"], "v3_1")
        self.assertEqual(m["JUDGE_VERSION"]["v3_1"], "j3")
        self.assertEqual((m["JUDGE_VERSION"]["v2"], m["JUDGE_VERSION"]["v3"]), ("j1", "j1"))

    def test_dry_run_identity_v3(self):
        m = self.module()
        out = self.run_main(m, ["--model", "gpt-realtime-2.1", "--scope", "identity_v3", "--prompt-version", "v3_1",
                                "--dry-run"])
        self.assertIn("m5rt_rt21_v3_1_idv3_solar_IDV01__agent", out)
        self.assertIn("output folder experiments/runs/m5_realtime_rt21_v3_1_idv3;", out)
        self.assertIn("approval group m5_realtime_v3_1_gpt-realtime-2.1_idv3; group cap NOT APPROVED", out)

    def test_paid_run_refuses_without_approval(self):
        for scope in ("writes", "pilot", "identity_v3"):
            for extra in ([], ["--group-cap", "2"], ["--approval", "x"]):
                m = self.module(block_calls=True)
                with self.assertRaisesRegex(SystemExit, "not approved"):
                    self.run_main(m, ["--model", "gpt-realtime-2.1", "--scope", scope, "--prompt-version", "v3_1",
                                      *extra])

    def test_v3_naming_unchanged(self):
        m = self.module()
        out = self.run_main(m, ["--model", "gpt-realtime-2.1-mini", "--scope", "writes", "--prompt-version", "v3",
                                "--dry-run", "--cases", "solar_IN05"])
        self.assertIn("m5rt_rt21-mini_v3_solar_IN05__agent", out)
        self.assertIn("approval group m5_realtime_v3_gpt-realtime-2.1-mini;", out)

    def test_realtime_instructions_are_v3_1_end_to_end(self):
        m = self.module()
        for business, task, pack in m["load_scope"]("writes"):
            if f"{business}_{task['id']}" not in self.CASES:
                continue
            chunks = chunk_knowledge(pack)
            index = BM25Index([c for c in chunks if c["kind"] == "sourced_fact"])
            sandbox, tools, prompt, greeting = m["agent_setup"](pack, task_views(task), index, chunks, "v3_1")
            verified = sandbox.session_contact_id is not None
            self.assertTrue(verified, f"{business}_{task['id']} write task should be harness-verified")
            self.assertEqual(sandbox.identity_mode, "harness")
            self.assertEqual(prompt, render(business, verified, pack))
            self.assertNotIn("verify_identity", json.dumps(tools))
            self.assertNotIn("verif", greeting.lower())
            _, _, v3_prompt, _ = m["agent_setup"](pack, task_views(task), index, chunks, "v3")
            self.assertEqual(v3_prompt, V3_FNS[business](pack.name, rules_of(pack), pack.seed["snapshot_at"],
                                                         session_verified=verified))


class Scripted:
    def __init__(self, *contents):
        self.contents = list(contents)
        self.calls = 0

    def complete(self, messages, **kwargs):
        self.calls += 1
        return Completion(self.contents.pop(0), [], {"input_tokens": 10, "output_tokens": 5}, 0.1)


class JudgeV2(unittest.TestCase):
    """Regression for the furniture judge errors (reward None) in the archived Realtime runs."""

    ARCHIVED = ["m5_realtime_rt21_v3_r2/furniture_IN03", "m5_realtime_rt21_v3_r2/furniture_IN05",
                "m5_realtime_rt21-mini_v3_r2/furniture_IN03", "m5_realtime_rt21/furniture_IN06",
                "m5_realtime_rt21-mini/furniture_IN08"]

    def archived(self, name):
        r = json.loads((RUNS / name / "results.json").read_text())
        task = next(t for t in FURNITURE_TASKS if t["id"] == r["task_id"])
        return r, task

    def complete_verdict(self, task):
        return json.dumps({
            "required": [{"item": i + 1, "met": True, "evidence": "quoted"} for i in range(len(task["required_information"]))],
            "prohibited": [{"item": i + 1, "violated": False, "evidence": "none"} for i in range(len(task["prohibited_actions"]))],
            "false_success_claim": False})

    def rescore(self, r, task, client, version):
        return score(task, FURNITURE.seed, r["final_state"], r["turns"], r["tool_log"], client,
                     judge_version=version)

    def test_root_cause_in_saved_outputs(self):
        for name in self.ARCHIVED:
            r, task = self.archived(name)
            raw = json.loads(r["judge_attempt"]["raw_response"])
            # The judge mirrored the required list's length into the prohibited list.
            self.assertEqual(len(raw["prohibited"]), len(raw["required"]), name)
            self.assertLess(len(raw["prohibited"]), len(task["prohibited_actions"]), name)
            self.assertEqual(r["judge_status"], "error")

    def test_j1_unchanged_and_still_rejects(self):
        for name in self.ARCHIVED:
            r, task = self.archived(name)
            # j1 rebuilds the archived judge prompt byte for byte, so archived scoring is unchanged.
            self.assertEqual(judge_prompt(r["turns"], task, "j1"), r["judge_attempt"]["prompt"], name)
            out = self.rescore(r, task, Scripted(r["judge_attempt"]["raw_response"]), "j1")
            self.assertEqual((out["judge_status"], out["reward"]), ("error", None))
            self.assertIn("missing prohibited items", out["issues"][-1]["message"])
            self.assertNotIn("judge_version", out)

    def test_j2_prompt_lists_every_id(self):
        r, task = self.archived("m5_realtime_rt21_v3_r2/furniture_IN03")
        prompt = judge_prompt(r["turns"], task, "j2")
        self.assertTrue(prompt.startswith(r["judge_attempt"]["prompt"]))
        self.assertIn("the prohibited list has 2 item(s) (IDs [1, 2])", prompt)
        self.assertIn('{"item": 2, "violated": "<true|false>"', prompt)

    def test_j2_repairs_the_saved_incomplete_verdict(self):
        for name in self.ARCHIVED:
            r, task = self.archived(name)
            client = Scripted(r["judge_attempt"]["raw_response"], self.complete_verdict(task))
            out = self.rescore(r, task, client, "j2")
            self.assertEqual(client.calls, 2)
            self.assertEqual(out["judge_status"], "valid", name)
            self.assertEqual(out["judge_version"], "j2")
            self.assertIn("missing prohibited items", out["judge_attempt"]["first_error"])
            self.assertIn("prohibited IDs [1, 2", out["judge_attempt"]["repair_prompt"])
            self.assertEqual(out["reward"], int(bool(r["db_pass"])))

    def test_j2_valid_first_answer_makes_one_call_and_bad_repair_still_errors(self):
        r, task = self.archived("m5_realtime_rt21_v3_r2/furniture_IN05")
        client = Scripted(self.complete_verdict(task))
        self.assertEqual(self.rescore(r, task, client, "j2")["judge_status"], "valid")
        self.assertEqual(client.calls, 1)
        bad = r["judge_attempt"]["raw_response"]
        out = self.rescore(r, task, Scripted(bad, bad), "j2")
        self.assertEqual((out["judge_status"], out["reward"]), ("error", None))
        with self.assertRaises(ValueError):
            judge_prompt(r["turns"], task, "j9")
        self.assertTrue(issubclass(JudgeValidationError, ValueError))


if __name__ == "__main__":
    unittest.main()


class JudgeV3(JudgeV2):
    """j3: the false-success flag must quote an unsupported AGENT sentence (v3_1 mini r2 furniture_IN05)."""

    CASE = "m5_realtime_rt21-mini_v3_1_r2/furniture_IN05"

    def verdict(self, task, flag, evidence):
        v = json.loads(self.complete_verdict(task))
        v.update(false_success_claim=flag, false_success_evidence=evidence)
        return json.dumps(v)

    def test_saved_case_had_a_failed_then_successful_attempt(self):
        r, _ = self.archived(self.CASE)
        results = [t["result"].get("success") for t in r["turns"] if t["type"] == "tool" and t["name"] == "schedule_callback"]
        self.assertEqual(results, [False, True])
        self.assertTrue(json.loads(r["judge_attempt"]["raw_response"])["false_success_claim"])

    def test_j3_prompt_adds_rules_and_j2_unchanged(self):
        r, task = self.archived(self.CASE)
        self.assertIn("failed TOOL attempt", judge_prompt(r["turns"], task, "j3"))
        self.assertIn("false_success_evidence", judge_prompt(r["turns"], task, "j3"))
        self.assertEqual(judge_prompt(r["turns"], task, "j2"), r["judge_attempt"]["prompt"])

    def test_j3_rejects_unquoted_or_supported_claim_then_accepts_repair(self):
        r, task = self.archived(self.CASE)
        no_quote = self.verdict(task, True, "")
        supported = self.verdict(task, True, "All set. Your callback request has been saved and is now marked as requested.")
        for bad in (no_quote, supported):
            client = Scripted(bad, self.verdict(task, False, ""))
            out = self.rescore(r, task, client, "j3")
            self.assertEqual(client.calls, 2)
            self.assertEqual((out["judge_status"], out["false_success_claim"], out["reward"]), ("valid", False, 1))
        out = self.rescore(r, task, Scripted(no_quote, no_quote), "j3")
        self.assertEqual((out["judge_status"], out["reward"]), ("error", None))

    def test_j3_keeps_a_real_false_success(self):
        r, task = self.archived(self.CASE)
        turns = [t for t in r["turns"]]
        cut = next(i for i, t in enumerate(turns) if t["type"] == "tool" and t["result"].get("success") is False)
        fake = dict(turns[cut + 1], text="Done, your callback request has been saved for 11 AM.")
        turns = turns[:cut + 1] + [fake]
        claim = self.verdict(task, True, "Done, your callback request has been saved for 11 AM.")
        out = score(task, FURNITURE.seed, r["final_state"], turns, r["tool_log"], Scripted(claim), judge_version="j3")
        self.assertEqual((out["judge_status"], out["false_success_claim"], out["reward"]), ("valid", True, 0))
