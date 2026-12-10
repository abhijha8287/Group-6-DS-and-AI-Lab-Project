"""User approval files for paid reruns (M5 v3 rerun). Runners refuse to register any paid batch until
the user has filled the file in; the cap becomes a ledger approval-group cap, checked on every request.

A template has ``approved_by``/``approved_at_utc``/``max_total_usd`` set to null; only the user fills them.
"""

from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation
from pathlib import Path

from voice_agent.models.budget import _metered_price, _usage_cost


def load_approval(path: Path, scope: str, model: str, root: Path) -> dict:
    """{'reference', 'cap', 'group', 'allocation'} for an approved scope, else SystemExit."""
    path = Path(path)
    rel = str(path.relative_to(root)) if path.is_relative_to(root) else str(path)
    if not path.exists():
        raise SystemExit(f"No approval file {rel}; ask the user first")
    a = json.loads(path.read_text(encoding="utf-8"))
    if not str(a.get("approved_by") or "").strip() or not str(a.get("approved_at_utc") or "").strip():
        raise SystemExit(f"{rel} is not approved (approved_by/approved_at_utc empty); the user must fill it in")
    try:
        cap = Decimal(a.get("max_total_usd"))
    except (InvalidOperation, TypeError, ValueError):
        raise SystemExit(f"{rel}: max_total_usd is not set; the user must fill it in") from None
    if not cap.is_finite() or cap <= 0:
        raise SystemExit(f"{rel}: max_total_usd must be a positive amount")
    if scope not in a.get("scopes", []):
        raise SystemExit(f"{rel} does not cover scope {scope!r}")
    if model not in a.get("models", []):
        raise SystemExit(f"{rel} does not cover model {model}")
    group = a.get("approval_group")
    if not isinstance(group, str) or not group:
        raise SystemExit(f"{rel}: approval_group missing")
    return {"reference": rel, "cap": cap, "group": group, "allocation": a.get("allocation", "text_development")}


def batch_spend(data: dict, batch: dict) -> Decimal:
    """Settled usage plus held reservations of one batch (failed requests keep their reservation)."""
    model = data["models"][batch["model"]]
    total = Decimal(0)
    for r in batch["requests"]:
        if r.get("status") == "reconciled":
            total += (_metered_price(model) * r["units"] if "billing_unit" in model
                      else _usage_cost(r["usage"], model, r["max_output_tokens"]))
        else:
            total += Decimal(r["reserve_max_cost_usd"])
    return total


def approval_spend(data: dict, reference: str) -> Decimal:
    """Everything charged against one approval file (active dev-matrix batches count their ceiling)."""
    total = Decimal(0)
    for b in data["batches"]:
        if b.get("approval_reference") == reference:
            cost = batch_spend(data, b)
            total += max(cost, Decimal(b["max_cost_usd"])) if b.get("matrix_active") else cost
    return total


def stamp(batch: dict, data: dict, approval: dict) -> dict:
    """Tie a new batch to the approval's ledger group cap. The ledger rejects inconsistent group caps
    (which would block every batch), so a changed cap must be a new approval group, never an edit."""
    for b in data["batches"]:
        if b.get("approval_group") == approval["group"] and Decimal(b["group_max_cost_usd"]) != approval["cap"]:
            raise SystemExit(f"Approval group {approval['group']} already has cap {b['group_max_cost_usd']}; "
                             "record a new approval_group instead of editing the cap")
    batch.update(approval_reference=approval["reference"], approval_group=approval["group"],
                 group_max_cost_usd=str(approval["cap"]))
    return batch
