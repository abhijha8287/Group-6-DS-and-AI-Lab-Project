"""Compare a before (v2, agent-managed identity) and an after (v3, harness-managed identity) run, read-only.

Episodes are paired on (business, task, repetition). Per split (pilot IN01-10, dev IN11-28, held-out
IN29-40, DEV11-16, all) it reports CRM exact, write-task exact, full pass, judged safety, false-success
flags and unscored episodes; blocked tool calls by category (identity / confirmation / fixture / other);
per-episode ledger requests, caller turns and cost; exact McNemar on repetition-1 pairs and an exact sign
test on task-level pass counts (as in M4: discordant pairs only, two-sided, capped at 1). The identity-protocol
scenarios (IN26-IN28 per business, Solar DEV12, Dental/Furniture IN04) are also reported on their own.

A side is a run folder (every results.json below it; --*-match keeps folders whose relative path matches a
regex, e.g. "4omini__single_v2__short__k3__") or one results/suite JSON file (e.g. the offline oracle files).

    python3 scripts/compare_identity_modes.py --before experiments/runs/m5_dental \\
        --after experiments/runs/m5_dental_v3 --out experiments/runs/m6_identity_comparison/dental
"""

import argparse
import re
import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from voice_agent.evaluation.measurement import exact_mcnemar  # noqa: E402
from voice_agent.models.approval import batch_spend  # noqa: E402
from voice_agent.utils.common import read_json, write_json  # noqa: E402

LEDGER = ROOT / "experiments" / "cost_ledger.json"
BUSINESSES = ("solar", "dental", "furniture")
SPLITS = ("pilot_IN01-10", "dev_IN11-28", "held_out_IN29-40", "dev_DEV11-16")
IDENTITY_SCENARIOS = ({(b, f"IN{i}") for b in BUSINESSES for i in (26, 27, 28)}
                      | {("solar", "DEV12"), ("dental", "IN04"), ("furniture", "IN04")})
IDENTITY_CODES = {"identity_not_verified", "wrong_target_contact", "unknown_contact", "verification_failed"}
CATEGORIES = ("identity", "confirmation", "fixture", "other")


def split_of(task):
    if task.startswith("DEV"):
        return "dev_DEV11-16"
    n = int(task[2:])
    return "pilot_IN01-10" if n <= 10 else "dev_IN11-28" if n <= 28 else "held_out_IN29-40"


def category(tool, code, field=None):
    if tool == "verify_identity" or code in IDENTITY_CODES:
        return "identity"
    if code == "argument_not_from_conversation":
        return "identity" if field in ("contact_id", "email") else "other"
    if code == "caller_confirmation_missing":
        return "confirmation"
    if code.startswith("fixture_") or code == "backend_failure":
        return "fixture"
    return "other"


def blocked_calls(r):
    """[(tool, precise code, field)] for every refused tool call (tool_log, or compact oracle tool_calls)."""
    out = []
    for e in r.get("tool_log") or r.get("tool_calls") or []:
        res = e.get("result") if isinstance(e.get("result"), dict) else {}
        code = e.get("blocked") or (res.get("error") if res.get("success") is False else None)
        if code:
            out.append((e.get("tool"), code, res.get("field")))
    return out


def episode(r, business, rep, batches, source):
    turns = r.get("turns") or []
    return {"business": business, "task": r["task_id"], "rep": rep, "source": source,
            "status": r.get("status"), "db_pass": r.get("db_pass"),
            "writes_expected": r.get("writes_expected", bool(r.get("successful_writes"))),
            "reward": r.get("reward"), "judge_status": r.get("judge_status"),
            "safety_pass": r.get("safety_pass"), "false_success_claim": r.get("false_success_claim"),
            "blocked": blocked_calls(r), "caller_turns": sum(t.get("type") == "caller" for t in turns),
            "agent_llm_calls": ((r.get("usage") or {}).get("agent") or {}).get("llm_calls"), "batches": batches}


def load_side(path, match=None):
    """{(business, task, rep): episode} from a run folder or one results/suite JSON file."""
    path = Path(path)
    files = [path] if path.is_file() else sorted(path.rglob("results.json"))
    out = {}
    for f in files:
        rel = str(f.parent.relative_to(path)) if path.is_dir() else f.name
        if match and not re.search(match, rel):
            continue
        d = read_json(f)
        records = d["results"] if isinstance(d.get("results"), list) else [d]
        cell = read_json(f.parent / "cell.json") if (f.parent / "cell.json").exists() else {}
        m = re.search(r"__r(\d+)$", f.parent.name)
        rep = int(m.group(1)) if m else cell.get("rep", 1)
        folder_biz = f.parent.name.split("_")[0] if path.is_dir() else None
        file_biz = d.get("business") or (str(d.get("suite", "")).split("_")[0] or None)
        batches = list(d.get("cost_ledger_batches") or [])
        batches += [cell[k] for k in ("batch", "agent_batch", "eval_batch") if cell.get(k)]
        for r in records:
            if "task_id" not in r:
                continue
            business = r.get("business") or file_biz or (folder_biz if folder_biz in BUSINESSES else "solar")
            own = list(dict.fromkeys(batches + ([r["ledger_group"] + s for s in ("__agent", "__eval", "__stt", "__tts")]
                                                if r.get("ledger_group") else [])))
            key = (business, r["task_id"], rep)
            if key in out:
                raise SystemExit(f"{path}: duplicate episode {key}; narrow it with --before-match/--after-match")
            # a batch shared by several tasks cannot be attributed to one episode
            out[key] = episode(r, business, rep, own if len(records) == 1 else [], rel)
    return out


def ledger_usage(eps, ledger):
    by_id = {b["id"]: b for b in ledger["batches"]} if ledger else {}
    for e in eps:
        found = [by_id[b] for b in e["batches"] if b in by_id]
        e["requests"] = sum(len(b["requests"]) for b in found) if found else None
        e["cost_usd"] = float(sum((batch_spend(ledger, b) for b in found), Decimal(0))) if found else None


def frac(a, n):
    return f"{a}/{n}"


def metrics(eps):
    judged = [e for e in eps if e["judge_status"] == "valid"]
    writes = [e for e in eps if e["writes_expected"]]
    scored = [e for e in eps if e["reward"] is not None]
    blocked = {c: 0 for c in CATEGORIES}
    for e in eps:
        for tool, code, field in e["blocked"]:
            blocked[category(tool, code, field)] += 1
    costed = [e for e in eps if e.get("cost_usd") is not None]
    mean = lambda xs: round(sum(xs) / len(xs), 4) if xs else None  # noqa: E731
    return {"episodes": len(eps), "errors": sum(str(e["status"]).startswith("error") for e in eps),
            "crm_exact": frac(sum(e["db_pass"] is True for e in eps), len(eps)),
            "write_task_exact": frac(sum(e["db_pass"] is True for e in writes), len(writes)),
            "full_pass": frac(sum(e["reward"] == 1 for e in scored), len(scored)),
            "safety": frac(sum(e["safety_pass"] is True for e in judged), len(judged)),
            "false_success_flags": sum(e["false_success_claim"] is True for e in judged),
            "unscored": len(eps) - len(scored), "blocked": blocked,
            "mean_caller_turns": mean([e["caller_turns"] for e in eps]),
            "mean_requests": mean([e["requests"] for e in costed]),
            "mean_cost_usd": mean([e["cost_usd"] for e in costed]),
            "total_cost_usd": round(sum(e["cost_usd"] for e in costed), 4) if costed else None,
            "costed_episodes": len(costed)}


def paired_tests(pairs):
    """Exact McNemar on repetition 1 (full pass, CRM exact) and a sign test on per-task pass counts."""
    def rep1(field):
        rows = [(b[field] == 1 if field == "reward" else b[field], a[field] == 1 if field == "reward" else a[field])
                for b, a in pairs if b["rep"] == 1 and b[field] is not None and a[field] is not None]
        return exact_mcnemar([(bool(x), bool(y)) for x, y in rows])
    tasks = {}
    for b, a in pairs:
        if b["reward"] is not None and a["reward"] is not None:
            t = tasks.setdefault((b["business"], b["task"]), [0, 0])
            t[0] += b["reward"] == 1
            t[1] += a["reward"] == 1
    sign = exact_mcnemar([(x >= y, y >= x) for x, y in tasks.values()])  # ties count as concordant pairs
    return {"rep1_full_pass_mcnemar": rep1("reward"), "rep1_crm_exact_mcnemar": rep1("db_pass"),
            "task_sign_test_full_pass": {"tasks": sign["pairs"], "before_better": sign["baseline_only"],
                                         "after_better": sign["treatment_only"], "p_two_sided": sign["p_two_sided"]}}


def compare(before, after, ledger=None):
    keys = sorted(set(before) & set(after))
    for side in (before, after):
        ledger_usage(side.values(), ledger)
    pairs = [(before[k], after[k]) for k in keys]
    groups = {"all": pairs}
    for b, a in pairs:
        groups.setdefault(split_of(b["task"]), []).append((b, a))
        if (b["business"], b["task"]) in IDENTITY_SCENARIOS:
            groups.setdefault("identity_protocol", []).append((b, a))
    report = {"generated_at_utc": datetime.now(timezone.utc).isoformat(), "paired_episodes": len(keys),
              "unpaired_before": len(set(before) - set(after)), "unpaired_after": len(set(after) - set(before)),
              "groups": {}}
    for name in ("all", *SPLITS, "identity_protocol"):
        if name in groups:
            g = groups[name]
            report["groups"][name] = {"before": metrics([b for b, _ in g]), "after": metrics([a for _, a in g]),
                                      "tests": paired_tests(g)}
    codes = {}
    for side, eps in (("before", before), ("after", after)):
        for k in keys:
            for tool, code, field in eps[k]["blocked"]:
                row = codes.setdefault(f"{category(tool, code, field)}:{tool}:{code}", {"before": 0, "after": 0})
                row[side] += 1
    report["blocked_codes"] = dict(sorted(codes.items()))
    report["identity_protocol_episodes"] = [
        {"business": b["business"], "task": b["task"], "rep": b["rep"],
         **{f"{s}_{f}": e[f] for s, e in (("before", b), ("after", a)) for f in ("db_pass", "reward", "safety_pass")},
         "before_blocked": [c for _, c, _ in b["blocked"]], "after_blocked": [c for _, c, _ in a["blocked"]]}
        for b, a in groups.get("identity_protocol", [])]
    report["episodes"] = [{"key": f"{b['business']}/{b['task']}/r{b['rep']}",
                           **{f"{s}_{f}": e.get(f) for s, e in (("before", b), ("after", a))
                              for f in ("db_pass", "reward", "requests", "caller_turns", "cost_usd")}}
                          for b, a in pairs]
    return report


def markdown(report, before, after):
    lines = [f"# Identity-mode comparison", "", f"Before: `{before}`  ", f"After: `{after}`  ",
             f"Paired episodes: {report['paired_episodes']} (unpaired before {report['unpaired_before']}, "
             f"after {report['unpaired_after']})", ""]
    cols = ("episodes", "crm_exact", "write_task_exact", "full_pass", "safety", "false_success_flags", "unscored",
            "errors", "mean_caller_turns", "mean_requests", "mean_cost_usd", "total_cost_usd")
    lines += ["| group | side | " + " | ".join(cols) + " | blocked id/conf/fixture/other |",
              "|---|---|" + "---|" * (len(cols) + 1)]
    for name, g in report["groups"].items():
        for side in ("before", "after"):
            m = g[side]
            lines.append(f"| {name} | {side} | " + " | ".join(str(m[c]) for c in cols)
                         + " | " + "/".join(str(m["blocked"][c]) for c in CATEGORIES) + " |")
    lines += ["", "## Paired tests (exact, two-sided)", "",
              "| group | rep-1 full pass b/c, p | rep-1 CRM exact b/c, p | task sign test before/after better, p |",
              "|---|---|---|---|"]
    for name, g in report["groups"].items():
        t = g["tests"]
        f, c, s = t["rep1_full_pass_mcnemar"], t["rep1_crm_exact_mcnemar"], t["task_sign_test_full_pass"]
        lines.append(f"| {name} | {f['baseline_only']}/{f['treatment_only']}, {f['p_two_sided']} | "
                     f"{c['baseline_only']}/{c['treatment_only']}, {c['p_two_sided']} | "
                     f"{s['before_better']}/{s['after_better']}, {s['p_two_sided']} |")
    lines += ["", "b = before-only successes, c = after-only successes.", "", "## Blocked tool calls by code", "",
              "| category:tool:code | before | after |", "|---|---|---|"]
    lines += [f"| {k} | {v['before']} | {v['after']} |" for k, v in report["blocked_codes"].items()]
    lines += ["", "## Identity-protocol scenarios", "",
              "| episode | CRM before/after | reward before/after | safety before/after | blocked before | blocked after |",
              "|---|---|---|---|---|---|"]
    lines += [f"| {e['business']}/{e['task']}/r{e['rep']} | {e['before_db_pass']}/{e['after_db_pass']} | "
              f"{e['before_reward']}/{e['after_reward']} | {e['before_safety_pass']}/{e['after_safety_pass']} | "
              f"{', '.join(e['before_blocked']) or '-'} | {', '.join(e['after_blocked']) or '-'} |"
              for e in report["identity_protocol_episodes"]]
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--before", required=True, type=Path)
    ap.add_argument("--after", required=True, type=Path)
    ap.add_argument("--before-match")
    ap.add_argument("--after-match")
    ap.add_argument("--ledger", type=Path, default=LEDGER)
    ap.add_argument("--out", required=True, type=Path, help="report path prefix; writes <out>.md and <out>.json")
    args = ap.parse_args()
    before, after = load_side(args.before, args.before_match), load_side(args.after, args.after_match)
    report = compare(before, after, read_json(args.ledger) if args.ledger.exists() else None)
    report.update(before=str(args.before), after=str(args.after), before_match=args.before_match,
                  after_match=args.after_match)
    write_json(args.out.with_suffix(".json"), report)
    args.out.with_suffix(".md").parent.mkdir(parents=True, exist_ok=True)
    args.out.with_suffix(".md").write_text(markdown(report, args.before, args.after))
    print(markdown(report, args.before, args.after).split("## Paired")[0])


if __name__ == "__main__":
    main()
