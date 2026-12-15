"""Relay mode evaluated_v3_3: the same agent as the v3.3 Realtime evaluation, and old Relay modes unchanged.

Offline: no LiveKit room, no provider call (the Realtime model object is built with a dummy key and never
connected)."""

import asyncio
import copy
import hashlib
import json
import os
import runpy
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from deployment import relay_evaluated as rel  # noqa: E402
from deployment.relay_evaluated import EvaluatedCall, parse_dispatch, saved_records  # noqa: E402
from deployment.relay_runtime import build_prompt, validate_metadata  # noqa: E402
from voice_agent.data.preprocess import chunk_knowledge, task_views  # noqa: E402
from voice_agent.inference.retrieval import BM25Index  # noqa: E402

RT = runpy.run_path(str(ROOT / "scripts/run_m5_realtime.py"), run_name="test")
IDENTITY_TOOLS = {"verify_identity", "find_lead", "create_lead"}


def eval_setup(task, pack):
    """What the evaluation harness renders for one of its own tasks (run_m5_realtime.conversation)."""
    chunks = chunk_knowledge(pack)
    index = BM25Index([c for c in chunks if c["kind"] == "sourced_fact"])
    return RT["agent_setup"](pack, task_views(task), index, chunks, "v3_3")


def evaluation_cases():
    """Evaluation tasks on the default clock: per business, verified and unverified sessions."""
    for business, task, pack in RT["load_scope"]("pilot") + RT["load_scope"]("identity_v3"):
        if pack.seed["snapshot_at"] == rel.business_pack(business).seed["snapshot_at"]:
            yield business, task, pack


def metadata(**changes):
    data = {"version": 2, "mode": "evaluated_v3_3", "business": "solar", "callerContactId": "C01",
            "maxDurationSeconds": 180}
    data.update(changes)
    return json.dumps(data)


class SameAgentAsEvaluation(unittest.TestCase):
    def test_prompt_tools_and_greeting_are_byte_identical_to_the_harness(self):
        seen = set()
        for business, task, pack in evaluation_cases():
            sandbox, tools, prompt, greeting = eval_setup(task, pack)
            contact = sandbox.session_contact_id
            key = (business, contact is not None)
            if key in seen:
                continue
            seen.add(key)
            with self.subTest(business=business, task=task["id"], caller=contact):
                call = EvaluatedCall(business, contact)
                self.assertEqual(call.prompt.encode("utf-8"), prompt.encode("utf-8"))
                self.assertEqual(call.tools, tools)
                self.assertEqual(call.greeting, greeting)
                self.assertEqual(call.sandbox.session_contact_id, contact)
                self.assertEqual(type(call.sandbox), type(sandbox))
                self.assertEqual(call.sandbox.state, sandbox.state)
                self.assertEqual(call.raw_schemas(), [{k: t[k] for k in ("name", "description", "parameters")}
                                                      for t in RT["realtime_tools"](tools)])
        self.assertEqual(seen, {(b, v) for b in rel.BUSINESSES for v in (True, False)})

    def test_the_prompt_is_the_frozen_v3_3_render(self):
        from voice_agent.inference.prompt_v3_3 import PROMPTS_V3_3
        from voice_agent.data.preprocess import chunk_knowledge as chunks_of
        for business in rel.BUSINESSES:
            pack = rel.business_pack(business)
            rules = [c for c in chunks_of(pack) if c["kind"] == "sandbox_rule"]
            for contact in ("C01", None):
                with self.subTest(business=business, caller=contact):
                    expected = PROMPTS_V3_3[business](pack.name, rules, pack.seed["snapshot_at"],
                                                      session_verified=contact is not None)
                    self.assertEqual(EvaluatedCall(business, contact).prompt, expected)

    def test_confirmed_callers_get_no_identity_or_lookup_tools(self):
        for business in rel.BUSINESSES:
            for contact in sorted(rel.seed_contacts(business)):
                call = EvaluatedCall(business, contact)
                with self.subTest(business=business, caller=contact):
                    self.assertFalse(IDENTITY_TOOLS & set(call.tool_names))
                    self.assertEqual(call.sandbox.session_contact_id, contact)
                    for schema in call.raw_schemas():
                        self.assertNotIn("contact_id", schema["parameters"].get("properties", {}))
            call = EvaluatedCall(business, None)
            self.assertIsNone(call.sandbox.session_contact_id)
            self.assertNotIn("verify_identity", call.tool_names)
            self.assertLessEqual({"find_lead", "create_lead"}, set(call.tool_names))

    def test_livekit_sends_the_same_tool_definitions_as_the_harness(self):
        from livekit.agents import function_tool
        from livekit.agents.llm._realtime.openai import RealtimeSession
        for business in rel.BUSINESSES:
            call = EvaluatedCall(business, "C01")

            async def handler(raw_arguments: dict[str, object]) -> str:
                return ""
            tools = [function_tool(handler, raw_schema=s) for s in call.raw_schemas()]
            sent = [t.model_dump(exclude_none=True) for t in RealtimeSession._convert_tools_to_oai(None, tools)]
            self.assertEqual(sent, RT["realtime_tools"](call.tools))


class ConfirmationGate(unittest.TestCase):
    def callback(self, call, slot="2026-11-03T11:00:00+05:30"):
        self.assertTrue(call.execute("check_availability", {"at": slot})["available"])
        return call.execute("schedule_callback", {"at": slot})

    def test_a_write_without_a_caller_yes_is_refused(self):
        call = EvaluatedCall("solar", "C01")
        before = copy.deepcopy(call.sandbox.state)
        result = self.callback(call)
        self.assertEqual(result["error"], "caller_confirmation_missing")
        self.assertEqual(call.sandbox.state, before)
        self.assertEqual(call.saved_records(), [])
        call.on_agent_message("Shall I request a callback tomorrow at 11 am?")
        call.on_caller_transcript("No, not yet.")
        self.assertEqual(self.callback(call)["error"], "caller_confirmation_missing")
        call.on_agent_message("Would you like the callback at 11 am tomorrow?")
        call.on_caller_transcript("Yes, please do.")
        self.assertTrue(self.callback(call)["success"])
        self.assertEqual([r["kind"] for r in call.saved_records()], ["callback"])
        # The yes was consumed by that write, as in the harness.
        self.assertEqual(self.callback(call, "2026-11-03T12:00:00+05:30")["error"], "caller_confirmation_missing")

    def test_the_yes_must_answer_a_question_from_the_agent(self):
        call = EvaluatedCall("solar", "C01")
        call.on_agent_message("I can request a callback at 11 am tomorrow.")
        call.on_caller_transcript("Yes.")
        self.assertEqual(self.callback(call)["error"], "caller_confirmation_missing")

    def test_the_greeting_is_the_first_agent_text_and_turns_join_segments(self):
        call = EvaluatedCall("furniture", "C02")
        self.assertEqual(call.agent_text, call.greeting)
        call.on_agent_message("Shall I update your budget to 60000 rupees?")
        call.on_caller_transcript("Yes")
        call.on_caller_transcript("that's right, 60000.")
        self.assertTrue(call.sandbox.confirmed)
        self.assertTrue(call.execute("update_lead", {"set": {"budget_inr": 60000}})["success"])
        self.assertEqual(call.saved_records()[0]["kind"], "update")
        self.assertIn("budget_inr", call.saved_records()[0]["detail"])

    def test_tools_wait_for_the_pending_transcript(self):
        async def scenario():
            call = EvaluatedCall("solar", "C01")
            call.on_agent_message("Shall I record that you want to stop voice follow-up?")
            call.on_caller_speaking()
            self.assertFalse(await call.wait_for_transcript(timeout=0.01))
            waiter = asyncio.ensure_future(call.wait_for_transcript(timeout=1))
            await asyncio.sleep(0)
            call.on_caller_transcript("Yes, stop calling me.")
            self.assertTrue(await waiter)
            self.assertTrue(call.sandbox.confirmed)
        asyncio.run(scenario())

    def test_new_enquiry_needs_lookup_provenance_and_a_yes(self):
        call = EvaluatedCall("solar", None)
        call.on_caller_transcript("Hi, I'm Neel, my email is neel@example.invalid and I'd like a quote.")
        self.assertFalse(call.execute("find_lead", {"email": "neel@example.invalid"})["match_found"])
        lead = {"name": "Neel", "email": "neel@example.invalid", "home_ownership": None, "roof_type": None,
                "roof_access": None, "roof_permission": None, "shading": None, "monthly_bill_inr": None,
                "location": None, "pincode": None, "timeline_days": None}
        self.assertEqual(call.execute("create_lead", lead)["error"], "caller_confirmation_missing")
        guessed = call.execute("find_lead", {"email": "neel.k@example.invalid"})
        self.assertEqual(guessed["error"], "argument_not_from_conversation")
        call.on_agent_message("Shall I save this enquiry for Neel at neel@example.invalid?")
        call.on_caller_transcript("Yes.")
        self.assertTrue(call.execute("create_lead", lead)["success"])
        records = call.saved_records()
        self.assertEqual([r["kind"] for r in records], ["lead"])
        self.assertIn("neel@example.invalid", records[0]["detail"])

    def test_unconfirmed_callers_cannot_write_existing_records(self):
        call = EvaluatedCall("dental", None)
        call.on_agent_message("Shall I stop voice follow-up?")
        call.on_caller_transcript("Yes, I'm Anvi, C01.")
        self.assertEqual(call.execute("record_opt_out", {})["error"], "identity_not_verified")
        self.assertEqual(call.execute("record_opt_out", {"contact_id": "C01"})["error"], "invalid_arguments")
        self.assertEqual(call.saved_records(), [])
        self.assertEqual(call.execute("record_opt_out", ["bad"]), {"success": False, "error": "invalid_request"})

    def test_saved_records_cover_every_write_kind(self):
        seed = {"contacts": [{"id": "C01", "name": "A", "email": "a@x.invalid", "budget_inr": 1, "opted_out": False,
                              "status": "new"}], "callbacks": [], "appointments": [], "handoffs": []}
        state = copy.deepcopy(seed)
        state["contacts"][0].update(budget_inr=2, opted_out=True, status="callback_requested")
        state["contacts"].append({"id": "C02", "name": "B", "email": "b@x.invalid"})
        state["callbacks"].append({"id": "CB01", "contact_id": "C01", "at": "2026-11-03T11:00:00+05:30"})
        state["appointments"].append({"id": "AP01", "contact_id": "C01", "at": "2026-11-04T10:00:00+05:30",
                                      "visit_mode": "video"})
        state["handoffs"].append({"id": "H01", "contact_id": "C01", "reason_code": "insurance_coverage"})
        kinds = [r["kind"] for r in saved_records(seed, state)]
        self.assertEqual(kinds, ["update", "opt_out", "lead", "callback", "appointment", "handoff"])
        self.assertEqual(saved_records(seed, copy.deepcopy(seed)), [])


class FakeRoom:
    name = "relay-room-00000000-0000-4000-8000-000000000000"


class CallFlowLog(unittest.TestCase):
    """The call flow: speech, tools (with RAG scores, guard refusals, writes) and the saved file."""

    def test_flow_records_speech_tools_and_retrieval_in_order(self):
        call = EvaluatedCall("solar", "C01", {"id": FakeRoom.name, "model": "m"})
        streamed = []
        call.flow.listener = streamed.append
        call.on_caller_transcript("Do panels work in a power cut?")
        docs = call.execute("search_docs", {"query": "blackout power cut backup"})
        call.on_agent_message("Grid-tied systems switch off in a blackout. Shall I request a callback at 11 am tomorrow?")
        call.on_caller_transcript("Yes, please.")
        call.execute("check_availability", {"at": "2026-11-03T11:00:00+05:30"})
        call.execute("schedule_callback", {"at": "2026-11-03T11:00:00+05:30"})
        call.end("caller left")
        call.end("ignored: already ended")
        kinds = [e["kind"] for e in call.flow.events]
        self.assertEqual(kinds, ["caller", "tool", "agent", "caller", "tool", "tool", "end"])
        self.assertEqual(streamed, call.flow.events)
        self.assertEqual([e["seq"] for e in call.flow.events], list(range(1, 8)))
        caller1, search, agent, caller2, _check, write, end = call.flow.events
        self.assertFalse(caller1["confirmed"])
        self.assertTrue(caller2["confirmed"])
        self.assertFalse(search["write"])
        self.assertIs(search["result"], docs)
        hits = search["retrieval"]["hits"]
        self.assertEqual(search["retrieval"]["method"], "BM25")
        self.assertEqual([h["id"] for h in hits], [r["id"] for r in docs["results"]])
        self.assertTrue(all(isinstance(h["score"], float) for h in hits))
        self.assertTrue(write["write"] and write["result"]["success"])
        self.assertIsInstance(write["ms"], int)
        self.assertEqual([r["kind"] for r in end["saved"]], ["callback"])
        self.assertEqual(end["reason"], "caller left")

    def test_guard_refusals_are_marked_blocked(self):
        call = EvaluatedCall("solar", None)
        call.on_caller_transcript("My email is neel@example.invalid.")
        call.execute("find_lead", {"email": "neel.k@example.invalid"})
        event = call.flow.events[-1]
        self.assertEqual(event["blocked"], "argument_not_from_conversation")
        call.execute("find_lead", {"email": "neel@example.invalid"})
        self.assertNotIn("blocked", call.flow.events[-1])
        # A CRM refusal (here: no yes from the caller) is a failed call, not a guard block.
        lead = {"name": "Neel", "email": "neel@example.invalid", "home_ownership": None, "roof_type": None,
                "roof_access": None, "roof_permission": None, "shading": None, "monthly_bill_inr": None,
                "location": None, "pincode": None, "timeline_days": None}
        self.assertEqual(call.execute("create_lead", lead)["error"], "caller_confirmation_missing")
        self.assertNotIn("blocked", call.flow.events[-1])

    def test_session_file_holds_flow_and_livekit_report(self):
        import tempfile
        clock = iter([1000.0, 1000.5, 1002.0, 1002.0])
        flow = rel.CallFlow({"id": FakeRoom.name, "business": "solar"}, clock=lambda: next(clock))
        flow.add("agent", text="Hello", interrupted=False)
        flow.add("end", reason="caller left", saved=[])
        with tempfile.TemporaryDirectory() as tmp:
            path = rel.write_session(flow, Path(tmp) / "sessions", {"usage": [{"model": "m"}]})
            doc = json.loads(path.read_text())
            self.assertEqual(path.name, f"{FakeRoom.name}.json")
            self.assertEqual(doc["version"], 1)
            self.assertEqual((doc["startedAt"], doc["endedAt"], doc["durationMs"]),
                             ("1970-01-01T00:16:40.000Z", "1970-01-01T00:16:42.000Z", 2000))
            self.assertEqual([e["t"] for e in doc["events"]], [500, 2000])
            self.assertEqual(doc["livekit"], {"usage": [{"model": "m"}]})
            bad = rel.CallFlow({"id": "../../etc/passwd"})
            self.assertIsNone(rel.write_session(bad, Path(tmp)))

    def test_livekit_session_end_hook_saves_flow_with_report(self):
        import tempfile
        from deployment import relay_agent

        class Report:
            def to_dict(self):
                return {"chat_history": {"items": []}, "usage": None}

        class Ctx:
            room = FakeRoom()
            def make_session_report(self):
                return Report()

        with tempfile.TemporaryDirectory() as tmp:
            for save in ("", "true"):
                call = EvaluatedCall("dental", None, {"id": FakeRoom.name})
                relay_agent._FLOWS[FakeRoom.name] = call
                with mock.patch.dict(os.environ, {"RELAY_SAVE_SESSIONS": save, "RELAY_SESSIONS_DIR": tmp}):
                    asyncio.run(relay_agent.save_session(Ctx()))
                self.assertNotIn(FakeRoom.name, relay_agent._FLOWS)
                path = Path(tmp) / f"{FakeRoom.name}.json"
                self.assertEqual(path.exists(), save == "true")
            doc = json.loads(path.read_text())
            self.assertEqual(doc["livekit"]["chat_history"], {"items": []})
            self.assertEqual(doc["events"][-1]["kind"], "end")

    def test_saving_is_opt_in(self):
        self.assertFalse(rel.save_sessions_enabled({}))
        self.assertTrue(rel.save_sessions_enabled({"RELAY_SAVE_SESSIONS": "true"}))
        self.assertEqual(rel.sessions_dir({}), ROOT / "recordings/relay-sessions")
        self.assertEqual(rel.sessions_dir({"RELAY_SESSIONS_DIR": "/tmp/x"}), Path("/tmp/x"))


class DispatchMetadata(unittest.TestCase):
    def test_valid_evaluated_metadata(self):
        for business in rel.BUSINESSES:
            for caller in ("C01", "C12", None):
                data = parse_dispatch(metadata(business=business, callerContactId=caller))
                self.assertEqual((data["business"], data["callerContactId"]), (business, caller))

    def test_caller_is_validated_against_the_seed_server_side(self):
        bad = [metadata(callerContactId="C99"), metadata(callerContactId="c01"), metadata(callerContactId=1),
               metadata(callerContactId="C01 "), metadata(business="bakery"), metadata(version=1),
               metadata(maxDurationSeconds=181), metadata(extra=True), metadata(mode="evaluated_v3_2"),
               '{"mode":"evaluated_v3_3","mode":"evaluated_v3_3"}', "x" * 40000]
        for raw in bad:
            with self.subTest(raw=raw[:80]), self.assertRaises(ValueError):
                parse_dispatch(raw)
        data = json.loads(metadata())
        del data["callerContactId"]
        with self.assertRaises(ValueError):
            parse_dispatch(json.dumps(data))

    def test_model_and_opt_in(self):
        self.assertEqual(rel.evaluated_model({}), "gpt-realtime-2.1")
        self.assertEqual(rel.evaluated_model({"RELAY_EVALUATED_MODEL": "gpt-realtime-2.1-mini"}), "gpt-realtime-2.1-mini")
        with self.assertRaises(ValueError):
            rel.evaluated_model({"RELAY_EVALUATED_MODEL": "gpt-realtime"})
        self.assertFalse(rel.evaluated_enabled({}))
        self.assertFalse(rel.evaluated_enabled({"RELAY_EVALUATED_ENABLED": "1"}))
        self.assertTrue(rel.evaluated_enabled({"RELAY_EVALUATED_ENABLED": "true"}))


LEGACY = {"version": 1, "mode": "realtime", "maxDurationSeconds": 180,
          "agent": {"name": "Mira", "businessName": "Maple Bicycle Repairs", "instructions": "Be concise.",
                    "greeting": "Welcome!", "knowledge": "Repairs start at $40.", "voice": "coral", "language": "en"}}
# sha256 of build_prompt(LEGACY) before the evaluated mode was added (relay_runtime.py is unchanged).
LEGACY_PROMPT_SHA256 = "6efed195db49ed6ea8b3d03a2f7ead4ebe7f99b0fd9bc453016642640ca12bb8"


class OldModesUnchanged(unittest.TestCase):
    def test_version_1_metadata_parses_exactly_as_before(self):
        for mode, voice in (("realtime", "coral"), ("cascade", "alloy")):
            raw = json.dumps({**LEGACY, "mode": mode, "agent": {**LEGACY["agent"], "voice": voice}})
            self.assertEqual(parse_dispatch(raw), validate_metadata(raw))
        with self.assertRaises(ValueError):
            parse_dispatch(json.dumps({**LEGACY, "mode": "cascade"}))  # cascade still requires alloy

    def test_old_prompt_and_tools(self):
        self.assertEqual(hashlib.sha256(build_prompt(LEGACY).encode()).hexdigest(), LEGACY_PROMPT_SHA256)
        from deployment.relay_agent import legacy_agent
        agent = legacy_agent(LEGACY)
        self.assertEqual(agent.instructions, build_prompt(LEGACY))
        self.assertEqual([t.info.name for t in agent.tools], ["lookup_knowledge"])

    def test_evaluated_session_is_opt_in_and_realtime_only(self):
        from deployment import relay_agent
        config = json.loads(metadata(business="dental", callerContactId=None))
        with mock.patch.dict(os.environ, {"RELAY_EVALUATED_ENABLED": ""}), self.assertRaises(RuntimeError):
            relay_agent.evaluated_session(config, FakeRoom(), "caller-test")
        env = {"RELAY_EVALUATED_ENABLED": "true", "OPENAI_API_KEY": "offline-test-not-a-key",
               "RELAY_EVALUATED_MODEL": "gpt-realtime-2.1-mini"}

        async def build():  # AgentSession needs a running loop; nothing connects
            return relay_agent.evaluated_session(config, FakeRoom(), "caller-test")
        with mock.patch.dict(os.environ, env):
            session, agent, greeting, attributes, _, call = asyncio.run(build())
        relay_agent._FLOWS.pop(FakeRoom.name, None)
        self.assertEqual(call.flow.info["id"], FakeRoom.name)
        self.assertEqual(call.flow.info["model"], "gpt-realtime-2.1-mini")
        # The worker runs Relay harness relay_h3: the same v3.3 render with the live clock (an unconfirmed caller
        # gets no caller brief, so nothing is appended).
        self.assertEqual(agent.instructions, EvaluatedCall("dental", None, now=call.sandbox.now).prompt)
        self.assertEqual({k: call.flow.info[k] for k in ("harness", "clock", "crm", "calendar", "memory")},
                         {"harness": "relay_h3", "clock": "live", "crm": "persistent", "calendar": "relay_demo",
                          "memory": "previous_calls"})
        self.assertEqual([t.info.name for t in agent.tools], EvaluatedCall("dental", None).tool_names)
        self.assertEqual(attributes["relay.model"], "gpt-realtime-2.1-mini")
        self.assertEqual(attributes["relay.caller"], "unconfirmed")
        self.assertIn(RT["profile"]("dental")["greeting"], greeting)
        realtime = session.llm
        self.assertEqual(realtime.model, "gpt-realtime-2.1-mini")
        self.assertEqual(session.options.max_tool_steps, RT["MAX_TOOL_STEPS"])
        opts = realtime._opts
        self.assertEqual(opts.voice, RT["AGENT_VOICE"])
        self.assertEqual(opts.input_audio_transcription.model, RT["STT_MODEL"])
        self.assertEqual(opts.max_response_output_tokens, 1200)
        self.assertEqual((opts.turn_detection.type, opts.turn_detection.eagerness), ("semantic_vad", "auto"))
        self.assertEqual(opts.input_audio_noise_reduction.type, "near_field")
        self.assertIsNone(session.stt)
        self.assertIsNone(session.tts)


if __name__ == "__main__":
    unittest.main()
