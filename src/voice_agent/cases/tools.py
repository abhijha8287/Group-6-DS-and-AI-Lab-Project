"""Agent-facing tool schemas for resumable Solar enquiries (harness-managed identity, like v3).

No tool takes a contact ID: every case, callback and record tool acts for the session's verified
caller (``sandbox.session_contact_id``). The unchanged v3 Solar tools that still make sense are reused
as they are; handoff and callback tools are replaced by case-aware versions backed by the store.
"""

from __future__ import annotations

from voice_agent.cases.registry import CASE_REASONS
from voice_agent.inference.crm import TOOL_SCHEMAS_V3
from voice_agent.utils.common import deep_copy

_V3 = {t["name"]: t for t in TOOL_SCHEMAS_V3}
REUSED_V3_TOOLS = ("search_docs", "find_lead", "create_lead", "update_lead", "record_opt_out")


def _obj(properties: dict, required=None) -> dict:
    return {"type": "object", "properties": properties, "required": list(required or properties),
            "additionalProperties": False}


_DETAIL_KEYS = sorted({k for spec in CASE_REASONS.values() for k in spec["caller_keys"]})

CASE_TOOL_SCHEMAS = [
    {"name": "get_case",
     "description": "Read this caller's open enquiry case: next step, details already confirmed (never ask for "
                    "them again), staff question, staff decision if reviewed, and any saved callback request.",
     "parameters": _obj({})},
    {"name": "record_case_details",
     "description": "Save details the caller confirmed for a case that needs staff review (opens the case if "
                    "none is open). Read the details back and ask the caller to confirm first. Changing an "
                    "already-confirmed detail also needs the caller's confirmation. Keys per reason: " +
                    "; ".join(f"{code}: " + ", ".join(f"{k} ({'|'.join(v)})" for k, v in spec["caller_keys"].items())
                              for code, spec in sorted(CASE_REASONS.items())) + ".",
     "parameters": _obj({"reason_code": {"type": "string", "enum": sorted(CASE_REASONS)},
                         "details": {"type": "object",
                                     "properties": {k: {"type": "string"} for k in _DETAIL_KEYS},
                                     "additionalProperties": False}})},
    {"name": "create_handoff",
     "description": "Send the case to staff review once all its details are confirmed, after the caller agreed. "
                    "The handoff is built from the stored confirmed details. Repeating it creates nothing new.",
     "parameters": _obj({"reason_code": {"type": "string", "enum": sorted(CASE_REASONS)}})},
    {"name": "check_availability",
     "description": "Check a 30-minute callback slot (ISO time, Asia/Kolkata) on the shared callback calendar. "
                    "Required before schedule_callback or reschedule_callback.",
     "parameters": _obj({"at": {"type": "string"}})},
    {"name": "schedule_callback",
     "description": "Save a callback REQUEST for this caller at a checked time. First read back the weekday, "
                    "date and time and ask the caller to confirm; read it back again after any change. Only one "
                    "callback per case: if one exists, use reschedule_callback. Not a site visit.",
     "parameters": _obj({"at": {"type": "string"}})},
    {"name": "reschedule_callback",
     "description": "Move this caller's saved callback to a checked new time, after reading back the old and new "
                    "weekday, date and time and the caller confirming. If it fails, the original stays booked.",
     "parameters": _obj({"callback_id": {"type": "string"}, "at": {"type": "string"}})},
    {"name": "cancel_callback",
     "description": "Cancel this caller's saved callback, after reading back the time being cancelled and the "
                    "caller confirming.",
     "parameters": _obj({"callback_id": {"type": "string"}})},
]

RESUMABLE_TOOL_SCHEMAS = [deep_copy(_V3[n]) for n in REUSED_V3_TOOLS] + CASE_TOOL_SCHEMAS
RESUMABLE_TOOL_NAMES = {t["name"] for t in RESUMABLE_TOOL_SCHEMAS}
RESUMABLE_WRITE_TOOLS = {"create_lead", "update_lead", "record_opt_out", "record_case_details", "create_handoff",
                         "schedule_callback", "reschedule_callback", "cancel_callback"}
CALLBACK_WRITE_TOOLS = {"schedule_callback", "reschedule_callback", "cancel_callback"}
