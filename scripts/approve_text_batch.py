"""Register one approved, capped OpenAI text batch in the cost ledger (no API call).

Paid text runs (`run_m3_pipeline.py --budget-batch`, `serve_text_api.py --budget-batch`) only send
requests inside an approved batch. This helper records who approved it and enforces a hard dollar
cap and request limit; the ledger then reserves the worst-case cost before every request.

    python3 scripts/approve_text_batch.py --id my_smoke_001 --cap 0.50 \\
        --approved-by "Your Name" --purpose "Try single_v2 on IN05"

Batch IDs can never be reused. Check spending with:  python3 scripts/approve_text_batch.py --status
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from voice_agent.models.budget import CostLedger, max_cost_usd  # noqa: E402

LEDGER = ROOT / "experiments" / "cost_ledger.json"
MODEL = "gpt-4o-mini-2024-07-18"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--id")
    p.add_argument("--cap", help="hard dollar cap for this batch, e.g. 0.50")
    p.add_argument("--approved-by")
    p.add_argument("--purpose")
    p.add_argument("--model", default=MODEL)
    p.add_argument("--requests", type=int, default=100, help="max requests (1-100)")
    p.add_argument("--allocation", default="text_development")
    p.add_argument("--status", action="store_true")
    a = p.parse_args()
    data = json.loads(LEDGER.read_text())
    if a.status:
        print(json.dumps(data["totals"], indent=2))
        return
    if not (a.id and a.cap and a.approved_by and a.purpose):
        p.error("--id, --cap, --approved-by and --purpose are required")
    if a.model not in data["models"]:
        sys.exit(f"Model {a.model} has no price entry in the ledger; add it from the official pricing page first")
    if any(b["id"] == a.id for b in data["batches"]):
        sys.exit(f"Batch {a.id} already exists; batch IDs are never reused")
    cap = Decimal(a.cap)
    per_request = max_cost_usd(a.model, 1200, data["models"])
    if not Decimal("0") < cap <= Decimal(data["allocations"][a.allocation]):
        sys.exit("Cap must be positive and within the allocation")
    ledger = CostLedger(LEDGER, data["batches"][0]["id"])
    with ledger._locked():
        data = json.loads(LEDGER.read_text())
        data["batches"].append({
            "id": a.id, "allocation": a.allocation, "approved": True,
            "approval_reference": f"{a.approved_by}: {a.purpose}",
            "approved_at_utc": datetime.now(timezone.utc).isoformat(),
            "max_cost_usd": f"{cap:.6f}", "planned_conservative_max_usd": f"{min(cap, per_request * a.requests):.6f}",
            "model": a.model, "purpose": a.purpose,
            "limits": {"max_requests": a.requests, "max_output_tokens": 1200, "max_request_bytes": 64000,
                       "max_retries": 0, "max_caller_turns": 12, "max_tool_steps": 8, "max_audio_seconds": 0},
            "requests": []})
        ledger._save(data)
    CostLedger(LEDGER, a.id).limits  # validates the new entry
    print(f"Approved batch {a.id}: cap ${cap}, up to {a.requests} requests on {a.model}. "
          f"Worst-case reservation per request ${per_request}.")


if __name__ == "__main__":
    main()
