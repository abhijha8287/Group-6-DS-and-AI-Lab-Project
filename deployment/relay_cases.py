"""The shared case store behind Relay's resumable-enquiry demo, and a JSON command line for the web app's staff page.

Standard library plus ``voice_agent.cases`` only (no LiveKit, no provider), so the Next.js server can run it as
a child process. The worker (``relay_resumable``) and this file open the same SQLite file:
``RELAY_CASES_DB``, default ``data/cases/solar.sqlite`` (the default of ``scripts/staff_cases.py`` and
``scripts/serve_staff.py`` too, so those tools see the same cases). A missing file is created from the M6
resumable CRM seed (``milestones/M6_deployment/resumable/crm_seed.json``). Everything in it is synthetic.

    python3 deployment/relay_cases.py overview          # handoffs, cases and the callback calendar
    python3 deployment/relay_cases.py handoff H01       # one handoff with its case, facts and history
    python3 deployment/relay_cases.py case C13          # the caller's open case as the agent would see it
    python3 deployment/relay_cases.py resolve < decision.json   # {"handoff", "staff_id", "text", "documents",
                                                                #  "callback_recommended", "expected_version"}
    python3 deployment/relay_cases.py reset             # delete the demo store and recreate it from the seed

Every command prints one JSON object. Errors print ``{"error": code}`` and exit with status 1.
"""

from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from voice_agent.cases.registry import CASE_REASONS  # noqa: E402
from voice_agent.cases.store import CaseStore, CaseStoreError  # noqa: E402
from voice_agent.utils.common import BUSINESS_TZ, read_json  # noqa: E402

DEFAULT_DB = ROOT / "data/cases/solar.sqlite"
SEED_PATH = ROOT / "milestones/M6_deployment/resumable/crm_seed.json"
HANDOFF_ID = re.compile(r"H[0-9A-Za-z]{1,8}")
CONTACT_ID = re.compile(r"C[0-9]{2}")
MAX_DECISION_TEXT = 1000
MAX_DOCUMENTS = 12
MAX_DOCUMENT = 200


def cases_db(env=os.environ) -> Path:
    value = env.get("RELAY_CASES_DB", "").strip()
    return Path(value).expanduser().resolve() if value else DEFAULT_DB


def seed() -> dict:
    return read_json(SEED_PATH)


def seed_contacts() -> dict:
    return {c["id"]: c for c in seed()["contacts"]}


def open_store(path: Path | None = None) -> CaseStore:
    """Open the shared store, creating it from the resumable seed the first time."""
    path = path or cases_db()
    fresh = not path.exists()
    store = CaseStore.open(path)
    if fresh:
        store.init_from_seed(seed())
    return store


def reset_store(path: Path | None = None) -> None:
    path = path or cases_db()
    for suffix in ("", "-wal", "-shm"):
        Path(str(path) + suffix).unlink(missing_ok=True)
    open_store(path).close()


def now() -> datetime:
    return datetime.now(BUSINESS_TZ).replace(microsecond=0)


def title(reason_code: str) -> str:
    spec = CASE_REASONS.get(reason_code)
    return spec["title"] if spec else reason_code.replace("_", " ").capitalize()


# ---- views ------------------------------------------------------------------------------------------------

def case_summary(store: CaseStore, case_id: str) -> dict:
    view = store.case_view(case_id)
    contact = seed_contacts().get(view["contact_id"], {})
    return {**view, "title": title(view["reason_code"]), "contact_name": contact.get("name")}


def overview(store: CaseStore) -> dict:
    contacts = seed_contacts()
    # Where each handoff came from: the call (session) whose create_handoff wrote it, or the seed file.
    created = {}
    for row in store._all("SELECT session_id, payload_json FROM events WHERE kind = 'handoff_created' ORDER BY id"):
        created.setdefault(json.loads(row["payload_json"] or "{}").get("handoff_id"), row["session_id"])
    handoffs = [{**h, "title": title(h["reason_code"]), "contact_name": contacts.get(h["contact_id"], {}).get("name"),
                 "created_by": created.get(h["id"]) or "seed"}
                for h in store.list_handoffs()]
    cases = [case_summary(store, row["id"]) for row in store._all("SELECT id FROM cases ORDER BY id")]
    calendar = store._all("SELECT id, case_id, contact_id, at, status, replaced_by FROM callbacks ORDER BY at, id")
    for row in calendar:
        row["contact_name"] = contacts.get(row["contact_id"], {}).get("name")
    return {"store": str(store.path), "handoffs": handoffs, "cases": cases, "callbacks": calendar}


def handoff_detail(store: CaseStore, handoff_id: str) -> dict:
    h = store.get_handoff(handoff_id)
    if h is None:
        raise CaseStoreError("unknown_handoff")
    ctx = h["context"] or {}
    return {"handoff": {k: h[k] for k in ("id", "case_id", "contact_id", "reason_code", "status", "created_at",
                                          "resolved_at", "staff_id", "staff_question", "decision_text",
                                          "decision", "case_version")},
            "title": title(h["reason_code"]),
            "contact_name": seed_contacts().get(h["contact_id"], {}).get("name"),
            "crm_context": ctx.get("seed_not_reconfirmed") or {},
            "knowledge_ids": ctx.get("knowledge_ids") or [],
            "case": case_summary(store, h["case_id"]),
            "history": store.case_history(h["case_id"])}


def caller_case(store: CaseStore, contact_id: str) -> dict:
    case = store.open_case_for(contact_id)
    return {"contact_id": contact_id, "case": case_summary(store, case.id) if case else None}


def resolve(store: CaseStore, body) -> dict:
    if not isinstance(body, dict):
        raise CaseStoreError("expected_json_object")
    handoff = body.get("handoff")
    if not isinstance(handoff, str) or not HANDOFF_ID.fullmatch(handoff):
        raise CaseStoreError("unknown_handoff")
    staff = body.get("staff_id")
    text = body.get("text")
    docs = body.get("documents", [])
    if not isinstance(staff, str) or not 0 < len(staff.strip()) <= 40:
        raise CaseStoreError("invalid_staff_id")
    if not isinstance(text, str) or len(text) > MAX_DECISION_TEXT:
        raise CaseStoreError("invalid_decision")
    if not isinstance(docs, list) or len(docs) > MAX_DOCUMENTS or \
            not all(isinstance(d, str) and len(d) <= MAX_DOCUMENT for d in docs):
        raise CaseStoreError("invalid_decision")
    version = body.get("expected_version")
    decision = {"text": text, "documents": [d.strip() for d in docs if d.strip()],
                "callback_recommended": body.get("callback_recommended") is True}
    store.resolve_handoff(handoff, staff.strip(), decision, version if type(version) is int else None, now())
    return {"resolved": handoff}


def main(argv=None, stdin=sys.stdin) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    command = args[0] if args else ""
    try:
        if command == "reset" and len(args) == 1:
            reset_store()
            result = {"reset": True}
        else:
            store = open_store()
            try:
                if command == "overview" and len(args) == 1:
                    result = overview(store)
                elif command == "handoff" and len(args) == 2 and HANDOFF_ID.fullmatch(args[1]):
                    result = handoff_detail(store, args[1])
                elif command == "case" and len(args) == 2 and CONTACT_ID.fullmatch(args[1]):
                    result = caller_case(store, args[1])
                elif command == "resolve" and len(args) == 1:
                    raw = stdin.read(16 * 1024 + 1)
                    if len(raw) > 16 * 1024:
                        raise CaseStoreError("too_large")
                    try:
                        body = json.loads(raw)
                    except ValueError:
                        raise CaseStoreError("expected_json_object") from None
                    result = resolve(store, body)
                else:
                    raise CaseStoreError("unknown_command")
            finally:
                store.close()
    except CaseStoreError as err:
        print(json.dumps({"error": err.code, **{k: v for k, v in err.detail.items() if k == "current_version"}}))
        return 1
    print(json.dumps(result, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
