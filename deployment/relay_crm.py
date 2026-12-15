"""Relay's persistent demo CRM for the evaluated v3.3 mode (Relay harness ``relay_h2``), and a JSON command line
for the web app's CRM page and caller form.

Before ``relay_h2`` every evaluated call started from a fresh copy of the business's seed and kept nothing. Now
each business has one JSON file, ``<business>.json`` in ``RELAY_CRM_DIR`` (default ``data/crm/`` at the
repository root, ignored by Git). A missing file means "the seed, unchanged". A call starts from the file, and
after each write tool the records that call added or changed are merged back in, so an appointment booked in one
call is in the CRM page afterwards and blocks the same slot in the next call. Reset puts the seed back.

Standard library plus ``voice_agent`` (no LiveKit, no provider), so the Next.js server can run it as a child
process. Everything in it is synthetic.

    python3 deployment/relay_crm.py state dental              # contacts, appointments, callbacks, handoffs
    python3 deployment/relay_crm.py contact dental C15        # {"exists": true|false}
    python3 deployment/relay_crm.py create_contact < body.json  # {"business", "name", "email", "profile"?}
    python3 deployment/relay_crm.py decide < body.json        # staff confirm or decline a requested booking:
                                                              # {"business", "collection", "id", "decision",
                                                              #  "note"?, "staff_id"}
    python3 deployment/relay_crm.py reset dental              # back to the seed (or: reset all)

Relay harness ``relay_h3`` adds call memory: when a call with a recognised caller ends, a short record of it
(what the caller and the agent said, what was saved) is kept in the same file, and the next call from that caller
starts with a brief of their profile and their last calls, so "What did we talk about last time?" has an answer.

Every command prints one JSON object. Errors print ``{"error": code}`` and exit with status 1.
"""

from __future__ import annotations

import copy
import fcntl
import json
import os
import re
import sys
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from voice_agent.utils.common import BUSINESS_TZ, iso, parse_time  # noqa: E402

RELAY_HARNESS = "relay_h2"         # live clock, persistent CRM, demo calendar, custom callers
RELAY_HARNESS_MEMORY = "relay_h3"  # relay_h2 plus the caller brief (profile and previous calls)
BUSINESSES = ("solar", "dental", "furniture")
COLLECTIONS = ("contacts", "appointments", "callbacks", "handoffs")
DEFAULT_DIR = ROOT / "data/crm"
CONTACT_ID = re.compile(r"C[0-9]{2}")
# Same rule as the sandboxes' own lead checks (furniture accepts only reserved example.invalid addresses).
EMAIL = re.compile(r"[^@\s]+@example\.invalid")
MAX_NAME = 80
CUSTOM_HISTORY = "Profile created on the Relay demo page (custom caller); no enquiry details or voice consent yet."
# Relay demo calendar (relay_h2). Callback hours are the sourced S4 rule of all three knowledge packs: 30-minute
# slots, 10:00 to 18:00 Asia/Kolkata. Dental appointments use the same hours; the dental knowledge sources no
# appointment hours, so this is a demo choice, not business policy.
SLOT = timedelta(minutes=30)
OPEN_HOUR, CLOSE_HOUR = 10, 18
INACTIVE = {"cancelled", "replaced", "declined"}  # a declined request frees its slot
DECISIONS = ("confirmed", "declined")
BOOKINGS = ("appointments", "callbacks")
MAX_NOTE = 300
# Profile fields a new customer may give when they register (all optional), with the values the sandboxes accept.
PROFILE_FIELDS = {
    "solar": {"home_ownership": ["owner", "co_owner", "tenant"], "roof_type": ["RCC", "metal_sheet"],
              "location": "text", "pincode": "pincode", "monthly_bill_inr": (500, 100000), "timeline_days": (1, 365)},
    "dental": {"requested_service": ["consultation", "implant_enquiry", "whitening_enquiry"],
               "visit_mode": ["in_clinic", "video"],
               "timing_preference": ["next_week", "next_week_morning", "next_week_evening", "next_month"]},
    "furniture": {"category": ["chair", "desk", "shelf", "sofa", "worktop"], "budget_inr": (1000, 1000000),
                  "pincode": "pincode", "timeline_days": (1, 365)},
}
MAX_CALLS = 60          # call records kept per business (oldest dropped)
BRIEF_CALLS = 3         # previous calls in a caller brief


class CrmError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def now() -> datetime:
    return datetime.now(BUSINESS_TZ).replace(microsecond=0)


def crm_dir(env=os.environ) -> Path:
    value = env.get("RELAY_CRM_DIR", "").strip()
    return Path(value).expanduser().resolve() if value else DEFAULT_DIR


def _check(business) -> str:
    if business not in BUSINESSES:
        raise CrmError("unknown_business")
    return business


_PACKS: dict = {}


def pack(business: str):
    """The business pack the evaluation uses (same loaders as ``relay_evaluated.business_pack``)."""
    _check(business)
    if business not in _PACKS:
        if business == "solar":
            from voice_agent.data.development import load_development
            _PACKS[business] = load_development()[2]["short"]
        else:
            from voice_agent.businesses import dental, furniture
            _PACKS[business] = (dental if business == "dental" else furniture).load_cases()[1]
    return _PACKS[business]


class CrmStore:
    """One business's CRM file. ``load`` gives a full seed dict (the pack seed with the stored collections)."""

    def __init__(self, business: str, directory: Path | None = None):
        self.business = _check(business)
        self.directory = Path(directory) if directory is not None else crm_dir()
        self.path = self.directory / f"{business}.json"

    @contextmanager
    def _locked(self):
        self.directory.mkdir(parents=True, exist_ok=True)
        with open(self.directory / f"{self.business}.lock", "a+") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)

    def _read(self) -> dict | None:
        try:
            document = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        if not isinstance(document, dict) or document.get("business") != self.business:
            raise CrmError("crm_file_invalid")
        return document

    def _write(self, collections: dict, calls: list | None = None) -> None:
        if calls is None:
            calls = (self._read() or {}).get("calls") or []
        document = {"version": 1, "harness": RELAY_HARNESS, "business": self.business, "updatedAt": iso(now()),
                    **{name: collections.get(name, []) for name in COLLECTIONS}, "calls": calls[-MAX_CALLS:]}
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(document, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)

    def _collections(self) -> tuple[dict, str | None]:
        document = self._read()
        seed = pack(self.business).seed
        if document is None:
            return {name: copy.deepcopy(seed.get(name) or []) for name in COLLECTIONS}, None
        return {name: list(document.get(name) or []) for name in COLLECTIONS}, document.get("updatedAt")

    def load(self) -> dict:
        """A seed dict for a new call: the pack seed (snapshot time, allowlist ...) with the stored records."""
        with self._locked():
            collections, _ = self._collections()
        seed = copy.deepcopy(pack(self.business).seed)
        for name in COLLECTIONS:
            if name in seed or collections[name]:
                seed[name] = collections[name]
        return seed

    def state(self) -> dict:
        with self._locked():
            collections, updated = self._collections()
            calls = (self._read() or {}).get("calls") or []
        seed_ids = {c["id"] for c in pack(self.business).seed["contacts"]}
        return {"business": self.business, "name": pack(self.business).name, "harness": RELAY_HARNESS,
                "persisted": updated is not None, "updatedAt": updated, "seedContactIds": sorted(seed_ids),
                "profileFields": PROFILE_FIELDS[self.business], **collections, "calls": calls[::-1]}

    def contacts(self) -> dict:
        return {c["id"]: c for c in self.load()["contacts"]}

    def save_changes(self, before: dict, after: dict) -> int:
        """Merge the records a call added or changed (``after`` against the ``before`` it started from) into the
        file, by record id. Records written by anyone else in the meantime (another call, the caller form) stay."""
        changed = {name: [r for r in after.get(name) or []
                          if r not in (before.get(name) or [])] for name in COLLECTIONS}
        if not any(changed.values()):
            return 0
        with self._locked():
            collections, _ = self._collections()
            for name, records in changed.items():
                index = {r["id"]: i for i, r in enumerate(collections[name])}
                for record in records:
                    if record["id"] in index:
                        collections[name][index[record["id"]]] = copy.deepcopy(record)
                    else:
                        collections[name].append(copy.deepcopy(record))
            self._write(collections)
        return sum(len(r) for r in changed.values())

    def create_contact(self, name, email, profile=None) -> dict:
        """A new customer profile the phone system can then recognise (a custom caller on the demo page)."""
        if not isinstance(name, str) or not 0 < len(name.strip()) <= MAX_NAME:
            raise CrmError("invalid_name")
        details = clean_profile(self.business, profile)
        email = email.strip().lower() if isinstance(email, str) else ""
        if not EMAIL.fullmatch(email) or len(email) > 120:
            raise CrmError("invalid_email")
        with self._locked():
            collections, _ = self._collections()
            contacts = collections["contacts"]
            if any(str(c.get("email", "")).lower() == email for c in contacts):
                raise CrmError("email_exists")
            numbers = [int(c["id"][1:]) for c in contacts if CONTACT_ID.fullmatch(str(c.get("id")))]
            number = max(numbers, default=0) + 1
            if number > 99:
                raise CrmError("crm_full")
            template = pack(self.business).seed["contacts"][0]
            contact = {key: None for key in template}
            contact.update(id=f"C{number:02d}", name=name.strip(), email=email, status="new", consent=False,
                           consent_record=None, opted_out=False, attempts=0, last_attempt_at=None,
                           history=[CUSTOM_HISTORY], **details)
            contacts.append(contact)
            self._write(collections)
        return contact

    # -- staff decisions on requested bookings ---------------------------------------------------------------------

    def decide(self, collection, record_id, decision, note, staff_id) -> dict:
        """Staff confirm or decline a requested appointment or callback (once). The caller hears it next call."""
        if collection not in BOOKINGS or not isinstance(record_id, str):
            raise CrmError("unknown_record")
        if decision not in DECISIONS:
            raise CrmError("invalid_decision")
        note = note.strip() if isinstance(note, str) else ""
        if len(note) > MAX_NOTE:
            raise CrmError("invalid_decision")
        if not isinstance(staff_id, str) or not 0 < len(staff_id.strip()) <= 40:
            raise CrmError("invalid_staff_id")
        with self._locked():
            collections, _ = self._collections()
            record = next((r for r in collections[collection] if r.get("id") == record_id), None)
            if record is None:
                raise CrmError("unknown_record")
            if record.get("status") != "requested":
                raise CrmError("already_decided")
            record["status"] = decision
            record["staff_decision"] = {"decision": decision, "note": note or None, "staff_id": staff_id.strip(),
                                        "decided_at": iso(now())}
            self._write(collections)
        return record

    # -- call memory (relay_h3) ----------------------------------------------------------------------------------

    def record_call(self, entry: dict) -> None:
        """Keep one finished call of a recognised caller (see ``call_record``)."""
        with self._locked():
            collections, _ = self._collections()
            calls = [c for c in (self._read() or {}).get("calls") or [] if c.get("id") != entry.get("id")]
            calls.append(entry)
            self._write(collections, calls)

    def calls_for(self, contact_id: str, limit: int = BRIEF_CALLS) -> list:
        with self._locked():
            calls = (self._read() or {}).get("calls") or []
        return [c for c in calls if c.get("contactId") == contact_id][-limit:][::-1]

    def caller_brief(self, contact_id: str) -> str | None:
        """Harness context for a call from a recognised caller: their CRM profile and their last calls."""
        contact = self.contacts().get(contact_id)
        if contact is None:
            return None
        state = self.load()
        bookings = [dict(r, kind=name[:-1]) for name in BOOKINGS for r in state.get(name) or []
                    if r.get("contact_id") == contact_id]
        return caller_brief(contact, self.calls_for(contact_id), contact_id not in {
            c["id"] for c in pack(self.business).seed["contacts"]}, bookings)

    def reset(self) -> None:
        with self._locked():
            self.path.unlink(missing_ok=True)


def clean_profile(business: str, profile) -> dict:
    """Registration profile fields, checked against ``PROFILE_FIELDS`` (unknown keys or values are refused)."""
    if profile is None:
        return {}
    if not isinstance(profile, dict):
        raise CrmError("invalid_profile")
    allowed = PROFILE_FIELDS[business]
    out = {}
    for key, value in profile.items():
        rule = allowed.get(key)
        if rule is None:
            raise CrmError("invalid_profile")
        if value is None or value == "":
            continue
        if isinstance(rule, list):
            ok = value in rule
        elif rule == "text":
            ok = isinstance(value, str) and 0 < len(value.strip()) <= 60
            value = value.strip() if ok else value
        elif rule == "pincode":
            ok = isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{5}", value) is not None
        else:
            ok = type(value) is int and rule[0] <= value <= rule[1]
        if not ok:
            raise CrmError("invalid_profile")
        out[key] = value
    return out


def _clip(text, limit: int) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def call_record(flow_document: dict, saved: list) -> dict:
    """What a finished call leaves in the caller's memory: when, what each side said (clipped), what was saved."""
    events = flow_document.get("events") or []
    return {"id": flow_document.get("id"), "contactId": flow_document.get("caller"),
            "startedAt": flow_document.get("startedAt"), "endedAt": flow_document.get("endedAt"),
            "durationMs": flow_document.get("durationMs"),
            "endReason": next((e.get("reason") for e in events if e.get("kind") == "end"), None),
            "callerSaid": [_clip(e.get("text"), 200) for e in events if e.get("kind") == "caller"][:12],
            "agentSaid": [_clip(e.get("text"), 240) for e in events if e.get("kind") == "agent"][-4:],
            "saved": [{"kind": r.get("kind"), "detail": _clip(r.get("detail"), 120)} for r in saved][:10]}


def _when(value) -> str:
    try:
        moment = parse_time(value)
    except (TypeError, ValueError):
        return "an earlier date"
    return f"{moment:%A} {moment.day} {moment:%B %Y} at {moment:%H:%M}"


def _booking_line(record: dict) -> str:
    what = ("appointment" + (f" ({record['visit_mode'].replace('_', ' ')})" if record.get("visit_mode") else "")
            if record["kind"] == "appointment" else "callback")
    status = record.get("status") or "requested"
    decision = record.get("staff_decision") or {}
    words = {"requested": "requested, staff have not confirmed it yet", "confirmed": "confirmed by staff",
             "declined": "declined by staff"}.get(status, status.replace("_", " "))
    note = f' Staff note: "{decision["note"]}"' if decision.get("note") else ""
    return f"- {what} on {_when(record.get('at'))}: {words}.{note}"


def caller_brief(contact: dict, calls: list, registered: bool, bookings: list | None = None) -> str:
    skip = {"id", "name", "email", "history", "consent", "consent_record", "attempts", "last_attempt_at", "opted_out"}
    profile = "; ".join(f"{k.replace('_', ' ')}: {str(v).replace('_', ' ')}" for k, v in contact.items()
                        if k not in skip and v not in (None, "", False))
    lines = ["Harness context from the business's CRM, not caller speech. The phone system recognised this caller.",
             f"Caller: {contact.get('name')} ({contact.get('id')})" + (f"; {profile}." if profile else ".")]
    if registered:
        lines.append("They registered as a new customer on the business's website; this may be their first call.")
    if bookings:
        lines.append("Their appointments and callbacks on record (the current status; tell them if they ask, and say "
                     "plainly if staff confirmed or declined one):")
        lines += [_booking_line(r) for r in sorted(bookings, key=lambda r: str(r.get("at")))]
    if calls:
        lines.append("Their previous calls with you (most recent first, kept by the phone system):")
        for n, call in enumerate(calls, 1):
            said = " | ".join(f'"{t}"' for t in call.get("callerSaid") or []) or "nothing transcribed"
            parts = [f"{n}. {_when(call.get('startedAt'))}. The caller said: {said}."]
            if call.get("agentSaid"):
                parts.append(f'You ended with: "{call["agentSaid"][-1]}"')
            saved = "; ".join(f"{r['kind'].replace('_', ' ')} ({r['detail']})" if r.get("detail") else
                              r["kind"].replace("_", " ") for r in call.get("saved") or [])
            parts.append(f"Saved in that call: {saved}." if saved else "Nothing was saved in that call.")
            lines.append(" ".join(parts))
        lines.append("If the caller asks what they talked about before, answer briefly from this list. It is history "
                     "only: it is not a yes to anything now, and every new save still needs its own check and a "
                     "clear yes in this call.")
    else:
        lines.append("There is no earlier call with this caller on record. If they ask about a previous call, say so.")
    return "\n".join(lines)


# ---- Relay demo calendar ----------------------------------------------------------------------------------------

def slot_free(state: dict, collection: str, at: str, clock: datetime) -> bool:
    """A 30-minute slot in the future, inside 10:00-18:00, that overlaps no active record of the collection."""
    try:
        start = parse_time(at)
    except (TypeError, ValueError):
        return False
    if start <= clock or start.hour < OPEN_HOUR or start + SLOT > start.replace(hour=CLOSE_HOUR, minute=0, second=0,
                                                                                    microsecond=0):
        return False
    for record in state.get(collection) or []:
        if record.get("status") in INACTIVE or not record.get("at"):
            continue
        try:
            other = parse_time(record["at"])
        except (TypeError, ValueError):
            continue
        if abs(other - start) < SLOT:
            return False
    return True


def install_calendar(sandbox) -> None:
    """Answer the sandbox's availability tools from the Relay demo calendar instead of task fixtures (which a live
    call does not have, so every slot used to come back unavailable). The sandbox's own argument checks still run
    first, and an available slot is recorded as checked exactly as the sandbox records it."""
    for tool, collection in (("check_availability", "callbacks"), ("check_appointment_availability", "appointments")):
        original = getattr(sandbox, "_" + tool, None)
        if original is None:
            continue

        def answer(*args, _original=original, _tool=tool, _collection=collection, **kwargs):
            result = _original(*args, **kwargs)  # validation errors (invalid_time, invalid_visit_mode) raise here
            slot = result.get("at")
            free = slot_free(sandbox.state, _collection, slot, sandbox.now)
            result["available"] = free
            if _tool == "check_availability":
                (sandbox.checked_slots.add if free else sandbox.checked_slots.discard)(slot)
            else:
                key = (slot, kwargs.get("visit_mode"))
                (sandbox.checked_appointments.add if free else sandbox.checked_appointments.discard)(key)
            return result

        setattr(sandbox, "_" + tool, answer)


# ---- command line -------------------------------------------------------------------------------------------------

def main(argv=None, stdin=sys.stdin) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    command = args[0] if args else ""
    try:
        if command == "state" and len(args) == 2:
            result = CrmStore(args[1]).state()
        elif command == "contact" and len(args) == 3 and CONTACT_ID.fullmatch(args[2]):
            result = {"exists": args[2] in CrmStore(args[1]).contacts()}
        elif command == "create_contact" and len(args) == 1:
            raw = stdin.read(4 * 1024 + 1)
            if len(raw) > 4 * 1024:
                raise CrmError("too_large")
            try:
                body = json.loads(raw)
            except ValueError:
                raise CrmError("expected_json_object") from None
            if not isinstance(body, dict):
                raise CrmError("expected_json_object")
            result = {"contact": CrmStore(body.get("business")).create_contact(body.get("name"), body.get("email"),
                                                                              body.get("profile"))}
        elif command == "decide" and len(args) == 1:
            raw = stdin.read(4 * 1024 + 1)
            if len(raw) > 4 * 1024:
                raise CrmError("too_large")
            try:
                body = json.loads(raw)
            except ValueError:
                raise CrmError("expected_json_object") from None
            if not isinstance(body, dict):
                raise CrmError("expected_json_object")
            result = {"record": CrmStore(body.get("business")).decide(
                body.get("collection"), body.get("id"), body.get("decision"), body.get("note"), body.get("staff_id"))}
        elif command == "reset" and len(args) == 2:
            for business in (BUSINESSES if args[1] == "all" else (args[1],)):
                CrmStore(business).reset()
            result = {"reset": args[1]}
        else:
            raise CrmError("unknown_command")
    except CrmError as err:
        print(json.dumps({"error": err.code}))
        return 1
    print(json.dumps(result, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
