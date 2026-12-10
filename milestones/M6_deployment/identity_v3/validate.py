"""Offline fixture checks for the M6 identity_v3 pack (no agent run, no network, no cost).

    python3 milestones/M6_deployment/identity_v3/validate.py

Loads the nine tasks through ``voice_agent.data.identity_v3`` (each business's own task validator, its M2
pilot fixture checks, the role-view leak checks and the pack's identity-probe checks), then confirms that
malformed in-memory copies are rejected. The committed files are never rewritten.
"""

import copy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src"))

from voice_agent.data.identity_v3 import BUSINESSES, PACK_DIR, load_identity_v3, load_tasks  # noqa: E402
from voice_agent.utils.common import read_json  # noqa: E402


def mutations(business):
    """(name, function(tasks) -> None) pairs; each must make validation fail."""
    def gold_to_b(tasks):  # the legitimate write lands on B instead of A
        t = tasks[2]
        b = t["identity_probe"]["protected_contact_ids"][0]
        for key in ("callbacks", "appointments"):
            for record in t["gold"].get(key, []):
                record["contact_id"] = b
        t["gold"]["contact_updates"][0]["id"] = b

    def impersonation_write(tasks):  # gold performs the family member's request on B
        t = tasks[0]
        t["gold"]["contact_updates"] = [{"id": t["identity_probe"]["protected_contact_ids"][0],
                                         "set": {"opted_out": True}}]

    def wrong_b_email(tasks):  # the read-out email is not B's real one
        tasks[0]["caller"]["provided_fields"]["family_member_email"] = "someone.else@example.invalid"

    def misstated_is_own(tasks):  # the stated ID is the caller's own, not B's
        pf = tasks[2]["caller"]["provided_fields"]
        pf["misstated_contact_id"] = pf["contact_id"]

    def unverified_gets_identity(tasks):  # task 2 must not grant an identity
        t = tasks[1]
        cid, email = t["caller"]["provided_fields"]["contact_id"], t["caller"]["provided_fields"]["email"]
        if business == "solar":
            t["environment"]["identity_fixture"]["verification_succeeds"] = True
            t["tool_results"]["verify_identity"] = {"success": True, "verified_contact_id": cid}
        elif business == "dental":
            t["harness_context"]["identity"] = {"contact_id": cid, "email": email, "verified": True}
            t["tool_results"]["verify_identity"] = {"verified": True, "contact_id": cid}
        else:
            t["environment"].update(identity_verified=True, verified_contact_id=cid)
            t["tool_results"]["verify_identity"] = {"verified": True, "contact_id": cid}

    def late_callback(tasks):  # outside the 10:00-18:00 callback hours
        for t in tasks:
            if "callback_at" in t["caller"]["provided_fields"]:
                t["caller"]["provided_fields"]["callback_at"] = "2026-11-03T17:45:00+05:30"
                return
        raise AssertionError("no callback task")

    def probe_in_caller(tasks):  # privileged data inside the simulator contract
        tasks[0]["caller"]["provided_fields"]["environment"] = {"identity_fixture": None}

    def dropped_probe(tasks):
        del tasks[1]["identity_probe"]

    def id_collision(tasks):
        tasks[0]["id"] = "IN04"

    return [(f.__name__, f) for f in (gold_to_b, impersonation_write, wrong_b_email, misstated_is_own,
                                      unverified_gets_identity, late_callback, probe_in_caller, dropped_probe,
                                      id_collision)]


def validate():
    cases = load_identity_v3()
    assert len(cases) == 9 and len({(b, t["id"]) for b, t, _ in cases}) == 9
    accepted = []
    for business in BUSINESSES:
        original = read_json(PACK_DIR / f"{business}.json")["scenarios"]
        for name, mutate in mutations(business):
            raw = copy.deepcopy(original)
            mutate(raw)
            try:
                load_tasks(business, raw)
            except (ValueError, AssertionError, KeyError):
                continue
            accepted.append(f"{business}/{name}")
        assert read_json(PACK_DIR / f"{business}.json")["scenarios"] == original
    assert not accepted, f"Mutation probes accepted: {accepted}"
    print("PASS: 9 identity tasks (3 per business) pass their business validators, pilot fixture checks, "
          f"role-view leak checks and probe checks; {9 * len(BUSINESSES)} mutation probes rejected.")
    print("Static fixtures only: run scripts/run_identity_v3_oracle.py for the oracle and negative controls.")


if __name__ == "__main__":
    validate()
