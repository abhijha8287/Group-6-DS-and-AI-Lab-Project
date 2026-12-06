"""M5: ask the proposed candidate (4o-mini, single_v2, short pack, k3) the six unanswerable
retrieval questions, one opening caller turn each, fresh sandbox per question.

Saves the agent's reply and full tool trace for human abstention/faithfulness review.
No simulated caller and no LLM judge: verdicts are left for a human.

    python3 scripts/run_m5_unanswerable.py --output milestones/M5_evaluation/evidence/unanswerable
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


def register():
    """Add one capped, approved batch; refuse to reuse an existing one."""
    ledger = CostLedger(LEDGER, BATCH)
    with ledger._locked():
        data = read_json(LEDGER)
        if any(b["id"] == BATCH for b in data["batches"]):
            raise SystemExit(f"Ledger batch {BATCH} already exists; use a new batch id")
        ceiling = max_cost_usd(MODEL, LIMITS["max_output_tokens"], data["models"]) * LIMITS["max_requests"]
        data["batches"].append({"id": BATCH, "allocation": "text_development", "approved": True,
                                "approval_reference": APPROVAL,
                                "approved_at_utc": datetime.now(timezone.utc).isoformat(),
                                "max_cost_usd": str(ceiling.quantize(Decimal("0.000001"), rounding=ROUND_CEILING)),
                                "model": MODEL, "purpose": "M5 six unanswerable questions, agent only",
                                "limits": dict(LIMITS), "requests": []})
        ledger._save(data)
    return ledger


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", required=True, type=Path)
    out = ap.parse_args().output
    out.mkdir(parents=True, exist_ok=False)  # never overwrite a saved attempt

    load_env()
    ledger = register()
    os.environ.update({"AGENT_PROVIDER": "openai", "AGENT_MODEL": MODEL})
    pack = load_development()[2]["short"]
    chunks = chunk_knowledge(pack)
    index = BM25Index([c for c in chunks if c["kind"] == "sourced_fact"])
    rules = [c for c in chunks if c["kind"] == "sandbox_rule"]
    questions = [q for q in json.loads(QUESTIONS.read_text())["short"]["questions"] if not q["answerable"]]
    assert len(questions) == 6, len(questions)

    rows, tokens = [], [0, 0]
    for q in questions:
        sandbox = CRMSandbox(pack.seed, {"environment": {}, "tool_results": {}}, index)
        sandbox.top_k = 3
        agent = SingleAgent(make_client("AGENT", budget=ledger), pack.name, rules, pack.seed["snapshot_at"], prompt_version="v2")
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
        "setting": {"model": MODEL, "mode": "single_v2", "doc": "short", "top_k": 3, "temperature": 0,
                    "turns_per_question": 1, "harness_fixtures": "none (empty environment/tool_results)"},
        "cost_ledger_batch": BATCH, "estimated_cost_usd": round(cost, 6), "tokens": {"input": tokens[0], "output": tokens[1]},
        "human_reviewed": False, "rows": rows})
    print(f"tokens in/out {tokens}, estimated ${cost:.5f}")


if __name__ == "__main__":
    main()
