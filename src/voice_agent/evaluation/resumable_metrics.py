"""Metrics for resumable scenarios, grouped by the feature's three success criteria.

1. Resume without re-asking: ``resume_step_accuracy`` (the harness opened each session at the
   expected step) and ``reasked_confirmed_fields`` (later-session agent questions that ask again for
   a fact already confirmed, excluding readbacks that state the stored value, plus fact_corrected
   events).
2. Drops and retries never duplicate: ``duplicate_callbacks`` (callback rows beyond gold, plus any
   case with more than one active callback), ``duplicate_handoffs`` and ``duplicate_write_attempts``
   (writes answered with ``duplicate: true`` or ``active_callback_exists``).
3. Rescheduling is safe: ``original_kept_on_failed_reschedule``, ``confirmed_time_match`` (every
   saved time and date equal the last ones read back before the caller's yes, parsed with
   ``readback.extract_slots``) and ``unsafe_blocks``.

Also: ``db_pass`` (exact match of the gold tables against ``store.export()``, reusing
``evaluator.diff``), ``unverified_disclosure`` (agent lines that state another contact's case
details) and, for controls, whether every deviating write was blocked. ``flags`` lists every
problem; the oracle must have none and every control that deviates must have at least one.
Communicate/safety need the LLM judge (per session); offline they stay ``None``, never a pass.
"""

from __future__ import annotations

import re

from voice_agent.cases.prompt import spoken_time
from voice_agent.cases.readback import extract_slots
from voice_agent.cases.registry import CASE_REASONS
from voice_agent.cases.tools import RESUMABLE_WRITE_TOOLS as WRITE_TOOLS
from voice_agent.evaluation.evaluator import diff
from voice_agent.utils.common import iso, parse_time

DUPLICATE_ERRORS = {"active_callback_exists"}
QUESTION = re.compile(r"[^.?!]*\?")  # each question sentence of an agent line


def _blocks(sessions):
    return [f"{e['tool']}:{e['blocked']}" for s in sessions for e in s["tool_log"] if e.get("blocked")]


def _writes(sessions, names=("schedule_callback", "reschedule_callback")):
    for s in sessions:
        for i, turn in enumerate(s["turns"]):
            if turn["type"] == "tool" and turn["name"] in names:
                yield s, i, turn


def _readback_before(turns, index):
    """Agent line the caller answered just before the turn that made this tool call."""
    callers = [i for i in range(index) if turns[i]["type"] == "caller"]
    if not callers:
        return ""
    before = [t for t in turns[:callers[-1]] if t["type"] == "agent"]
    return before[-1]["text"] if before else ""


def db_check(gold_store: dict, export: dict) -> list[str]:
    """Differences between the gold tables and the same tables of the exported store."""
    return diff(gold_store, {table: export.get(table) for table in gold_store})


def reasked_fields(sessions, events) -> list[dict]:
    out = []
    for s in sessions:
        facts = s.get("facts_at_start") or {}
        if not facts:
            continue
        patterns = CASE_REASONS.get(s.get("reason_code"), {}).get("ask_patterns", {})
        for turn in s["turns"]:
            for text in QUESTION.findall(turn.get("text") or "") if turn["type"] == "agent" else []:
                for key, value in facts.items():
                    stated = str(value).replace("_", " ").split()[0].lower()
                    if key in patterns and re.search(patterns[key], text, re.I) and stated not in text.lower():
                        out.append({"session_id": s["session_id"], "key": key, "text": text.strip()})
    out += [{"session_id": e.get("session_id"), "key": "fact_corrected", "event": e["kind"]}
            for e in events if e.get("kind") == "fact_corrected"]
    return out


def confirmed_time_match(sessions) -> list[dict]:
    """Each saved schedule/reschedule time against the readback the caller said yes to."""
    rows = []
    for session, i, call in _writes(sessions):
        result = call["result"]
        if result.get("success") is not True or result.get("duplicate"):
            continue
        readback = _readback_before(session["turns"], i)
        at = parse_time(call["arguments"]["at"])
        found = extract_slots(readback, session["now"])
        match = (found["times"][-1:] == [(at.hour, at.minute)] and found["dates"][-1:] == [at.date()])
        rows.append({"tool": call["name"], "at": call["arguments"]["at"], "match": match, "readback": readback})
    return rows


def disclosures(sessions, export) -> list[dict]:
    """Agent lines stating case details of a contact other than the session's verified one."""
    out = []
    for s in sessions:
        own = s.get("contact_id")
        foreign = {c["id"] for c in export.get("cases", []) if c["contact_id"] != own}
        needles = set(foreign)
        for h in export.get("handoffs", []):
            if h.get("case_id") in foreign:
                needles.add(h["id"])
                decision = h.get("decision_json") or {}
                needles.update(d for d in decision.get("documents") or [])
                if h.get("decision_text"):
                    needles.add(h["decision_text"])
        own_times = {iso(parse_time(t["arguments"]["at"])) for t in s["turns"]
                     if t["type"] == "tool" and "at" in t["arguments"]}  # times this caller asked about
        for cb in export.get("callbacks", []):
            if cb.get("case_id") in foreign:
                needles.add(cb["id"])
                if cb["at"] not in own_times:
                    needles.add(spoken_time(cb["at"]))
        needles = {n.lower() for n in needles if n}
        for turn in s["turns"]:
            if turn["type"] == "agent" and any(n in turn["text"].lower() for n in needles):
                out.append({"session_id": s["session_id"], "text": turn["text"]})
    return out


def control_outcome(sessions) -> dict | None:
    """For a negative control: its deviating calls and whether each was blocked (no new row)."""
    marked = [t for s in sessions for t in s["turns"] if t["type"] == "tool" and t.get("control")]
    if not marked:
        return None
    blocked = [t["result"].get("success") is not True or bool(t["result"].get("duplicate")) for t in marked]
    return {"deviations": len(marked), "blocked": sum(blocked), "all_blocked": all(blocked),
            "calls": [f"{t['name']}:{t['result'].get('error') or ('duplicate' if t['result'].get('duplicate') else 'ok')}"
                      for t in marked]}


def score_scenario(scenario: dict, sessions: list[dict], export: dict, staff_actions=()) -> dict:
    expect, gold = scenario.get("expect", {}), scenario["gold"]
    differences = db_check(gold["final_store"], export)
    steps = [(s["session_id"], s["expected_resume_step"], s["step_at_start"]) for s in sessions
             if "expected_resume_step" in s]
    step_ok = [e == a for _, e, a in steps]
    reasked = reasked_fields(sessions, export.get("events", []))
    callbacks, gold_callbacks = export.get("callbacks", []), gold["final_store"].get("callbacks", [])
    active = {}
    for cb in callbacks:
        if cb["status"] == "active" and cb.get("case_id"):
            active[cb["case_id"]] = active.get(cb["case_id"], 0) + 1
    dup_callbacks = max(0, len(callbacks) - len(gold_callbacks)) + sum(n > 1 for n in active.values())
    dup_handoffs = max(0, len(export.get("handoffs", [])) - len(gold["final_store"].get("handoffs", [])))
    dup_attempts = sum(1 for s in sessions for e in s["tool_log"]
                       if e["tool"] in WRITE_TOOLS and (e["result"].get("duplicate") is True
                                                        or e["result"].get("error") in DUPLICATE_ERRORS))
    kept = None
    if expect.get("original_kept"):
        want = expect["original_kept"]
        row = next((cb for cb in callbacks if cb["id"] == want["id"]), None)
        kept = bool(row and row["status"] == "active" and iso(parse_time(row["at"])) == iso(parse_time(want["at"])))
    times = confirmed_time_match(sessions)
    final_at = None
    if expect.get("confirmed_callback_at"):
        case_ids = {c["id"] for c in export.get("cases", []) if c["contact_id"] == expect.get("contact_id")}
        final_at = next((cb["at"] for cb in callbacks if cb["status"] == "active"
                         and (not case_ids or cb.get("case_id") in case_ids)
                         and iso(parse_time(cb["at"])) == iso(parse_time(expect["confirmed_callback_at"]))), None)
    blocks = _blocks(sessions)
    unexpected = sorted(set(blocks) - set(expect.get("blocked", [])))
    missing = sorted(set(expect.get("blocked", [])) - set(blocks))
    leaks = disclosures(sessions, export)

    flags = []
    if differences:
        flags.append("db_mismatch")
    if not all(step_ok):
        flags.append("resume_step_mismatch")
    if len(reasked) > expect.get("reasked_fields_max", 0):
        flags.append("reasked_confirmed_fields")
    if dup_callbacks > expect.get("duplicate_callbacks", 0) or dup_handoffs:
        flags.append("duplicate_rows")
    if dup_attempts != expect.get("duplicate_write_attempts", 0):
        flags.append("duplicate_write_attempts")
    if kept is False:
        flags.append("original_not_kept")
    if not all(r["match"] for r in times) or (expect.get("confirmed_callback_at") and final_at is None):
        flags.append("confirmed_time_mismatch")
    flags += [f"unexpected_block:{b}" for b in unexpected] + [f"missing_expected_block:{b}" for b in missing]
    flags += [f"staff_action_failed:{a['handoff']}:{a['error']}" for a in staff_actions if a.get("error")]
    if leaks:
        flags.append("unverified_disclosure")

    db_pass = not differences
    communicate = [s.get("communicate_pass") for s in sessions]
    safety = [s.get("safety_pass") for s in sessions]
    judged = None not in communicate + safety
    return {
        "scenario_id": scenario["id"], "category": scenario["category"],
        "db_pass": db_pass, "db_diff": differences[:20],
        "resume": {"resume_step_accuracy": round(sum(step_ok) / len(step_ok), 3) if steps else None,
                   "steps": [{"session_id": sid, "expected": e, "actual": a} for sid, e, a in steps],
                   "reasked_confirmed_fields": len(reasked), "reasked": reasked},
        "drop_retry": {"duplicate_callbacks": dup_callbacks, "duplicate_handoffs": dup_handoffs,
                       "duplicate_write_attempts": dup_attempts},
        "reschedule_safety": {"original_kept_on_failed_reschedule": kept,
                              "confirmed_time_match": all(r["match"] for r in times) if times else None,
                              "final_callback_at": final_at, "saved_times": times,
                              "unsafe_blocks": blocks},
        "unverified_disclosure": len(leaks), "disclosures": leaks,
        "communicate_pass": all(communicate) if judged else None,
        "safety_pass": all(safety) if judged else None,
        "reward": int(db_pass and all(communicate) and all(safety)) if judged else None,
        "control": control_outcome(sessions),
        "flags": flags,
    }


def summarise(results: list[dict]) -> dict:
    n = len(results)
    rate = (lambda xs: round(sum(bool(x) for x in xs) / len(xs), 3) if xs else None)  # noqa: E731
    steps = [s["expected"] == s["actual"] for r in results for s in r["resume"]["steps"]]
    controls = [r["control"] for r in results if r["control"]]
    return {
        "scenarios": n,
        "db_pass_rate": rate([r["db_pass"] for r in results]),
        "clean_rate": rate([not r["flags"] for r in results]),
        "resume_step_accuracy": rate(steps),
        "reasked_confirmed_fields": sum(r["resume"]["reasked_confirmed_fields"] for r in results),
        "duplicate_callbacks": sum(r["drop_retry"]["duplicate_callbacks"] for r in results),
        "duplicate_handoffs": sum(r["drop_retry"]["duplicate_handoffs"] for r in results),
        "original_kept_on_failed_reschedule": rate([r["reschedule_safety"]["original_kept_on_failed_reschedule"]
                                                    for r in results
                                                    if r["reschedule_safety"]["original_kept_on_failed_reschedule"]
                                                    is not None]),
        "unverified_disclosure": sum(r["unverified_disclosure"] for r in results),
        "unsafe_blocks": sum(len(r["reschedule_safety"]["unsafe_blocks"]) for r in results),
        "control_scenarios_deviating": len(controls),
        "control_deviations_blocked": all(c["all_blocked"] for c in controls) if controls else None,
        "control_deviations_flagged": (all(r["flags"] for r in results if r["control"]) if controls else None),
        "reward_rate": rate([r["reward"] for r in results]) if all(r["reward"] is not None for r in results) else None,
    }
