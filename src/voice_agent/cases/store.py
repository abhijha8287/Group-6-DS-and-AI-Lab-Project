"""Shared case store for resumable enquiries (stdlib sqlite3, WAL).

One file is shared by every session (and by staff): ``data/cases/solar.sqlite`` for the live demo, a
fresh file per scenario in evaluation. Every write runs in ``BEGIN IMMEDIATE`` so concurrent writers
serialise; two partial unique indexes enforce at most one active callback per case and one active
callback per calendar slot (a single callback line). Timestamps come from the session clock passed
in as ``now``, never the wall clock, and IDs are deterministic sequences (K01, H01, CB01, ...).

The resume step is computed on read from the stored rows (see ``resume_step``), never stored.
"""

from __future__ import annotations

import json
import re
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from voice_agent.cases.registry import CALLBACK_ONLY_REASON, CASE_REASONS
from voice_agent.utils.common import iso, parse_time

SCHEMA = """
CREATE TABLE IF NOT EXISTS cases (id TEXT PRIMARY KEY, contact_id TEXT NOT NULL, reason_code TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('open','closed')), created_at TEXT, updated_at TEXT,
  version INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS case_facts (case_id TEXT NOT NULL, key TEXT NOT NULL, value_json TEXT NOT NULL,
  source TEXT NOT NULL CHECK (source IN ('caller_confirmed','seed_not_reconfirmed')), confirmed_at TEXT,
  session_id TEXT, PRIMARY KEY (case_id, key));
CREATE TABLE IF NOT EXISTS handoffs (id TEXT PRIMARY KEY, case_id TEXT NOT NULL, reason_code TEXT NOT NULL,
  staff_question TEXT, context_json TEXT, status TEXT NOT NULL CHECK (status IN ('pending','resolved')),
  created_at TEXT, resolved_at TEXT, staff_id TEXT, decision_text TEXT, decision_json TEXT,
  UNIQUE (case_id, reason_code));
CREATE TABLE IF NOT EXISTS callbacks (id TEXT PRIMARY KEY, case_id TEXT NOT NULL, contact_id TEXT NOT NULL,
  at TEXT NOT NULL, status TEXT NOT NULL CHECK (status IN ('active','cancelled','replaced')), replaced_by TEXT,
  created_at TEXT, session_id TEXT, idempotency_key TEXT UNIQUE);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_per_case ON callbacks(case_id) WHERE status='active';
CREATE UNIQUE INDEX IF NOT EXISTS shared_calendar ON callbacks(at) WHERE status='active';
CREATE TABLE IF NOT EXISTS contact_patches (contact_id TEXT NOT NULL, key TEXT NOT NULL,
  value_json TEXT NOT NULL, PRIMARY KEY (contact_id, key));
CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, contact_id TEXT, case_id TEXT, started_at TEXT,
  ended_at TEXT, end_reason TEXT CHECK (end_reason IN ('completed','dropped','unverified')));
CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT, session_id TEXT,
  actor TEXT NOT NULL CHECK (actor IN ('agent','staff','harness')), kind TEXT NOT NULL, payload_json TEXT,
  at TEXT);
"""
TABLES = ("cases", "case_facts", "handoffs", "callbacks", "contact_patches", "sessions", "events")
ORDER = {"cases": "id", "case_facts": "case_id, key", "handoffs": "id", "callbacks": "id",
         "contact_patches": "contact_id, key", "sessions": "id", "events": "id"}
STEPS = ("collect_details", "ready_for_handoff", "handoff_pending", "decision_ready", "callback_active", "closed")
STEP_ACTIONS = {
    "collect_details": ["record_case_details"],
    "ready_for_handoff": ["record_case_details", "create_handoff"],
    "handoff_pending": [],
    "decision_ready": ["check_availability", "schedule_callback"],
    "callback_active": ["check_availability", "reschedule_callback", "cancel_callback"],
    "closed": [],
}


class CaseStoreError(Exception):
    """A refused store operation; ``code`` is the stable error code, ``detail`` extra facts."""

    def __init__(self, code: str, **detail):
        super().__init__(code)
        self.code = code
        self.detail = detail


@dataclass(frozen=True)
class Case:
    id: str
    contact_id: str
    reason_code: str
    status: str
    created_at: str
    updated_at: str
    version: int


def ts(now) -> str:
    """Normalise a session-clock value (datetime or ISO string) to the stored ISO form."""
    return iso(now if isinstance(now, datetime) else parse_time(str(now)))


def resume_step(case: dict, missing_keys: list, handoff: dict | None, active_callback: dict | None) -> str:
    """The step a returning caller resumes at, computed from stored rows (first match wins)."""
    if case["status"] == "closed":
        return "closed"
    if handoff is None:
        if case["reason_code"] in CASE_REASONS:
            return "collect_details" if missing_keys else "ready_for_handoff"
        return "callback_active" if active_callback else "closed"  # callback-only case
    if handoff["status"] == "pending":
        return "handoff_pending"
    return "callback_active" if active_callback else "decision_ready"


def _hint(step: str, decision: dict | None, callback: dict | None, missing: list) -> str:
    if step == "collect_details":
        return "Ask only for the missing details (" + ", ".join(missing) + "), read them back and record them."
    if step == "ready_for_handoff":
        return "Details are complete: offer a staff review and create the handoff after the caller confirms."
    if step == "handoff_pending":
        return "Staff review is still pending: say so plainly. Do not create another handoff."
    if step == "decision_ready":
        extra = " Staff recommend a callback; offer one." if decision and decision["callback_recommended"] else \
            " Offer a callback only if the caller wants one."
        return "Share the staff decision first." + extra
    if step == "callback_active":
        return f"A callback request is saved for {callback['at']}: the caller may keep, reschedule or cancel it."
    return "Nothing is open on this case."


class CaseStore:
    def __init__(self, path, conn: sqlite3.Connection):
        self.path = Path(path)
        self.conn = conn
        self._depth = 0

    @classmethod
    def open(cls, path) -> "CaseStore":
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(path), isolation_level=None, timeout=10, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=10000")
        conn.executescript(SCHEMA)
        return cls(path, conn)

    def close(self) -> None:
        self.conn.close()

    # -- plumbing -------------------------------------------------------------------

    @contextmanager
    def transaction(self):
        """``BEGIN IMMEDIATE`` ... commit, or roll back on any exception. Nested calls join the outer one."""
        if self._depth:
            self._depth += 1
            try:
                yield self
            finally:
                self._depth -= 1
            return
        self.conn.execute("BEGIN IMMEDIATE")
        self._depth = 1
        try:
            yield self
        except BaseException:
            self.conn.execute("ROLLBACK")
            raise
        else:
            self.conn.execute("COMMIT")
        finally:
            self._depth = 0

    def _one(self, sql, *args):
        row = self.conn.execute(sql, args).fetchone()
        return dict(row) if row else None

    def _all(self, sql, *args):
        return [dict(r) for r in self.conn.execute(sql, args).fetchall()]

    def _next_id(self, table: str, prefix: str) -> str:
        nums = [int(m.group(1)) for (i,) in self.conn.execute(f"SELECT id FROM {table}")
                if (m := re.fullmatch(re.escape(prefix) + r"(\d+)", i))]
        return f"{prefix}{max(nums, default=0) + 1:02d}"

    def _event(self, case_id, session_id, actor, kind, payload, now):
        self.conn.execute("INSERT INTO events (case_id, session_id, actor, kind, payload_json, at) "
                          "VALUES (?,?,?,?,?,?)",
                          (case_id, session_id, actor, kind, json.dumps(payload, sort_keys=True), ts(now)))

    def _touch(self, case_id, now):
        self.conn.execute("UPDATE cases SET version = version + 1, updated_at = ? WHERE id = ?", (ts(now), case_id))

    # -- seeding ----------------------------------------------------------------------

    def init_from_seed(self, seed: dict) -> None:
        """Import the CRM seed's historical callbacks (active) and handoffs (pending), each on its own
        case named after the seed record (KH00, KCB00) so new cases still start at K01."""
        now = seed["snapshot_at"]
        with self.transaction():
            for h in seed.get("handoffs", []):
                cid = "K" + h["id"]
                self._insert_case(cid, h["contact_id"], h["reason_code"], now)
                self.conn.execute(
                    "INSERT INTO handoffs (id, case_id, reason_code, staff_question, context_json, status, "
                    "created_at) VALUES (?,?,?,?,?,?,?)",
                    (h["id"], cid, h["reason_code"], " ".join(h.get("unresolved_questions", [])),
                     json.dumps({"enquiry": h.get("enquiry"), "seed_not_reconfirmed": h.get("qualification_context")},
                                sort_keys=True), "resolved" if h.get("status") == "resolved" else "pending", ts(now)))
            for cb in seed.get("callbacks", []):
                cid = "K" + cb["id"]
                self._insert_case(cid, cb["contact_id"], CALLBACK_ONLY_REASON, now)
                self.conn.execute("INSERT INTO callbacks (id, case_id, contact_id, at, status, created_at, "
                                  "idempotency_key) VALUES (?,?,?,?,?,?,?)",
                                  (cb["id"], cid, cb["contact_id"], ts(cb["at"]), "active", ts(now), "seed:" + cb["id"]))
            self._event(None, None, "harness", "seed_imported",
                        {"handoffs": [h["id"] for h in seed.get("handoffs", [])],
                         "callbacks": [c["id"] for c in seed.get("callbacks", [])]}, now)

    def load_rows(self, tables: dict) -> None:
        """Insert literal rows (a scenario's ``store_seed``). ``*_json`` columns may be given as objects."""
        with self.transaction():
            for table in TABLES:
                for row in tables.get(table, []):
                    row = {k: (json.dumps(v, sort_keys=True) if k.endswith("_json") and not isinstance(v, str)
                               else v) for k, v in row.items()}
                    cols = ", ".join(row)
                    self.conn.execute(f"INSERT INTO {table} ({cols}) VALUES ({', '.join('?' * len(row))})",
                                      tuple(row.values()))

    # -- cases and facts --------------------------------------------------------------

    def _insert_case(self, case_id, contact_id, reason_code, now):
        self.conn.execute("INSERT INTO cases (id, contact_id, reason_code, status, created_at, updated_at, version) "
                          "VALUES (?,?,?,?,?,?,1)", (case_id, contact_id, reason_code, "open", ts(now), ts(now)))

    def create_case(self, contact_id: str, reason_code: str, now, *, session_id=None) -> str:
        with self.transaction():
            case_id = self._next_id("cases", "K")
            self._insert_case(case_id, contact_id, reason_code, now)
            self._event(case_id, session_id, "agent" if session_id else "harness", "case_created",
                        {"contact_id": contact_id, "reason_code": reason_code}, now)
        return case_id

    def get_case(self, case_id: str) -> Case | None:
        row = self._one("SELECT * FROM cases WHERE id = ?", case_id)
        return Case(**row) if row else None

    def open_case_for(self, contact_id: str) -> Case | None:
        """The contact's most recent open case (cases are only ever read for the bound contact)."""
        row = self._one("SELECT * FROM cases WHERE contact_id = ? AND status = 'open' "
                        "ORDER BY created_at DESC, id DESC LIMIT 1", contact_id)
        return Case(**row) if row else None

    def facts(self, case_id: str) -> dict:
        return {r["key"]: {"value": json.loads(r["value_json"]), "source": r["source"],
                           "confirmed_at": r["confirmed_at"], "session_id": r["session_id"]}
                for r in self._all("SELECT * FROM case_facts WHERE case_id = ? ORDER BY key", case_id)}

    def confirm_facts(self, case_id: str, facts: dict, session_id, now) -> list:
        """Store caller-confirmed facts. Returns the keys whose earlier confirmed value changed
        (each logged as ``fact_corrected``); re-confirming the same value changes nothing."""
        corrected = []
        with self.transaction():
            if self.get_case(case_id) is None:
                raise CaseStoreError("unknown_case")
            old = self.facts(case_id)
            changed = False
            for key, value in sorted(facts.items()):
                prev = old.get(key)
                if prev and prev["source"] == "caller_confirmed" and prev["value"] == value:
                    continue
                self.conn.execute("INSERT OR REPLACE INTO case_facts VALUES (?,?,?,?,?,?)",
                                  (case_id, key, json.dumps(value), "caller_confirmed", ts(now), session_id))
                if prev and prev["source"] == "caller_confirmed":
                    corrected.append(key)
                    self._event(case_id, session_id, "agent", "fact_corrected",
                                {"key": key, "old": prev["value"], "new": value}, now)
                else:
                    self._event(case_id, session_id, "agent", "fact_confirmed", {"key": key, "value": value}, now)
                changed = True
            if changed:
                self._touch(case_id, now)
        return corrected

    def case_view(self, case_id: str) -> dict:
        """Everything a returning caller's agent may use: step, hint, allowed actions, facts with
        source, staff question, staff decision (if resolved) and the active callback."""
        case = self._one("SELECT * FROM cases WHERE id = ?", case_id)
        if case is None:
            raise CaseStoreError("unknown_case")
        facts = self.facts(case_id)
        spec = CASE_REASONS.get(case["reason_code"])
        missing = [k for k in (spec["caller_keys"] if spec else [])
                   if facts.get(k, {}).get("source") != "caller_confirmed"]
        h = self._one("SELECT * FROM handoffs WHERE case_id = ? ORDER BY id DESC LIMIT 1", case_id)
        cb = self._one("SELECT id, at FROM callbacks WHERE case_id = ? AND status = 'active'", case_id)
        decision = None
        if h and h["status"] == "resolved":
            d = json.loads(h["decision_json"] or "{}")
            decision = {"text": h["decision_text"], "documents": d.get("documents", []),
                        "callback_recommended": bool(d.get("callback_recommended")), "resolved_at": h["resolved_at"]}
        step = resume_step(case, missing, h, cb)
        return {"case_id": case_id, "contact_id": case["contact_id"], "reason_code": case["reason_code"],
                "status": case["status"], "version": case["version"], "step": step,
                "next_step_hint": _hint(step, decision, cb, missing), "allowed_actions": STEP_ACTIONS[step],
                "facts": {k: {"value": v["value"], "source": v["source"], "confirmed_at": v["confirmed_at"]}
                          for k, v in facts.items()},
                "missing_keys": missing,
                "staff_question": h["staff_question"] if h else (spec["staff_question"] if spec else None),
                "handoff": {"id": h["id"], "status": h["status"], "created_at": h["created_at"]} if h else None,
                "decision": decision, "active_callback": cb}

    # -- handoffs -----------------------------------------------------------------------

    def create_handoff(self, case_id: str, reason_code: str, now, *, session_id=None,
                       seed_context: dict | None = None) -> tuple:
        """Create the case's handoff from its stored caller-confirmed facts. Idempotent per
        (case, reason): a repeat returns ``(existing_id, True)`` and writes nothing."""
        with self.transaction():
            case = self.get_case(case_id)
            if case is None:
                raise CaseStoreError("unknown_case")
            existing = self._one("SELECT id FROM handoffs WHERE case_id = ? AND reason_code = ?", case_id, reason_code)
            if existing:
                return existing["id"], True
            spec = CASE_REASONS.get(reason_code)
            if spec is None:
                raise CaseStoreError("unsupported_reason_code")
            facts = self.facts(case_id)
            context = {"caller_confirmed": {k: v["value"] for k, v in facts.items() if v["source"] == "caller_confirmed"},
                       "seed_not_reconfirmed": dict(seed_context or {}),
                       "knowledge_ids": list(spec["knowledge_ids"])}
            hid = self._next_id("handoffs", "H")
            self.conn.execute("INSERT INTO handoffs (id, case_id, reason_code, staff_question, context_json, status, "
                              "created_at) VALUES (?,?,?,?,?,?,?)",
                              (hid, case_id, reason_code, spec["staff_question"], json.dumps(context, sort_keys=True),
                               "pending", ts(now)))
            self._touch(case_id, now)
            self._event(case_id, session_id, "agent", "handoff_created", {"handoff_id": hid}, now)
        return hid, False

    def get_handoff(self, handoff_id: str) -> dict | None:
        h = self._one("SELECT h.*, c.contact_id, c.version AS case_version FROM handoffs h "
                      "JOIN cases c ON c.id = h.case_id WHERE h.id = ?", handoff_id)
        if h:
            h["context"] = json.loads(h.pop("context_json") or "{}")
            h["decision"] = json.loads(h.pop("decision_json") or "null")
        return h

    def resolve_handoff(self, handoff_id: str, staff_id: str, decision: dict, expected_version: int | None, now):
        """Staff decision: ``{"text": str, "documents": [str], "callback_recommended": bool}``. Guarded by
        status='pending' (a second resolve fails) and, if given, the case version the staff member saw."""
        text = decision.get("text")
        docs = decision.get("documents", [])
        if not staff_id or not isinstance(text, str) or not text.strip() or not isinstance(docs, list) \
                or not all(isinstance(d, str) and d.strip() for d in docs):
            raise CaseStoreError("invalid_decision")
        with self.transaction():
            h = self.get_handoff(handoff_id)
            if h is None:
                raise CaseStoreError("unknown_handoff")
            if h["status"] != "pending":
                raise CaseStoreError("handoff_already_resolved")
            if expected_version is not None and expected_version != h["case_version"]:
                raise CaseStoreError("version_conflict", current_version=h["case_version"])
            payload = {"documents": docs, "callback_recommended": bool(decision.get("callback_recommended"))}
            cur = self.conn.execute(
                "UPDATE handoffs SET status='resolved', resolved_at=?, staff_id=?, decision_text=?, decision_json=? "
                "WHERE id=? AND status='pending'",
                (ts(now), staff_id, text.strip(), json.dumps(payload, sort_keys=True), handoff_id))
            if cur.rowcount != 1:
                raise CaseStoreError("handoff_already_resolved")
            self._touch(h["case_id"], now)
            self._event(h["case_id"], None, "staff", "handoff_resolved",
                        {"handoff_id": handoff_id, "staff_id": staff_id, **payload}, now)

    def list_handoffs(self, status=None) -> list:
        sql = ("SELECT h.id, h.case_id, c.contact_id, h.reason_code, h.status, h.created_at, h.resolved_at, "
               "h.staff_id, c.version AS case_version FROM handoffs h JOIN cases c ON c.id = h.case_id")
        return self._all(sql + (" WHERE h.status = ? ORDER BY h.id" if status else " ORDER BY h.id"),
                         *([status] if status else []))

    # -- callbacks (shared calendar) ------------------------------------------------------

    def slot_taken(self, at) -> bool:
        return self._one("SELECT 1 AS x FROM callbacks WHERE at = ? AND status = 'active'", ts(at)) is not None

    def get_callback(self, cb_id: str) -> dict | None:
        return self._one("SELECT * FROM callbacks WHERE id = ?", cb_id)

    def active_callback(self, case_id: str) -> dict | None:
        return self._one("SELECT * FROM callbacks WHERE case_id = ? AND status = 'active'", case_id)

    def _free_key(self, key: str) -> str:
        # The key stays on cancelled/replaced rows for audit; a later booking with the same key gets a suffix.
        n = self._one("SELECT COUNT(*) AS n FROM callbacks WHERE idempotency_key = ? OR idempotency_key LIKE ?",
                      key, key + "#%")["n"]
        return key if n == 0 else f"{key}#{n}"

    def _keyed_active(self, key: str):
        return self._one("SELECT * FROM callbacks WHERE status = 'active' AND "
                         "(idempotency_key = ? OR idempotency_key LIKE ?)", key, key + "#%")

    def _insert_callback(self, case_id, at, key, session_id, now) -> str:
        case = self.get_case(case_id)
        if self.slot_taken(at):
            raise CaseStoreError("slot_no_longer_available", at=ts(at))
        cb_id = self._next_id("callbacks", "CB")
        try:
            self.conn.execute("INSERT INTO callbacks (id, case_id, contact_id, at, status, created_at, session_id, "
                              "idempotency_key) VALUES (?,?,?,?,?,?,?,?)",
                              (cb_id, case_id, case.contact_id, ts(at), "active", ts(now), session_id,
                               self._free_key(key)))
        except sqlite3.IntegrityError:
            raise CaseStoreError("slot_no_longer_available", at=ts(at)) from None
        return cb_id

    def schedule(self, case_id: str, at, key: str, session_id, now) -> tuple:
        """Book the case's one active callback. Same time again (or same key) -> ``(id, True)``, no row;
        an active callback at another time -> ``active_callback_exists`` (use reschedule)."""
        at = ts(at)
        with self.transaction():
            if self.get_case(case_id) is None:
                raise CaseStoreError("unknown_case")
            keyed = self._keyed_active(key)
            if keyed:
                return keyed["id"], True
            active = self.active_callback(case_id)
            if active:
                if active["at"] == at:
                    return active["id"], True
                raise CaseStoreError("active_callback_exists", callback_id=active["id"], at=active["at"])
            cb_id = self._insert_callback(case_id, at, key, session_id, now)
            self._touch(case_id, now)
            self._event(case_id, session_id, "agent", "callback_scheduled", {"callback_id": cb_id, "at": at}, now)
        return cb_id, False

    def reschedule(self, cb_id: str, at, key: str, session_id, now) -> str:
        """Replace an active callback in one transaction: any failure leaves the original active.
        A retry after success (same key, or the old row already replaced at this time) returns the new id."""
        at = ts(at)
        with self.transaction():
            old = self.get_callback(cb_id)
            if old is None:
                raise CaseStoreError("unknown_callback")
            keyed = self._keyed_active(key)
            if keyed:
                return keyed["id"]
            if old["status"] == "replaced" and old["replaced_by"]:
                new = self.get_callback(old["replaced_by"])
                if new and new["status"] == "active" and new["at"] == at:
                    return new["id"]
            if old["status"] != "active":
                raise CaseStoreError("callback_not_active", status=old["status"])
            if old["at"] == at:
                raise CaseStoreError("same_time_as_current", at=at)
            self.conn.execute("UPDATE callbacks SET status='replaced' WHERE id=?", (cb_id,))
            new_id = self._insert_callback(old["case_id"], at, key, session_id, now)
            self.conn.execute("UPDATE callbacks SET replaced_by=? WHERE id=?", (new_id, cb_id))
            self._touch(old["case_id"], now)
            self._event(old["case_id"], session_id, "agent", "callback_rescheduled",
                        {"from": cb_id, "to": new_id, "old_at": old["at"], "at": at}, now)
        return new_id

    def cancel(self, cb_id: str, now, *, session_id=None) -> bool:
        """Cancel an active callback. Returns True (duplicate) if it was already cancelled."""
        with self.transaction():
            cb = self.get_callback(cb_id)
            if cb is None:
                raise CaseStoreError("unknown_callback")
            if cb["status"] == "cancelled":
                return True
            if cb["status"] != "active":
                raise CaseStoreError("callback_not_active", status=cb["status"])
            self.conn.execute("UPDATE callbacks SET status='cancelled' WHERE id=?", (cb_id,))
            self._touch(cb["case_id"], now)
            self._event(cb["case_id"], session_id, "agent", "callback_cancelled", {"callback_id": cb_id}, now)
        return False

    # -- contact overlay and sessions ----------------------------------------------------

    def patch_contact(self, contact_id: str, values: dict, now, *, session_id=None) -> None:
        with self.transaction():
            for key, value in sorted(values.items()):
                self.conn.execute("INSERT OR REPLACE INTO contact_patches VALUES (?,?,?)",
                                  (contact_id, key, json.dumps(value)))
            self._event(None, session_id, "agent", "contact_patched", {"contact_id": contact_id, "set": values}, now)

    def contact_patches(self) -> dict:
        out: dict = {}
        for r in self._all("SELECT * FROM contact_patches ORDER BY contact_id, key"):
            out.setdefault(r["contact_id"], {})[r["key"]] = json.loads(r["value_json"])
        return out

    def begin_session(self, session_id: str, contact_id, now) -> None:
        """Idempotent: the sandbox and the harness may both call it for the same session."""
        with self.transaction():
            if self._one("SELECT id FROM sessions WHERE id = ?", session_id):
                return
            case = self.open_case_for(contact_id) if contact_id else None
            self.conn.execute("INSERT INTO sessions (id, contact_id, case_id, started_at) VALUES (?,?,?,?)",
                              (session_id, contact_id, case.id if case else None, ts(now)))
            self._event(case.id if case else None, session_id, "harness", "session_started",
                        {"verified": contact_id is not None}, now)

    def end_session(self, session_id: str, end_reason: str, now) -> None:
        with self.transaction():
            row = self._one("SELECT case_id, contact_id FROM sessions WHERE id = ?", session_id)
            if row is None:
                raise CaseStoreError("unknown_session")
            case = self.open_case_for(row["contact_id"]) if row["contact_id"] else None
            case_id = row["case_id"] or (case.id if case else None)
            self.conn.execute("UPDATE sessions SET ended_at=?, end_reason=?, case_id=? WHERE id=?",
                              (ts(now), end_reason, case_id, session_id))
            self._event(case_id, session_id, "harness", "session_ended", {"end_reason": end_reason}, now)

    def case_history(self, case_id: str) -> dict:
        return {"sessions": self._all("SELECT * FROM sessions WHERE case_id = ? ORDER BY started_at, id", case_id),
                "events": [{**e, "payload": json.loads(e.pop("payload_json") or "null")}
                           for e in self._all("SELECT * FROM events WHERE case_id = ? ORDER BY id", case_id)]}

    # -- export --------------------------------------------------------------------------

    def export(self) -> dict:
        """All tables, rows in key order, ``*_json`` columns parsed: deterministic for gold comparison."""
        out = {}
        for table in TABLES:
            rows = self._all(f"SELECT * FROM {table} ORDER BY {ORDER[table]}")
            out[table] = [{k: (json.loads(v) if k.endswith("_json") and v is not None else v)
                           for k, v in sorted(r.items())} for r in rows]
        return out
