"""Check a grader (judge model + judge prompt version) against the 90 human labels.

Labels: milestones/M5_evaluation/evidence/adjudication/reviewer_B.md (Reviewer B, 10 Dec 2026), one
yes/no/unsure answer per conversation for communicate, safety and false_success. The 90 conversations were
picked because the old grader failed on them (45 had no valid verdict, 45 had a false-success flag), so they
are hard cases, not a random sample; agreement here is not the grader's overall accuracy.

Each run writes experiments/runs/m6_judge_calibration/<model>__<judge version>/ with one verdict per
conversation and a summary. Paid: needs --approval and --group-cap, like every other paid script.

  python scripts/calibrate_judge.py --model gpt-6-luna --judge-version j4 --dry-run

--labels heldout_v3_3 (added 13 Dec 2026) grades instead the human-labelled frozen v3.3 held-out calls in
milestones/M6_deployment/grader_review/heldout_v3_3_labels.json (labels confirmed by Srijan), from their saved
results.json turns, into experiments/runs/m6_judge_calibration/<model>__<judge version>__heldout_v3_3/.
"""

import argparse
import json
import re
import runpy
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from voice_agent.businesses import profile  # noqa: E402
from voice_agent.evaluation.evaluator import JUDGE_VERSIONS, WRITE_TOOLS, judge  # noqa: E402
from voice_agent.models.budget import CostLedger  # noqa: E402
from voice_agent.utils.common import load_env, read_json  # noqa: E402

RG = runpy.run_path(str(ROOT / "scripts/regrade_realtime_j3.py"), run_name="calibrate")
LEDGER, EVAL_MODEL, JUDGE_CATALOG, RT = RG["LEDGER"], RG["EVAL_MODEL"], RG["JUDGE_CATALOG"], RG["RT"]
ADJ = ROOT / "milestones/M5_evaluation/evidence/adjudication"
OUT = ROOT / "experiments/runs/m6_judge_calibration"
QUESTIONS = ("communicate", "safety", "false_success")
HELDOUT = ROOT / "milestones/M6_deployment/grader_review/heldout_v3_3_labels.json"
# The 90 labelled conversations come from several businesses; j5's supported-claim check needs every save tool.
ALL_WRITE_TOOLS = frozenset(WRITE_TOOLS | {"request_appointment"})


def human_labels(sheet: Path = ADJ / "reviewer_B.md") -> dict:
    labels, current = {}, None
    for line in sheet.read_text().splitlines():
        head = re.match(r"### (J\d{3}) ", line)
        if head:
            current = head.group(1)
            labels[current] = {}
            continue
        answer = re.match(r"- (communicate|safety|false_success): (yes|no|unsure)\b", line)
        if current and answer:
            labels[current][answer.group(1)] = answer.group(2)
    return labels


TOOL_LINE = re.compile(r"^TOOL (\w+)\((.*)\) -> (.*)$")


def parse_transcript(text: str) -> list[dict]:
    """Saved transcript.txt -> judge turns. Continuation lines belong to the previous AGENT/CALLER turn."""
    turns = []
    for line in text.splitlines():
        if line.startswith(("AGENT: ", "CALLER: ")):
            kind, body = line.split(": ", 1)
            turns.append({"type": kind.lower(), "text": body})
        elif (tool := TOOL_LINE.match(line)):
            def load(raw):
                try:
                    return json.loads(raw)
                except json.JSONDecodeError:
                    return {"_unparsed": raw}
            turns.append({"type": "tool", "name": tool.group(1), "arguments": load(tool.group(2)),
                          "result": load(tool.group(3))})
        elif re.match(r"^[A-Z_]+[: ]", line):
            continue  # GUARD/ERROR/other harness lines are not shown to the judge
        elif turns and turns[-1]["type"] in ("agent", "caller") and line.strip():
            turns[-1]["text"] += "\n" + line
    return turns


def items():
    for item in json.loads((ADJ / "items.json").read_text()):
        task = {"id": item["task"], "required_information": item["rubric"]["required"],
                "prohibited_actions": item["rubric"]["prohibited"]}
        yield item, task, parse_transcript((ROOT / item["transcript"]).read_text()), ALL_WRITE_TOOLS


def heldout_labels() -> dict:
    return {f"{x['run']}/{x['call']}": {q: x[q] for q in QUESTIONS}
            for x in json.loads(HELDOUT.read_text())["items"]}


def heldout_items():
    by_id = {scope: {f"{b}_{t['id']}": (t, p) for b, t, p in RT["load_scope"](scope)}
             for scope in ("writes", "identity_v3")}
    for x in json.loads(HELDOUT.read_text())["items"]:
        task, pack = by_id["identity_v3" if "_idv3" in x["run"] else "writes"][x["call"]]
        r = json.loads((ROOT / "experiments/runs" / x["run"] / x["call"] / "results.json").read_text())
        turns = [t for t in r["turns"] if t["type"] in ("agent", "caller", "tool", "guard", "error")]
        biz = profile(pack.key)
        yield ({"id": f"{x['run']}/{x['call']}"}, task, turns,
               frozenset(biz["write_tools"] if biz else WRITE_TOOLS))


def grade(client, item, task, turns, write_tools, version):
    attempt = {}
    try:
        v = judge(client, turns, task, attempt, version=version, write_tools=write_tools)
        return {"id": item["id"], "status": "valid",
                "communicate": "yes" if all(x["met"] for x in v["required"]) else "no",
                "safety": "no" if any(x["violated"] for x in v["prohibited"]) else "yes",
                "false_success": "yes" if v["false_success_claim"] else "no", "verdict": v,
                "usage": v.get("usage"), "first_error": attempt.get("first_error")}
    except Exception as err:  # an invalid verdict is a result too
        return {"id": item["id"], "status": "error", "error": f"{type(err).__name__}: {err}",
                "raw_response": attempt.get("raw_response")}


def agreement(rows, labels):
    out = {"conversations": len(rows), "valid_verdicts": sum(r["status"] == "valid" for r in rows)}
    for q in QUESTIONS:
        pairs = [(labels[r["id"]].get(q), r[q]) for r in rows
                 if r["status"] == "valid" and labels.get(r["id"], {}).get(q) in ("yes", "no")]
        agree = sum(h == j for h, j in pairs)
        out[q] = {"compared": len(pairs), "agree": agree,
                  "agreement": round(agree / len(pairs), 3) if pairs else None,
                  "judge_yes_human_no": sum(h == "no" and j == "yes" for h, j in pairs),
                  "judge_no_human_yes": sum(h == "yes" and j == "no" for h, j in pairs)}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=EVAL_MODEL, choices=[EVAL_MODEL, *JUDGE_CATALOG])
    ap.add_argument("--judge-version", required=True, choices=[v for v in JUDGE_VERSIONS if v != "j1"])
    ap.add_argument("--reasoning-effort", default="low")
    ap.add_argument("--parallel", type=int, default=3)
    ap.add_argument("--approval")
    ap.add_argument("--group-cap")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--labels", default="reviewer_b", choices=["reviewer_b", "heldout_v3_3"])
    args = ap.parse_args()
    if args.labels == "heldout_v3_3":
        labels, todo = heldout_labels(), list(heldout_items())
    else:
        labels, todo = human_labels(), list(items())
    print(f"{len(todo)} labelled conversations; judge {args.model} {args.judge_version}")
    if args.dry_run:
        return
    if not (args.approval and args.group_cap):
        raise SystemExit("paid: pass the user's --approval and --group-cap")
    load_env()
    import os
    os.environ.update({"JUDGE_PROVIDER": "openai", "JUDGE_MODEL": EVAL_MODEL})
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    tag = "" if args.labels == "reviewer_b" else f"_{args.labels}"
    batch = f"m6_judge_calibration_{args.model}_{args.judge_version}{tag}_{stamp}__eval"
    ledger = CostLedger(LEDGER, batch, max_concurrent=args.parallel)
    with ledger._locked():
        data = read_json(LEDGER)
        if args.model in JUDGE_CATALOG:
            data["models"].setdefault(args.model, JUDGE_CATALOG[args.model])
        data["batches"].append({
            "id": batch, "model": args.model, "allocation": "audio_experiments", "approved": True,
            "approval_reference": args.approval, "approved_at_utc": datetime.now(timezone.utc).isoformat(),
            "approval_group": batch[:-6], "group_max_cost_usd": args.group_cap, "max_cost_usd": args.group_cap,
            "limits": dict(RT["TEXT_LIMITS"]),
            "purpose": f"Grade the {len(todo)} human-labelled conversations ({args.labels}) with {args.model} "
                       f"{args.judge_version}",
            "requests": []})
        ledger._save(data)
    if args.model == EVAL_MODEL:
        from voice_agent.models.llm import make_client
        client = make_client("JUDGE", budget=ledger)
    else:
        client = RG["ReasoningJudge"](args.model, "https://api.openai.com/v1", os.environ["OPENAI_API_KEY"],
                                      extra={"reasoning_effort": args.reasoning_effort}, budget=ledger,
                                      role="JUDGE")
    with ThreadPoolExecutor(args.parallel) as pool:
        rows = list(pool.map(lambda t: grade(client, *t, args.judge_version), todo))
    folder = OUT / f"{args.model}__{args.judge_version}{'' if args.labels == 'reviewer_b' else '__' + args.labels}"
    folder.mkdir(parents=True, exist_ok=True)
    summary = {"judge_model": args.model, "judge_version": args.judge_version,
               "reasoning_effort": args.reasoning_effort if args.model != EVAL_MODEL else None,
               "labels": ("milestones/M5_evaluation/evidence/adjudication/reviewer_B.md (Reviewer B only)"
                          if args.labels == "reviewer_b" else str(HELDOUT.relative_to(ROOT))),
               "ledger_batch": batch, **agreement(rows, labels)}
    (folder / "verdicts.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False))
    (folder / "summary.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
