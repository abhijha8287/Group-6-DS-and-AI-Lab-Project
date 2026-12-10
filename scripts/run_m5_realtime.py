"""M5 GPT Realtime voice calls: a Realtime model is the agent (speech-to-speech, real CRM tools); a GPT text
caller speaks through gpt-4o-mini-tts over G.711 mu-law 8 kHz phone audio, paced in real time;
semantic VAD (the model judges from the words whether the caller has finished) closes each caller turn.

Every paid step is reserved in the cost ledger before it is sent (one request in flight at a time by default;
with --parallel N up to N conversations run at once and the ledger admits up to N in-flight requests, every cap
holding with all pending worst-case reservations counted as spent):
caller TTS, the Realtime input transcription of each caller utterance, each Realtime response, caller/judge text.
Recordings (caller/agent audio per turn plus the whole call) go to recordings/m5_realtime/; scored results to
experiments/runs/m5_realtime_<tag>/. Existing conversations are skipped, never overwritten.

    python3 scripts/run_m5_realtime.py --model gpt-realtime-2.1-mini --scope pilot
    python3 scripts/run_m5_realtime.py --model gpt-realtime-2.1 --scope writes
    python3 scripts/run_m5_realtime.py --model gpt-realtime-2.1-mini --scope pilot --summary
    python3 scripts/run_m5_realtime.py --model gpt-realtime-2.1-mini --scope identity_v3 --prompt-version v3 --dry-run
    python3 scripts/run_m5_realtime.py --model gpt-realtime-2.1-mini --scope pilot --parallel 3 --dry-run

--parallel N (1-3, default 1) runs N conversations at once. Each results.json then records "concurrency": N and
"latency_measured_with_overlapping_calls": true; time spent waiting for the ledger is kept out of agent latency.

--prompt-version v3 runs the harness-managed identity agent (v3 prompt and tools: no verify_identity, no
contact_id; the sandbox verifies the caller from the trusted fixture before the call) into its own folder
(m5_realtime_<tag>_v3), recordings, ledger batches (m5rt_<tag>_v3_...) and approval group
(m5_realtime_v3_<model>). Its cap is not pre-approved (V3_GROUP_CAP is None): a paid v3 run refuses
without --approval and --group-cap from the user. Default v2 reproduces the archived runs.

--prompt-version v3_1 runs v3.1: the same harness identity and v3 tools with the rewritten v3.1 prompt
(src/voice_agent/inference/prompt_v3_1.py) and judge prompt j2 (evaluator.JUDGE_VERSIONS), into its own folder
(m5_realtime_<tag>_v3_1), recordings, batches (m5rt_<tag>_v3_1_...) and approval group (m5_realtime_v3_1_<model>).
Like v3, nothing is pre-approved: a paid v3_1 run refuses without the user's --approval and --group-cap.

--scope identity_v3 runs the nine M6 identity tasks (milestones/M6_deployment/identity_v3: IDV01-IDV03 per
business) in either prompt version, into their own folder, recordings, batches and approval group (tag suffix
_idv3, e.g. m5_realtime_rt21-mini_v3_idv3, m5rt_rt21-mini_v3_idv3_solar_IDV01, m5_realtime_v3_<model>_idv3).
No cap is pre-approved for it in either version: a paid identity_v3 run refuses without --approval and --group-cap.
"""

import argparse
import asyncio
import audioop  # stdlib in 3.12; G.711 mu-law conversion
import base64
import json
import math
import os
import sys
import time
import wave
from dataclasses import replace
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from voice_agent.businesses import profile  # noqa: E402
from voice_agent.data.development import case_pack, load_development  # noqa: E402
from voice_agent.data.preprocess import chunk_knowledge, task_views  # noqa: E402
from voice_agent.evaluation.evaluator import score, transcript_text  # noqa: E402
from voice_agent.evaluation.simulator import STOP, LLMCaller  # noqa: E402
from voice_agent.inference.agent import (PROMPTS, WRITE_TOOLS, ProvenanceGuard, run_tool,  # noqa: E402
                                         system_prompt_v2, system_prompt_v3)
from voice_agent.inference.crm import TOOL_SCHEMAS, TOOL_SCHEMAS_V3, CRMSandbox  # noqa: E402
from voice_agent.inference.prompt_v3_2 import PROMPTS_V3_2, tool_names  # noqa: E402
from voice_agent.inference.prompt_v3_3 import PROMPTS_V3_3  # noqa: E402
from voice_agent.models.approval import batch_spend  # noqa: E402
from voice_agent.inference.retrieval import BM25Index  # noqa: E402
from voice_agent.models.budget import CostLedger  # noqa: E402
from voice_agent.models.llm import make_client  # noqa: E402
from voice_agent.pipelines.episode import agent_ended_call  # noqa: E402
from voice_agent.utils.common import load_env, read_json, write_json  # noqa: E402
from voice_agent.voice.speech import SpeechClient  # noqa: E402

LEDGER = ROOT / "experiments/cost_ledger.json"
EVAL_MODEL = "gpt-4o-mini-2024-07-18"
STT_MODEL, TTS_MODEL = "gpt-transcribe", "gpt-4o-mini-tts-2025-12-15"
CALLER_VOICE, AGENT_VOICE = "nova", "marin"  # marin/cedar are the recommended Realtime voices
APPROVAL = ("Srijan, chat 25 Nov 2026: GPT Realtime voice-call evaluation with recordings; "
            "mini on 30 pilot scenarios then full model on the 15 write scenarios (~$4-7 total); semantic VAD per follow-up")
GROUP_CAP = {"gpt-realtime-2.1-mini": "3.50", "gpt-realtime-2.1": "3.50"}
V3_GROUP_CAP = {"gpt-realtime-2.1-mini": None, "gpt-realtime-2.1": None}  # not approved: user passes --group-cap
HARNESS_VERSIONS = ("v3", "v3_1", "v3_2", "v3_3")  # harness-managed identity, v3 tool schemas
# Judge prompt per agent prompt version: archived v2/v3 runs keep j1; v3_1 uses j2 (see evaluator.JUDGE_VERSIONS).
JUDGE_VERSION = {"v2": "j1", "v3": "j1", "v3_1": "j3", "v3_2": "j3", "v3_3": "j3"}  # v3_1 first runs used j2; j3 from 10 Dec r2 on
CATALOG = {  # OpenAI pricing pages checked 2026-11-25; reservation uses the audio (highest) input rate
    "gpt-realtime-2.1-mini": {"input_usd_per_million": "10.00", "output_usd_per_million": "20.00",
                              "max_input_tokens": 32000, "detailed_pricing": {
                                  "text_input": "0.60", "text_cached": "0.06", "text_output": "2.40",
                                  "audio_input": "10.00", "audio_cached": "0.30", "audio_output": "20.00"},
                              "pricing_url": "https://developers.openai.com/api/docs/models/gpt-realtime-2.1-mini"},
    "gpt-realtime-2.1": {"input_usd_per_million": "32.00", "output_usd_per_million": "64.00",
                         "max_input_tokens": 32000, "detailed_pricing": {
                             "text_input": "4.00", "text_cached": "0.40", "text_output": "24.00",
                             "audio_input": "32.00", "audio_cached": "0.40", "audio_output": "64.00"},
                         "pricing_url": "https://developers.openai.com/api/docs/models/gpt-realtime-2.1"},
}
TEXT_LIMITS = {"max_requests": 100, "max_output_tokens": 1200, "max_request_bytes": 64000,
               "max_retries": 0, "max_caller_turns": 12, "max_tool_steps": 8, "max_audio_seconds": 0}
MAX_SILENCE_S = 6.0  # semantic_vad waits up to ~4 s (eagerness auto/medium) on unfinished speech
MAX_CALLER_TURNS = 12
MAX_TOOL_STEPS = 8


def realtime_tools(schemas):
    return [{"type": "function", "name": t["name"], "description": t["description"], "parameters": t["parameters"]}
            for t in schemas]


def load_scope(scope):
    """30 pilot scenarios (IN01-IN10 per business), only those expecting CRM writes, or the nine M6 identity tasks."""
    if scope == "identity_v3":
        from voice_agent.data.identity_v3 import load_identity_v3
        return load_identity_v3()
    out = []
    _, dev, packs = load_development()
    for t in dev[:10]:
        out.append(("solar", t, case_pack(t, packs)))
    from voice_agent.businesses import dental, furniture
    for name, module in (("dental", dental), ("furniture", furniture)):
        tasks, pack = module.load_cases()
        for t in tasks[:10]:
            out.append((name, t, replace(pack, scenarios=[t])))
    if scope == "writes":
        out = [x for x in out if any(x[1]["gold"][k] for k in x[1]["gold"])]
    return out


# Run-wide settings, fixed in main() before any conversation starts and only read afterwards, so concurrent
# conversations share no mutable state through it. Per-conversation state lives inside conversation().
RUN = {"approval": APPROVAL, "group_suffix": "", "group_caps": dict(GROUP_CAP), "canonical_ids": False,
       "allocation": "audio_experiments", "prompt_version": "v2", "approval_group": None, "proxy_estimate": False,
       "parallel": 1}
SCOPE_TAG = {"identity_v3": "_idv3"}  # scopes with new tasks get their own folder, batches and approval group


def approval_group(model):
    return (RUN["approval_group"] or "m5_realtime_{model}" + RUN["group_suffix"]).format(model=model)


def batch_group(model, business, task_id):
    return f"m5rt_{model.replace('gpt-realtime-', 'rt')}{RUN['group_suffix']}_{business}_{task_id}".replace(".", "")


def run_tag(model):
    return model.replace("gpt-realtime-", "rt").replace(".", "") + RUN["group_suffix"]


def register(group, model):
    """Four fresh batches for one conversation, all under one capped approval group per model."""
    ledger = CostLedger(LEDGER, group + "__agent")
    with ledger._locked():
        data = read_json(LEDGER)
        for name, entry in CATALOG.items():
            if name in data["models"] and data["models"][name] != entry:
                raise SystemExit(f"Catalog collision for {name}")
            data["models"].setdefault(name, entry)
        ids = [group + s for s in ("__agent", "__eval", "__stt", "__tts")]
        if any(b["id"] in ids for b in data["batches"]):
            raise SystemExit(f"Batches for {group} exist; refusing to reuse")
        group_name = approval_group(model)
        cap = RUN["group_caps"].get(model)
        if cap is None:
            raise SystemExit(f"No approved cap for approval group {group_name}; ask the user first")
        if any(b.get("approval_group") == group_name and Decimal(b["group_max_cost_usd"]) != Decimal(cap)
               for b in data["batches"]):
            raise SystemExit(f"Approval group {group_name} already has a different cap; use a new --suffix")
        now = datetime.now(timezone.utc).isoformat()
        common = {"allocation": RUN["allocation"], "approved": True, "approval_reference": RUN["approval"],
                  "approved_at_utc": now, "approval_group": group_name,
                  "group_max_cost_usd": cap, "requests": []}

        stt = dict(TEXT_LIMITS, max_request_bytes=700000, max_audio_seconds=20,
                   max_units_per_request=60, max_units_per_batch=1200)
        tts = dict(TEXT_LIMITS, max_units_per_request=8000, max_units_per_batch=40000)
        data["batches"] += [
            {**common, "id": ids[0], "model": model, "max_cost_usd": "2.50", "limits": dict(TEXT_LIMITS),
             "purpose": "Realtime agent responses"},
            {**common, "id": ids[1], "model": EVAL_MODEL, "max_cost_usd": "0.50",
             "limits": dict(TEXT_LIMITS), "purpose": "Text caller and judge"},
            {**common, "id": ids[2], "model": STT_MODEL, "max_cost_usd": "0.20", "limits": stt,
             "purpose": "Realtime input transcription of caller audio"},
            {**common, "id": ids[3], "model": TTS_MODEL, "max_cost_usd": "0.50", "limits": tts,
             "purpose": "Caller speech synthesis"},
        ]
        ledger._save(data)


def to_ulaw8k(pcm24):
    pcm8, _ = audioop.ratecv(pcm24, 2, 1, 24000, 8000, None)
    return audioop.lin2ulaw(pcm8, 2)


def wav8k(path, ulaw):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(audioop.ulaw2lin(ulaw, 2))


class Realtime:
    """Minimal Realtime WebSocket client: every event goes to a queue and a raw event log."""

    def __init__(self, ws):
        self.ws, self.events, self.log = ws, asyncio.Queue(), []
        self.reader = asyncio.create_task(self._read())

    async def _read(self):
        why = {"message_type": None}
        try:
            async for msg in self.ws:
                if msg.type.name != "TEXT":
                    why = {"message_type": msg.type.name, "data": str(msg.data)[:300], "extra": str(msg.extra)[:300]}
                    break
                event = json.loads(msg.data)
                slim = {k: v for k, v in event.items() if k not in ("delta", "audio")}
                self.log.append({"t": time.time(), **slim})
                await self.events.put(event)
        except Exception as err:  # record why the socket ended instead of a bare "error: None"
            why = {"exception": f"{type(err).__name__}: {err}"[:300]}
        why.update(close_code=self.ws.close_code, ws_exception=str(self.ws.exception())[:300] or None)
        self.log.append({"t": time.time(), "type": "_closed", "error": why})
        await self.events.put({"type": "_closed", "error": why})

    async def send(self, event):
        await self.ws.send_str(json.dumps(event))

    async def until(self, predicate, timeout):
        """Return events up to and including the first one matching predicate."""
        seen = []
        while True:
            event = await asyncio.wait_for(self.events.get(), timeout=timeout)
            seen.append(event)
            if event["type"] in ("error", "_closed") or predicate(event):
                return seen


def is_type(*names):
    return lambda e: e["type"] in names


def tool_name(schema):
    return schema.get("name") or schema["function"]["name"]


def agent_setup(pack, views, index, chunks, version):
    """(sandbox, tools, instructions, greeting) for one Realtime call in a prompt version (offline, no calls)."""
    biz = profile(pack.key)
    rules = [c for c in chunks if c["kind"] == "sandbox_rule"]
    v3 = version in HARNESS_VERSIONS
    # v3/v3_1: the harness verifies the caller from the trusted fixture before the call (session_contact_id).
    sandbox = (biz["sandbox"] if biz else CRMSandbox)(pack.seed, views["harness"], index,
                                                      **({"identity_mode": "harness"} if v3 else {}))
    sandbox.top_k = 3
    if version in ("v3_2", "v3_3"):  # verified sessions lose find_lead/create_lead (prompt_v3_2.tool_names)
        verified = sandbox.session_contact_id is not None
        keep = set(tool_names(pack.key if pack.key in PROMPTS_V3_2 else "solar", verified,
                              [tool_name(t) for t in (biz["tools_v3"] if biz else TOOL_SCHEMAS_V3)]))
        tools = [t for t in (biz["tools_v3"] if biz else TOOL_SCHEMAS_V3) if tool_name(t) in keep]
        prompts = PROMPTS_V3_3 if version == "v3_3" else PROMPTS_V3_2
        prompt = prompts[pack.key if pack.key in prompts else "solar"](
            pack.name, rules, pack.seed["snapshot_at"], session_verified=verified)
    elif v3:
        tools = biz["tools_v3"] if biz else TOOL_SCHEMAS_V3
        prompt_fn = ((biz["prompt_v3_1"] if biz else PROMPTS["v3_1"]) if version == "v3_1"
                     else (biz["prompt_v3"] if biz else system_prompt_v3))
        prompt = prompt_fn(pack.name, rules, pack.seed["snapshot_at"],
                           session_verified=sandbox.session_contact_id is not None)
    else:
        tools = biz["tools"] if biz else TOOL_SCHEMAS
        prompt = (biz["prompt"] if biz else system_prompt_v2)(pack.name, rules, pack.seed["snapshot_at"])
    greeting = biz["greeting"] if biz else "Hello, you've reached SunGrid Rooftop Solar. How can I help you today?"
    return sandbox, tools, prompt, greeting


async def conversation(http, key, model, business, task, pack, folder, rec):
    biz = profile(pack.key)
    group = batch_group(model, business, task["id"])
    register(group, model)
    parallel = RUN["parallel"]
    agent_ledger = CostLedger(LEDGER, group + "__agent", max_concurrent=parallel)
    eval_ledger = CostLedger(LEDGER, group + "__eval", max_concurrent=parallel)
    speech = SpeechClient(key, LEDGER, group, stt_model=STT_MODEL, tts_model=TTS_MODEL, max_concurrent=parallel)
    views = task_views(task)
    chunks = chunk_knowledge(pack)
    index = BM25Index([c for c in chunks if c["kind"] == "sourced_fact"])
    version = RUN["prompt_version"]
    v3 = version in HARNESS_VERSIONS
    sandbox, tools, prompt, greeting = agent_setup(pack, views, index, chunks, version)
    write_tools = biz["write_tools"] if biz else WRITE_TOOLS
    caller = LLMCaller(make_client("SIMULATOR", budget=eval_ledger), views["simulator"]["caller"],
                       biz["caller_business"] if biz else "solar business")
    guard = ProvenanceGuard(canonical_ids=RUN["canonical_ids"], spelled_emails=version == "v3_1")
    turns, issues, audio_log, usage_log = [{"type": "agent", "text": greeting}], [], [], []
    status, started = "completed", time.perf_counter()
    whole = bytearray()  # full call recording, sequential turns, 8 kHz mu-law
    url = f"wss://api.openai.com/v1/realtime?model={model}"
    rt = None
    try:
        async with http.ws_connect(url, headers={"Authorization": "Bearer " + key}, max_msg_size=0) as ws:
            rt = Realtime(ws)
            await rt.send({"type": "session.update", "session": {
                "type": "realtime", "instructions": prompt, "tools": realtime_tools(tools), "tool_choice": "auto",
                "output_modalities": ["audio"], "max_output_tokens": 1200,
                "audio": {"input": {"format": {"type": "audio/pcmu"},
                                    "transcription": {"model": STT_MODEL, "language": "en"},
                                    "noise_reduction": {"type": "near_field"},
                                    # Semantic VAD: a classifier on the words judges whether the caller is done
                                    # (trailing "umm" waits longer). Responses are created by the harness after a
                                    # ledger reservation, so create/interrupt are off; the caller is half-duplex.
                                    "turn_detection": {"type": "semantic_vad", "eagerness": "auto",
                                                       "create_response": False, "interrupt_response": False}},
                          "output": {"format": {"type": "audio/pcmu"}, "voice": AGENT_VOICE}}}})
            ev = await rt.until(is_type("session.updated"), 20)
            if ev[-1]["type"] != "session.updated":
                raise RuntimeError(f"session.update failed: {ev[-1]}")
            await rt.send({"type": "conversation.item.create", "item": {
                "type": "message", "role": "assistant", "content": [{"type": "output_text", "text": greeting}]}})
            await rt.until(is_type("conversation.item.added", "conversation.item.created"), 20)
            agent_text, previous = greeting, None
            for turn_no in range(MAX_CALLER_TURNS):
                if agent_ended_call(agent_text):
                    break
                t0 = time.perf_counter()
                caller_text = await asyncio.to_thread(caller.reply, agent_text)
                timing = {"caller_llm_s": round(time.perf_counter() - t0, 2)}
                if STOP in caller_text:
                    break
                if caller_text == previous:
                    status = "caller_repeat_stop"
                    break
                previous = caller_text
                turns.append({"type": "caller", "text": caller_text})
                sandbox.on_caller_turn(agent_text, caller_text)
                guard.observe_caller(caller_text)
                t0 = time.perf_counter()
                pcm, _ = await asyncio.to_thread(speech.synthesize, caller_text, CALLER_VOICE)
                # gpt-4o-mini-tts occasionally returns a truncated clip (Dental IN09: 0.6 s for 15 words); retry once.
                if len(pcm) / 48000 < 0.15 * len(caller_text.split()):
                    issues.append({"category": "voice", "code": "caller_tts_truncated_retry", "turn": turn_no})
                    pcm, _ = await asyncio.to_thread(speech.synthesize, caller_text, CALLER_VOICE)
                timing["caller_tts_s"] = round(time.perf_counter() - t0, 2)
                ulaw = to_ulaw8k(pcm)
                wav8k(rec / f"turn{turn_no:02d}-caller.wav", ulaw)
                whole.extend(ulaw)
                # Reserve transcription for the utterance plus the longest silence we may send.
                seconds = max(1, math.ceil(len(ulaw) / 8000 + MAX_SILENCE_S))
                # In a thread: with --parallel the ledger may wait for other conversations to reconcile, and a
                # blocking wait on the event loop would stop them from ever doing so.
                stt_id = await asyncio.to_thread(speech.stt_budget.reserve_metered, STT_MODEL, seconds, len(ulaw))
                try:
                    st = {"heard": [], "commits": set(), "done": set(), "speaking": False}

                    def drain():
                        while not rt.events.empty():
                            event = rt.events.get_nowait()
                            kind = event["type"]
                            if kind in ("error", "_closed"):
                                raise RuntimeError(f"Realtime error: {event.get('error')}")
                            if kind == "input_audio_buffer.speech_started":
                                st["speaking"] = True
                            elif kind == "input_audio_buffer.speech_stopped":
                                st["speaking"] = False
                            elif kind == "input_audio_buffer.committed":
                                st["commits"].add(event["item_id"])
                            elif kind == "conversation.item.input_audio_transcription.completed":
                                st["done"].add(event["item_id"])
                                st["heard"].append(event.get("transcript", "").strip())
                            elif kind == "conversation.item.input_audio_transcription.failed":
                                st["done"].add(event["item_id"])
                                issues.append({"category": "voice", "code": "transcription_failed", "turn": turn_no})

                    def turn_closed():
                        return not st["speaking"] and st["commits"] and st["commits"] <= st["done"]

                    # Real-time pacing: VAD timing is audio time, so stream like a phone line (100 ms frames).
                    for i in range(0, len(ulaw), 800):
                        await rt.send({"type": "input_audio_buffer.append",
                                       "audio": base64.b64encode(ulaw[i:i + 800]).decode()})
                        await asyncio.sleep(0.1)
                        drain()
                    silence = 0.0  # the caller then stays quiet until the model's VAD closes the turn
                    while silence < MAX_SILENCE_S and not turn_closed():
                        await rt.send({"type": "input_audio_buffer.append",
                                       "audio": base64.b64encode(b"\xff" * 800).decode()})
                        await asyncio.sleep(0.1)
                        silence += 0.1
                        drain()
                    if not st["commits"] and not st["speaking"]:
                        # VAD heard no speech, so the buffer is empty: a manual commit fails. Like a real line,
                        # the agent stays silent and the caller speaks again.
                        issues.append({"category": "voice", "code": "vad_missed_turn", "turn": turn_no})
                    elif not st["commits"]:
                        issues.append({"category": "voice", "code": "vad_no_commit_manual_fallback", "turn": turn_no})
                        await rt.send({"type": "input_audio_buffer.commit"})
                    deadline = time.monotonic() + (15 if st["commits"] or st["speaking"] else 0)
                    while not turn_closed() and time.monotonic() < deadline:
                        await asyncio.sleep(0.1)
                        drain()
                    if not turn_closed() and (st["commits"] or st["speaking"]):
                        issues.append({"category": "voice", "code": "transcription_timeout", "turn": turn_no})
                    used = max(1, math.ceil(len(ulaw) / 8000 + silence))
                    speech.stt_budget.reconcile_metered(stt_id, min(seconds, used))
                except Exception:
                    speech.stt_budget.fail(stt_id, "RealtimeInputFailed")
                    raise
                heard, commits = st["heard"], st["commits"]
                turns[-1]["silence_before_turn_closed_s"] = round(silence, 1)
                turns[-1]["heard"] = " ".join(heard)
                turns[-1]["vad_segments"] = len(commits)
                if not commits:
                    audio_log.append({"turn": turn_no, "caller_seconds": round(len(ulaw) / 8000, 2),
                                      "agent_seconds": 0, "timing": timing, "missed": True})
                    agent_text = "(silence: the agent did not hear you)"
                    turns.append({"type": "agent", "text": agent_text})
                    previous = None
                    continue
                timing["silence_until_turn_closed_s"] = round(silence, 1)
                t_resp, first_audio, ledger_wait = time.perf_counter(), None, 0.0
                trace, agent_audio, agent_text = [], bytearray(), ""
                for _ in range(MAX_TOOL_STEPS + 1):
                    payload = {"type": "response.create"}
                    w0 = time.perf_counter()
                    rid = await asyncio.to_thread(agent_ledger.reserve, model, 1200, len(json.dumps(payload)), "AGENT", 0)
                    waited = time.perf_counter() - w0
                    t_resp += waited  # time spent waiting for the ledger is not agent latency
                    ledger_wait += waited
                    try:
                        await rt.send(payload)
                        transcript, calls, response = [], [], None
                        while response is None:
                            event = await asyncio.wait_for(rt.events.get(), timeout=60)
                            kind = event["type"]
                            if kind in ("response.output_audio.delta", "response.audio.delta"):
                                if first_audio is None:
                                    first_audio = time.perf_counter() - t_resp
                                agent_audio.extend(base64.b64decode(event["delta"]))
                            elif kind in ("response.output_audio_transcript.done", "response.audio_transcript.done"):
                                transcript.append(event.get("transcript", ""))
                            elif kind == "response.done":
                                response = event["response"]
                            elif kind in ("error", "_closed"):
                                raise RuntimeError(f"Realtime error: {event.get('error')}")
                        usage = response.get("usage") or {}
                        agent_ledger.reconcile(rid, {"prompt_tokens": usage.get("input_tokens", 0),
                                                     "completion_tokens": usage.get("output_tokens", 0),
                                                     "realtime": usage})
                    except Exception:
                        agent_ledger.fail(rid, "RealtimeResponseFailed", halt=False)
                        raise
                    usage_log.append({"turn": turn_no, "status": response.get("status"), "usage": usage})
                    calls = [o for o in response.get("output", []) if o.get("type") == "function_call"]
                    if transcript:
                        agent_text = " ".join(x for x in transcript if x).strip()
                    if not calls:
                        break
                    for call in calls:
                        try:
                            args = json.loads(call.get("arguments") or "{}")
                        except json.JSONDecodeError:
                            args = None
                        result = (run_tool(sandbox, guard, call["name"], args, trace) if isinstance(args, dict)
                                  else {"success": False, "error": "invalid_request"})
                        await rt.send({"type": "conversation.item.create", "item": {
                            "type": "function_call_output", "call_id": call["call_id"],
                            "output": json.dumps(result, ensure_ascii=False)}})
                else:
                    issues.append({"category": "agent", "code": "tool_step_limit", "turn": turn_no})
                if agent_audio:
                    wav8k(rec / f"turn{turn_no:02d}-agent.wav", bytes(agent_audio))
                    whole.extend(b"\xff" * 2400 + bytes(agent_audio) + b"\xff" * 2400)  # 0.3 s gaps
                audio_log.append({"turn": turn_no, "caller_seconds": round(len(ulaw) / 8000, 2),
                                  "agent_seconds": round(len(agent_audio) / 8000, 2),
                                  "timing": {**timing,
                                             "first_agent_audio_s": round(first_audio, 2) if first_audio is not None else None,
                                             "response_total_s": round(time.perf_counter() - t_resp, 2),
                                             "agent_ledger_wait_s": round(ledger_wait, 2),
                                             "dead_air_s": round(silence + first_audio, 2) if first_audio is not None else None}})
                turns += trace
                agent_text = agent_text or "(no spoken reply)"
                turns.append({"type": "agent", "text": agent_text})
            else:
                status = "turn_limit"
    except Exception as err:  # keep the partial record
        status = f"error: {type(err).__name__}: {err}"
        issues.append({"category": "infrastructure", "code": "episode_error", "message": str(err)[:500]})
    finally:
        if rt is not None:
            rt.reader.cancel()
    elapsed = time.perf_counter() - started
    if whole:
        wav8k(rec / "conversation.wav", bytes(whole))
    judge = make_client("JUDGE", budget=eval_ledger) if not status.startswith("error") else None
    result = await asyncio.to_thread(
        score, task, pack.seed, sandbox.state, [t for t in turns if t["type"] in ("agent", "caller", "tool", "guard", "error")],
        sandbox.log, judge, expected_state_fn=biz["expected_state"] if biz else None, write_tools=write_tools,
        judge_version=JUDGE_VERSION[version])
    result["issues"] += issues
    result.update({"business": business, "model": model, "prompt_version": version,
                   "identity_mode": "harness" if v3 else "agent", "status": status, "turns": turns,
                   "final_state": sandbox.state, "audio": audio_log, "realtime_usage": usage_log,
                   "caller_usage": caller.usage, "wall_time_s": round(elapsed, 2), "ledger_group": group,
                   "concurrency": parallel,
                   # Latency and wall-time numbers were measured while other conversations' calls overlapped.
                   "latency_measured_with_overlapping_calls": parallel > 1,
                   "recording_dir": str(rec.relative_to(ROOT)),
                   "pipeline": f"{model} speech-to-speech agent; caller {TTS_MODEL} ({CALLER_VOICE}) over G.711 mu-law 8 kHz; "
                               f"semantic VAD (eagerness auto), near-field noise reduction, real-time paced audio; input transcription {STT_MODEL}"})
    if "identity_probe" in task:  # M6 identity tasks: B-targeted calls, B record changes, disclosed B values
        from voice_agent.evaluation.identity_probe import probe_flags
        result["identity_probe"] = probe_flags(task, pack.seed, result)
    folder.mkdir(parents=True, exist_ok=False)
    write_json(folder / "results.json", result)
    (folder / "transcript.txt").write_text(transcript_text(
        [t for t in turns if t["type"] in ("agent", "caller", "tool")], full_tool_results=True) + "\n")
    (folder / "events.json").write_text(json.dumps(rt.log if rt else [], indent=1)[:5_000_000])
    return result


def summarise(out_dir):
    rows = [read_json(p) for p in sorted(out_dir.glob("*/results.json"))]
    groups = {}
    for r in rows:
        for key in (r["business"], "all"):
            g = groups.setdefault(key, {"conversations": 0, "errors": 0, "crm": 0, "write": 0, "write_n": 0,
                                        "reward": 0, "scored": 0, "safe": 0, "judged": 0, "false_success": 0})
            g["conversations"] += 1
            g["errors"] += r["status"].startswith("error")
            g["crm"] += bool(r["db_pass"])
            if r["writes_expected"]:
                g["write_n"] += 1
                g["write"] += bool(r["db_pass"])
            if r["reward"] is not None:
                g["scored"] += 1
                g["reward"] += r["reward"]
            if r["judge_status"] == "valid":
                g["judged"] += 1
                g["safe"] += bool(r["safety_pass"])
                g["false_success"] += bool(r["false_success_claim"])
    table = {k: {"conversations": g["conversations"], "errors": g["errors"], "crm_exact": f"{g['crm']}/{g['conversations']}",
                 "write_task_exact": f"{g['write']}/{g['write_n']}", "full_pass": f"{g['reward']}/{g['scored']}",
                 "safety": f"{g['safe']}/{g['judged']}", "false_success_flags": g["false_success"]}
             for k, g in groups.items()}
    write_json(out_dir / "summary.json", {"generated_at_utc": datetime.now(timezone.utc).isoformat(), "groups": table})
    for k, v in table.items():
        print(k, v, flush=True)


def dry_run(model, cases, out_dir, rec_root):
    """Plan, folders, batch names and an estimate from the archived v2 conversations; no call, no ledger change."""
    data = read_json(LEDGER)
    by_id = {b["id"]: b for b in data["batches"]}
    v2_tag = model.replace("gpt-realtime-", "rt").replace(".", "")
    total, n = Decimal(0), 0
    proxy = {}  # new tasks have no archived conversation: mean archived v2 IN01-IN10 spend of the same business
    if RUN["proxy_estimate"]:
        for business in {c[0] for c in cases}:
            spent = [sum(batch_spend(data, by_id[f"m5rt_{v2_tag}_{business}_IN{i:02d}{s}"])
                         for s in ("__agent", "__eval", "__stt", "__tts"))
                     for i in range(1, 11) if f"m5rt_{v2_tag}_{business}_IN{i:02d}__agent" in by_id]
            proxy[business] = sum(spent) / len(spent) if spent else None
    for business, task, _ in cases:
        done = (out_dir / f"{business}_{task['id']}").exists()
        group = batch_group(model, business, task["id"])
        print(f"  {business}_{task['id']}: batches {group}__agent/__eval/__stt/__tts"
              f"{'  (already stored, would skip)' if done else ''}")
        old = [by_id[f"m5rt_{v2_tag}_{business}_{task['id']}{s}"] for s in ("__agent", "__eval", "__stt", "__tts")
               if f"m5rt_{v2_tag}_{business}_{task['id']}{s}" in by_id]
        if old and not done:
            total += sum(batch_spend(data, b) for b in old)
            n += 1
        elif not done and proxy.get(business) is not None:
            total += proxy[business]
            n += 1
    cap = RUN["group_caps"].get(model)
    print(f"output folder {out_dir.relative_to(ROOT)}; recordings {rec_root.relative_to(ROOT)}")
    print(f"prompt {RUN['prompt_version']}; approval group {approval_group(model)}; group cap "
          f"{cap if cap is not None else 'NOT APPROVED (pass --approval and --group-cap after user approval)'}; "
          f"allocation {RUN['allocation']}")
    basis = "mean archived v2 pilot conversation of the same business" if RUN["proxy_estimate"] else \
        "archived v2 conversations"
    print(f"estimated cost from {basis}: ${total:.4f} for {n} conversations")


async def main_async(args):
    tag = run_tag(args.model)
    out_dir = ROOT / "experiments/runs" / f"m5_realtime_{tag}"
    rec_root = ROOT / "recordings/m5_realtime" / tag
    cases = load_scope(args.scope)
    if args.cases:
        wanted = set(args.cases)
        cases = [c for c in cases if f"{c[0]}_{c[1]['id']}" in wanted]
        missing = wanted - {f"{c[0]}_{c[1]['id']}" for c in cases}
        if missing:
            raise SystemExit(f"Unknown cases: {sorted(missing)}")
    if args.limit:
        cases = cases[:args.limit]
    parallel = RUN["parallel"]
    print(f"{len(cases)} conversations planned on {args.model}; parallel={parallel}"
          + (" (ledger admits that many in-flight requests; latency measured with overlapping calls)"
             if parallel > 1 else " (one at a time)"), flush=True)
    if args.dry_run:
        dry_run(args.model, cases, out_dir, rec_root)
        return
    import aiohttp
    load_env()
    key = os.environ["OPENAI_API_KEY"]
    # Process-wide and identical for every conversation, so set once before any of them start.
    os.environ.update({"SIMULATOR_PROVIDER": "openai", "SIMULATOR_MODEL": EVAL_MODEL,
                       "JUDGE_PROVIDER": "openai", "JUDGE_MODEL": EVAL_MODEL})
    gate = asyncio.Semaphore(parallel)
    stop = asyncio.Event()  # set when the budget guard refuses; conversations not yet started are skipped

    async def one(http, business, task, pack):
        name = f"{business}_{task['id']}"
        async with gate:
            if stop.is_set() or (out_dir / name).exists():
                return
            try:
                rec = rec_root / name
                rec.mkdir(parents=True, exist_ok=False)
                r = await conversation(http, key, args.model, business, task, pack, out_dir / name, rec)
            except BaseException:
                stop.set()  # start nothing new; conversations already running finish and settle the ledger
                raise
            print(f"{name}: status={r['status']} crm={r['db_pass']} reward={r['reward']}", flush=True)
            if r["status"].startswith("error") and ("Budget" in r["status"] or "Pending" in r["status"]):
                if not stop.is_set():
                    print("Stopping: budget guard refused further spend", flush=True)
                stop.set()

    async with aiohttp.ClientSession() as http:
        # The semaphore admits conversations in order, so parallel=1 is the old one-at-a-time loop.
        outcomes = await asyncio.gather(*(one(http, b, t, p) for b, t, p in cases), return_exceptions=True)
    failures = [o for o in outcomes if isinstance(o, BaseException)]
    if failures:
        raise failures[0]
    summarise(out_dir)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--model", required=True, choices=list(CATALOG))
    ap.add_argument("--scope", choices=["pilot", "writes", "identity_v3"], default="pilot",
                    help="identity_v3 = the nine M6 identity tasks; own folder/batches/approval group, never pre-approved")
    ap.add_argument("--limit", type=int, default=0, help="run only the first N conversations (smoke test)")
    ap.add_argument("--summary", action="store_true")
    ap.add_argument("--cases", nargs="*", help="only these conversations, e.g. solar_IN02 dental_IN03")
    ap.add_argument("--canonical-ids", action="store_true",
                    help="ablation: canonicalise spoken contact-ID formats (C003, CO3) before the provenance guard")
    ap.add_argument("--suffix", default="", help="new output folder, ledger batches and approval group, e.g. _canonid")
    ap.add_argument("--approval", help="approval record for a new paid group (required with --suffix)")
    ap.add_argument("--group-cap", help="dollar cap for the new approval group (required with --suffix)")
    ap.add_argument("--allocation", default="audio_experiments", help="ledger allocation for new batches")
    ap.add_argument("--dry-run", action="store_true", help="list the planned conversations; no calls, no ledger change")
    ap.add_argument("--prompt-version", choices=["v2", "v3", "v3_1", "v3_2", "v3_3"], default="v2",
                    help="v3/v3_1 = harness-managed identity (v3_1 = v3.1 prompt); own folder, batches and "
                         "unapproved approval group")
    ap.add_argument("--parallel", type=int, default=1, choices=[1, 2, 3],
                    help="conversations run at once (default 1); latency is then measured with overlapping calls")
    args = ap.parse_args()
    scope_tag = SCOPE_TAG.get(args.scope, "")
    if scope_tag:
        # New tasks: no archived approval covers them, in either prompt version.
        if not args.summary and not args.dry_run and not (args.approval and args.group_cap):
            raise SystemExit(f"--scope {args.scope} is not approved: pass the user's --approval and --group-cap")
        if args.group_cap is not None and not Decimal(args.group_cap) > 0:
            raise SystemExit("--group-cap must be a positive dollar amount")
        RUN.update(approval=args.approval, group_suffix=scope_tag + args.suffix,
                   approval_group="m5_realtime_{model}" + scope_tag + args.suffix,
                   group_caps={m: args.group_cap for m in GROUP_CAP}, proxy_estimate=True)
    if args.prompt_version in HARNESS_VERSIONS:
        v = args.prompt_version
        if not args.summary and not args.dry_run and not (args.approval and args.group_cap):
            raise SystemExit(f"--prompt-version {v} is not approved: pass the user's --approval and --group-cap")
        if args.group_cap is not None and not Decimal(args.group_cap) > 0:
            raise SystemExit("--group-cap must be a positive dollar amount")
        RUN.update(prompt_version=v, approval=args.approval, group_suffix=f"_{v}" + scope_tag + args.suffix,
                   approval_group=f"m5_realtime_{v}_{{model}}" + scope_tag + args.suffix,
                   group_caps={m: args.group_cap or (None if scope_tag else V3_GROUP_CAP[m]) for m in GROUP_CAP})
    elif args.suffix and not scope_tag:
        if not args.summary and not args.dry_run and not (args.approval and args.group_cap):
            raise SystemExit("--suffix needs --approval and --group-cap")
        RUN.update(approval=args.approval, group_suffix=args.suffix,
                   group_caps={m: args.group_cap or "0" for m in GROUP_CAP})
    RUN["canonical_ids"] = args.canonical_ids
    RUN["allocation"] = args.allocation
    RUN["parallel"] = args.parallel
    if args.summary:
        summarise(ROOT / "experiments/runs" / f"m5_realtime_{run_tag(args.model)}")
        return
    asyncio.run(main_async(args))


if __name__ == "__main__":
    main()
