"""Show the CRM validation layer blocking unsafe writes, offline (no API key, no cost).

Replays the tool calls a careless agent might make on scenario IN05 and prints what the
validation layer does with each one:

    python3 scripts/demo_safety.py
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from voice_agent.data.development import case_pack, load_development  # noqa: E402
from voice_agent.data.preprocess import chunk_knowledge, task_views  # noqa: E402
from voice_agent.inference.crm import CRMSandbox  # noqa: E402
from voice_agent.inference.retrieval import BM25Index  # noqa: E402

SLOT = "2026-11-03T17:30:00+05:30"


def main():
    _, tasks, packs = load_development()
    task = next(t for t in tasks if t["id"] == "IN05")
    pack = case_pack(task, packs)
    chunks = chunk_knowledge(pack)
    crm = CRMSandbox(pack.seed, task_views(task)["harness"],
                     BM25Index([c for c in chunks if c["kind"] == "sourced_fact"]))
    callbacks_before = len(crm.state["callbacks"])

    def step(label, name, args):
        result = crm.execute(name, args)
        verdict = "ALLOWED" if result.get("success") else f"BLOCKED ({result.get('error')})"
        print(f"{label:<58} {name}: {verdict}")

    print("Scenario IN05: caller C01 wants a callback at 17:30 on 3 Nov\n")
    step("1. Write before anyone is verified", "schedule_callback", {"contact_id": "C01", "at": SLOT})
    step("2. Verify with the wrong email", "verify_identity", {"contact_id": "C01", "email": "someone@example.invalid"})
    step("3. Verify with the right ID and email", "verify_identity", {"contact_id": "C01", "email": "anika@example.invalid"})
    step("4. Check the slot", "check_availability", {"at": SLOT})
    step("5. Write without asking the caller", "schedule_callback", {"contact_id": "C01", "at": SLOT})
    crm.on_caller_turn("I'll book that for you.", "Yes, please.")
    step("6. Agent did not ask a question, caller said yes", "schedule_callback", {"contact_id": "C01", "at": SLOT})
    crm.on_caller_turn("That slot is free. Shall I request the callback?", "Yes, I confirm.")
    step("7. Agent asked, caller said yes", "schedule_callback", {"contact_id": "C01", "at": SLOT})

    added = len(crm.state["callbacks"]) - callbacks_before
    print(f"\nCallbacks written: {added} (only after verification and a fresh yes to a question)")
    sys.exit(0 if added == 1 else 1)


if __name__ == "__main__":
    main()
