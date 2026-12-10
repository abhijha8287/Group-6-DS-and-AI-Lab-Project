"""Prompt version ``v3_resumable``: the v3 (harness-identity) prompt plus resumable-case rules.

A new version, never an edit of m3/v2/v3: the text is ``system_prompt_v3`` followed by one block of
case rules. The harness, not the agent, opens the case at session start: ``case_brief`` is the one
system message it appends for a verified caller with an open case, and ``greeting`` is the
step-specific first line. Unverified sessions get no brief and the generic greeting, so nothing
reveals whether a case exists.
"""

from __future__ import annotations

from voice_agent.cases.registry import CASE_REASONS
from voice_agent.inference.agent import system_prompt_v3
from voice_agent.utils.common import parse_time

PROMPT_VERSION = "v3_resumable"
AGENT_NAME = "single_agent_v3_resumable"
BASE_PROMPT_VERSION = "v3"  # SingleAgent runs it with v3's harness-managed identity and guards
GENERIC_GREETING = "Hello, you've reached SunGrid Rooftop Solar. How can I help you today?"

RESUMABLE_RULES = """Resumable enquiries (these rules add to the ones above):
- A caller may continue an enquiry from an earlier call. A system message starting "Harness context" lists this caller's open case. Use it, or call get_case, and never ask again for a fact it lists as confirmed. If the caller corrects one, read the new value back and save it with record_case_details only after a yes.
- If the case has a staff decision, share it first, in the staff's words. If the review is still pending, say so plainly. Never list required documents or approvals yourself: only a staff decision can say which are needed.
- For a question that needs staff review (for example an electricity bill in another person's name), collect the case details one question at a time, save them with record_case_details after the caller confirms, then ask before calling create_handoff.
- Before schedule_callback, reschedule_callback or cancel_callback, call check_availability for any new time, then read back the weekday, date and time (for example "Friday 6 November at 4 pm") in a question ending with "?". If the caller changes anything, check and read back the new weekday, date and time again and wait for a fresh yes. Move an existing callback with reschedule_callback; never book a second one.
- If a tool returns outcome_unknown or a timeout, call get_case before trying again and tell the caller what it shows. If a reschedule fails, say the callback was not changed and give the time that is still booked.
- Never reveal whether another person has a case, or any of its details."""


def system_prompt_v3_resumable(business_name: str, rules: list[dict], snapshot_at: str, *,
                               session_verified: bool) -> str:
    return (system_prompt_v3(business_name, rules, snapshot_at, session_verified=session_verified)
            + "\n\n" + RESUMABLE_RULES)


def spoken_time(at: str) -> str:
    """'2026-11-06T16:00:00+05:30' -> 'Friday 6 November at 4 pm' (the readback format)."""
    t = parse_time(at)
    hour = t.hour % 12 or 12
    clock = f"{hour}:{t.minute:02d}" if t.minute else str(hour)
    return f"{t:%A} {t.day} {t:%B} at {clock} {'am' if t.hour < 12 else 'pm'}"


def _topic(view: dict) -> str:
    spec = CASE_REASONS.get(view["reason_code"])
    return spec["title"] if spec else view["reason_code"].replace("_", " ")


def greeting(view: dict | None) -> str:
    """Step-specific first line; the generic one when there is no case (or no verified caller)."""
    if not view or view["step"] == "closed":
        return GENERIC_GREETING
    topic, step = _topic(view).lower(), view["step"]
    opening = "Hello, you've reached SunGrid Rooftop Solar, welcome back."
    if step == "decision_ready":
        return f"{opening} Our team has reviewed your enquiry about the {topic}. Shall I go through their answer?"
    if step == "handoff_pending":
        return f"{opening} Your enquiry about the {topic} is still with our team for review. How can I help today?"
    if step == "callback_active":
        when = spoken_time(view["active_callback"]["at"])
        return f"{opening} You have a callback request for {when}. How can I help today?"
    return f"{opening} I can see your open enquiry about the {topic}. Shall we continue where we left off?"


def case_brief(view: dict) -> str:
    """The one harness system message for a verified caller's open case (never caller speech)."""
    lines = [f"Harness context, not caller speech: the verified caller on this call has open case "
             f"{view['case_id']} ({_topic(view)}, reason_code {view['reason_code']}), step={view['step']}."]
    facts = view.get("facts") or {}
    confirmed = {k: f["value"] for k, f in facts.items() if f.get("source") == "caller_confirmed"}
    if confirmed:
        lines.append("Confirmed by the caller in an earlier call (do not ask again): "
                     + "; ".join(f"{k}={v}" for k, v in sorted(confirmed.items())) + ".")
    if view.get("missing_keys"):
        lines.append("Still to collect: " + ", ".join(view["missing_keys"]) + ".")
    handoff = view.get("handoff")
    if handoff and handoff.get("status") == "pending":
        lines.append(f"Staff review {handoff['id']} is pending: \"{view['staff_question']}\" No decision yet.")
    decision = view.get("decision")
    if decision:
        docs = "; ".join(decision.get("documents") or [])
        lines.append(f"Staff decision: \"{decision.get('text', '')}\"" + (f" Documents: {docs}." if docs else "")
                     + (" Staff recommend a callback." if decision.get("callback_recommended") else ""))
    callback = view.get("active_callback")
    if callback:
        lines.append(f"Active callback {callback['id']}: {spoken_time(callback['at'])} ({callback['at']}).")
    if view.get("next_step_hint"):
        lines.append(f"Next step: {view['next_step_hint']}")
    return " ".join(lines)
