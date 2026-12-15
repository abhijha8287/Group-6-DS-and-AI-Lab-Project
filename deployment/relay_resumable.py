"""Relay mode ``resumable_v3``: the resumable-enquiry agent (M6 novelty feature) on a live Realtime call, offline parts only.

No LiveKit or provider code here, so it is unit-tested without network. Nothing of the novelty feature is
copied: the prompt, tools, sandbox and store are the ones the offline scenarios R01-R12 check.

* Business: SunGrid Rooftop Solar with the resumable CRM seed (``pipelines.resumable.load_pack``: C01-C14,
  including C13 Meera Demo, whose electricity bill is in her spouse's name).
* Prompt: version ``v3_resumable`` (``cases.prompt.system_prompt_v3_resumable``), unchanged. Like the
  scenario runner, the harness appends the case brief (``case_brief``) for a verified caller with an open case,
  and the call opens with the step greeting (``cases.prompt.greeting``).
* Identity: harness-managed, as in v3. The dispatch metadata carries the simulated phone-system result (a seed
  contact ID or ``null``), validated here against the seed contacts.
* Tools: ``RESUMABLE_TOOL_SCHEMAS`` run through ``run_tool`` (ProvenanceGuard, then ``ResumableSandbox``: identity,
  time-bound readback confirmation, availability, one active callback per case, shared callback calendar).
* Store: one SQLite file shared by every call and by staff (``relay_cases.cases_db``). Unlike the evaluated v3.3
  mode, what the agent saves is KEPT after the call, so the next call (and the staff page) sees it.

Two differences from the offline scenarios, both demo-only harness choices:

* The session clock is the real current time in Asia/Kolkata (scenarios use a fixed November 2026 clock).
* The harness appends one more context line naming today's weekday and date, because a live caller says
  "Friday" about the real calendar. The scenario runner did not need it (its oracle wrote exact times).
"""

from __future__ import annotations

import asyncio
import json
import uuid

try:
    from . import relay_cases
    from .relay_evaluated import CONTACT_ID, MAX_SAVED_RECORDS, CallFlow, EvaluatedCall, harness, parse_dispatch
    from .relay_runtime import MAX_METADATA_BYTES, _unique_object
except ImportError:
    import relay_cases
    from relay_evaluated import CONTACT_ID, MAX_SAVED_RECORDS, CallFlow, EvaluatedCall, harness, parse_dispatch
    from relay_runtime import MAX_METADATA_BYTES, _unique_object

RESUMABLE_MODE = "resumable_v3"
PROMPT_VERSION = "v3_resumable"
BUSINESS = "solar"
ABNORMAL_ENDS = {"time limit reached", "session failed"}

_PACK = None


def resumable_pack():
    """Solar knowledge with the resumable CRM seed (the pack the offline scenarios use)."""
    global _PACK
    if _PACK is None:
        harness()  # puts src/ on sys.path
        from voice_agent.pipelines.resumable import load_pack
        _PACK = load_pack()[0]
    return _PACK


# ---- dispatch metadata -----------------------------------------------------------------------------------------

def validate_resumable_metadata(data: dict) -> dict:
    if set(data) != {"version", "mode", "callerContactId", "maxDurationSeconds"}:
        raise ValueError("invalid metadata fields")
    if type(data["version"]) is not int or data["version"] != 3 or data["mode"] != RESUMABLE_MODE:
        raise ValueError("unsupported metadata version")
    duration = data["maxDurationSeconds"]
    if type(duration) is not int or not 30 <= duration <= 180:
        raise ValueError("duration must be an integer from 30 to 180 seconds")
    caller = data["callerContactId"]
    if caller is not None:
        if not isinstance(caller, str) or not CONTACT_ID.fullmatch(caller):
            raise ValueError("invalid callerContactId")
        if caller not in relay_cases.seed_contacts():
            raise ValueError("callerContactId is not a seed contact of the resumable demo")
    return data


def parse_relay_dispatch(raw):
    """Version-3 ``resumable_v3`` metadata, else whatever ``relay_evaluated.parse_dispatch`` accepts."""
    if isinstance(raw, str) and len(raw.encode("utf-8")) <= MAX_METADATA_BYTES:
        try:
            data = json.loads(raw, object_pairs_hook=_unique_object)
        except (ValueError, RecursionError):
            data = None
        if isinstance(data, dict) and data.get("mode") == RESUMABLE_MODE:
            return validate_resumable_metadata(data)
    return parse_dispatch(raw)


# ---- one call --------------------------------------------------------------------------------------------------

def today_line(now) -> str:
    return (f"Harness context, not caller speech: today is {now:%A} {now.day} {now:%B %Y}, "
            f"{now:%H:%M} Asia/Kolkata. Work out weekdays and dates from this.")


class ResumableCall(EvaluatedCall):
    """Per-call state of the resumable agent. Same interface as ``EvaluatedCall`` (the worker drives both)."""

    def __init__(self, caller_contact_id: str | None, flow_info: dict | None = None, *, store_path=None, now=None):
        harness()  # puts src/ on sys.path
        from voice_agent.cases import prompt as case_prompt
        from voice_agent.cases.sandbox import ResumableSandbox
        from voice_agent.cases.tools import RESUMABLE_TOOL_SCHEMAS, RESUMABLE_WRITE_TOOLS
        from voice_agent.data.preprocess import chunk_knowledge
        from voice_agent.inference.agent import ProvenanceGuard
        from voice_agent.inference.retrieval import BM25Index
        from voice_agent.utils.common import iso

        pack = resumable_pack()
        info = dict(flow_info or {})
        self.business = BUSINESS
        self.caller_contact_id = caller_contact_id
        self.session_id = info.get("id") or f"relay-{uuid.uuid4()}"
        self.now = now or relay_cases.now()
        stamp = iso(self.now)
        harness_view = {"id": self.session_id, "tool_results": {}, "now": stamp, "environment": {}}
        if caller_contact_id is not None:
            contact = relay_cases.seed_contacts().get(caller_contact_id)
            if contact is None:
                raise ValueError("caller is not a seed contact of the resumable demo")
            harness_view["environment"] = {"identity_fixture": {"contact_id": caller_contact_id,
                                                                "email": contact["email"],
                                                                "verification_succeeds": True}}
        chunks = chunk_knowledge(pack)
        self.index = BM25Index([c for c in chunks if c["kind"] == "sourced_fact"])
        rules = [c for c in chunks if c["kind"] == "sandbox_rule"]
        self.store = relay_cases.open_store(store_path)
        self.crm = None  # the case store above is this mode's persistence, not relay_crm
        self.sandbox = ResumableSandbox(dict(pack.seed, snapshot_at=stamp), harness_view, self.index,
                                        store=self.store, session_id=self.session_id)
        self.sandbox.top_k = 3
        verified = self.sandbox.session_contact_id
        if verified != caller_contact_id:
            self.store.close()
            raise RuntimeError("phone-system result did not bind the session as expected")
        case = self.store.open_case_for(verified) if verified else None
        self.case_at_start = self.store.case_view(case.id) if case else None
        brief = case_prompt.case_brief(self.case_at_start) if self.case_at_start else None
        self.brief = brief
        self.prompt = "\n\n".join(part for part in (
            case_prompt.system_prompt_v3_resumable(pack.name, rules, stamp, session_verified=verified is not None),
            today_line(self.now), brief) if part)
        self.greeting = case_prompt.greeting(self.case_at_start)
        self.tools = RESUMABLE_TOOL_SCHEMAS
        self.write_tools = RESUMABLE_WRITE_TOOLS
        self.guard = ProvenanceGuard()  # v3 default, as SingleAgent runs v3_resumable
        self.trace: list = []
        self.agent_text = self.greeting
        self._caller_parts: list[str] = []
        self._transcribed = asyncio.Event()
        self._transcribed.set()
        self._closed = False
        self.flow = CallFlow({"mode": RESUMABLE_MODE, "business": BUSINESS, "caller": caller_contact_id,
                              "promptVersion": PROMPT_VERSION,
                              "stepAtStart": self.case_at_start["step"] if self.case_at_start else None, **info})

    # -- what the page shows ---------------------------------------------------------------------------------

    def saved_records(self) -> list[dict]:
        """What this call wrote to the shared store, from the store's own event log (agent events of this session)."""
        if self._closed:
            return self._final_records
        rows = self.store._all("SELECT kind, case_id, payload_json FROM events WHERE session_id = ? AND actor = 'agent' "
                               "ORDER BY id", self.session_id)
        records = []
        for row in rows:
            payload = json.loads(row["payload_json"] or "{}")
            kind, case_id = row["kind"], row["case_id"] or ""
            contact = self.caller_contact_id or ""
            if kind == "case_created":
                reason = self.store.get_case(case_id).reason_code if self.store.get_case(case_id) else ""
                records.append({"kind": "case", "id": case_id, "contactId": contact, "detail": reason})
            elif kind in ("fact_confirmed", "fact_corrected"):
                records.append({"kind": "case_detail", "id": f"{case_id}-{payload.get('key')}", "contactId": contact,
                                "detail": f"{payload.get('key')}: {payload.get('value', payload.get('new'))}"})
            elif kind == "handoff_created":
                h = self.store.get_handoff(payload.get("handoff_id", "")) or {}
                records.append({"kind": "handoff", "id": payload.get("handoff_id", ""), "contactId": contact,
                                "detail": h.get("reason_code", "")})
            elif kind == "callback_scheduled":
                records.append({"kind": "callback", "id": payload.get("callback_id", ""), "contactId": contact,
                                "detail": payload.get("at", "")})
            elif kind == "callback_rescheduled":
                records.append({"kind": "callback_moved", "id": payload.get("to", ""), "contactId": contact,
                                "detail": f"{payload.get('old_at', '')} · {payload.get('at', '')}"})
            elif kind == "callback_cancelled":
                cb = self.store.get_callback(payload.get("callback_id", "")) or {}
                records.append({"kind": "callback_cancelled", "id": payload.get("callback_id", ""),
                                "contactId": contact, "detail": cb.get("at", "")})
            elif kind == "contact_patched":
                values = payload.get("set") or {}
                if values.get("opted_out") is True and len(values) == 1:
                    records.append({"kind": "opt_out", "id": contact, "contactId": contact,
                                    "detail": "Voice follow-up stopped"})
                else:
                    records.append({"kind": "update", "id": contact, "contactId": contact,
                                    "detail": ", ".join(f"{k}: {v}" for k, v in values.items())[:160]})
        for record in records:
            record["detail"] = str(record["detail"])[:160]
        return records[-MAX_SAVED_RECORDS:]

    def case_snapshot(self) -> dict:
        """The caller's open case as it stands now (published to the page as ``relay.case``)."""
        if self._closed:
            return self._final_case
        cid = self.sandbox.session_contact_id
        case = self.store.open_case_for(cid) if cid else None
        view = relay_cases.case_summary(self.store, case.id) if case else None
        if view is not None:
            view = {k: view[k] for k in ("case_id", "title", "reason_code", "step", "facts", "missing_keys",
                                         "staff_question", "handoff", "decision", "active_callback")}
        return {"version": 1, "verified": cid is not None,
                "stepAtStart": self.case_at_start["step"] if self.case_at_start else None, "case": view}

    def end(self, reason: str) -> None:
        """Log the end in the flow and the store (once), then close the store connection."""
        if self._closed:
            return
        super().end(reason)
        self._final_records = self.saved_records()
        self._final_case = self.case_snapshot()
        end_reason = ("unverified" if self.sandbox.session_contact_id is None
                      else "dropped" if reason in ABNORMAL_ENDS else "completed")
        try:
            self.store.end_session(self.session_id, end_reason, relay_cases.now())
        finally:
            self._closed = True
            self.store.close()
