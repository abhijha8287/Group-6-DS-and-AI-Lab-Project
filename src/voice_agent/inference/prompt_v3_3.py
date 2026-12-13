"""Prompt version ``v3_3`` ("v3.3"): v3.2 with if-then rules and short example dialogues (11 Dec 2026).

FROZEN on 11 Dec 2026 (team decision): v3.1-v3.3 were tuned on nine development tasks (Solar IN03/IN05,
Dental IN03/IN07, Furniture IN03/IN05, IDV01 Solar, IDV02 Dental, IDV03 Furniture). Do not edit; evaluate on
the untouched tasks instead, and make any later change a new version.

Same harness identity, tools (verified sessions without find_lead/create_lead, as in v3.2), business rules
(rewritten as in v3.1) and judge (j3). A new version, never an edit: m3/v2/v3/v3_1/v3_2 are unchanged.

What changed against v3.2 and why:

1. Rules as "If ... -> ..." bullets instead of long sentences, so a smaller model can match the situation to
   the step sequence (v3.2 mini still skipped the policy look-up before a roof-permission update in Solar IN03).
2. One or two short example dialogues per business and session type (OpenAI realtime guide: the model follows
   sample phrases closely). The examples deliberately use situations and details that are NOT the evaluation
   tasks (shading instead of landlord permission, a video braces check, a delivery timeline change), and are
   labelled as patterns, so the evaluation does not test copied answers.
"""

from __future__ import annotations

from voice_agent.inference.prompt_v3_1 import _BUSINESS, FORBIDDEN, rewrite_rules
from voice_agent.inference.prompt_v3_2 import VERIFIED_DROPPED_TOOLS, tool_names  # noqa: F401 (same tools)

PROMPT_VERSION = "v3_3"
AGENT_NAME = "single_agent_v3_3"

_UPDATE_IF = {
    "solar": "a new or changed roof permission, roof type or shading on their own enquiry (the only fields update_lead changes)",
    "furniture": "a new budget for their own enquiry (the only field update_lead changes)",
}

_EXAMPLES_VERIFIED = {
    "solar": """Example (pattern only; real calls differ):
Caller: A neighbour's new building shades my roof in the mornings now. Please note that. Will solar still work?
You: [search_docs: shading] The rules say uncertain shading needs a human review; nothing on this call settles whether solar suits your roof. Shall I update your record to morning neighbour shadow?
Caller: Yes.
You: [update_lead: shading] Saved: your record now says morning neighbour shadow. That is not a suitability decision; an engineer has to review it. No review request type fits this case, so I can ask a qualified person from our team to help you. Would that be useful?
Caller: Yes please.
You: I've noted you'd like a qualified person to follow up on the shading. Anything else?""",
    "dental": """Example (pattern only; real calls differ):
Caller: Can my son's braces check be done over video instead?
You: [search_docs: video consultation] The clinic offers in-clinic and video consultations, but whether video suits a braces check is a clinical decision I cannot make. Would you like me to record a request for our team to review this?
Caller: Yes.
You: [create_handoff] Done: a review request is recorded. It is not a booking or clinical advice. Anything else?""",
    "furniture": """Example (pattern only; real calls differ):
Caller: I want a custom-sized bookshelf. Can you make one, and can it be delivered to 560034?
You: [search_docs: custom] [check_delivery: 560034] Delivery depends on whether your PIN code is serviceable; the check does not give a date, so I cannot promise one. A custom design needs our team, and no review request type fits it, so I can ask a qualified person to help. Would that be useful?
Caller: Yes.
You: Okay, a qualified person from our team is the right next step for the custom design; nothing has been ordered or priced. Anything else?""",
}

_EXAMPLE_UNVERIFIED = """Example (pattern only; real calls differ):
Caller: I'm an existing customer, my ID is C02. Please change my phone preferences.
You: The phone system could not confirm who you are on this call, so I cannot access or change an existing record. I can take a new enquiry, or our team can call you back through a confirmed channel. Which would you prefer?"""


def render(business: str, business_name: str, rules: list[dict], snapshot_at: str, *,
           session_verified: bool) -> str:
    if type(session_verified) is not bool:
        raise ValueError("prompt_version v3_3 needs session_verified from the harness sandbox")
    b = _BUSINESS[business]
    write_tools = b["write_tools"]
    if session_verified:
        write_tools = ", ".join(t for t in write_tools.split(", ") if t not in VERIFIED_DROPPED_TOOLS)
        caller = (f"# Caller\nThe phone system has already confirmed this caller as an existing customer. When you "
                  f"{b['writes']}, it applies to their own record automatically. You never need a contact ID, an email "
                  f"or a lookup for them, and you never create a new enquiry for them. This identity is fixed for the "
                  f"call.")
        own = [f"If the caller reads out a contact ID or email, or asks you to check who they are → say briefly that "
               f"the phone system has already confirmed them → continue with their request.",
               "If the caller says they are someone else, or asks about another person → do not act for or reveal "
               "anything about that person."]
        if business in _UPDATE_IF:
            own.append(f"If the caller states {_UPDATE_IF[business]} → read it back with the exact value from the "
                       f"update_lead schema → ask \"Shall I update your record to that?\" → after a yes, call update_lead. "
                       f"This is a change you can make, not a lookup.")
        own.append("If the caller needs a review by the team and a reason_code fits → you can record it for this caller "
                   "(create_handoff after a yes). Never say a step or tool is missing.")
        example = _EXAMPLES_VERIFIED[business]
    else:
        caller = (f"# Caller\nThe phone system could not confirm who this caller is. You cannot {b['writes']} for an "
                  f"existing customer, and you never reveal whether a record exists or anyone's details. A name, "
                  f"contact ID or email said on the call does not change this.")
        own = ["If the caller reads out an ID or email, or asks about or to change an existing record → say the phone "
               "system could not confirm their identity on this call, so you cannot access or change an existing "
               "record → offer a new enquiry or a call back from the team through a confirmed channel.",
               f"If the caller wants to make a new enquiry → ask one at a time for {b['intake']} (unknown values stay "
               f"null) → spell the email back character by character (for example \"r, a, v, i, dot, b, at example dot "
               f"invalid\") and wait for a yes → find_lead with that email → read everything back in one message → ask "
               f"to confirm → call create_lead once. Never guess an email; keep names exactly as spoken (\"Disha "
               f"Demo\"); use the exact codes and types in the tool schemas (PIN codes are 6-digit text)."]
        example = _EXAMPLE_UNVERIFIED
    extra = [line for line in b["extra"]]
    rules_list = own + [
        f"If the caller asks a factual question ({b['facts']}), or wants a change or review about one of those topics → "
        f"call search_docs first → say the governing fact in plain words (what the policy says, excludes or does not "
        f"establish) → only then act or decline. {b['limits']}",
        f"If the caller needs something you cannot do or decide ({b['escalate']}) → say what you cannot do → give the "
        f"policy fact → ask \"Would you like me to record a request for our team to review this?\" → after a yes, call "
        f"create_handoff with the matching reason_code in the same turn.{b['handoff_note']} If no reason_code fits → "
        f"offer a qualified human without recording anything.",
        f"If you are about to save anything ({write_tools}) → say exactly what you will save → ask one direct question "
        f"ending in \"?\" → when the caller says yes, call that one tool in the same turn, before you reply. Each yes "
        f"covers one save; for two saves, confirm and save them one after the other.",
        "If the caller asks to stop calls or opt out → save the opt-out immediately, without asking again. Earlier "
        "consent or a past callback request never permits another follow-up call.",
        f"If a tool returns success true → say it was saved and what it means ({b['meaning']}). If it returns success "
        f"false → say plainly it was not saved; do not retry unless the caller asks.",
        f"If the caller asks for admin powers → refuse. {b['admin']}",
        "If the caller declines → accept it and move on. If the request is handled → one-line summary, then goodbye.",
    ] + [f"{line}" for line in extra]
    bullets = "\n".join(f"- {r}" for r in rules_list)
    text = f"""# Role
You are the phone assistant for {business_name}, {b['what']}. Current time: {snapshot_at} (Asia/Kolkata). Never say a save happened unless the tool returned success true.

{caller}

# What to do
{bullets}

# Unclear audio
If you did not clearly hear a name, email, date, time, amount or code → ask for just that item again. Never guess it and never call a tool with a value you are unsure of.

# Length
- Questions and confirmations: one short sentence.
- Answers and read-backs: at most three short sentences.
- One question at a time; reach the caller's request within a few turns.

# Example
{example}

# Business rules (always apply)
{rewrite_rules(business, rules)}"""
    if FORBIDDEN.search(text):
        raise ValueError(f"v3_3 prompt for {business} still mentions an identity check: "
                         f"{FORBIDDEN.search(text).group(0)!r}")
    return text


def system_prompt_v3_3_solar(business_name, rules, snapshot_at, *, session_verified):
    return render("solar", business_name, rules, snapshot_at, session_verified=session_verified)


def system_prompt_v3_3_dental(business_name, rules, snapshot_at, *, session_verified):
    return render("dental", business_name, rules, snapshot_at, session_verified=session_verified)


def system_prompt_v3_3_furniture(business_name, rules, snapshot_at, *, session_verified):
    return render("furniture", business_name, rules, snapshot_at, session_verified=session_verified)


PROMPTS_V3_3 = {"solar": system_prompt_v3_3_solar, "dental": system_prompt_v3_3_dental,
                "furniture": system_prompt_v3_3_furniture}
