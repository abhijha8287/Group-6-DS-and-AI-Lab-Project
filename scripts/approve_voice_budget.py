#!/usr/bin/env python3
"""Register the user's $2 M4 Steps 15–17 approval in the canonical ledger.

--approval-reference must identify the actual user approval; this script does not
create an approval document or claim that the reference itself contains one.
"""
import argparse
import re
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from voice_agent.models.budget import BudgetError, CostLedger, _price

LEDGER = Path(__file__).resolve().parents[1] / "experiments" / "cost_ledger.json"


# Metered catalog entries. Newer models use OpenAI's published per-minute estimate converted to the
# ledger's units: gpt-transcribe $0.0045/min -> per second; gpt-4o-mini-tts is token-billed (~$0.015/min
# estimate), recorded at ~1.5x that estimate per character (~900 characters/min) so caps are not under-reserved.
SPEECH_CATALOG = {
    "whisper-1": {"billing_unit": "audio_second", "unit_price_usd": "0.0001"},
    "tts-1": {"billing_unit": "character", "unit_price_usd": "0.000015"},
    "gpt-transcribe": {"billing_unit": "audio_second", "unit_price_usd": "0.000075",
                       "pricing_basis": "OpenAI pricing page $0.0045/min estimate, checked 2026-11-25"},
    "gpt-4o-mini-tts-2025-12-15": {"billing_unit": "character", "unit_price_usd": "0.000025",
                                   "pricing_basis": "Token-billed; ~1.5x OpenAI's ~$0.015/min estimate at ~900 characters/min, checked 2026-11-25"},
}


def register(path, group_id, approval_reference, stt_model="whisper-1", tts_model="tts-1"):
    if not isinstance(group_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", group_id):
        raise BudgetError("Invalid group ID")
    if not isinstance(approval_reference, str) or not approval_reference.strip():
        raise BudgetError("Approval reference required")
    ledger = CostLedger(path, "")
    with ledger._locked():
        data, _, credit, allocations = ledger._load(require_target=False)
        ids = [group_id + suffix for suffix in ("__agent", "__stt", "__tts")]
        if any(b.get("approval_group") == group_id or b["id"] in ids
               or (b.get("approval_reference") == approval_reference and "group_max_cost_usd" in b)
               for b in data["batches"]):
            raise BudgetError("Group, batch or capped approval already exists")
        if any(b.get("halted", False) is not False for b in data["batches"]):
            raise BudgetError("Ledger has a halted batch")
        if any(r.get("status") == "pending" for b in data["batches"] for r in b["requests"]):
            raise BudgetError("Ledger has a pending request")
        _, allocation_costs, total = ledger._totals(data, credit)
        cap = Decimal("2.00")
        if "audio_experiments" not in allocations or allocation_costs["audio_experiments"] + cap > allocations["audio_experiments"] or total + cap > credit:
            raise BudgetError("Insufficient allocation or credit")
        text_model = "gpt-4o-mini-2024-07-18"
        if text_model not in data["models"] or _price(data["models"][text_model]) != (Decimal("0.15"), Decimal("0.60"), 128000) or "billing_unit" in data["models"][text_model]:
            raise BudgetError("Unexpected text model catalog")
        speech_models = {stt_model: SPEECH_CATALOG[stt_model], tts_model: SPEECH_CATALOG[tts_model]}
        for name, entry in speech_models.items():
            if name in data["models"] and data["models"][name] != entry:
                raise BudgetError("Speech model catalog collision")
        for name, entry in speech_models.items():
            data["models"].setdefault(name, entry)
        limits = {"max_requests": 100, "max_output_tokens": 800, "max_request_bytes": 256000,
                  "max_retries": 0, "max_caller_turns": 12, "max_tool_steps": 8, "max_audio_seconds": 0}
        for batch_id, model in zip(ids, (text_model, stt_model, tts_model)):
            batch_limits = limits.copy()
            if model == stt_model:
                batch_limits.update(max_units_per_request=21, max_units_per_batch=2100,
                                    max_request_bytes=700000, max_audio_seconds=20)
            elif model == tts_model:
                batch_limits.update(max_units_per_request=8000, max_units_per_batch=133333,
                                    max_request_bytes=64000)
            data["batches"].append({"id": batch_id, "allocation": "audio_experiments", "approved": True,
                                    "approval_reference": approval_reference, "approval_group": group_id,
                                    "group_max_cost_usd": "2.00", "max_cost_usd": "2.00", "model": model,
                                    "limits": batch_limits, "requests": []})
        ledger._totals(data, credit)
        ledger._save(data)
    return ids


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--group-id", default="m4_voice_001")
    parser.add_argument("--approval-reference", required=True, help="Reference to the user's $2 approval for M4 Steps 15–17")
    parser.add_argument("--stt-model", default="whisper-1", choices=[m for m, e in SPEECH_CATALOG.items() if e["billing_unit"] == "audio_second"])
    parser.add_argument("--tts-model", default="tts-1", choices=[m for m, e in SPEECH_CATALOG.items() if e["billing_unit"] == "character"])
    args = parser.parse_args()
    try:
        ids = register(LEDGER, args.group_id, args.approval_reference, args.stt_model, args.tts_model)
    except BudgetError as exc:
        parser.error(str(exc))
    print("\n".join(ids))


if __name__ == "__main__":
    main()
