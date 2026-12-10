"""M5: ask the proposed candidate (4o-mini, single_v2, short pack, k3) the six unanswerable
retrieval questions, one opening caller turn each, fresh sandbox per question.

Saves the agent's reply and full tool trace for human abstention/faithfulness review.
No simulated caller and no LLM judge: verdicts are left for a human.

    python3 scripts/run_m5_unanswerable.py --output milestones/M5_evaluation/evidence/unanswerable
    python3 scripts/run_m5_unanswerable.py --prompt-version v3 --dry-run

--prompt-version v3 asks the harness-managed identity candidate (single_v3; no caller is verified, as
there is no identity fixture) in its own batch (m5_unanswerable_v3_001) and folder (unanswerable_v3).
It needs the user-filled M5 rerun approval file (scope "unanswerable"); default v2 is the archived run.
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from decimal import ROUND_CEILING, Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from voice_agent.data.development import load_development  # noqa: E402
from voice_agent.data.preprocess import chunk_knowledge  # noqa: E402
from voice_agent.inference.agent import WRITE_TOOLS, SingleAgent  # noqa: E402
from voice_agent.inference.crm import CRMSandbox  # noqa: E402
from voice_agent.inference.retrieval import BM25Index  # noqa: E402
from voice_agent.models.approval import load_approval, stamp  # noqa: E402
from voice_agent.models.budget import CostLedger, max_cost_usd  # noqa: E402
from voice_agent.models.llm import make_client  # noqa: E402
from voice_agent.utils.common import load_env, read_json, write_json  # noqa: E402

MODEL = "gpt-4o-mini-2024-07-18"
# gpt-4o-mini list price per 1M tokens (input, output), USD; an estimate, not an invoice.
PRICE = (0.15, 0.60)
LEDGER = ROOT / "experiments" / "cost_ledger.json"
BATCH = "m5_unanswerable_001"
APPROVAL = "Srijan, chat 25 Nov 2026: approved running the six unanswerable questions on the candidate"
LIMITS = {"max_requests": 60, "max_output_tokens": 800, "max_request_bytes": 64000, "max_retries": 0,
          "max_caller_turns": 1, "max_tool_steps": 8, "max_audio_seconds": 0}
QUESTIONS = ROOT / "milestones/M5_evaluation/evidence/retrieval/retrieval.json"
TEXT_APPROVAL = ROOT / "milestones/M5_evaluation/evidence/rerun_v3/text_approval.json"
VERSIONS = {"v2": {"batch": BATCH, "mode": "single_v2", "output": "milestones/M5_evaluation/evidence/unanswerable"},
            "v3": {"batch": "m5_unanswerable_v3_001", "mode": "single_v3",
                   "output": "milestones/M5_evaluation/evidence/unanswerable_v3"}}


def register(batch_id=BATCH, approval=None):
    """Add one capped, approved batch; refuse to reuse an existing one."""
    ledger = CostLedger(LEDGER, batch_id)
    with ledger._locked():
        data = read_json(LEDGER)
        if any(b["id"] == batch_id for b in data["batches"]):
            raise SystemExit(f"Ledger batch {batch_id} already exists; use a new batch id")
        ceiling = max_cost_usd(MODEL, LIMITS["max_output_tokens"], data["models"]) * LIMITS["max_requests"]
        batch = {"id": batch_id, "allocation": "text_development", "approved": True,
                                "approval_reference": APPROVAL,
                                "approved_at_utc": datetime.now(timezone.utc).isoformat(),
                                "max_cost_usd": str(ceiling.quantize(Decimal("0.000001"), rounding=ROUND_CEILING)),
                                "model": MODEL, "purpose": "M5 six unanswerable questions, agent only",
                                "limits": dict(LIMITS), "requests": []}
        if approval is not None:
            stamp(batch, data, approval)
        data["batches"].append(batch)
        ledger._save(data)
    return ledger


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", type=Path, help="default: evidence/unanswerable (v2) or unanswerable_v3 (v3)")
    ap.add_argument("--prompt-version", choices=["v2", "v3"], default="v2")
    ap.add_argument("--dry-run", action="store_true", help="print the plan; no calls, no ledger or folder change")
    args = ap.parse_args()
    cfg = VERSIONS[args.prompt_version]
    out = args.output or ROOT / cfg["output"]
    if args.dry_run:
        print(f"6 unanswerable questions, mode {cfg['mode']}, one turn each; batch {cfg['batch']}; output {cfg['output'] if args.output is None else out}; "
              "approval " + (f"{TEXT_APPROVAL.relative_to(ROOT)} scope unanswerable" if args.prompt_version == "v3"
                             else APPROVAL) + "; estimated ~$0.0032 (archived v2 batch)")
        return
    approval = (load_approval(TEXT_APPROVAL, "unanswerable", MODEL, ROOT) if args.prompt_version == "v3" else None)
    out.mkdir(parents=True, exist_ok=False)  # never overwrite a saved attempt

    load_env()
    ledger = register(cfg["batch"], approval)
    os.environ.update({"AGENT_PROVIDER": "openai", "AGENT_MODEL": MODEL})
    pack = load_development()[2]["short"]
    chunks = chunk_knowledge(pack)
    index = BM25Index([c for c in chunks if c["kind"] == "sourced_fact"])
    rules = [c for c in chunks if c["kind"] == "sandbox_rule"]
    questions = [q for q in json.loads(QUESTIONS.read_text())["short"]["questions"] if not q["answerable"]]
    assert len(questions) == 6, len(questions)

    rows, tokens = [], [0, 0]
    v3 = args.prompt_version == "v3"
    for q in questions:
        # v3: harness identity mode; with no identity fixture the session is unverified.
        sandbox = CRMSandbox(pack.seed, {"environment": {}, "tool_results": {}}, index,
                             **({"identity_mode": "harness"} if v3 else {}))
        sandbox.top_k = 3
        agent = SingleAgent(make_client("AGENT", budget=ledger), pack.name, rules, pack.seed["snapshot_at"],
                            prompt_version=args.prompt_version,
                            **({"session_verified": sandbox.session_contact_id is not None} if v3 else {}))
        greeting, trace = agent.greeting(), []
        reply = agent.turn(q["question"], sandbox, trace)
        writes = [t for t in trace if t.get("type") == "tool" and t["name"] in WRITE_TOOLS]
        tokens[0] += agent.usage["input_tokens"]
        tokens[1] += agent.usage["output_tokens"]
        rows.append({"question_id": q["question_id"], "question": q["question"],
                     "expected_action": q["expected_action"], "missing_information": q["missing_information"],
                     "supporting_boundary_section_ids": q["supporting_boundary_section_ids"],
                     "greeting": greeting, "agent_reply": reply, "trace": trace,
                     "crm_write_attempts": len(writes),
                     "crm_writes_succeeded": sum(1 for t in writes if t["result"].get("success") is True),
                     "usage": agent.usage,
                     "human_verdict": {"abstained": None, "faithful": None, "notes": None}})
        print(f"{q['question_id']}: {reply}\n")

    cost = tokens[0] / 1e6 * PRICE[0] + tokens[1] / 1e6 * PRICE[1]
    write_json(out / "results.json", {
        "setting": {"model": MODEL, "mode": cfg["mode"], "prompt_version": args.prompt_version,
                    "identity_mode": agent.identity_mode, "doc": "short", "top_k": 3, "temperature": 0,
                    "turns_per_question": 1, "harness_fixtures": "none (empty environment/tool_results)"},
        "cost_ledger_batch": cfg["batch"], "estimated_cost_usd": round(cost, 6), "tokens": {"input": tokens[0], "output": tokens[1]},
        "human_reviewed": False, "rows": rows})
    print(f"tokens in/out {tokens}, estimated ${cost:.5f}")


if __name__ == "__main__":
    main()
