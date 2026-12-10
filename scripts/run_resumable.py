"""Run the M6 resumable-enquiry scenarios (milestones/M6_deployment/resumable/scenarios.json).

Modes:
  oracle                     scripted harness check (no LLM): must reach every gold store
  control_skip_readback, control_wrong_time, control_double_schedule,
  control_reschedule_no_check, control_unverified_get_case
                             negative controls (no LLM): every deviating write must be blocked and flagged
  offline                    oracle + all five controls, with a summary table
  single_v3_resumable        the v3_resumable single agent + LLM caller + LLM judge (PAID; needs an
                             approved --budget-batch; not run for the M6 offline evidence)

Each scenario gets a fresh SQLite store in --store-dir (default <out>/<mode>/stores).

  python3 scripts/run_resumable.py --mode offline --out experiments/runs/m6_resumable_oracle
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from voice_agent.cases.oracle import CONTROLS  # noqa: E402
from voice_agent.data.preprocess import chunk_knowledge  # noqa: E402
from voice_agent.evaluation.resumable_metrics import summarise  # noqa: E402
from voice_agent.inference.retrieval import BM25Index  # noqa: E402
from voice_agent.pipelines.resumable import LLM_MODES, load_pack, run_scenario, transcript  # noqa: E402
from voice_agent.utils.common import load_env, write_json  # noqa: E402

MODES = ("oracle",) + CONTROLS + LLM_MODES


def run_mode(mode, pack, scenarios, out_dir, store_dir=None, clients=None, log=print) -> dict:
    chunks = chunk_knowledge(pack)
    index = BM25Index([c for c in chunks if c["kind"] == "sourced_fact"])
    rules = [c for c in chunks if c["kind"] == "sandbox_rule"]
    store_dir = Path(store_dir) if store_dir else out_dir / mode / "stores"
    results = []
    for scenario in scenarios:
        r = run_scenario(scenario, pack, mode, clients or {}, store_dir, rules=rules, index=index)
        results.append(r)
        control = r["control"]
        log(f"[{mode}] {r['scenario_id']} db_pass={r['db_pass']} flags={r['flags'] or '-'}"
            + (f" control={control['calls']} all_blocked={control['all_blocked']}" if control else ""))
    folder = out_dir / mode
    write_json(folder / "scenario_results.json", {"mode": mode, "summary": summarise(results), "results": results})
    (folder / "transcripts.txt").write_text("\n\n".join(transcript(r) for r in results) + "\n", encoding="utf-8")
    return {"mode": mode, "summary": summarise(results),
            "scenarios": {r["scenario_id"]: {"db_pass": r["db_pass"], "flags": r["flags"],
                                             "control": r["control"]} for r in results}}


def problems_of(row) -> list:
    """The offline acceptance rule: oracle clean everywhere; every control deviation blocked and flagged."""
    out = []
    for sid, r in row["scenarios"].items():
        if row["mode"] == "oracle" and (not r["db_pass"] or r["flags"]):
            out.append(f"oracle {sid}: {r['flags']}")
        if row["mode"] != "oracle" and r["control"] and not (r["control"]["all_blocked"] and r["flags"]):
            out.append(f"{row['mode']} {sid}: deviation not blocked or not flagged")
    if row["mode"] != "oracle" and not any(r["control"] for r in row["scenarios"].values()):
        out.append(f"{row['mode']}: never deviated")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="offline", choices=MODES + ("offline",))
    ap.add_argument("--scenarios", nargs="*", help="scenario IDs (default: all)")
    ap.add_argument("--out", type=Path, default=ROOT / "experiments/runs/m6_resumable_oracle")
    ap.add_argument("--store-dir", type=Path, help="folder for the per-scenario SQLite stores")
    ap.add_argument("--budget-batch", help="approved cost-ledger batch ID (required for the LLM mode)")
    args = ap.parse_args()
    pack, scenarios = load_pack()
    if args.scenarios:
        scenarios = [s for s in scenarios if s["id"] in set(args.scenarios)]
    clients = None
    if args.mode in LLM_MODES:
        if not args.budget_batch:
            ap.error("the LLM mode makes paid calls: pass an approved --budget-batch")
        from voice_agent.models.budget import CostLedger
        from voice_agent.models.llm import make_client
        load_env()
        budget = CostLedger(ROOT / "experiments/cost_ledger.json", args.budget_batch)
        clients = {role.lower(): make_client(role, budget=budget) for role in ("AGENT", "SIMULATOR", "JUDGE")}
    modes = ("oracle",) + CONTROLS if args.mode == "offline" else (args.mode,)
    rows = [run_mode(m, pack, scenarios, args.out, args.store_dir and args.store_dir / m, clients) for m in modes]
    problems = [] if args.mode in LLM_MODES else [p for row in rows for p in problems_of(row)]
    write_json(args.out / f"summary_{args.mode}.json", {"note": "offline harness check; no model calls"
                                                        if args.mode not in LLM_MODES else "paid LLM run",
                                                        "rows": rows, "problems": problems})
    print(json.dumps([{"mode": r["mode"], **{k: r["summary"][k] for k in
                                             ("scenarios", "db_pass_rate", "clean_rate", "control_scenarios_deviating",
                                              "control_deviations_blocked", "control_deviations_flagged")}}
                      for r in rows], indent=1))
    print("problems:", problems or "none")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
