"""Handoff reasons that a resumable case can carry.

Kept apart from ``crm.HANDOFF_REGISTRY``, which feeds the frozen Solar tool-schema enum.

* caller_keys: the details the caller must confirm before a handoff (allowed values).
* ask_patterns: regexes that recognise the agent asking for a key again (the re-ask metric).
* seed_keys: CRM fields copied into the handoff as context that was NOT re-confirmed on the call.
"""

from __future__ import annotations

from voice_agent.inference.crm import HANDOFF_REGISTRY, PICKLISTS

_TENANT = HANDOFF_REGISTRY["tenant_roof_permission_and_structure"]

CASE_REASONS = {
    "bill_in_other_name_documents": {
        "title": "Electricity bill in another person's name",
        "caller_keys": {
            "bill_holder_relationship": ["spouse", "parent", "landlord", "other"],
            "property_owner": ["self", "bill_holder", "joint", "unknown"],
            "application_type": ["net_metering", "subsidy_enquiry", "installation_enquiry"],
        },
        "ask_patterns": {
            "bill_holder_relationship": r"whose name|name on (the|your) (electricity )?bill|bill.*\bin\b.*name|"
                                        r"relationship|related to",
            "property_owner": r"who owns|owner of the (house|home|property)|own the (house|home|property)",
            "application_type": r"net[- ]metering|subsidy|type of application|"
                                r"what (are you|would you like) (applying|enquiring)",
        },
        "seed_keys": ["home_ownership", "roof_type", "monthly_bill_inr", "location", "pincode"],
        "staff_question": "Which documents must the applicant bring when the electricity bill is in a "
                          "family member's name?",
        "knowledge_ids": ["F3", "F4", "S3", "S7"],
    },
    "tenant_roof_permission_and_structure": {
        "title": "Tenant roof permission and structure review",
        "caller_keys": {"roof_permission": list(PICKLISTS["roof_permission"])},
        "ask_patterns": {"roof_permission": r"landlord|permission|approval|allowed to use the roof"},
        "seed_keys": list(_TENANT["seed_keys"]),
        "staff_question": " ".join(_TENANT["unresolved_questions"]),
        "knowledge_ids": list(_TENANT["knowledge_ids"]),
    },
}

# A case opened only to hold a callback (no staff review), e.g. the seed's historical CB00.
CALLBACK_ONLY_REASON = "callback_request"


def check_case_value(reason_code: str, key: str, value) -> str | None:
    """Error code for a caller-confirmed value that does not fit the reason's key, else None."""
    allowed = CASE_REASONS[reason_code]["caller_keys"].get(key)
    if allowed is None:
        return "unsupported_fields"
    if not isinstance(value, str) or value not in allowed:
        return f"invalid_{key}"
    return None
