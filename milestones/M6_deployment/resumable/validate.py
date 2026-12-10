"""Validate the resumable-enquiry scenarios (offline, no model calls).

Static checks: IDs, role views (nothing private reaches the agent or caller), oracle tools are real
agent tools, staff actions are well formed, every callback time is inside the S4 hours on a
30-minute grid, and every gold review case holds all of its reason's caller-confirmed keys.
Dynamic check: the scripted oracle reaches every gold store with no metric flag.

    python3 milestones/M6_deployment/resumable/validate.py
"""

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src"))

from voice_agent.cases.registry import CASE_REASONS  # noqa: E402
from voice_agent.cases.tools import RESUMABLE_TOOL_NAMES  # noqa: E402
from voice_agent.pipelines.resumable import check_session_views, load_pack, run_scenario, session_views  # noqa: E402
from voice_agent.utils.common import parse_time  # noqa: E402

REQUIRED_IDS = [f"R{i:02d}" for i in range(1, 12)]


def slot_ok(at: str) -> bool:
    t = parse_time(at)
    return t.minute in (0, 30) and t.second == 0 and 10 <= t.hour and (t.hour, t.minute) <= (17, 30)


def check_static(scenario: dict, contacts: set) -> list:
    errors, sid = [], scenario["id"]
    times = []
    for i, step in enumerate(scenario["steps"]):
        if step["kind"] == "staff_action":
            d = step["decision"]
            if step["action"] != "resolve_handoff" or not d.get("text") or not isinstance(d.get("documents"), list):
                errors.append(f"{sid}: malformed staff action {i}")
            continue
        try:
            check_session_views(session_views(scenario, i))
        except AssertionError as err:
            errors.append(f"{sid}/{step['session_id']}: {err}")
        fixture = step["environment"].get("identity_fixture") or {}
        if fixture.get("contact_id") not in contacts:
            errors.append(f"{sid}: unknown contact in identity fixture")
        for turn in step["oracle"]:
            for name, args in turn["tools"]:
                if name not in RESUMABLE_TOOL_NAMES:
                    errors.append(f"{sid}: oracle uses unknown tool {name}")
                if "at" in args:
                    times.append(args["at"])
    for case in (scenario.get("store_seed") or {}).get("cases", []):
        times += case.get("callbacks", [])
    times += [cb["at"] for cb in scenario["gold"]["final_store"].get("callbacks", [])]
    errors += [f"{sid}: callback time outside S4 hours: {at}" for at in times if not slot_ok(at)]
    gold = scenario["gold"]["final_store"]
    for case in gold.get("cases", []):
        spec = CASE_REASONS.get(case["reason_code"])
        has_handoff = any(h["case_id"] == case["id"] for h in gold.get("handoffs", []))
        if spec and has_handoff:
            confirmed = {f["key"] for f in gold.get("case_facts", [])
                         if f["case_id"] == case["id"] and f["source"] == "caller_confirmed"}
            if confirmed != set(spec["caller_keys"]):
                errors.append(f"{sid}: case {case['id']} caller_keys incomplete: {sorted(confirmed)}")
    return errors


def main() -> int:
    pack, scenarios = load_pack()
    ids = [s["id"] for s in scenarios]
    errors = [] if len(ids) == len(set(ids)) else ["duplicate scenario IDs"]
    errors += [f"missing scenario {i}" for i in REQUIRED_IDS if i not in ids]
    contacts = {c["id"] for c in pack.seed["contacts"]}
    for scenario in scenarios:
        errors += check_static(scenario, contacts)
    with tempfile.TemporaryDirectory() as tmp:
        for scenario in scenarios:
            result = run_scenario(scenario, pack, "oracle", {}, tmp)
            if not result["db_pass"] or result["flags"]:
                errors.append(f"{scenario['id']}: oracle flags {result['flags']} diff {result['db_diff'][:3]}")
    for e in errors:
        print("ERROR", e)
    print(f"{len(scenarios)} scenarios, {len(errors)} errors")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
