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
  caller's speech has been transcribed, with the agent's last spoken text. Nothing is stored after the call.

Old Relay modes (``cascade``/``realtime``, metadata version 1) are parsed by ``relay_runtime.validate_metadata``
unchanged; this module only adds a version-2 shape next to them.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import re
from pathlib import Path

try:
    from .relay_runtime import MAX_METADATA_BYTES, _unique_object, validate_metadata
except ImportError:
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
        if business == "solar":
            from voice_agent.data.development import load_development
            _PACKS[business] = load_development()[2]["short"]
        else:
            from voice_agent.businesses import dental, furniture
            _PACKS[business] = (dental if business == "dental" else furniture).load_cases()[1]
    return _PACKS[business]


def seed_contacts(business: str) -> dict:
    return {c["id"]: c for c in business_pack(business).seed["contacts"]}


def harness_view(business: str, contact_id: str | None) -> dict:
    """Trusted harness view for one Relay call, in the shape the evaluation tasks use for this business.

    ``contact_id`` is the simulated phone-system result: a seed contact the phone system confirmed, or None.
    No tool-result fixtures are set, so no forced backend failures and no fixture-listed free slots."""
    if contact_id is not None:
        contact = seed_contacts(business).get(contact_id)
        if contact is None:
            raise ValueError("caller is not a seed contact of this business")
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
        if caller not in seed_contacts(data["business"]):  # server-side: only a seed contact can be confirmed
            raise ValueError("callerContactId is not a seed contact of this business")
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


# ---- one call --------------------------------------------------------------------------------------------------

class EvaluatedCall:
    """The evaluated agent's per-call state: prompt, tool schemas, sandbox, guard and the confirmation feed."""

    def __init__(self, business: str, caller_contact_id: str | None):
        h = harness()
        from voice_agent.businesses import profile
        from voice_agent.data.preprocess import chunk_knowledge
        from voice_agent.inference.agent import WRITE_TOOLS, ProvenanceGuard
        from voice_agent.inference.retrieval import BM25Index
        from voice_agent.utils.common import deep_copy

        pack = business_pack(business)
        self.business = business
        self.caller_contact_id = caller_contact_id
        views = {"harness": harness_view(business, caller_contact_id)}
        chunks = chunk_knowledge(pack)
        index = BM25Index([c for c in chunks if c["kind"] == "sourced_fact"])
        # Exactly the evaluation's construction (run_m5_realtime.conversation): agent_setup, then the guard.
        self.sandbox, self.tools, self.prompt, self.greeting = h.agent_setup(pack, views, index, chunks, PROMPT_VERSION)
        if (self.sandbox.session_contact_id is not None) != (caller_contact_id is not None):
            raise RuntimeError("phone-system result did not bind the session as expected")
        self.guard = ProvenanceGuard(canonical_ids=False, spelled_emails=False)  # v3_3 runs: both off
        biz = profile(pack.key)
        self.write_tools = biz["write_tools"] if biz else WRITE_TOOLS
        self.seed = deep_copy(pack.seed)
        self.trace: list = []
        self.agent_text = self.greeting  # the harness starts with the greeting as the agent's last message
        self._caller_parts: list[str] = []
        self._transcribed = asyncio.Event()
        self._transcribed.set()

    @property
    def tool_names(self) -> list[str]:
        return [harness().tool_name(t) for t in self.tools]

    # -- conversation feed (the harness's on_caller_turn / observe_caller) ------------------------------------

    def on_agent_message(self, text: str) -> None:
        """The agent finished saying something: it becomes the text the next caller reply answers."""
        if text and text.strip():
            self.agent_text = text.strip()
            self._caller_parts = []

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
        if not isinstance(args, dict):
            return {"success": False, "error": "invalid_request"}
        return run_tool(self.sandbox, self.guard, name, args, self.trace)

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
