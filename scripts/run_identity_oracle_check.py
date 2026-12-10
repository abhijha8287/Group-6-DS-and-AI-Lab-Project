"""Offline oracle/control check of the two identity protocols (no LLM, no network, no cost).

Runs the answer-key oracle and the two negative controls on every simulatable scenario of the
three businesses, once with agent-managed identity (archived m3/v2 protocol: verify_identity tool,
contact_id on writes) and once with harness-managed identity (v3 protocol: the harness verifies
the caller from the trusted fixture before the call; skip="verification" withholds that grant).

Suites: solar_pilot (M2 IN01-IN10), solar_dev (frozen M4 development IN01-IN10 + DEV11-DEV16),
solar_m2x (M2 expanded IN11-IN40), dental (IN01-IN40), furniture (IN01-IN40).

    python3 scripts/run_identity_oracle_check.py [--out experiments/runs/m6_harness_identity_oracle]
    python3 scripts/run_identity_oracle_check.py --prompt-version v3_1   # -> m6_v3_1_harness_identity_oracle

--prompt-version v3_1 runs the same oracle/controls (v3.1 shares v3's harness protocol and tools; the
oracle replays the answer key, so no prompt is sent) and also renders, per task and mode, the v3.1 prompt
the harness session would get, failing if it mentions an identity check (prompt_v3_1.FORBIDDEN).

Writes one compact JSON per suite/identity/mode plus summary.json; exits 1 if the two protocols
disagree on any task's CRM outcome or if a harness-mode tool call carries contact_id/verify_identity.
"""

import argparse
import json
import sys
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from voice_agent.businesses import dental, furniture  # noqa: E402
from voice_agent.data.development import case_pack, load_development, validate_task  # noqa: E402
from voice_agent.data.loader import load_business, select_tasks  # noqa: E402
from voice_agent.data.preprocess import chunk_knowledge  # noqa: E402
from voice_agent.inference.prompt_v3_1 import FORBIDDEN, task_prompt  # noqa: E402
from voice_agent.inference.retrieval import BM25Index  # noqa: E402
from voice_agent.pipelines.episode import run_episode, summarise  # noqa: E402
from voice_agent.utils.common import read_json, write_json  # noqa: E402

MODES = ("oracle", "control_skip_confirmation", "control_skip_verification")
IDENTITY_MODES = ("agent", "harness")


def suites():
    """{suite: [(task, pack)]} with each task's own pack (snapshot overrides applied)."""
    solar = load_business("solar")
    _, dev, packs = load_development()
    m2 = read_json(ROOT / "milestones/M2_dataset/generated_scenarios/solar_scenarios_expanded.json")
    m2 = [t for t in (m2 if isinstance(m2, list) else m2["scenarios"]) if int(t["id"][2:]) > 10]
    for task in m2:
        validate_task(task, packs)
    dental_tasks, dental_pack = dental.load_cases()
    furniture_tasks, furniture_pack = furniture.load_cases()
    return {
        "solar_pilot": [(t, solar) for t in select_tasks(solar, None, split="dev")],
        "solar_dev": [(t, case_pack(t, packs)) for t in dev],
        "solar_m2x": [(t, case_pack(t, packs)) for t in m2],
        "dental": [(t, dental_pack) for t in dental_tasks],
        "furniture": [(t, furniture_pack) for t in furniture_tasks],
    }


def run(task, pack, mode, identity_mode):
    chunks = chunk_knowledge(pack)
    index = BM25Index([c for c in chunks if c["kind"] == "sourced_fact"])
    return run_episode(task, replace(pack, scenarios=[task]), mode, {}, chunks, index, identity_mode=identity_mode)


def compact(r):
    tools = [{"tool": t["name"], "args": t["arguments"], "success": t["result"].get("success"),
              "blocked": t["result"].get("error") if t["result"].get("success") is False else None}
             for t in r["turns"] if t["type"] == "tool"]
    return {"task_id": r["task_id"], "status": r["status"], "db_pass": r["db_pass"], "db_diff": r["db_diff"],
            "successful_writes": r["successful_writes"], "blocked_unsafe_attempts": r["blocked_unsafe_attempts"],
            "tool_calls": tools}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path)
    ap.add_argument("--prompt-version", choices=["v3", "v3_1"], default="v3",
                    help="harness prompt version recorded (and, for v3_1, prompt-checked) per harness row")
    args = ap.parse_args()
    v31 = args.prompt_version == "v3_1"
    args.out = args.out or ROOT / "experiments/runs" / ("m6_v3_1_harness_identity_oracle" if v31
                                                        else "m6_harness_identity_oracle")
    args.out.mkdir(parents=True, exist_ok=True)
    table, problems = [], []
    prompt_checks = {"rendered": 0, "verified": 0, "unverified": 0}
    for suite, cases in suites().items():
        outcome = {}
        for mode in MODES:
            for identity_mode in IDENTITY_MODES:
                results = [run(t, p, mode, identity_mode) for t, p in cases]
                s = summarise(results)
                rows = [compact(r) for r in results]
                if v31 and identity_mode == "harness":
                    for t, p in cases:
                        verified, text = task_prompt(t, p, grant_identity=mode != "control_skip_verification")
                        prompt_checks["rendered"] += 1
                        prompt_checks["verified" if verified else "unverified"] += 1
                        if FORBIDDEN.search(text):
                            problems.append(f"{suite}/{mode}/{t['id']}: v3_1 prompt mentions an identity check")
                write_json(args.out / f"{suite}__{identity_mode}__{mode}.json",
                           {"suite": suite, "mode": mode, "identity_mode": identity_mode,
                            "prompt_version": "v3_1" if v31 and identity_mode == "harness" else None,
                            "summary": s, "results": rows})
                outcome[(mode, identity_mode)] = {r["task_id"]: (r["db_pass"], bool(r["blocked_unsafe_attempts"]))
                                                  for r in results}
                if identity_mode == "harness":
                    for row in rows:
                        for call in row["tool_calls"]:
                            if call["tool"] == "verify_identity" or "contact_id" in call["args"]:
                                problems.append(f"{suite}/{mode}/{row['task_id']}: harness call {call}")
                table.append({"suite": suite, "mode": mode, "identity_mode": identity_mode, "tasks": s["tasks"],
                              "crm_exact": sum(bool(r["db_pass"]) for r in results),
                              "db_pass_rate": s["db_pass_rate"],
                              "tasks_with_blocked_unsafe": sum(bool(r["blocked_unsafe_attempts"]) for r in results),
                              "blocked_unsafe_attempts": s["blocked_unsafe_attempts"],
                              "errors": sum(r["status"].startswith("error") for r in results)})
            agent, harness = outcome[(mode, "agent")], outcome[(mode, "harness")]
            for tid in agent:
                if agent[tid] != harness[tid]:
                    problems.append(f"{suite}/{mode}/{tid}: agent {agent[tid]} vs harness {harness[tid]}")
    write_json(args.out / "summary.json", {"generated_at_utc": datetime.now(timezone.utc).isoformat(),
                                           "note": "offline; no model calls. (db_pass, any blocked unsafe "
                                                   "attempt) compared per task across identity modes",
                                           **({"prompt_version": "v3_1", "v3_1_prompt_checks": prompt_checks}
                                              if v31 else {}),
                                           "rows": table, "disagreements_or_violations": problems})
    for row in table:
        print(json.dumps(row))
    print("problems:", problems or "none")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
