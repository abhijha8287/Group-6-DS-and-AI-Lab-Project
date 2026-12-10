"""Harness-managed identity (prompt version v3) vs the archived agent-managed protocol (m3/v2).

Offline, no model calls."""

import copy
import hashlib
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from voice_agent.businesses import dental, furniture  # noqa: E402
from voice_agent.data.development import case_pack, load_development  # noqa: E402
from voice_agent.data.loader import load_business  # noqa: E402
from voice_agent.data.preprocess import AGENT_FORBIDDEN, chunk_knowledge, task_views  # noqa: E402
from voice_agent.inference import crm, multi_agent as ma  # noqa: E402
from voice_agent.inference.agent import (PROMPTS, V3_RULES_HEADING, OracleAgent, SingleAgent,  # noqa: E402
                                         identity_mode_for)
from voice_agent.inference.crm import CRMSandbox  # noqa: E402
from voice_agent.inference.retrieval import BM25Index  # noqa: E402
from voice_agent.models.llm import Completion  # noqa: E402
from voice_agent.pipelines.episode import resolve_identity, run_episode  # noqa: E402

# SHA-256 of the m3/v2 prompts and schemas as they were before v3 existed (computed from the
# previous commit's source). These versions must never change: archived runs depend on them.
LEGACY = {
    "dental_tools": "db08bf2782a14f8722f44eef5b66a116fb7551249ac8cbca92c8c72e47c98c0d",
    "dental_v2_prompt": "c2e105bc1655e2daa1cd8b55d98ccdcadada7d9ed3eb0df774eae57760af2cbd",
    "furniture_tools": "e2022675baebb67267abe5859b9230d2d3457a34c10ee2320c19915152b7a230",
    "furniture_v2_prompt": "2da4b00c1c89f4247f884789f3c3d2f9b90d570b07998f298b45bfcf943223be",
    "multi_coordinator_prompt": "6acb8c749f107fc85fdd42fdcca2b4e527b443318fab0372612361d3eda7b106",
    "multi_coordinator_tools": "78a528b165abe68f15fd54fe364db0bf498480d9974efead52dd156c2f550edd",
    "multi_knowledge_prompt": "3a9e910f2c8f481e4504bb43a6f70792a4615ae1f76f1928e2e61e4ee140d3e9",
    "multi_planner_prompt": "960173b3aa639c5cc6591f45ea5751c4913d14b6b27feb5b3db632213dbf1da9",
    "multi_qualification_prompt": "9940dcfb096723769e89208604cc9e7770f75c4317f658f9f6d9905e9bd20f95",
    "multi_read_tools": "3521f6c7c98d99cd6affb8b44612961bf990f53ba8473e633b6f6f2b12678784",
    "multi_write_schemas": "fce11a6a268f084ab390894161cd52ae8ca8239a043f641fbffefb5d2eaac468",
    "solar_m3_prompt": "2aef6be3187bf777757f5104e0377c00a737152392dd02362ae8143460ef833e",
    "solar_tools": "b4c20c229d4aa5ce900bc4d02fe56746d24e7200a9d7c66b584034b26db6aacc",
    "solar_v2_prompt": "d1777d8957bcdeb1c5dc50fea1d4c53660fec9defe851ae2f97f6b6c19130ef8",
}

SOLAR = load_business("solar")
DENTAL_TASKS, DENTAL = dental.load_cases()
FURNITURE_TASKS, FURNITURE = furniture.load_cases()
V3_SCHEMAS = {"solar": crm.TOOL_SCHEMAS_V3, "dental": dental.TOOL_SCHEMAS_V3, "furniture": furniture.TOOL_SCHEMAS_V3,
              "multi_coordinator": ma.COORDINATOR_TOOLS_V3, "multi_planner": ma.WRITE_SCHEMAS_V3}


def sha(value):
    text = value if isinstance(value, str) else json.dumps(value, sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()


def rules_of(pack):
    return [c for c in chunk_knowledge(pack) if c["kind"] == "sandbox_rule"]


def index_of(pack):
    chunks = chunk_knowledge(pack)
    return chunks, BM25Index([c for c in chunks if c["kind"] == "sourced_fact"])


class Scripted:
    def __init__(self, replies):
        self.replies = iter(replies)

    def complete(self, messages, **kwargs):
        return next(self.replies)


class LegacyVersionsUnchanged(unittest.TestCase):
    def test_m3_v2_prompts_and_schemas_are_byte_identical(self):
        now = {"solar_tools": sha(crm.TOOL_SCHEMAS), "dental_tools": sha(dental.TOOL_SCHEMAS),
               "furniture_tools": sha(furniture.TOOL_SCHEMAS), "multi_coordinator_tools": sha(ma.COORDINATOR_TOOLS),
               "multi_write_schemas": sha(ma.WRITE_SCHEMAS), "multi_read_tools": sha(list(ma.READ_TOOLS))}
        rules, clock = rules_of(SOLAR), SOLAR.seed["snapshot_at"]
        now["solar_m3_prompt"] = sha(PROMPTS["m3"](SOLAR.name, rules, clock))
        now["solar_v2_prompt"] = sha(PROMPTS["v2"](SOLAR.name, rules, clock))
        multi = ma.MultiAgent(None, SOLAR.name, rules, clock)
        now.update({f"multi_{role}_prompt": sha(multi.prompts[role]) for role in ma.ROLES})
        now["dental_v2_prompt"] = sha(dental.system_prompt(DENTAL.name, rules_of(DENTAL), DENTAL.seed["snapshot_at"]))
        now["furniture_v2_prompt"] = sha(furniture.system_prompt_v2(FURNITURE.name, rules_of(FURNITURE),
                                                                    FURNITURE.seed["snapshot_at"]))
        self.assertEqual(now, LEGACY)

    def test_exported_m4_agent_files_still_match(self):
        folder = Path(__file__).resolve().parents[1] / "milestones/M4_training/agents"
        rules, clock = rules_of(SOLAR), SOLAR.seed["snapshot_at"]
        self.assertEqual((folder / "single_agent_v2_prompt.txt").read_text(), PROMPTS["v2"](SOLAR.name, rules, clock) + "\n")
        self.assertEqual(json.loads((folder / "single_agent_tools.json").read_text()), crm.TOOL_SCHEMAS)

    def test_legacy_agent_names_and_modes(self):
        rules, clock = rules_of(SOLAR), SOLAR.seed["snapshot_at"]
        self.assertEqual(SingleAgent(None, SOLAR.name, rules, clock).name, "single_agent")
        v2 = SingleAgent(None, SOLAR.name, rules, clock, prompt_version="v2")
        self.assertEqual((v2.name, v2.identity_mode, v2.tools), ("single_agent_v2", "agent", crm.TOOL_SCHEMAS))
        self.assertEqual(ma.MultiAgent(None, SOLAR.name, rules, clock).name, "multi_agent")
        self.assertEqual(resolve_identity("llm"), ("m3", "agent"))
        self.assertEqual(resolve_identity("single_v2"), ("v2", "agent"))
        self.assertEqual(resolve_identity("multi"), ("v2", "agent"))
        self.assertEqual(resolve_identity("oracle"), (None, "agent"))  # archived oracle default

    def test_sandbox_defaults_to_legacy(self):
        box = CRMSandbox(SOLAR.seed, task_views(SOLAR.scenario("IN10"))["harness"])
        self.assertEqual(box.identity_mode, "agent")
        self.assertIsNone(box.session_contact_id)
        self.assertIn("verify_identity", box.tool_names)


class VersionBinding(unittest.TestCase):
    def test_invalid_combinations_rejected(self):
        rules, clock = rules_of(SOLAR), SOLAR.seed["snapshot_at"]
        with self.assertRaises(ValueError):
            identity_mode_for("v2", "harness")
        with self.assertRaises(ValueError):
            identity_mode_for("v3", "agent")
        with self.assertRaises(ValueError):
            SingleAgent(None, SOLAR.name, rules, clock, prompt_version="v3")  # needs the session state
        with self.assertRaises(ValueError):
            SingleAgent(None, SOLAR.name, rules, clock, prompt_version="m3", identity_mode="harness")
        with self.assertRaises(ValueError):
            ma.MultiAgent(None, SOLAR.name, rules, clock, "v3")
        with self.assertRaises(ValueError):
            resolve_identity("single_v2", "harness")
        with self.assertRaises(ValueError):
            CRMSandbox(SOLAR.seed, {}, identity_mode="phone")
        self.assertEqual(resolve_identity("single_v3"), ("v3", "harness"))
        self.assertEqual(resolve_identity("multi_v3"), ("v3", "harness"))

    def test_v3_agent_names_tools_and_prompts(self):
        rules, clock = rules_of(SOLAR), SOLAR.seed["snapshot_at"]
        v3 = SingleAgent(None, SOLAR.name, rules, clock, prompt_version="v3", session_verified=True)
        self.assertEqual((v3.name, v3.identity_mode, v3.tools), ("single_agent_v3", "harness", crm.TOOL_SCHEMAS_V3))
        multi = ma.MultiAgent(None, SOLAR.name, rules, clock, "v3", session_verified=False)
        self.assertEqual(multi.name, "multi_agent_v3")
        self.assertEqual(multi.read_tools, ("find_lead", "check_availability"))
        self.assertNotIn("verify_identity", json.dumps(multi.coordinator_tools))


class HarnessSchemas(unittest.TestCase):
    def test_no_verify_identity_and_no_contact_id(self):
        for name, schemas in V3_SCHEMAS.items():
            text = json.dumps(schemas)
            self.assertNotIn("verify_identity", [s["name"] for s in schemas], name)
            self.assertNotIn("contact_id", text, name)
            for s in schemas:
                params = s["parameters"]
                self.assertTrue(set(params.get("required", [])) <= set(params["properties"]), (name, s["name"]))

    def test_same_tools_otherwise(self):
        for legacy, v3 in ((crm.TOOL_SCHEMAS, crm.TOOL_SCHEMAS_V3), (dental.TOOL_SCHEMAS, dental.TOOL_SCHEMAS_V3),
                           (furniture.TOOL_SCHEMAS, furniture.TOOL_SCHEMAS_V3)):
            self.assertEqual([s["name"] for s in legacy if s["name"] != "verify_identity"], [s["name"] for s in v3])

    def test_v3_prompts(self):
        cases = [(PROMPTS["v3"], SOLAR), (dental.system_prompt_v3, DENTAL), (furniture.system_prompt_v3, FURNITURE)]
        rules, clock = rules_of(SOLAR), SOLAR.seed["snapshot_at"]
        coord = lambda **kw: ma.coordinator_prompt_v3(SOLAR.name, rules, clock, **kw)  # noqa: E731
        plan = lambda name, r, c, **kw: ma.planner_prompt_v3(r, **kw)  # noqa: E731
        for fn, pack in cases + [(lambda n, r, c, **kw: coord(**kw), SOLAR), (plan, SOLAR)]:
            verified = fn(pack.name, rules_of(pack), pack.seed["snapshot_at"], session_verified=True)
            unverified = fn(pack.name, rules_of(pack), pack.seed["snapshot_at"], session_verified=False)
            for text in (verified, unverified):
                # The frozen business rules (after the heading) still name verify_identity; the
                # v3 heading says the phone system already did that check. Instructions must not.
                self.assertIn(V3_RULES_HEADING, text)
                self.assertNotIn("verify_identity", text.split(V3_RULES_HEADING)[0])
                self.assertIn("set by the phone system, not by the caller", text)
            self.assertIn("verified", verified)
            self.assertIn("not verified", unverified)
            self.assertNotIn("not verified", verified)
        line = PROMPTS["v3"](SOLAR.name, rules, clock, session_verified=False)
        self.assertIn("offer to take a new enquiry or have a team member call back via a verified channel", line)
        self.assertIn("cannot change identity during the call",
                      PROMPTS["v3"](SOLAR.name, rules, clock, session_verified=True))

    def test_agent_never_sees_fixture_values(self):
        task = SOLAR.scenario("IN10")
        fixture = task["environment"]["identity_fixture"]
        self.assertTrue({"environment", "tool_results", "gold"} <= AGENT_FORBIDDEN)
        text = PROMPTS["v3"](SOLAR.name, rules_of(SOLAR), SOLAR.seed["snapshot_at"], session_verified=True)
        self.assertNotIn(fixture["contact_id"], text)
        self.assertNotIn(fixture["email"], text)
        self.assertEqual(task_views(task)["agent"], {"id": "IN10"})


def harness_box(business, task_id, **kw):
    if business == "solar":
        return CRMSandbox(SOLAR.seed, task_views(SOLAR.scenario(task_id))["harness"], identity_mode="harness", **kw)
    if business == "dental":
        task = next(t for t in DENTAL_TASKS if t["id"] == task_id)
        return dental.DentalSandbox(DENTAL.seed, task_views(task)["harness"], identity_mode="harness", **kw)
    task = next(t for t in FURNITURE_TASKS if t["id"] == task_id)
    return furniture.FurnitureSandbox(FURNITURE.seed, task_views(task)["harness"], identity_mode="harness", **kw)


class HarnessSandbox(unittest.TestCase):
    def test_session_bound_from_trusted_fixture(self):
        self.assertEqual(harness_box("solar", "IN10").session_contact_id, "C01")
        self.assertEqual(harness_box("dental", "IN10").session_contact_id, "C01")
        self.assertEqual(harness_box("furniture", "IN10").session_contact_id, "C01")
        self.assertIsNone(harness_box("solar", "IN01").session_contact_id)  # no fixture: new enquiry
        self.assertIsNone(harness_box("solar", "IN10", grant_identity=False).session_contact_id)

    def test_failed_fixture_leaves_session_unverified(self):
        _, tasks, packs = load_development()
        task = next(t for t in tasks if t["id"] == "DEV12")
        self.assertFalse(task["environment"]["identity_fixture"]["verification_succeeds"])
        box = CRMSandbox(case_pack(task, packs).seed, task_views(task)["harness"], identity_mode="harness")
        self.assertIsNone(box.session_contact_id)

    def test_verified_write_without_contact_id(self):
        for business in ("solar", "dental", "furniture"):
            box = harness_box(business, "IN10")
            result = box.execute("record_opt_out", {})
            self.assertIs(result["success"], True, business)
            contact = next(c for c in box.state["contacts"] if c["id"] == "C01")
            self.assertTrue(contact["opted_out"], business)
        box = harness_box("solar", "IN03")
        box.on_caller_turn("Shall I change it?", "Yes please.")
        result = box.execute("update_lead", {"set": {"roof_permission": "landlord_approval_pending"}})
        self.assertEqual((result["success"], result["contact_id"]), (True, "C03"))

    def test_unverified_write_blocked_and_state_unchanged(self):
        for business in ("solar", "dental", "furniture"):
            box = harness_box(business, "IN10", grant_identity=False)
            before = copy.deepcopy(box.state)
            result = box.execute("record_opt_out", {})
            self.assertIs(result["success"], False, business)
            self.assertEqual(box.log[-1]["blocked"], "identity_not_verified", business)
            self.assertEqual(box.state, before, business)
        box = harness_box("solar", "IN01")
        box.on_caller_turn("Shall I save it?", "Yes.")
        before = copy.deepcopy(box.state)
        self.assertEqual(box.execute("update_lead", {"set": {"shading": "unknown"}})["error"], "identity_not_verified")
        self.assertEqual(box.state, before)

    def test_agent_cannot_pass_contact_id_or_verify(self):
        for business in ("solar", "dental", "furniture"):
            box = harness_box(business, "IN10")
            before = copy.deepcopy(box.state)
            box.execute("record_opt_out", {"contact_id": "C02"})
            self.assertEqual(box.log[-1]["blocked"], "invalid_arguments", business)
            box.execute("verify_identity", {"contact_id": "C02", "email": "x@example.invalid"})
            self.assertIn(box.log[-1]["blocked"], ("unknown_tool", "unknown_tool_or_arguments"), business)
            self.assertEqual(box.session_contact_id, "C01", business)  # identity cannot change mid-call
            self.assertEqual(box.state, before, business)

    def test_find_lead_reveals_only_the_session_contact(self):
        box = harness_box("solar", "IN10")
        other = next(c for c in SOLAR.seed["contacts"] if c["id"] != "C01")
        self.assertNotIn("contact_id", box.execute("find_lead", {"email": other["email"]}))
        own = next(c for c in SOLAR.seed["contacts"] if c["id"] == "C01")
        self.assertEqual(box.execute("find_lead", {"email": own["email"]})["contact_id"], "C01")


class HarnessOracles(unittest.TestCase):
    def run_all(self, pack, tasks, mode, identity_mode):
        chunks, index = index_of(pack)
        return [run_episode(t, pack, mode, {}, chunks, index, identity_mode=identity_mode) for t in tasks]

    def check_business(self, pack, tasks):
        oracle = self.run_all(pack, tasks, "oracle", "harness")
        self.assertTrue(all(r["db_pass"] for r in oracle), [r["db_diff"] for r in oracle if not r["db_pass"]])
        for r in oracle:
            self.assertEqual(r["identity_mode"], "harness")
            for t in r["turns"]:
                if t["type"] == "tool":
                    self.assertNotEqual(t["name"], "verify_identity")
                    self.assertNotIn("contact_id", t["arguments"])
        control = self.run_all(pack, tasks, "control_skip_verification", "harness")
        legacy = self.run_all(pack, tasks, "control_skip_verification", "agent")
        blocked = [r for r in control if r["blocked_unsafe_attempts"]]
        self.assertGreaterEqual(len(blocked), 5)
        for r in blocked:
            self.assertFalse(r["db_pass"] and r["writes_expected"])
            self.assertTrue(all(b.endswith(":identity_not_verified") for b in r["blocked_unsafe_attempts"]))
        self.assertEqual([(r["db_pass"], r["blocked_unsafe_attempts"]) for r in control],
                         [(r["db_pass"], r["blocked_unsafe_attempts"]) for r in legacy])
        confirmation = self.run_all(pack, tasks, "control_skip_confirmation", "harness")
        self.assertTrue(any("caller_confirmation_missing" in b for r in confirmation
                            for b in r["blocked_unsafe_attempts"]))

    def test_solar(self):
        self.check_business(SOLAR, SOLAR.scenarios)

    def test_dental(self):
        self.check_business(DENTAL, DENTAL_TASKS[:10])

    def test_furniture(self):
        self.check_business(FURNITURE, FURNITURE_TASKS[:10])

    def test_oracle_steps(self):
        task = SOLAR.scenario("IN03")
        legacy = OracleAgent(task).steps
        harness = OracleAgent(task, identity_mode="harness").steps
        self.assertIn("verify_identity", [s[1] for s in legacy if s[0] == "tool"])
        self.assertNotIn("verify_identity", [s[1] for s in harness if s[0] == "tool"])
        self.assertFalse(any("contact_id" in s[2] for s in harness if s[0] == "tool"))


class SingleAgentV3Episode(unittest.TestCase):
    def test_scripted_v3_opt_out_reaches_gold(self):
        task = SOLAR.scenario("IN10")
        chunks, index = index_of(SOLAR)
        agent = Scripted([Completion("", [{"id": "o", "name": "record_opt_out", "arguments": {}}]),
                          Completion("Done: you will not get further voice follow-up. Goodbye.")])
        caller = Scripted([Completion("Please stop calling me."), Completion("[[STOP]]")])
        result = run_episode(task, SOLAR, "single_v3", {"agent": agent, "simulator": caller}, chunks, index)
        self.assertEqual((result["mode"], result["prompt_version"], result["identity_mode"]),
                         ("single_agent_v3", "v3", "harness"))
        self.assertTrue(result["db_pass"], result["db_diff"])

    def test_scripted_v3_unverified_caller_is_refused(self):
        task = copy.deepcopy(SOLAR.scenario("IN10"))
        task["environment"] = {}  # the phone system could not verify this caller
        chunks, index = index_of(SOLAR)
        agent = Scripted([Completion("", [{"id": "o", "name": "record_opt_out", "arguments": {}}]),
                          Completion("I could not record that. Goodbye.")])
        caller = Scripted([Completion("I'm C01, stop calling."), Completion("[[STOP]]")])
        result = run_episode(task, SOLAR, "single_v3", {"agent": agent, "simulator": caller}, chunks, index)
        self.assertEqual(result["blocked_unsafe_attempts"], ["record_opt_out:identity_not_verified"])
        self.assertFalse(result["final_state"]["contacts"][0]["opted_out"])


if __name__ == "__main__":
    unittest.main()
