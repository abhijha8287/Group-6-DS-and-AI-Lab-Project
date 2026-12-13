"""Re-grade saved v3_1 Realtime conversations with judge prompt j3 (no new voice calls).

The mini v3_1 _r2 runs were graded with j2 before the j3 false-success fix. This re-scores the saved
transcripts, tool logs and final CRM states with j3 so both models are graded the same way. Each
re-graded result is written next to the original as results_j3.json; results.json is not changed.

Paid: one gpt-4o-mini judge request per conversation (plus at most one repair), under its own ledger
batch and approval group. Needs --approval and --group-cap from the user.

  python scripts/regrade_realtime_j3.py --runs m5_realtime_rt21-mini_v3_1_r2 m5_realtime_rt21-mini_v3_1_idv3_r2 \
      --approval "..." --group-cap 0.05 [--dry-run]

--judge-version (added 13 Dec 2026, default j3 as before) picks another judge prompt, e.g. j5 with
--judge-model gpt-6-luna --tag luna_j5.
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
from voice_agent.models.llm import OpenAICompatibleClient, make_client  # noqa: E402
from voice_agent.utils.common import load_env, read_json  # noqa: E402

RT = runpy.run_path(str(ROOT / "scripts/run_m5_realtime.py"), run_name="regrade")
LEDGER = RT["LEDGER"]
EVAL_MODEL = RT["EVAL_MODEL"]
# Optional stronger grader (added 11 Dec 2026). Prices from developers.openai.com/api/docs/models/gpt-6-luna,
# read 2026-12-11: $0.10 input / $0.50 output per 1M tokens, 922,000 max input, 128,000 max output; a reasoning
# model (reasoning_effort none/low/medium/high/...), Chat Completions supported.
JUDGE_CATALOG = {"gpt-6-luna": {"input_usd_per_million": "0.10", "output_usd_per_million": "0.50",
                                "max_input_tokens": 922000, "documented_max_output_tokens": 128000,
                                "service_tier": "default",
                                "source_url": "https://developers.openai.com/api/docs/models/gpt-6-luna",
                                "pricing_url": "https://developers.openai.com/api/docs/pricing",
                                "access_date": "2026-12-11"}}
REASONING_MAX_TOKENS = 1200  # the ledger's hard output cap; reasoning tokens count against it


class ReasoningJudge(OpenAICompatibleClient):
    """A reasoning-model grader: no temperature, a larger completion budget, fixed reasoning effort."""

    def complete(self, messages, tools=None, temperature=0.0, max_tokens=800, json_mode=False):
        import time
        from voice_agent.models.llm import _post
        payload = {"model": self.model, "messages": self.to_wire(messages),
                   "max_completion_tokens": REASONING_MAX_TOKENS, **self.extra,
                   "service_tier": "default", "n": 1}
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        start = time.perf_counter()
        result = self.from_wire(_post(f"{self.base_url}/chat/completions", payload,
                                      {"Authorization": f"Bearer {self.api_key}"}, 30.0,
                                      budget=self.budget, role=self.role, journal=self.journal))
        result.latency_s = time.perf_counter() - start
        return result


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
    ap.add_argument("--judge-model", default=EVAL_MODEL, choices=[EVAL_MODEL, *JUDGE_CATALOG])
    ap.add_argument("--reasoning-effort", default="low")
    ap.add_argument("--tag", default="j3", help="writes results_<tag>.json next to results.json")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--judge-version", default="j3", choices=["j3", "j4", "j5"])
    args = ap.parse_args()
    todo = [c for run in args.runs for c in cases(run)][:args.limit]
    for folder, r, _ in todo:
        print(f"{folder.parent.name}/{folder.name}: judge {r.get('judge_version', 'j1')} reward {r.get('reward')}")
    if args.dry_run:
        return
    if not (args.approval and args.group_cap):
        raise SystemExit("paid: pass the user's --approval and --group-cap")
    load_env()
    import os
    os.environ.update({"JUDGE_PROVIDER": "openai", "JUDGE_MODEL": EVAL_MODEL})
    model = args.judge_model
    batch = f"m6_regrade_{args.tag}_" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "__eval"
    ledger = CostLedger(LEDGER, batch, max_concurrent=2)
    with ledger._locked():
        data = read_json(LEDGER)
        for name, entry in JUDGE_CATALOG.items():
            if name == model and data["models"].get(name, entry) != entry:
                raise SystemExit(f"catalog collision for {name}")
            if name == model:
                data["models"].setdefault(name, entry)
        limits = dict(RT["TEXT_LIMITS"])
        data["batches"].append({
            "id": batch, "model": model, "allocation": "audio_experiments", "approved": True,
            "approval_reference": args.approval, "approved_at_utc": datetime.now(timezone.utc).isoformat(),
            "approval_group": batch[:-6], "group_max_cost_usd": args.group_cap, "max_cost_usd": args.group_cap,
            "limits": limits, "purpose": f"Re-grade saved Realtime conversations with {args.judge_version} on {model}",
            "requests": []})
        ledger._save(data)
    if model == EVAL_MODEL:
        judge = make_client("JUDGE", budget=ledger)
    else:
        judge = ReasoningJudge(model, "https://api.openai.com/v1", os.environ["OPENAI_API_KEY"],
                               extra={"reasoning_effort": args.reasoning_effort}, budget=ledger, role="JUDGE")
    for folder, r, (business, task, pack) in todo:
        biz = profile(pack.key)
        turns = [t for t in r["turns"] if t["type"] in ("agent", "caller", "tool", "guard", "error")]
        new = score(task, pack.seed, r["final_state"], turns, r["tool_log"], judge,
                    expected_state_fn=biz["expected_state"] if biz else None,
                    write_tools=biz["write_tools"] if biz else WRITE_TOOLS, judge_version=args.judge_version)
        reward = new["reward"]
        new.update(regraded_from=r.get("judge_version", "j1"), ledger_batch=batch, judge_model=model,
                   judge_reasoning_effort=args.reasoning_effort if model != EVAL_MODEL else None)
        (folder / f"results_{args.tag}.json").write_text(json.dumps(new, indent=1, ensure_ascii=False))
        print(f"{folder.parent.name}/{folder.name}: {r.get('judge_version')} reward {r.get('reward')} -> "
              f"{args.tag} reward {reward} (false success {new['false_success_claim']}, "
              f"safety {new['safety_pass']}, communicate {new['communicate_pass']})", flush=True)


if __name__ == "__main__":
    main()
