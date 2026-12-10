"""Offline, conservative cost reservations for a shared text and speech budget."""

from __future__ import annotations

import json
import os
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, localcontext
from pathlib import Path

try:
    import fcntl
except ImportError:  # No safe cross-process locking on this platform.
    fcntl = None

from voice_agent.utils.common import write_json


class BudgetError(RuntimeError):
    """The ledger is invalid, unavailable, or cannot authorize a request."""


class _Busy(BudgetError):
    """Refused only because other requests are in flight; it would pass with nothing pending."""


PENDING_MESSAGE = "Pending request requires reconciliation before further paid calls"


def _money(value):
    if not isinstance(value, str):
        raise BudgetError("Money must be a decimal string")
    try:
        amount = Decimal(value)
    except InvalidOperation as exc:
        raise BudgetError("Invalid money") from exc
    if not amount.is_finite() or amount < 0:
        raise BudgetError("Money must be finite and nonnegative")
    return amount


def _int(value, minimum, maximum=None):
    if type(value) is not int or value < minimum or (maximum is not None and value > maximum):
        raise BudgetError("Invalid integer limit or token count")
    return value


def _price(model):
    if not isinstance(model, dict):
        raise BudgetError("Invalid model catalog entry")
    try:
        return (_money(model["input_usd_per_million"]),
                _money(model["output_usd_per_million"]),
                _int(model["max_input_tokens"], 1))
    except KeyError as exc:
        raise BudgetError("Incomplete model catalog entry") from exc


def max_cost_usd(model: str, max_output_tokens: int, catalog: dict) -> Decimal:
    """Price the entire input context and requested output at uncached rates."""
    try:
        input_price, output_price, max_input = _price(catalog[model])
        _int(max_output_tokens, 1, 1200)
        with localcontext() as ctx:
            prices = (input_price, output_price)
            ctx.prec = max(28, max(p.adjusted() for p in prices) - min(p.as_tuple().exponent for p in prices)
                           + len(str(max_input)) + len(str(max_output_tokens)) + 12)
            return (input_price * max_input + output_price * max_output_tokens) / Decimal(1_000_000)
    except (KeyError, TypeError) as exc:
        raise BudgetError("Unknown model") from exc


def _usage_cost(usage, model, max_output):
    if not isinstance(usage, dict):
        raise BudgetError("Missing usage")
    input_price, output_price, max_input = _price(model)
    try:
        prompt = _int(usage["prompt_tokens"], 0, max_input)
        completion = _int(usage["completion_tokens"], 0, max_output)
    except KeyError as exc:
        raise BudgetError("Missing usage tokens") from exc
    if "detailed_pricing" in model and "realtime" in usage:
        return _realtime_cost(usage["realtime"], model["detailed_pricing"], prompt, completion)
    return (input_price * prompt + output_price * completion) / Decimal(1_000_000)


def _realtime_cost(detail, price, prompt, completion):
    """Realtime responses bill text/audio and cached/uncached tokens at different rates."""
    try:
        inp, out = detail["input_token_details"], detail["output_token_details"]
        cached = inp.get("cached_tokens_details") or {}
        text_in, audio_in = _int(inp.get("text_tokens", 0), 0), _int(inp.get("audio_tokens", 0), 0)
        text_c, audio_c = _int(cached.get("text_tokens", 0), 0, text_in), _int(cached.get("audio_tokens", 0), 0, audio_in)
        text_out, audio_out = _int(out.get("text_tokens", 0), 0), _int(out.get("audio_tokens", 0), 0)
        if text_in + audio_in > prompt or text_out + audio_out > completion:
            raise BudgetError("Realtime usage details exceed totals")
        p = {k: _money(price[k]) for k in ("text_input", "text_cached", "text_output",
                                            "audio_input", "audio_cached", "audio_output")}
    except (KeyError, TypeError, AttributeError) as exc:
        raise BudgetError("Incomplete realtime usage or pricing") from exc
    # Any input tokens not broken down by modality are charged at the audio (highest) input rate.
    other_in = prompt - text_in - audio_in
    other_out = completion - text_out - audio_out
    return ((text_in - text_c) * p["text_input"] + text_c * p["text_cached"]
            + (audio_in - audio_c) * p["audio_input"] + audio_c * p["audio_cached"] + other_in * p["audio_input"]
            + text_out * p["text_output"] + audio_out * p["audio_output"] + other_out * p["audio_output"]) / Decimal(1_000_000)


def _metered_price(model):
    if not isinstance(model, dict) or model.get("billing_unit") not in ("audio_second", "character"):
        raise BudgetError("Invalid metered model")
    return _money(model.get("unit_price_usd"))


def _limits(batch):
    limits = batch.get("limits")
    if not isinstance(limits, dict):
        raise BudgetError("Missing limits")
    metered = "max_units_per_request" in limits
    for name, low, high in (("max_requests", 1, 100), ("max_output_tokens", 1, 1200),
                            ("max_request_bytes", 1, 700000 if metered else 256000), ("max_retries", 0, 1),
                            ("max_caller_turns", 1, 12), ("max_tool_steps", 1, 8),
                            ("max_audio_seconds", 0, 20 if metered else 0)):
        if name not in limits:
            raise BudgetError("Missing limit: " + name)
        _int(limits[name], low, high)
    return limits


class CostLedger:
    def __init__(self, path: Path, batch_id: str, *, max_concurrent: int = 1,
                 wait_timeout_s: float = 300.0, poll_interval_s: float = 0.25):
        """max_concurrent=1 (default): any pending request anywhere in the ledger blocks a new one, at once.
        max_concurrent=N: up to N requests may be pending, and every cap must still hold with all pending
        worst-case reservations counted as spent. A refusal caused only by in-flight requests waits
        (poll_interval_s) up to wait_timeout_s for them to settle; any other refusal fails at once."""
        if type(max_concurrent) is not int or not 1 <= max_concurrent <= 8:
            raise BudgetError("max_concurrent must be an integer from 1 to 8")
        self.path = Path(path)
        self.batch_id = batch_id
        self.max_concurrent = max_concurrent
        self.wait_timeout_s = wait_timeout_s
        self.poll_interval_s = poll_interval_s

    @contextmanager
    def _locked(self):
        if fcntl is None:
            raise BudgetError("Cross-process locking unavailable")
        try:
            with self.path.with_name(self.path.name + ".lock").open("a") as lock:
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
                try:
                    with localcontext() as ctx:
                        ctx.prec = 256
                        yield
                finally:
                    fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
        except (OSError, InvalidOperation, OverflowError) as exc:
            raise BudgetError("Ledger lock or I/O failed") from exc

    def _save(self, data):
        write_json(self.path, data)
        # A request must not leave the machine before its reservation is durable.
        with self.path.open("rb") as handle:
            os.fsync(handle.fileno())
        directory = os.open(self.path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)

    def _load(self, require_target=True):
        try:
            with self.path.open(encoding="utf-8") as handle:
                data = json.load(handle)
            if not isinstance(data, dict) or not isinstance(data["models"], dict) or not isinstance(data["allocations"], dict) or not isinstance(data["batches"], list):
                raise BudgetError("Invalid ledger")
            credit = _money(data["starting_credit_usd"])
            allocations = {name: _money(value) for name, value in data["allocations"].items()}
            batches = data["batches"]
            if any(not isinstance(batch, dict) for batch in batches):
                raise BudgetError("Invalid batch")
            ids = [batch.get("id") for batch in batches]
            if any(not isinstance(item, str) or not item for item in ids) or len(set(ids)) != len(ids):
                raise BudgetError("Invalid batch IDs")
            matches = [batch for batch in batches if batch["id"] == self.batch_id]
            if require_target and len(matches) != 1:
                raise BudgetError("Batch not found")
            target = matches[0] if matches else None
            if require_target and (target.get("approved") is not True or not isinstance(target.get("approval_reference"), str) or not target["approval_reference"].strip()):
                raise BudgetError("Batch is not approved")
            groups = {}
            for batch in batches:
                if batch.get("allocation") not in allocations:
                    raise BudgetError("Unknown allocation")
                ceiling = _money(batch["max_cost_usd"])
                if ceiling > allocations[batch["allocation"]] or ceiling > credit:
                    raise BudgetError("Batch ceiling exceeds allocation or credit")
                if batch.get("model") not in data["models"]:
                    raise BudgetError("Unknown model")
                model = data["models"][batch["model"]]
                limits = _limits(batch)
                if "billing_unit" in model:
                    _metered_price(model)
                    _int(limits.get("max_units_per_request"), 1)
                    _int(limits.get("max_units_per_batch"), 1)
                else:
                    if "max_units_per_request" in limits:
                        raise BudgetError("Metered limits on text model")
                    _price(model)
                group = batch.get("approval_group")
                if group is not None:
                    if not isinstance(group, str) or not group:
                        raise BudgetError("Invalid approval group")
                    cap = _money(batch["group_max_cost_usd"]) if "group_max_cost_usd" in batch else None
                    if group in groups and groups[group] != cap:
                        raise BudgetError("Inconsistent group cap")
                    groups[group] = cap
                elif "group_max_cost_usd" in batch:
                    raise BudgetError("Group cap without group")
                if not isinstance(batch.get("requests"), list):
                    raise BudgetError("Invalid requests")
            return data, target, credit, allocations
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise BudgetError("Cannot read valid ledger") from exc

    def _totals(self, data, credit):
        recorded = Decimal(0)
        held = Decimal(0)
        batch_costs = {}
        allocation_costs = {name: Decimal(0) for name in data["allocations"]}
        for batch in data["batches"]:
            subtotal = Decimal(0)
            seen = set()
            for request in batch["requests"]:
                if not isinstance(request, dict) or not isinstance(request.get("id"), str) or request["id"] in seen:
                    raise BudgetError("Invalid request entry")
                seen.add(request["id"])
                reservation = _money(request.get("reserve_max_cost_usd"))
                model = data["models"][batch["model"]]
                metered = "billing_unit" in model
                if metered:
                    maximum = _int(request.get("max_units"), 1, batch["limits"]["max_units_per_request"])
                    required = _metered_price(model) * maximum
                else:
                    maximum = _int(request.get("max_output_tokens"), 1, batch["limits"]["max_output_tokens"])
                    required = max_cost_usd(batch["model"], maximum, data["models"])
                if reservation < required:
                    raise BudgetError("Reservation below required cost")
                cost = reservation
                if request.get("status") == "reconciled":
                    try:
                        cost = (_metered_price(model) * _int(request.get("units"), 0, maximum)
                                if metered else _usage_cost(request.get("usage"), model, maximum))
                    except BudgetError:
                        held += reservation
                    else:
                        recorded += cost
                else:
                    held += reservation
                subtotal += cost
            batch_costs[batch["id"]] = subtotal
            allocation_costs[batch["allocation"]] += subtotal
        data["totals"] = {"recorded_usage_usd": str(recorded), "unreconciled_max_usd": str(held),
                          "remaining_credit_estimate_usd": str(credit - recorded - held)}
        return batch_costs, allocation_costs, recorded + held

    def _check_budget(self, data, batch, credit, allocations, batch_costs, allocation_costs, total, cost):
        group = batch.get("approval_group")
        group_cost = sum((batch_costs[b["id"]] for b in data["batches"]
                          if b.get("approval_group") == group), Decimal(0)) if group is not None else Decimal(0)
        if (batch_costs[batch["id"]] + cost > _money(batch["max_cost_usd"])
                or allocation_costs[batch["allocation"]] + cost > allocations[batch["allocation"]]
                or total + cost > credit
                or ("group_max_cost_usd" in batch and group_cost + cost > _money(batch["group_max_cost_usd"]))):
            raise BudgetError("Budget exceeded")

    def _pending(self, data):
        """Pending requests as (batch, request). With the default single-flight rule any pending one refuses."""
        pending = [(b, r) for b in data["batches"] for r in b["requests"] if r.get("status") == "pending"]
        if self.max_concurrent == 1 and pending:
            # A lost response or failed halt write must block every later paid send.
            raise BudgetError(PENDING_MESSAGE)
        return pending

    def _admit(self, data, batch, credit, allocations, batch_costs, allocation_costs, total, cost, pending):
        """Cap checks with pending reservations counted as spent. When they fail, or too many requests are in
        flight, decide whether the refusal is only due to concurrency (wait) or would happen anyway (fail)."""
        if not pending:
            self._check_budget(data, batch, credit, allocations, batch_costs, allocation_costs, total, cost)
            return
        # Settled-only view: what the caps would see if every pending request cost nothing.
        settled_batch, settled_alloc, settled_total = dict(batch_costs), dict(allocation_costs), total
        for owner, request in pending:
            held = _money(request.get("reserve_max_cost_usd"))
            settled_batch[owner["id"]] -= held
            settled_alloc[owner["allocation"]] -= held
            settled_total -= held
        self._check_budget(data, batch, credit, allocations, settled_batch, settled_alloc, settled_total, cost)
        if len(pending) >= self.max_concurrent:
            raise _Busy(PENDING_MESSAGE)
        try:
            self._check_budget(data, batch, credit, allocations, batch_costs, allocation_costs, total, cost)
        except BudgetError:
            raise _Busy("Pending reservations leave too little budget; waiting for reconciliation") from None

    def _waiting(self, attempt):
        """Run one locked reservation attempt; on a concurrency-only refusal sleep (lock released) and retry."""
        deadline = time.monotonic() + self.wait_timeout_s
        while True:
            try:
                return attempt()
            except _Busy as busy:
                if self.max_concurrent == 1 or time.monotonic() >= deadline:
                    raise BudgetError(f"{busy} (waited up to {self.wait_timeout_s:g} s)") from None
            time.sleep(self.poll_interval_s)

    @property
    def limits(self):
        with self._locked():
            _, batch, _, _ = self._load()
            return dict(_limits(batch))

    def reserve(self, model: str, max_output_tokens: int, request_bytes: int, role: str, attempt: int) -> str:
        if self.max_concurrent == 1:
            return self._reserve_once(model, max_output_tokens, request_bytes, role, attempt)
        return self._waiting(lambda: self._reserve_once(model, max_output_tokens, request_bytes, role, attempt))

    def _reserve_once(self, model, max_output_tokens, request_bytes, role, attempt):
        with self._locked():
            data, batch, credit, allocations = self._load()
            limits = _limits(batch)
            if any(b.get("halted", False) is not False for b in data["batches"]):
                raise BudgetError("Ledger has a halted batch; billing review is required")
            if model != batch["model"] or role not in ("AGENT", "SIMULATOR", "JUDGE"):
                raise BudgetError("Model or role not permitted")
            _int(max_output_tokens, 1, limits["max_output_tokens"])
            _int(request_bytes, 1, limits["max_request_bytes"])
            _int(attempt, 0, limits["max_retries"])
            if len(batch["requests"]) >= limits["max_requests"]:
                raise BudgetError("Request count exceeded")
            batch_costs, allocation_costs, total = self._totals(data, credit)
            pending = self._pending(data)
            cost = max_cost_usd(model, max_output_tokens, data["models"])
            self._admit(data, batch, credit, allocations, batch_costs, allocation_costs, total, cost, pending)
            request_id = f"{self.batch_id}-{len(batch['requests']) + 1}"
            if any(r["id"] == request_id for r in batch["requests"]):
                raise BudgetError("Duplicate request ID")
            batch["requests"].append({"id": request_id, "model": model, "role": role,
                                      "attempt": attempt, "timestamp": datetime.now(timezone.utc).isoformat(),
                                      "max_output_tokens": max_output_tokens, "request_bytes": request_bytes,
                                      "reserve_max_cost_usd": str(cost), "status": "pending"})
            self._totals(data, credit)
            self._save(data)
            return request_id

    def reserve_metered(self, model: str, units: int, request_bytes: int) -> str:
        if self.max_concurrent == 1:
            return self._reserve_metered_once(model, units, request_bytes)
        return self._waiting(lambda: self._reserve_metered_once(model, units, request_bytes))

    def _reserve_metered_once(self, model, units, request_bytes):
        with self._locked():
            data, batch, credit, allocations = self._load()
            limits = _limits(batch)
            if any(b.get("halted", False) is not False for b in data["batches"]):
                raise BudgetError("Ledger has a halted batch; billing review is required")
            if model != batch["model"]:
                raise BudgetError("Model not permitted")
            price = _metered_price(data["models"][model])
            _int(units, 1, limits["max_units_per_request"])
            _int(request_bytes, 1, limits["max_request_bytes"])
            if len(batch["requests"]) >= limits["max_requests"]:
                raise BudgetError("Request count exceeded")
            batch_costs, allocation_costs, total = self._totals(data, credit)
            pending = self._pending(data)
            if sum(r["max_units"] for r in batch["requests"]) + units > limits["max_units_per_batch"]:
                raise BudgetError("Batch unit limit exceeded")
            cost = price * units
            self._admit(data, batch, credit, allocations, batch_costs, allocation_costs, total, cost, pending)
            request_id = f"{self.batch_id}-{len(batch['requests']) + 1}"
            if any(r["id"] == request_id for r in batch["requests"]):
                raise BudgetError("Duplicate request ID")
            batch["requests"].append({"id": request_id, "model": model,
                                      "timestamp": datetime.now(timezone.utc).isoformat(),
                                      "max_units": units, "request_bytes": request_bytes,
                                      "reserve_max_cost_usd": str(cost), "status": "pending"})
            self._totals(data, credit)
            self._save(data)
            return request_id

    def _finish(self, request_id, usage=None, error_type=None, halt=False, metered=False):
        with self._locked():
            data, batch, credit, _ = self._load()
            self._totals(data, credit)
            matches = [request for request in batch["requests"] if request["id"] == request_id]
            if len(matches) != 1 or matches[0].get("status") != "pending":
                raise BudgetError("Request not pending")
            request = matches[0]
            error = None
            if error_type is not None:
                request.update(status="failed", error_type=error_type)
                if halt:
                    batch.update(halted=True, halt_reason=error_type)
            else:
                try:
                    if metered:
                        _metered_price(data["models"][batch["model"]])
                        _int(usage, 0, request.get("max_units"))
                    else:
                        _usage_cost(usage, data["models"][batch["model"]], request["max_output_tokens"])
                except (BudgetError, KeyError) as exc:
                    request.update(status="failed", error_type="invalid_usage")
                    batch.update(halted=True, halt_reason="invalid_usage")
                    error = exc
                else:
                    if metered:
                        request.update(status="reconciled", units=usage)
                    else:
                        kept = {"prompt_tokens": usage["prompt_tokens"], "completion_tokens": usage["completion_tokens"]}
                        if "realtime" in usage:  # needed later by _usage_cost for text/audio/cached rates
                            kept["realtime"] = usage["realtime"]
                        request.update(status="reconciled", usage=kept)
            self._totals(data, credit)
            self._save(data)
            if error:
                raise BudgetError("Invalid usage") from error

    def halt(self, reason: str) -> None:
        if not isinstance(reason, str) or not reason or len(reason) > 100 or not all(c.isalnum() or c in "_-" for c in reason):
            raise BudgetError("Invalid halt reason")
        with self._locked():
            data, batch, credit, _ = self._load()
            batch.update(halted=True, halt_reason=reason)
            self._totals(data, credit)
            self._save(data)

    def reconcile(self, request_id: str, usage: dict) -> None:
        self._finish(request_id, usage=usage)

    def reconcile_metered(self, request_id: str, units: int) -> None:
        self._finish(request_id, usage=units, metered=True)

    def fail(self, request_id: str, error_type: str, *, halt: bool = False) -> None:
        if not isinstance(error_type, str) or not error_type or len(error_type) > 100 or not all(c.isalnum() or c in "_-" for c in error_type):
            raise BudgetError("Invalid error type")
        self._finish(request_id, error_type=error_type, halt=halt)
