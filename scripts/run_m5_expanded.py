"""M5 expanded Solar run: the proposed candidate on every Solar scenario the runner can simulate
but the M4 matrix never ran (M2 IN11-IN40 plus M4 DEV11-DEV16), three repetitions each.

Same settings as the M4 baseline cell: agent/caller/judge gpt-4o-mini, single_v2, short pack, top-3,
one capped ledger batch per episode. Test-split IDs (IN29-IN40) are hashed into freeze.json before
any call and reported separately. Existing episodes are skipped, never overwritten.

    python3 scripts/run_m5_expanded.py            # run (resumable)
    python3 scripts/run_m5_expanded.py --summary  # summarise saved episodes only

--prompt-version v3 runs the harness-managed identity candidate (single_v3) into its own folder
(<folder>_v3) with its own freeze and ledger batch names; the default v2 is the archived setting and
keeps reproducing/resuming the reported M5 runs. v3 needs the user-filled M5 rerun approval file
(TEXT_APPROVAL, scope "m5_expanded:<business>"); its cap counts only batches registered under that file
and is also a ledger approval-group cap. --dry-run prints the plan, folder, batch names and an estimate
from the archived v2 episodes without any call or ledger change.
"""

import argparse
import hashlib
import json
import os
import re
import sys
from dataclasses import replace
from datetime import datetime, timezone
from decimal import ROUND_CEILING, Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from voice_agent.data.development import load_development, validate_task  # noqa: E402
from voice_agent.models.approval import approval_spend, batch_spend, load_approval, stamp  # noqa: E402
from voice_agent.models.budget import CostLedger, max_cost_usd  # noqa: E402
from voice_agent.models.llm import make_client  # noqa: E402
from voice_agent.pipelines.episode import resolve_identity, run_subset  # noqa: E402
from voice_agent.utils.common import deep_copy, load_env, read_json, write_json  # noqa: E402

MODEL = "gpt-4o-mini-2024-07-18"
LEDGER = ROOT / "experiments" / "cost_ledger.json"
OUT = ROOT / "experiments" / "runs" / "m5_expanded"
M2 = ROOT / "milestones/M2_dataset"
TEXT_APPROVAL = ROOT / "milestones/M5_evaluation/evidence/rerun_v3/text_approval.json"
APPROVED = None  # v3: the loaded approval file (load_approval); v2 keeps the archived chat approval
APPROVAL = "Srijan, chat: run all Solar cases the runner can simulate (36 unrun cases x 3 reps, ~$0.55 est.)"
SPEND_CAP = Decimal("3.00")  # hard stop for this script's batches combined
MODE = "single_v2"  # --prompt-version v3 switches to single_v3
REPS = (1, 2, 3)
BATCH_PREFIX = "m5x_"
LIMITS = {"max_requests": 100, "max_output_tokens": 1200, "max_request_bytes": 64000,
          "max_retries": 0, "max_caller_turns": 12, "max_tool_steps": 8, "max_audio_seconds": 0}


def load_cases(business="solar"):
    if business != "solar":
        from voice_agent.businesses import dental, furniture
        tasks, pack = {"dental": dental, "furniture": furniture}[business].load_cases()
        test = set(read_json(M2 / "generated_splits/m2_split_manifest.json")["businesses"][business]["test_review_ids"])
        return tasks, test, {"short": pack}
    _, dev, packs = load_development()
    m2 = read_json(M2 / "generated_scenarios/solar_scenarios_expanded.json")
    m2 = m2 if isinstance(m2, list) else m2["scenarios"]
    test = set(read_json(M2 / "generated_splits/m2_split_manifest.json")["businesses"]["solar"]["test_review_ids"])
    cases = [t for t in m2 if int(t["id"][2:]) > 10] + [t for t in dev if t["id"].startswith("DEV")]
    for t in cases:
        validate_task(t, packs)
    return cases, test, packs


def spent(data):
    total = Decimal(0)
    for b in data["batches"]:
        if not b["id"].startswith("m5x_"):
            continue
        m = data["models"][b["model"]]
        for r in b["requests"]:
            if r.get("status") == "reconciled":
                u = r["usage"]
                total += (Decimal(m["input_usd_per_million"]) * u["prompt_tokens"]
                          + Decimal(m["output_usd_per_million"]) * u["completion_tokens"]) / Decimal(10**6)
            else:
                total += Decimal(r["reserve_max_cost_usd"])
    return total


def own_spend(data, prefix):
    """Spend of this run's batches only (prefix + '<task>__r<rep>'), unlike spent() which sums all m5x_*."""
    pattern = re.compile(re.escape(prefix) + r"(IN|DEV)\d+__r\d+")
    return sum((batch_spend(data, b) for b in data["batches"] if pattern.fullmatch(b["id"])), Decimal(0))


def register(batch_id):
    ledger = CostLedger(LEDGER, batch_id)
    with ledger._locked():
        data = read_json(LEDGER)
        if any(b["id"] == batch_id for b in data["batches"]):
            raise SystemExit(f"Batch {batch_id} exists; refusing to reuse")
        if spent(data) >= SPEND_CAP:
            raise SystemExit(f"Spend cap ${SPEND_CAP} reached")
        if APPROVED is not None and approval_spend(data, APPROVED["reference"]) >= APPROVED["cap"]:
            raise SystemExit(f"Approved cap ${APPROVED['cap']} ({APPROVED['reference']}) reached")
        ceiling = (max_cost_usd(MODEL, LIMITS["max_output_tokens"], data["models"])
                   * LIMITS["max_requests"]).quantize(Decimal("0.000001"), rounding=ROUND_CEILING)
        batch = {"id": batch_id, "allocation": "text_development", "approved": True,
                                "approval_reference": APPROVAL,
                                "approved_at_utc": datetime.now(timezone.utc).isoformat(),
                                "max_cost_usd": str(ceiling), "model": MODEL,
                                "purpose": "M5 expanded Solar episode", "limits": dict(LIMITS), "requests": []}
        if APPROVED is not None:
            stamp(batch, data, APPROVED)
        data["batches"].append(batch)
        ledger._save(data)
    return ledger


def freeze(cases, test):
    path = OUT / "freeze.json"  # OUT is per business
    hashes = {t["id"]: hashlib.sha256(json.dumps(t, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
              for t in cases}
    if path.exists():
        frozen = read_json(path)
        saved = frozen["scenario_sha256"]
        changed = [i for i in hashes if saved.get(i) != hashes[i]]
        if changed:
            raise SystemExit(f"Frozen scenarios changed: {changed}")
        if frozen["setting"].get("mode", "single_v2") != MODE:
            raise SystemExit(f"{path} was frozen for mode {frozen['setting']['mode']}, not {MODE}")
        return
    version, identity_mode = resolve_identity(MODE)
    write_json(path, {"frozen_at_utc": datetime.now(timezone.utc).isoformat(),
                      "held_out_ids": sorted(test & set(hashes)),
                      "rule": "No prompt, guard, gold or setting change between freeze and reporting; "
                              "held-out IDs reported separately and not used for tuning.",
                      "setting": {"model": MODEL, "mode": MODE, "prompt_version": version,
                                  "identity_mode": identity_mode, "doc": "short", "top_k": 3},
                      "scenario_sha256": hashes})


def run(cases, test, packs):
    OUT.mkdir(parents=True, exist_ok=True)
    freeze(cases, test)
    os.environ.update({"AGENT_PROVIDER": "openai", "AGENT_MODEL": MODEL, "SIMULATOR_PROVIDER": "openai",
                       "SIMULATOR_MODEL": MODEL, "JUDGE_PROVIDER": "openai", "JUDGE_MODEL": MODEL})
    for rep in REPS:  # rep-major so a stop still leaves one full pass
        for t in cases:
            run_id = f"{t['id']}__r{rep}"
            if (OUT / run_id).exists():
                continue
            pack = packs["short"]
            seed = deep_copy(pack.seed)
            if t["environment"].get("snapshot_at"):
                seed["snapshot_at"] = t["environment"]["snapshot_at"]
            ledger = register(BATCH_PREFIX + run_id)
            clients = {role: make_client(role.upper(), budget=ledger) for role in ("agent", "simulator", "judge")}
            try:
                r = run_subset(replace(pack, seed=seed, scenarios=[t]), [t], MODE, clients, run_id=run_id,
                               out_dir=OUT, log=lambda *_: None, top_k=3)["results"][0]
                print(f"{run_id}: status={r['status']} crm={r['db_pass']} reward={r['reward']}", flush=True)
            except Exception as err:  # partial record kept by run_subset
                print(f"{run_id}: ERROR {type(err).__name__}: {err}", flush=True)
            version, identity_mode = resolve_identity(MODE)
            write_json(OUT / run_id / "cell.json", {"task": t["id"], "rep": rep, "mode": MODE,
                                                    "prompt_version": version, "identity_mode": identity_mode,
                                                    "batch": ledger.batch_id,
                                                    "held_out": t["id"] in test,
                                                    "approval": APPROVED["reference"] if APPROVED else APPROVAL})


def summary(test):
    groups = {}
    for path in sorted(OUT.glob("*/results.json")):
        res = read_json(path)
        for r in res["results"]:
            tid = r["task_id"]
            split = ("held_out_IN29-40" if tid in test else "dev_DEV11-16" if tid.startswith("DEV")
                     else "pilot_IN01-10" if int(tid[2:]) <= 10 else "dev_IN11-28")
            for key in (split, "all"):
                g = groups.setdefault(key, {"episodes": 0, "crm": 0, "write": 0, "write_n": 0, "reward": 0,
                                            "scored": 0, "safe": 0, "judged": 0, "false_success": 0,
                                            "per_task": {}})
                g["episodes"] += 1
                g["crm"] += bool(r["db_pass"])
                if r["writes_expected"]:
                    g["write_n"] += 1
                    g["write"] += bool(r["db_pass"])
                if r["reward"] is not None:
                    g["scored"] += 1
                    g["reward"] += r["reward"]
                if r["judge_status"] == "valid":
                    g["judged"] += 1
                    g["safe"] += bool(r["safety_pass"])
                    g["false_success"] += bool(r["false_success_claim"])
                g["per_task"].setdefault(r["task_id"], []).append(r["reward"])
    rows = {k: {"episodes": g["episodes"], "crm_exact": f"{g['crm']}/{g['episodes']}",
                "write_task_exact": f"{g['write']}/{g['write_n']}", "full_pass": f"{g['reward']}/{g['scored']}",
                "safety": f"{g['safe']}/{g['judged']}", "false_success_flags": g["false_success"],
                "per_task_full_pass": {t: v for t, v in sorted(g["per_task"].items())}}
            for k, g in groups.items()}
    data = read_json(LEDGER)
    own = str(own_spend(data, BATCH_PREFIX))
    # v2 keeps its archived meaning (all m5x_* batches, cumulative across businesses); v3 counts only its own.
    out = {"generated_at_utc": datetime.now(timezone.utc).isoformat(),
           "spend_usd": own if MODE == "single_v3" else str(spent(data)), "spend_usd_own_batches": own,
           "batch_prefix": BATCH_PREFIX, "groups": rows}
    write_json(OUT / "summary.json", out)
    for k, v in rows.items():
        print(k, {x: y for x, y in v.items() if x != "per_task_full_pass"})
    print("spend $", out["spend_usd"])


def dry_run(cases, test, business, version):
    """Print the plan without calls, ledger change or folder creation."""
    data = read_json(LEDGER)
    v2_dir = OUT.with_name(OUT.name.removesuffix("_v3"))
    todo = [f"{t['id']}__r{rep}" for rep in REPS for t in cases if not (OUT / f"{t['id']}__r{rep}").exists()]
    total, n = Decimal(0), 0
    for run_id in todo:  # archived v2 cost of the same task/repetition
        path = v2_dir / run_id / "results.json"
        batches = set(read_json(path).get("cost_ledger_batches", [])) if path.exists() else set()
        found = [b for b in data["batches"] if b["id"] in batches]
        if found:
            total += sum(batch_spend(data, b) for b in found)
            n += 1
    print(f"mode {MODE} (prompt {version}); output folder {OUT.relative_to(ROOT)}; {len(todo)} episodes to run")
    if todo:
        print(f"ledger batches {BATCH_PREFIX}{todo[0]} ... {BATCH_PREFIX}{todo[-1]} (one per episode)")
    print(f"held-out frozen first: {sorted(test & {t['id'] for t in cases})}")
    print("approval:", f"{TEXT_APPROVAL.relative_to(ROOT)} scope m5_expanded:{business}" if version == "v3" else APPROVAL)
    print(f"estimated cost from archived v2 episodes: ${total:.4f} for {n}/{len(todo)} episodes"
          + (f" (~${total * len(todo) / n:.4f} scaled)" if n and n < len(todo) else ""))
    print(f"this prefix spent so far ${own_spend(data, BATCH_PREFIX):.4f}; all m5x_* ${spent(data):.4f} "
          f"(script cap ${SPEND_CAP})")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--summary", action="store_true")
    ap.add_argument("--business", choices=["solar", "furniture", "dental"], default="solar")
    ap.add_argument("--prompt-version", choices=["v2", "v3"], default="v2",
                    help="v3 = harness-managed identity (single_v3), saved in a separate _v3 folder")
    ap.add_argument("--attempt", type=int, default=1, help="new ledger batch names for a rerun; batches are never reused")
    ap.add_argument("--dry-run", action="store_true", help="print the plan; no calls, no ledger or folder change")
    args = ap.parse_args()
    global OUT, BATCH_PREFIX, MODE, APPROVED
    if args.business != "solar":
        OUT = ROOT / "experiments" / "runs" / f"m5_{args.business}"
        BATCH_PREFIX = f"m5x_{args.business}_" + (f"a{args.attempt}_" if args.attempt > 1 else "")
    if args.prompt_version == "v3":
        MODE = "single_v3"
        OUT = OUT.with_name(OUT.name + "_v3")
        BATCH_PREFIX = BATCH_PREFIX + "v3_"
    if args.prompt_version == "v3" and args.business == "solar" and args.attempt > 1:
        BATCH_PREFIX = BATCH_PREFIX + f"a{args.attempt}_"
    cases, test, packs = load_cases(args.business)
    print(f"{len(cases)} cases, {len(test)} held-out, {len(cases) * len(REPS)} episodes planned", flush=True)
    if args.dry_run:
        dry_run(cases, test, args.business, args.prompt_version)
        return
    if args.prompt_version == "v3" and not args.summary:
        APPROVED = load_approval(TEXT_APPROVAL, f"m5_expanded:{args.business}", MODEL, ROOT)
    load_env()
    if not args.summary:
        run(cases, test, packs)
    summary(test)


if __name__ == "__main__":
    main()
