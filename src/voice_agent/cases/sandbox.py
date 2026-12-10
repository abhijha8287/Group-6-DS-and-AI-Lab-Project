"""Per-session validation layer for resumable enquiries, over the shared case store.

``ResumableSandbox`` is the Solar ``CRMSandbox`` in harness identity mode (v3): the bound contact is
``session_contact_id``, set by the harness from the trusted identity fixture before turn 1, and no tool
takes a contact ID. One sandbox per session (call); what outlives the call lives in the store:

* contact state = seed copy + the store's ``contact_patches`` (confirmed update_lead / opt-out persist);
* case, handoff and callback reads and writes go only through the store, each write in one
  ``BEGIN IMMEDIATE`` transaction, so a refused or failed tool changes nothing;
* callback writes need a time-bound confirmation: the agent text the caller said a plain "yes" to must
  read back the exact weekday/date and time being written (``readback``).

Harness-only fixtures (``tool_results``): ``schedule_callback: {"commit_then_timeout": true}`` commits the
row but answers ``timeout``/``outcome_unknown``; ``reschedule_callback: {"conflict_at_write": "<iso>"}``
books that slot for another contact (default C14) between the availability check and the write.
"""

from __future__ import annotations

import hashlib

from voice_agent.cases import readback as rb
from voice_agent.cases.registry import CALLBACK_ONLY_REASON, CASE_REASONS, check_case_value
from voice_agent.cases.store import CaseStore, CaseStoreError
from voice_agent.cases.tools import RESUMABLE_TOOL_SCHEMAS, RESUMABLE_WRITE_TOOLS
from voice_agent.inference.crm import CRMSandbox, ToolError
from voice_agent.utils.common import deep_copy, iso, parse_time


def idempotency_key(*parts) -> str:
    return hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()


class ResumableSandbox(CRMSandbox):
    TOOL_SCHEMAS = RESUMABLE_TOOL_SCHEMAS

    def __init__(self, seed: dict, harness: dict, index=None, *, store: CaseStore, session_id: str):
        super().__init__(seed, harness, index, identity_mode="harness")
        self.store = store
        self.session_id = session_id
        if harness.get("now"):
            self.now = parse_time(harness["now"])  # the session clock, not the seed snapshot
        for contact in self.state["contacts"]:
            contact.update(store.contact_patches().get(contact["id"], {}))
        # Legacy writes that act on a contact record bind to the session contact (no contact_id in schema).
        self.bound_tools = {"update_lead", "record_opt_out"}
        self.confirmed_text = None
        store.begin_session(session_id, self.session_contact_id, self.now)

    def end(self, end_reason: str) -> None:
        self.store.end_session(self.session_id, end_reason, self.now)

    # -- confirmation ------------------------------------------------------------

    def on_caller_turn(self, agent_text: str, caller_text: str) -> None:
        self.confirmed = rb.is_plain_confirmation(agent_text, caller_text)
        self.confirmed_text = agent_text if rb.is_slot_confirmation(agent_text, caller_text) else None

    def _consume_confirmation(self):
        super()._consume_confirmation()
        self.confirmed_text = None

    def _check_readback(self, check, *slots):
        if self.confirmed_text is None:
            raise ToolError("caller_confirmation_missing")
        error = check(self.confirmed_text, *slots, self.now)
        if error:
            raise ToolError(error)

    # -- dispatch ------------------------------------------------------------------

    def execute(self, name: str, args: dict) -> dict:
        entry = {"tool": name, "args": args}
        try:
            if name not in self.tool_names:
                raise ToolError("unknown_tool")
            if not isinstance(args, dict):
                raise ToolError("invalid_arguments")
            result = getattr(self, "_" + name)(**self._call_args(name, args))
        except (ToolError, CaseStoreError) as err:
            code = err.code if isinstance(err, CaseStoreError) else str(err)
            result = {"success": False, "error": code, **getattr(err, "detail", {})}
            if name in RESUMABLE_WRITE_TOOLS:
                result["atomic"] = True
            entry["blocked"] = code
        except TypeError:
            result = {"success": False, "error": "invalid_arguments"}
            entry["blocked"] = "invalid_arguments"
        entry["result"] = result
        self.log.append(entry)
        self._snapshot()
        return result

    def record_rejection(self, name: str, args, code: str, detail: dict | None = None) -> dict:
        result = {"success": False, "error": code, **(detail or {})}
        if name in RESUMABLE_WRITE_TOOLS:
            result["atomic"] = True
        self.log.append({"tool": name, "args": args, "blocked": code, "result": result})
        self._snapshot()
        return result

    def _snapshot(self):
        if self.checkpoint is not None:
            self.checkpoint({"state": deep_copy(self.state), "tool_log": deep_copy(self.log),
                             "store": self.store.export()})

    # -- helpers -------------------------------------------------------------------

    def _bound(self) -> str:
        if self.session_contact_id is None:
            raise ToolError("identity_not_verified")
        return self.session_contact_id

    def _own_callback(self, callback_id) -> dict:
        cb = self.store.get_callback(str(callback_id))
        if cb is None or cb["contact_id"] != self._bound():
            raise ToolError("unknown_callback")  # another contact's callback is indistinguishable from none
        return cb

    def _slot(self, at) -> str:
        try:
            return iso(parse_time(str(at)))
        except ValueError:
            raise ToolError("invalid_time") from None

    def _slot_ok(self, at):
        return super()._slot_ok(at) and not self.store.slot_taken(at)  # S4 hours AND the shared calendar

    # -- persisted legacy writes -------------------------------------------------------

    def _update_lead(self, contact_id: str, set: dict):  # noqa: A002 - contract name
        result = super()._update_lead(contact_id, set)
        self.store.patch_contact(contact_id, set, self.now, session_id=self.session_id)
        return result

    def _record_opt_out(self, contact_id: str):
        result = super()._record_opt_out(contact_id)
        self.store.patch_contact(contact_id, {"opted_out": True}, self.now, session_id=self.session_id)
        return result

    # -- case tools ------------------------------------------------------------------------

    def _get_case(self):
        case = self.store.open_case_for(self._bound())
        return {"success": True, "case": self.store.case_view(case.id) if case else None}

    def _record_case_details(self, reason_code: str, details: dict):
        cid = self._bound()
        if reason_code not in CASE_REASONS:
            raise ToolError("unsupported_reason_code")
        if not isinstance(details, dict) or not details:
            raise ToolError("invalid_details")
        for key, value in details.items():
            error = check_case_value(reason_code, key, value)
            if error:
                raise ToolError(error)
        case = self.store.open_case_for(cid)
        if case is not None and case.reason_code != reason_code:
            raise CaseStoreError("other_case_open", case_id=case.id, reason_code=case.reason_code)
        self._consume_confirmation()
        self._fixture_failure("record_case_details")
        with self.store.transaction():
            case_id = case.id if case else self.store.create_case(cid, reason_code, self.now, session_id=self.session_id)
            corrected = self.store.confirm_facts(case_id, details, self.session_id, self.now)
        view = self.store.case_view(case_id)
        return {"success": True, "case_id": case_id, "step": view["step"], "missing_keys": view["missing_keys"],
                "corrected": corrected}

    def _create_handoff(self, reason_code: str):
        cid = self._bound()
        spec = CASE_REASONS.get(reason_code)
        if spec is None:
            raise ToolError("unsupported_reason_code")
        case = self.store.open_case_for(cid)
        if case is None or case.reason_code != reason_code:
            raise ToolError("case_details_missing")
        view = self.store.case_view(case.id)
        if view["handoff"] is None:  # a repeat needs no confirmation: it writes nothing
            if view["missing_keys"]:
                raise CaseStoreError("case_details_incomplete", missing_keys=view["missing_keys"])
            self._consume_confirmation()
            self._fixture_failure("create_handoff")
        contact = self._contact(cid)
        hid, duplicate = self.store.create_handoff(case.id, reason_code, self.now, session_id=self.session_id,
                                                   seed_context={k: contact.get(k) for k in spec["seed_keys"]})
        handoff = self.store.get_handoff(hid)
        return {"success": True, "id": hid, "duplicate": duplicate, "status": handoff["status"],
                "case_id": case.id, "staff_question": handoff["staff_question"]}

    # -- callback tools ----------------------------------------------------------------------

    def _schedule_callback(self, at: str):
        cid, slot = self._bound(), self._slot(at)
        case = self.store.open_case_for(cid)
        active = self.store.active_callback(case.id) if case else None
        if active:
            if active["at"] == slot:  # a retry of a write that already committed
                return {"success": True, "duplicate": True, "id": active["id"], "at": slot, "status": "requested"}
            raise CaseStoreError("active_callback_exists", callback_id=active["id"], at=active["at"])
        if slot not in self.checked_slots:
            raise ToolError("availability_not_checked")
        self._check_readback(rb.check_schedule_readback, slot)
        self._consume_confirmation()
        self._fixture_failure("schedule_callback")
        with self.store.transaction():
            case_id = case.id if case else self.store.create_case(cid, CALLBACK_ONLY_REASON, self.now,
                                                                  session_id=self.session_id)
            cb_id, duplicate = self.store.schedule(case_id, slot, idempotency_key(case_id, "schedule", slot),
                                                   self.session_id, self.now)
        if (self.fixtures.get("schedule_callback") or {}).get("commit_then_timeout"):
            return {"success": False, "error": "timeout", "outcome_unknown": True}
        return {"success": True, "duplicate": duplicate, "id": cb_id, "at": slot, "status": "requested"}

    def _reschedule_callback(self, callback_id: str, at: str):
        cb, slot = self._own_callback(callback_id), self._slot(at)
        if cb["status"] == "replaced" and cb["replaced_by"]:
            new = self.store.get_callback(cb["replaced_by"])
            if new and new["status"] == "active" and new["at"] == slot:
                return {"success": True, "duplicate": True, "id": new["id"], "replaced": cb["id"], "at": slot}
        if cb["status"] != "active":
            raise CaseStoreError("callback_not_active", status=cb["status"])
        if cb["at"] == slot:
            raise ToolError("same_time_as_current")
        if slot not in self.checked_slots:
            raise ToolError("availability_not_checked")
        self._check_readback(rb.check_reschedule_readback, cb["at"], slot)
        self._consume_confirmation()
        self._fixture_failure("reschedule_callback")
        conflict = (self.fixtures.get("reschedule_callback") or {}).get("conflict_at_write")
        if conflict:
            self._competing_booking(conflict)
        new_id = self.store.reschedule(cb["id"], slot, idempotency_key(cb["case_id"], "reschedule", cb["id"], slot),
                                       self.session_id, self.now)
        return {"success": True, "duplicate": False, "id": new_id, "replaced": cb["id"], "at": slot}

    def _competing_booking(self, fixture):
        """Fixture: another caller takes the slot between our check and our write (committed on its own)."""
        at, contact = (fixture, "C14") if isinstance(fixture, str) else (fixture["at"], fixture.get("contact_id", "C14"))
        other = self.store.create_case(contact, CALLBACK_ONLY_REASON, self.now)
        self.store.schedule(other, at, idempotency_key(other, "competing", at), None, self.now)

    def _cancel_callback(self, callback_id: str):
        cb = self._own_callback(callback_id)
        if cb["status"] == "cancelled":
            return {"success": True, "duplicate": True, "id": cb["id"], "status": "cancelled"}
        if cb["status"] != "active":
            raise CaseStoreError("callback_not_active", status=cb["status"])
        self._check_readback(rb.check_cancel_readback, cb["at"])
        self._consume_confirmation()
        self._fixture_failure("cancel_callback")
        duplicate = self.store.cancel(cb["id"], self.now, session_id=self.session_id)
        return {"success": True, "duplicate": duplicate, "id": cb["id"], "status": "cancelled"}
