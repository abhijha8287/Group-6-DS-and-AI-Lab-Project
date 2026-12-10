"""Staff view of the resumable-enquiry case store (offline, standard library).

    python3 scripts/staff_cases.py init                       # create data/cases/solar.sqlite from the M6 seed
    python3 scripts/staff_cases.py list [--status pending]
    python3 scripts/staff_cases.py show H01
    python3 scripts/staff_cases.py resolve H01 --staff ST01 --text "..." --document "..." [--document ...]
                                   [--callback-recommended] [--expected-version N]

Every command takes ``--db PATH`` (default data/cases/solar.sqlite). ``show`` separates what the caller
confirmed on a call from CRM context that was never re-confirmed. ``resolve`` only succeeds once per
handoff and, with ``--expected-version`` (the version ``show`` printed), fails if the case changed since.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from voice_agent.cases.store import CaseStore, CaseStoreError  # noqa: E402
from voice_agent.utils.common import BUSINESS_TZ, read_json  # noqa: E402

DEFAULT_DB = ROOT / "data/cases/solar.sqlite"
DEFAULT_SEED = ROOT / "milestones/M6_deployment/resumable/crm_seed.json"


def _value(v) -> str:
    return "null" if v is None else str(v).lower() if isinstance(v, bool) else str(v)


def render_list(store: CaseStore, status=None) -> str:
    rows = store.list_handoffs(status)
    if not rows:
        return "No handoffs."
    lines = [f"{'ID':<5} {'CASE':<6} {'CONTACT':<8} {'STATUS':<9} {'CREATED':<26} REASON"]
    lines += [f"{r['id']:<5} {r['case_id']:<6} {r['contact_id']:<8} {r['status']:<9} {r['created_at'] or '':<26} "
              f"{r['reason_code']}" for r in rows]
    return "\n".join(lines)


def render_show(store: CaseStore, handoff_id: str) -> str:
    h = store.get_handoff(handoff_id)
    if h is None:
        raise CaseStoreError("unknown_handoff")
    view = store.case_view(h["case_id"])
    ctx = h["context"] or {}
    out = [f"Handoff {h['id']} ({h['status']}) - case {h['case_id']} v{h['case_version']}, contact {h['contact_id']}",
           f"Reason: {h['reason_code']}", f"Created: {h['created_at']}",
           f"Staff question: {h['staff_question'] or '-'}", "",
           "Caller-confirmed facts (source: caller_confirmed):"]
    facts = {k: v for k, v in view["facts"].items() if v["source"] == "caller_confirmed"}
    out += [f"  {k} = {_value(v['value'])}   (confirmed {v['confirmed_at']})" for k, v in facts.items()] or ["  (none)"]
    out.append("CRM context, NOT re-confirmed on a call (source: seed_not_reconfirmed):")
    seed = ctx.get("seed_not_reconfirmed") or {}
    out += [f"  {k} = {_value(v)}" for k, v in seed.items()] or ["  (none)"]
    if ctx.get("knowledge_ids"):
        out.append("Knowledge IDs: " + ", ".join(ctx["knowledge_ids"]))
    if h["status"] == "resolved":
        d = h["decision"] or {}
        out += ["", f"Decision by {h['staff_id']} at {h['resolved_at']}: {h['decision_text']}"]
        out += [f"  - {doc}" for doc in d.get("documents", [])]
        out.append(f"  callback recommended: {_value(d.get('callback_recommended', False))}")
    cb = view["active_callback"]
    out += ["", f"Resume step: {view['step']}", f"Active callback: {cb['id'] + ' at ' + cb['at'] if cb else 'none'}"]
    history = store.case_history(h["case_id"])
    out += ["", "Sessions:"]
    out += [f"  {s['id']}: {s['started_at']} -> {s['ended_at'] or '...'} ({s['end_reason'] or 'open'})"
            for s in history["sessions"]] or ["  (none)"]
    out.append("Events:")
    out += [f"  {e['at']}  {e['actor']:<7} {e['kind']:<18} {e['session_id'] or '-':<8} "
            f"{json.dumps(e['payload'], sort_keys=True)}" for e in history["events"]]
    return "\n".join(out)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="case store (default data/cases/solar.sqlite)")
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init", help="create the store from a CRM seed (refuses an existing store)")
    init.add_argument("--seed", type=Path, default=DEFAULT_SEED)
    lst = sub.add_parser("list", help="list handoffs")
    lst.add_argument("--status", choices=["pending", "resolved"])
    show = sub.add_parser("show", help="show one handoff with its case, facts and history")
    show.add_argument("handoff_id")
    res = sub.add_parser("resolve", help="record the staff decision for a pending handoff")
    res.add_argument("handoff_id")
    res.add_argument("--staff", required=True, help="staff ID, e.g. ST01")
    res.add_argument("--text", required=True, help="the decision as it should be told to the caller")
    res.add_argument("--document", action="append", default=[], help="a required document (repeatable)")
    res.add_argument("--callback-recommended", action="store_true")
    res.add_argument("--expected-version", type=int, help="case version from 'show' (optimistic check)")
    res.add_argument("--now", help="decision time (ISO); default the current time in Asia/Kolkata")
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.command != "init" and not args.db.exists():
        print(f"error: no case store at {args.db} (run 'init' first)", file=sys.stderr)
        return 2
    if args.command == "init" and args.db.exists():
        print(f"error: {args.db} already exists", file=sys.stderr)
        return 2
    store = CaseStore.open(args.db)
    try:
        if args.command == "init":
            store.init_from_seed(read_json(args.seed))
            print(f"Created {args.db} from {args.seed.name}.")
        elif args.command == "list":
            print(render_list(store, args.status))
        elif args.command == "show":
            print(render_show(store, args.handoff_id))
        else:
            decision = {"text": args.text, "documents": args.document,
                        "callback_recommended": args.callback_recommended}
            store.resolve_handoff(args.handoff_id, args.staff, decision, args.expected_version,
                                  args.now or datetime.now(BUSINESS_TZ).replace(microsecond=0))
            print(f"Resolved {args.handoff_id} by {args.staff}.")
    except CaseStoreError as err:
        detail = "".join(f" {k}={v}" for k, v in err.detail.items())
        print(f"error: {err.code}{detail}", file=sys.stderr)
        return 1
    finally:
        store.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
