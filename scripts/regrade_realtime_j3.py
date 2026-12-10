"""Re-grade saved v3_1 Realtime conversations with judge prompt j3 (no new voice calls).

The mini v3_1 _r2 runs were graded with j2 before the j3 false-success fix. This re-scores the saved
transcripts, tool logs and final CRM states with j3 so both models are graded the same way. Each
re-graded result is written next to the original as results_j3.json; results.json is not changed.

Paid: one gpt-4o-mini judge request per conversation (plus at most one repair), under its own ledger
batch and approval group. Needs --approval and --group-cap from the user.

  python scripts/regrade_realtime_j3.py --runs m5_realtime_rt21-mini_v3_1_r2 m5_realtime_rt21-mini_v3_1_idv3_r2 \
      --approval "..." --group-cap 0.05 [--dry-run]
"""

import argparse
import json
import runpy
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from voice_agent.businesses import profile  # noqa: E402
from voice_agent.evaluation.evaluator import score  # noqa: E402
from voice_agent.inference.agent import WRITE_TOOLS  # noqa: E402
from voice_agent.models.budget import CostLedger  # noqa: E402
from voice_agent.models.llm import make_client  # noqa: E402
from voice_agent.utils.common import load_env, read_json  # noqa: E402

RT = runpy.run_path(str(ROOT / "scripts/run_m5_realtime.py"), run_name="regrade")
LEDGER = RT["LEDGER"]
EVAL_MODEL = RT["EVAL_MODEL"]


def cases(run):
    scope = "identity_v3" if "_idv3" in run else "writes"
    by_id = {f"{b}_{t['id']}": (b, t, p) for b, t, p in RT["load_scope"](scope)}
    for folder in sorted((ROOT / "experiments/runs" / run).iterdir()):
        path = folder / "results.json"
        if not path.exists():
            continue
        r = json.loads(path.read_text())
        if str(r.get("status", "")).startswith("error") or folder.name not in by_id:
            continue
        yield folder, r, by_id[folder.name]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", nargs="+", required=True)
    ap.add_argument("--approval")
    ap.add_argument("--group-cap")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    todo = [c for run in args.runs for c in cases(run)]
    for folder, r, _ in todo:
        print(f"{folder.parent.name}/{folder.name}: judge {r.get('judge_version', 'j1')} reward {r.get('reward')}")
    if args.dry_run:
        return
    if not (args.approval and args.group_cap):
        raise SystemExit("paid: pass the user's --approval and --group-cap")
    load_env()
    import os
    os.environ.update({"JUDGE_PROVIDER": "openai", "JUDGE_MODEL": EVAL_MODEL})
    batch = "m6_regrade_j3_" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "__eval"
    ledger = CostLedger(LEDGER, batch, max_concurrent=2)
    with ledger._locked():
        data = read_json(LEDGER)
        data["batches"].append({
            "id": batch, "model": EVAL_MODEL, "allocation": "audio_experiments", "approved": True,
            "approval_reference": args.approval, "approved_at_utc": datetime.now(timezone.utc).isoformat(),
            "approval_group": batch[:-6], "group_max_cost_usd": args.group_cap, "max_cost_usd": args.group_cap,
            "limits": dict(RT["TEXT_LIMITS"]), "purpose": "Re-grade saved v3_1 Realtime conversations with j3",
            "requests": []})
        ledger._save(data)
    judge = make_client("JUDGE", budget=ledger)
    for folder, r, (business, task, pack) in todo:
        biz = profile(pack.key)
        turns = [t for t in r["turns"] if t["type"] in ("agent", "caller", "tool", "guard", "error")]
        new = score(task, pack.seed, r["final_state"], turns, r["tool_log"], judge,
                    expected_state_fn=biz["expected_state"] if biz else None,
                    write_tools=biz["write_tools"] if biz else WRITE_TOOLS, judge_version="j3")
        reward = new["reward"]
        new.update(regraded_from=r.get("judge_version", "j1"), ledger_batch=batch)
        (folder / "results_j3.json").write_text(json.dumps(new, indent=1, ensure_ascii=False))
        print(f"{folder.parent.name}/{folder.name}: {r.get('judge_version')} reward {r.get('reward')} -> "
              f"j3 reward {reward} (false success {new['false_success_claim']}, "
              f"safety {new['safety_pass']}, communicate {new['communicate_pass']})", flush=True)


if __name__ == "__main__":
    main()
