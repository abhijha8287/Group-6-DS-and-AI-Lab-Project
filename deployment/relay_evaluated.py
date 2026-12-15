"""Relay mode ``evaluated_v3_3``: the evaluated single GPT Realtime agent, offline parts only.

This module holds no LiveKit or provider code, so it is unit-tested without network. It does not copy the
evaluated agent: the prompt, tool schemas, sandbox and its guards come from the evaluation harness itself,
``scripts/run_m5_realtime.py`` (``agent_setup`` with prompt version ``v3_3``), loaded from that file.

* Prompt: the frozen v3.3 prompt (``voice_agent.inference.prompt_v3_3``), rendered by ``agent_setup``.
* Identity: harness-managed, as in the evaluation. The dispatch metadata carries the simulated phone-system
  result (a seed contact ID or ``null``); it is validated here against the business's seed contacts and turned
  into the same trusted fixture shape the evaluation tasks use. A confirmed caller gets no verify_identity,
  find_lead or create_lead, and write tools carry no contact_id.
* Tools: the evaluation's v3 schemas, executed through ``run_tool`` (ProvenanceGuard, then the CRM sandbox's
  identity, confirmation, availability and atomicity checks) against a fresh in-memory copy of the seed.
* Confirmation gate: like the harness, ``sandbox.on_caller_turn(agent_text, caller_text)`` runs once the
  caller's speech has been transcribed, with the agent's last spoken text. The CRM is not kept after the call.
* Call flow: ``CallFlow`` records every step of the call in order (caller and agent speech, each tool call with
  its arguments, result and time, and the scored knowledge hits behind each search_docs). The worker streams
  each step to the page; with ``RELAY_SAVE_SESSIONS=true`` it also saves one JSON file per call
  (``RELAY_SESSIONS_DIR``, default ``recordings/relay-sessions/``, ignored by Git) from LiveKit's own
  ``on_session_end`` hook: the flow plus LiveKit's ``SessionReport`` (chat history, events, token usage).
  Recording never changes what the agent sees: tool results are the harness's own.
* Relay harness ``relay_h2`` (the worker's choice; ``EvaluatedCall``'s defaults stay the evaluation's own setup):
  ``now`` puts the live Asia/Kolkata time into the v3.3 prompt's {snapshot_at} and the sandbox clock instead of
  the frozen evaluation clock; ``crm`` (a ``relay_crm.CrmStore``) starts the call from the business's persistent
  demo CRM and merges each write back into it; ``calendar`` answers availability from the Relay demo calendar
  (``relay_crm.install_calendar``) instead of task fixtures. The prompt template, tools and guards are unchanged.
* Relay harness ``relay_h3`` = ``relay_h2`` plus ``memory``: for a recognised caller the harness appends one
  context block after the v3.3 prompt (their CRM profile and their last calls, ``CrmStore.caller_brief``), and
  when the call ends it keeps a short record of it for the next one (``relay_crm.call_record``).

Old Relay modes (``cascade``/``realtime``, metadata version 1) are parsed by ``relay_runtime.validate_metadata``
unchanged; this module only adds a version-2 shape next to them.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import re
import time
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

try:
    from . import relay_crm
    from .relay_runtime import MAX_METADATA_BYTES, _unique_object, validate_metadata
except ImportError:
    import relay_crm
    from relay_runtime import MAX_METADATA_BYTES, _unique_object, validate_metadata

ROOT = Path(__file__).resolve().parents[1]
HARNESS_SCRIPT = ROOT / "scripts/run_m5_realtime.py"
EVALUATED_MODE = "evaluated_v3_3"
PROMPT_VERSION = "v3_3"
BUSINESSES = ("solar", "dental", "furniture")
MODELS = ("gpt-realtime-2.1", "gpt-realtime-2.1-mini")
DEFAULT_MODEL = "gpt-realtime-2.1"
CONTACT_ID = re.compile(r"C[0-9]{2}")
# Seconds a tool call waits for the caller's pending transcript. The harness always finished transcription before
# it asked for a response; a live Realtime session can start a response first, so the tool waits (bounded) instead.
TRANSCRIPT_WAIT_S = 5.0
MAX_SAVED_RECORDS = 20
FLOW_VERSION = 1
DEFAULT_SESSIONS_DIR = ROOT / "recordings/relay-sessions"
# run_tool's code for a call the ProvenanceGuard refused (an argument the caller never said); CRM refusals differ.
GUARD_REFUSAL = "argument_not_from_conversation"
ROOM_NAME = re.compile(r"relay-room-[0-9a-f-]{36}")

_HARNESS = None
_PACKS: dict = {}


def harness():
    """The evaluation script's namespace (agent_setup, tool_name, MAX_TOOL_STEPS, ...), loaded once, no calls."""
    global _HARNESS
    if _HARNESS is None:
        spec = importlib.util.spec_from_file_location("relay_evaluation_harness", HARNESS_SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _HARNESS = module
    return _HARNESS


def business_pack(business: str):
    """The same business pack the evaluation runs use (Solar: frozen development ``short`` pack)."""
    if business not in BUSINESSES:
        raise ValueError("invalid business")
    if business not in _PACKS:
        harness()  # puts src/ on sys.path
        _PACKS[business] = relay_crm.pack(business)
    return _PACKS[business]


def seed_contacts(business: str) -> dict:
    return {c["id"]: c for c in business_pack(business).seed["contacts"]}


def harness_view(business: str, contact_id: str | None, contacts: dict | None = None) -> dict:
    """Trusted harness view for one Relay call, in the shape the evaluation tasks use for this business.

    ``contact_id`` is the simulated phone-system result: a contact the phone system confirmed, or None.
    ``contacts`` is the CRM the call starts from (default: the seed). No tool-result fixtures are set, so no
    forced backend failures and no fixture-listed free slots."""
    if contact_id is not None:
        contact = (contacts if contacts is not None else seed_contacts(business)).get(contact_id)
        if contact is None:
            raise ValueError("caller is not a contact of this business")
    if business == "furniture":
        verified = contact_id is not None
        environment = {"identity_verified": verified, "verified_contact_id": contact_id, "confirmed_action": "none"}
        tool_results = {"verify_identity": {"verified": verified, "contact_id": contact_id}}
    else:
        environment = ({"identity_fixture": {"contact_id": contact_id, "email": contact["email"],
                                             "verification_succeeds": True}} if contact_id is not None else {})
        tool_results = {}
    return {"id": f"relay-{business}", "environment": environment, "tool_results": tool_results}


def evaluated_model(env=os.environ) -> str:
    model = env.get("RELAY_EVALUATED_MODEL", "").strip() or DEFAULT_MODEL
    if model not in MODELS:
        raise ValueError("RELAY_EVALUATED_MODEL must be gpt-realtime-2.1 or gpt-realtime-2.1-mini")
    return model


def evaluated_enabled(env=os.environ) -> bool:
    return env.get("RELAY_EVALUATED_ENABLED", "").lower() == "true"


# ---- dispatch metadata -----------------------------------------------------------------------------------------

def validate_evaluated_metadata(data: dict) -> dict:
    if set(data) != {"version", "mode", "business", "callerContactId", "maxDurationSeconds"}:
        raise ValueError("invalid metadata fields")
    if type(data["version"]) is not int or data["version"] != 2 or data["mode"] != EVALUATED_MODE:
        raise ValueError("unsupported metadata version")
    if data["business"] not in BUSINESSES:
        raise ValueError("invalid business")
    duration = data["maxDurationSeconds"]
    if type(duration) is not int or not 30 <= duration <= 180:
        raise ValueError("duration must be an integer from 30 to 180 seconds")
    caller = data["callerContactId"]
    if caller is not None:
        if not isinstance(caller, str) or not CONTACT_ID.fullmatch(caller):
            raise ValueError("invalid callerContactId")
        # Server-side: only a contact in the business's demo CRM (seed, or a profile created on the demo page or
        # by an earlier call) can be confirmed by the simulated phone system.
        if caller not in relay_crm.CrmStore(data["business"]).contacts():
            raise ValueError("callerContactId is not a contact of this business")
    return data


def parse_dispatch(raw):
    """Version-2 ``evaluated_v3_3`` metadata, or the unchanged version-1 Relay metadata."""
    if not isinstance(raw, str) or len(raw.encode("utf-8")) > MAX_METADATA_BYTES:
        raise ValueError("metadata must be a UTF-8 JSON string of at most 32 KiB")
    try:
        data = json.loads(raw, object_pairs_hook=_unique_object)
    except (ValueError, RecursionError) as exc:
        raise ValueError("invalid metadata JSON") from exc
    if isinstance(data, dict) and data.get("mode") == EVALUATED_MODE:
        return validate_evaluated_metadata(data)
    return validate_metadata(raw)


# ---- call flow ---------------------------------------------------------------------------------------------

def save_sessions_enabled(env=os.environ) -> bool:
    return env.get("RELAY_SAVE_SESSIONS", "").lower() == "true"


def sessions_dir(env=os.environ) -> Path:
    value = env.get("RELAY_SESSIONS_DIR", "").strip()
    return Path(value).expanduser() if value else DEFAULT_SESSIONS_DIR


def _iso(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class CallFlow:
    """Every step of one call, in order: what the page's Call flow view and the saved session file show.

    Each event is ``{"seq", "t" (ms since the call started), "kind", ...}`` with kind ``caller``, ``agent``,
    ``tool`` or ``end``. ``listener`` (if set) is called with each new event."""

    def __init__(self, info: dict, clock=time.time):
        self.clock = clock
        self.started = clock()
        self.info = dict(info)
        self.events: list[dict] = []
        self.ended_at: float | None = None
        self.listener = None

    def ms(self, at: float | None = None) -> int:
        return max(0, round(((self.clock() if at is None else at) - self.started) * 1000))

    def add(self, kind: str, at: float | None = None, **data) -> dict:
        event = {"seq": len(self.events) + 1, "t": self.ms(at), "kind": kind, **data}
        self.events.append(event)
        if kind == "end":
            self.ended_at = self.clock()
        if self.listener is not None:
            self.listener(event)
        return event

    def document(self) -> dict:
        ended = self.ended_at
        return {"version": FLOW_VERSION, **self.info, "startedAt": _iso(self.started),
                "endedAt": _iso(ended) if ended is not None else None,
                "durationMs": self.ms(ended) if ended is not None else self.ms(), "events": self.events}


def write_session(flow: CallFlow, directory: Path, livekit_report: dict | None = None) -> Path | None:
    """Save the flow (and LiveKit's session report, if given) as ``<room>.json``, replacing it atomically.
    Only a room name of the shape the web app issues is used as a file name."""
    room = flow.info.get("id")
    if not isinstance(room, str) or not ROOM_NAME.fullmatch(room):
        return None
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{room}.json"
    tmp = path.with_suffix(".json.tmp")
    document = flow.document()
    if livekit_report is not None:
        document["livekit"] = livekit_report
    tmp.write_text(json.dumps(document, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    os.replace(tmp, path)
    return path


# ---- one call --------------------------------------------------------------------------------------------------

class EvaluatedCall:
    """The evaluated agent's per-call state: prompt, tool schemas, sandbox, guard and the confirmation feed."""

    def __init__(self, business: str, caller_contact_id: str | None, flow_info: dict | None = None, *,
                 now: datetime | None = None, crm=None, calendar: bool = False, memory: bool = False):
        h = harness()
        from voice_agent.businesses import profile
        from voice_agent.data.preprocess import chunk_knowledge
        from voice_agent.inference.agent import WRITE_TOOLS, ProvenanceGuard
        from voice_agent.inference.retrieval import BM25Index
        from voice_agent.utils.common import deep_copy

        from voice_agent.utils.common import iso

        pack = business_pack(business)
        seed = crm.load() if crm is not None else pack.seed
        if now is not None:
            seed = dict(seed, snapshot_at=iso(now))
        if seed is not pack.seed:
            pack = replace(pack, seed=seed)  # same knowledge; only the CRM records and/or the clock differ
        self.business = business
        self.caller_contact_id = caller_contact_id
        self.crm = crm
        views = {"harness": harness_view(business, caller_contact_id, {c["id"]: c for c in seed["contacts"]})}
        chunks = chunk_knowledge(pack)
        index = BM25Index([c for c in chunks if c["kind"] == "sourced_fact"])
        # Exactly the evaluation's construction (run_m5_realtime.conversation): agent_setup, then the guard.
        self.sandbox, self.tools, self.prompt, self.greeting = h.agent_setup(pack, views, index, chunks, PROMPT_VERSION)
        if (self.sandbox.session_contact_id is not None) != (caller_contact_id is not None):
            raise RuntimeError("phone-system result did not bind the session as expected")
        if calendar:
            relay_crm.install_calendar(self.sandbox)
        self.memory = bool(memory and crm is not None)
        self.brief = crm.caller_brief(caller_contact_id) if self.memory and caller_contact_id else None
        if self.brief:
            self.prompt = self.prompt + "\n\n" + self.brief
        self.guard = ProvenanceGuard(canonical_ids=False, spelled_emails=False)  # v3_3 runs: both off
        biz = profile(pack.key)
        self.write_tools = biz["write_tools"] if biz else WRITE_TOOLS
        self.seed = deep_copy(pack.seed)
        self.trace: list = []
        self.agent_text = self.greeting  # the harness starts with the greeting as the agent's last message
        self._caller_parts: list[str] = []
        self._transcribed = asyncio.Event()
        self._transcribed.set()
        self.index = index
        harness_info = ({"harness": relay_crm.RELAY_HARNESS_MEMORY if self.memory else relay_crm.RELAY_HARNESS,
                         "memory": "previous_calls" if self.memory else "none", "clock": "live" if now is not None else "evaluation",
                         "crm": "persistent" if crm is not None else "fresh_seed",
                         "calendar": "relay_demo" if calendar else "fixtures"}
                        if (now is not None or crm is not None or calendar) else {})
        self.flow = CallFlow({"mode": EVALUATED_MODE, "business": business, "caller": caller_contact_id,
                              "promptVersion": PROMPT_VERSION, "currentTime": seed["snapshot_at"], **harness_info,
                              **(flow_info or {})})

    @property
    def tool_names(self) -> list[str]:
        return [harness().tool_name(t) for t in self.tools]

    # -- conversation feed (the harness's on_caller_turn / observe_caller) ------------------------------------

    def on_agent_message(self, text: str, interrupted: bool = False, at: float | None = None) -> None:
        """The agent finished saying something: it becomes the text the next caller reply answers."""
        if text and text.strip():
            self.agent_text = text.strip()
            self._caller_parts = []
            self.flow.add("agent", at=at, text=self.agent_text, interrupted=bool(interrupted))

    def on_caller_speaking(self) -> None:
        self._transcribed.clear()

    def on_caller_transcript(self, text: str) -> None:
        """A final transcript of caller speech. All speech since the agent last spoke is one caller turn."""
        text = (text or "").strip()
        if text:
            self._caller_parts.append(text)
            caller_text = " ".join(self._caller_parts)
            self.sandbox.on_caller_turn(self.agent_text, caller_text)
            self.guard.observe_caller(caller_text)
            # confirmed: the confirmation gate counted this turn as a yes to the agent's last question.
            self.flow.add("caller", text=text, confirmed=bool(getattr(self.sandbox, "confirmed", False)))
        self._transcribed.set()

    async def wait_for_transcript(self, timeout: float = TRANSCRIPT_WAIT_S) -> bool:
        try:
            await asyncio.wait_for(self._transcribed.wait(), timeout)
            return True
        except TimeoutError:
            return False

    # -- tools -------------------------------------------------------------------------------------------------

    def execute(self, name: str, args) -> dict:
        """One tool call, as the harness runs it (run_tool: ProvenanceGuard, then the CRM sandbox)."""
        from voice_agent.inference.agent import run_tool
        started = time.perf_counter()
        at = self.flow.clock()
        if not isinstance(args, dict):
            result = {"success": False, "error": "invalid_request"}
        else:
            result = run_tool(self.sandbox, self.guard, name, args, self.trace)
        event = {"name": name, "arguments": args if isinstance(args, dict) else None, "result": result,
                 "ms": round((time.perf_counter() - started) * 1000), "write": name in self.write_tools}
        if result.get("error") == GUARD_REFUSAL:
            event["blocked"] = GUARD_REFUSAL  # refused by the provenance guard before reaching the CRM
        if self.crm is not None and event["write"] and result.get("success") is not False:
            try:  # keep what this call wrote in the business's demo CRM (the next call starts from it)
                # Merge only what changed since this call's last save, so a record someone else changed in the
                # meantime (a staff decision, another call) is not overwritten by this call's older copy.
                from voice_agent.utils.common import deep_copy
                self.crm.save_changes(getattr(self, "_crm_base", self.seed), self.sandbox.state)
                self._crm_base = deep_copy(self.sandbox.state)
            except Exception as exc:  # never change the agent's tool result because the demo store failed
                event["crmSaveError"] = type(exc).__name__
        if name == "search_docs" and isinstance(args, dict) and isinstance(args.get("query"), str) and result.get("success"):
            # The same BM25 search the sandbox ran, with its scores (the agent only receives ids and texts).
            hits = self.index.search(args["query"], k=getattr(self.sandbox, "top_k", 3))
            event["retrieval"] = {"query": args["query"], "method": "BM25",
                                  "hits": [{"id": h["id"], "score": h.get("score"), "text": h["text"]} for h in hits]}
        self.flow.add("tool", at=at, **event)
        return result

    def end(self, reason: str) -> None:
        if not any(e["kind"] == "end" for e in self.flow.events):
            saved = self.saved_records()
            self.flow.add("end", reason=reason, saved=saved)
            if getattr(self, "memory", False) and self.caller_contact_id:
                try:  # call memory (relay_h3): what the next call from this caller is told about this one
                    self.crm.record_call(relay_crm.call_record(self.flow.document(), saved))
                except Exception:
                    pass  # the demo store failing must not break ending the call

    def raw_schemas(self) -> list[dict]:
        """LiveKit raw function schemas: the same name/description/parameters the harness sends to Realtime."""
        return [{"name": t["name"], "description": t["description"], "parameters": t["parameters"]}
                for t in harness().realtime_tools(self.tools)]

    def saved_records(self) -> list[dict]:
        return saved_records(self.seed, self.sandbox.state)[:MAX_SAVED_RECORDS]


def _text(value) -> str:
    return "" if value is None else str(value)[:160]


def saved_records(seed: dict, state: dict) -> list[dict]:
    """What the agent actually wrote in this call: the CRM state against the seed it started from."""
    records = []
    before = {c["id"]: c for c in seed["contacts"]}
    skip = {"status", "history", "opted_out", "attempts", "last_attempt_at"}
    for contact in state["contacts"]:
        old = before.get(contact["id"])
        if old is None:
            records.append({"kind": "lead", "id": contact["id"], "contactId": contact["id"],
                            "detail": _text(" · ".join(str(contact[k]) for k in ("name", "email") if contact.get(k)))})
            continue
        changed = [k for k in contact if k not in skip and contact.get(k) != old.get(k)]
        if changed:
            records.append({"kind": "update", "id": contact["id"], "contactId": contact["id"],
                            "detail": _text(", ".join(f"{k}: {old.get(k)} → {contact[k]}" for k in changed))})
        if contact.get("opted_out") and not old.get("opted_out"):
            records.append({"kind": "opt_out", "id": contact["id"], "contactId": contact["id"],
                            "detail": "Voice follow-up stopped"})
    for collection, kind, fields in (("callbacks", "callback", ("at",)),
                                     ("appointments", "appointment", ("at", "visit_mode")),
                                     ("handoffs", "handoff", ("reason_code",))):
        known = {r["id"] for r in seed.get(collection, [])}
        for record in state.get(collection, []):
            if record["id"] not in known:
                records.append({"kind": kind, "id": record["id"], "contactId": _text(record.get("contact_id")),
                                "detail": _text(" · ".join(str(record[k]) for k in fields if record.get(k)))})
    return records
