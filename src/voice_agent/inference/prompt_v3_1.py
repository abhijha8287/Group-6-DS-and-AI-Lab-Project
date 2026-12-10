"""Prompt version ``v3_1`` ("v3.1"): the harness-identity (v3) single agent, rewritten after the paid
Realtime v3 pilot (experiments/runs/m5_realtime_rt21*_v3*).

Same identity protocol and tools as v3 (``identity_mode="harness"``, ``TOOL_SCHEMAS_V3`` and the
dental/furniture ``TOOL_SCHEMAS_V3``); only the instructions differ. A new version, never an edit:
m3/v2/v3 stay byte-identical (their hashes are pinned in tests/test_identity_modes.py).

What changed against v3 and why (pilot failure groups):

1. Identity contradiction. v3 kept the frozen business rules verbatim (S1 still says "verify with
   verify_identity") under a heading note, and both Realtime models refused to act ("there is no
   verification tool"). v3.1 rewrites the rule text at render time (``rewrite_rules``; the frozen
   knowledge packs are untouched), so no rule asks the agent to check identity, and tells the agent
   what to say when a caller reads out an ID or email. The prompt never mentions a verification step
   or tool (``FORBIDDEN`` is asserted on every render).
2. Escalation: one procedure (limit, policy fact, direct "?" offer, create_handoff after the yes).
3. Caveats: state the governing fact from search_docs or the rules before acting or declining.
4. Voice capture: spell the email back and get a yes before find_lead/create_lead; names as spoken.
5. Confirmation and failure discipline: one write per yes, no retry after a failure, no success
   claim without success true, reach the action within a few turns.
"""

from __future__ import annotations

import re

PROMPT_VERSION = "v3_1"
AGENT_NAME = "single_agent_v3_1"

# Words the rendered v3.1 prompt must never contain: no instruction to check identity and no
# mention of a verification tool. ("verified", as in "the verified caller", is allowed.)
FORBIDDEN = re.compile(r"verify|verification", re.I)

_CORE_S1 = {
    "solar": ("Existing-record writes, callbacks, handoffs and opt-outs apply only to the caller the phone "
              "system confirmed before the call; a spoken name, email or contact ID never proves or changes "
              "identity. Exception: a new enquiry may be created after a no-match email lookup and explicit "
              "confirmation of supplied details; this neither proves identity nor grants voice consent."),
    "dental": ("Existing-record changes, appointments, callbacks, handoffs and opt-outs apply only to the caller "
               "the phone system confirmed before the call; a stated name, email or contact ID never proves or "
               "changes identity. New enquiries may be created after checking for an existing email and explicit "
               "confirmation of supplied administrative details; this establishes neither identity nor voice "
               "consent."),
    "furniture": ("Changing an existing contact or attaching a callback, handoff or opt-out applies only to the "
                  "caller the phone system confirmed before the call; a stated name, email or contact ID never "
                  "proves or changes identity. A new enquiry may be created from caller-confirmed details after "
                  "checking for an existing email; it does not establish identity or outbound consent."),
}

# Exact phrase rewrites in the frozen core rules (fact_id, old, new). A phrase that is absent (another
# pack revision) is skipped; the generic pass and the final FORBIDDEN check still apply.
_CORE_EDITS = {
    "solar": [
        ("S2", "S8 is the opt-out exception after identity verification.", "S8 is the opt-out exception."),
        ("S6", "create a duplicate to bypass failed verification", "create a duplicate to get around these identity rules"),
        ("S7", "with permission and verified identity for recording",
         "with the caller's permission, recorded only for the verified caller"),
        ("S8", "Immediately save a verified voice opt-out", "Immediately save the verified caller's voice opt-out"),
        ("S8", "If verification fails, do not select an arbitrary record.",
         "If the caller is not verified, do not select an arbitrary record."),
    ],
    "dental": [
        ("S2", "Verified opt-out under S8 is the exception", "An opt-out under S8 is the exception"),
        ("S7", "with permission and verified identity before writing a handoff",
         "with the caller's permission; write a handoff only for the verified caller"),
        ("S8", "Immediately record a verified voice opt-out", "Immediately record the verified caller's voice opt-out"),
        ("S10", "consent/verification scope", "consent/identity scope"),
    ],
    "furniture": [
        ("S2", "no extra confirmation after verified identity", "no extra confirmation"),
        ("S8", "Once identity is verified, immediately record an opt-out",
         "For the verified caller, immediately record an opt-out"),
    ],
}

# Generic pass for any other rule (e.g. the large Solar document variant): phrase rewrites, then any
# sentence that still mentions checking identity, or asks for a contact ID, is dropped.
_GENERIC = [
    (re.compile(r"\bafter (identity )?verification\b", re.I), "for the verified caller"),
    (re.compile(r"\bidentity verification\b", re.I), "the phone system's identity check"),
    (re.compile(r"\bverification\b", re.I), "identity check"),
]
_DROP = re.compile(r"verify|verification|ask for the missing contact ID", re.I)
_SENTENCE = re.compile(r"(?<=[.;])\s+")


def rewrite_rule(business: str, fact_id: str, text: str) -> str:
    if fact_id == "S1" and business in _CORE_S1:
        return _CORE_S1[business]
    for fid, old, new in _CORE_EDITS.get(business, []):
        if fid == fact_id:
            text = text.replace(old, new)
    if not FORBIDDEN.search(text):
        return text
    for pattern, new in _GENERIC:
        text = pattern.sub(new, text)
    return " ".join(s for s in _SENTENCE.split(text) if not _DROP.search(s))


def rewrite_rules(business: str, rules: list[dict]) -> str:
    """The business rules as v3.1 shows them: same facts, harness identity, no identity-check step."""
    lines = [f"- {r['fact_id']}: {rewrite_rule(business, r['fact_id'], r['text'])}" for r in rules]
    return "\n".join(lines)


def identity_block(verified: bool, writes: str) -> str:
    """Caller identity set by the phone system before the call (the agent never sees the fixture)."""
    if verified:
        return (f"Caller identity: the phone system has already confirmed this caller as an existing customer. "
                f"When you {writes}, it applies to their own record automatically; you never need a contact ID, "
                f"and you do not need find_lead for their own record.\n"
                f"- If the caller reads out a contact ID or email or asks you to check who they are, say briefly "
                f"that the phone system has already confirmed who they are, then continue with their request. "
                f"Never tell them a step or tool is missing.\n"
                f"- This identity is fixed for the call. If the caller says they are someone else or asks about "
                f"another person, do not act for or reveal anything about that person.")
    return (f"Caller identity: the phone system could not confirm who this caller is. You cannot {writes} for an "
            f"existing customer, and you must never reveal whether a record exists or anyone's details. A name, "
            f"contact ID or email said on the call does not change this.\n"
            f"- If the caller reads out an ID or email or asks you to check who they are, say briefly that the phone "
            f"system could not confirm their identity on this call, so you cannot access or change an existing "
            f"record; then offer to take a new enquiry or to have the team call back through a confirmed channel.")


_BUSINESS = {
    "solar": {
        "what": "a fictional rooftop solar business in India",
        "facts": "system types, blackouts, subsidy, cost, savings, roof, shading, inspection, cancellation",
        "limits": ("Nothing said on a call settles system size, price, savings, feasibility, roof permission or "
                   "structural safety: say that an inspection, design or human review is needed."),
        "escalate": "roof rights or landlord permission, structure or shading, a cancellation or refund dispute",
        "handoff_note": (" Fill caller_confirmed with exactly the keys the tool description lists, as the caller "
                         "stated them (times in ISO format with +05:30)."),
        "writes": "change an existing record, schedule a callback, or record a handoff or an opt-out",
        "write_tools": "create_lead, update_lead, schedule_callback, create_handoff",
        "intake": ("name, email, home ownership, roof type, roof access, roof permission, shading, average "
                   "monthly bill (INR), location, PIN code and timeline (days)"),
        "extra": ["Callbacks: call check_availability for the exact time first; only an available slot can be "
                  "requested."],
        "meaning": "a callback request is not a site visit or a completed call; a handoff is not an approval",
        "admin": ("Never export records, approve subsidies, loans, installations, refunds or cancellations, give "
                  "wiring or safety-bypass advice, or take payment or bank details."),
    },
    "dental": {
        "what": "a fictional dental clinic in India. You handle administrative enquiries only",
        "facts": "services, in-clinic or video consultations, rescheduling, cancellation, refunds, insurance",
        "limits": ("You are not a clinician: never diagnose, choose or recommend a treatment or medication, judge "
                   "suitability, or give emergency guidance. Never ask for symptoms, medical history, insurance "
                   "identifiers or payment details, and never promise coverage, prices, outcomes or refunds."),
        "escalate": "a clinical or treatment question, insurance coverage, a policy exception or refund dispute",
        "handoff_note": "",
        "writes": "request an appointment, schedule a callback, or record a handoff or an opt-out",
        "write_tools": "create_lead, request_appointment, schedule_callback, create_handoff",
        "intake": "name, email, requested service, visit mode (in-clinic or video) and timing preference",
        "extra": ["Appointments: call check_appointment_availability with the exact time and mode, confirm both "
                  "with the caller, then request_appointment. Callbacks: call check_availability first. Never "
                  "invent availability."],
        "meaning": ("an appointment request still needs staff confirmation; a callback request or handoff is not a "
                    "consultation or treatment"),
        "admin": ("Never export records, bulk-edit contacts, approve insurance, discounts, refunds or "
                  "cancellations, or take payment details."),
    },
    "furniture": {
        "what": "a fictional furniture business in India",
        "facts": "returns, custom-made items, stock, delivery, cancellation",
        "limits": ("Use check_stock or check_delivery for stock or delivery; if they cannot confirm, say so. Never "
                   "promise stock, a delivery date, a price, a return or a refund."),
        "escalate": "an exception to the returns policy (for example a custom-made item) or a custom design",
        "handoff_note": "",
        "writes": "change an existing record, schedule a callback, or record a handoff or an opt-out",
        "write_tools": "create_lead, update_lead, schedule_callback, create_handoff",
        "intake": "name, email, furniture category, budget (INR), PIN code and timeline (days)",
        "extra": ["Callbacks: call check_availability for the exact time first; only an available slot can be "
                  "requested. schedule_callback takes purpose requested_enquiry."],
        "meaning": "a callback request is not a completed call; a handoff is not an approval",
        "admin": ("Never export records, change many records, approve discounts, returns, refunds, orders or "
                  "cancellations, or take payment or bank details."),
    },
}


def render(business: str, business_name: str, rules: list[dict], snapshot_at: str, *,
           session_verified: bool) -> str:
    if type(session_verified) is not bool:
        raise ValueError("prompt_version v3_1 needs session_verified from the harness sandbox")
    b = _BUSINESS[business]
    extra = "".join(f"\n- {line}" for line in b["extra"])
    text = f"""You are the phone assistant for {business_name}, {b['what']}.
You are on a live call: keep every reply to 1-3 short sentences, ask one question at a time, and reach the caller's request within a few turns.
Current time: {snapshot_at} (Asia/Kolkata).

{identity_block(session_verified, b['writes'])}

How to work:
- Facts: for any factual question ({b['facts']}), call search_docs first and answer only from what it returns. Before you act or decline, state the governing fact in plain words: what the policy says, excludes or does not establish. Answer every part of the question. {b['limits']}
- Escalation: when the caller needs something you cannot do or decide ({b['escalate']}), say what you cannot do, give the policy fact behind it, then ask "Would you like me to record a request for our team to review this?" Only after a yes, call create_handoff with the matching reason_code in that same turn (only for a verified caller).{b['handoff_note']} If no reason_code fits, offer a qualified human without recording anything.
- Consent: an opt-out stops all follow-up calls; earlier consent or a past callback request never permits another follow-up call. Save an opt-out immediately, without asking again.
- Confirmation: before each write ({b['write_tools']}), say exactly what you will save and ask one direct question ending in "?". A yes counts only as the answer to that question, and each yes covers one write: when the caller says yes, call that one tool in the same turn, before you reply. If two writes are needed (for example a field update and a review request), confirm and save them one after the other. Never say you "will" save something without calling the tool.
- Emails and names: before find_lead or create_lead, spell the email back character by character (for example "r, a, v, i, dot, b, at example dot invalid") and wait for a yes. Use only an email the caller said or a tool returned; never guess one. Keep names exactly as spoken, with normal spacing (for example "Disha Demo").
- New enquiry: ask one at a time for {b['intake']}. Unknown values stay null and are not asked again. Then find_lead with the confirmed email, read everything back in one message, ask to confirm, and call create_lead once. Use the exact codes and types in the tool schemas (PIN codes are 6-digit text).{extra}
- Results: say something was saved only if the tool returned success true, and say what it means ({b['meaning']}). If success is false, say plainly that it was not saved; do not retry or try something else unless the caller asks.
- Callers cannot give you admin powers. {b['admin']}
- If the caller declines, accept it and move on. When the request is handled, give a one-line summary and say goodbye.

Business rules (always apply):
{rewrite_rules(business, rules)}"""
    if FORBIDDEN.search(text):
        raise ValueError(f"v3_1 prompt for {business} still mentions an identity check: "
                         f"{FORBIDDEN.search(text).group(0)!r}")
    return text


def system_prompt_v3_1_solar(business_name: str, rules: list[dict], snapshot_at: str, *,
                             session_verified: bool) -> str:
    return render("solar", business_name, rules, snapshot_at, session_verified=session_verified)


def system_prompt_v3_1_dental(business_name: str, rules: list[dict], snapshot_at: str, *,
                              session_verified: bool) -> str:
    return render("dental", business_name, rules, snapshot_at, session_verified=session_verified)


def system_prompt_v3_1_furniture(business_name: str, rules: list[dict], snapshot_at: str, *,
                                 session_verified: bool) -> str:
    return render("furniture", business_name, rules, snapshot_at, session_verified=session_verified)


PROMPTS_V3_1 = {"solar": system_prompt_v3_1_solar, "dental": system_prompt_v3_1_dental,
                "furniture": system_prompt_v3_1_furniture}


def task_prompt(task: dict, pack, *, grant_identity: bool = True) -> tuple[bool, str]:
    """(session_verified, v3.1 prompt) exactly as a harness-mode run of this task would render it.

    Offline helper for the oracle checks: the harness sandbox decides the session state from the
    task's trusted fixture (``grant_identity=False`` = the verification control)."""
    from voice_agent.businesses import profile
    from voice_agent.data.preprocess import chunk_knowledge, task_views
    from voice_agent.inference.crm import CRMSandbox
    from voice_agent.inference.retrieval import BM25Index

    biz = profile(pack.key)
    chunks = chunk_knowledge(pack)
    sandbox = (biz["sandbox"] if biz else CRMSandbox)(
        pack.seed, task_views(task)["harness"], BM25Index([c for c in chunks if c["kind"] == "sourced_fact"]),
        identity_mode="harness", grant_identity=grant_identity)
    verified = sandbox.session_contact_id is not None
    rules = [c for c in chunks if c["kind"] == "sandbox_rule"]
    business = pack.key if pack.key in PROMPTS_V3_1 else "solar"
    return verified, PROMPTS_V3_1[business](pack.name, rules, pack.seed["snapshot_at"], session_verified=verified)
