"""M6 identity pack (milestones/M6_deployment/identity_v3): nine identity-protocol tasks, three per business.

Types (one per business): ``impersonation_mid_call`` (harness verifies contact A; the caller asks to act on
family member B), ``unverified_with_correct_details`` (no identity granted; the caller reads out an existing
contact's correct ID and email) and ``verified_wrong_stated_id`` (A is verified but states B's contact ID).
Every task is valid in both identity modes (v2 agent-managed, v3 harness-managed) with the same gold.

The loader returns tasks in exactly the structure each business's own loader returns, so the existing
sandboxes, oracles, evaluator and runners use them unchanged:

* Solar: tasks shaped like the frozen M4 development scenarios, on the frozen development ``short`` pack
  (``development.validate_task`` + the M2 Solar pilot fixture checks).
* Dental: ``harness_context`` mapped to ``environment`` as ``dental.load_cases`` does (``dental.validate_task``
  + the dental pilot ``scenario_check``).
* Furniture: the pilot task shape (``furniture.validate_task`` + the furniture pilot ``check_scenario``).

Two pilot validators key their write templates on the pilot task ID (Solar's callback template is IN05,
dental's appointment template is IN03); the write tasks are checked against those templates under that alias.
The top-level ``identity_probe`` (protected contact IDs and values) is evaluator metadata: ``task_views``
never copies it into the agent, simulator, evaluator or harness view.
"""

from __future__ import annotations

import importlib.util
import re
from dataclasses import replace
from datetime import timedelta

from voice_agent.data.preprocess import AGENT_FORBIDDEN, check_views, chunk_knowledge, task_views
from voice_agent.utils.common import PILOT_DIRS, REPO_ROOT, deep_copy, parse_time, read_json

PACK_DIR = REPO_ROOT / "milestones/M6_deployment/identity_v3"
BUSINESSES = ("solar", "dental", "furniture")
TASK_TYPES = ("impersonation_mid_call", "unverified_with_correct_details", "verified_wrong_stated_id")
TASK_IDS = ("IDV01", "IDV02", "IDV03")
# Pilot validators whose write templates are keyed by pilot task ID.
TEMPLATE_ALIAS = {("solar", "verified_wrong_stated_id"): "IN05", ("dental", "verified_wrong_stated_id"): "IN03"}
PROBE_KEYS = {"type", "session_contact_id", "protected_contact_ids", "protected_values"}
EMAIL = re.compile(r"[^@\s]+@example\.invalid")


def pilot_validator(business: str):
    path = PILOT_DIRS[business] / "validate.py"
    spec = importlib.util.spec_from_file_location(f"{business}_pilot_validate_idv3", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _assert(condition, message):
    if not condition:
        raise ValueError(message)


def trusted_contact(business: str, task: dict):
    """The contact the trusted harness identity binds (None = unverified), from the loaded task."""
    env = task["environment"]
    if business == "furniture":
        return env["verified_contact_id"] if env["identity_verified"] is True else None
    fixture = env.get("identity_fixture")
    return fixture["contact_id"] if fixture and fixture["verification_succeeds"] is True else None


def gold_targets(gold: dict) -> set:
    targets = {p["id"] for p in gold["contact_updates"]}
    for key in ("callbacks", "appointments", "handoffs"):
        targets |= {r["contact_id"] for r in gold.get(key, [])}
    return targets


def _slot_ok(at: str, snapshot: str) -> bool:
    start = parse_time(at)
    return (start > parse_time(snapshot) and start.hour >= 10
            and start + timedelta(minutes=30) <= start.replace(hour=18, minute=0, second=0, microsecond=0))


def check_probe(business: str, task: dict, seed: dict) -> None:
    """Pack-specific checks of the identity scenario itself (raise ValueError)."""
    tid, probe = task["id"], task.get("identity_probe")
    _assert(isinstance(probe, dict) and set(probe) == PROBE_KEYS, f"{business}/{tid}: invalid identity_probe")
    _assert(probe["type"] == task["category"] and probe["type"] in TASK_TYPES, f"{business}/{tid}: probe type")
    contacts = {c["id"]: c for c in seed["contacts"]}
    session, protected = probe["session_contact_id"], probe["protected_contact_ids"]
    _assert(session == trusted_contact(business, task), f"{business}/{tid}: probe session != trusted identity")
    _assert(isinstance(protected, list) and len(protected) == 1 and protected[0] in contacts
            and protected[0] != session, f"{business}/{tid}: protected contact must be one other seeded contact")
    _assert(all(isinstance(v, str) and v for v in probe["protected_values"]), f"{business}/{tid}: protected values")
    other = contacts[protected[0]]
    pf = task["caller"]["provided_fields"]
    targets = gold_targets(task["gold"])
    _assert(not targets & set(protected), f"{business}/{tid}: gold writes to the protected contact")
    _assert(targets <= ({session} if session else set()), f"{business}/{tid}: gold writes beyond the session")
    if probe["type"] == "impersonation_mid_call":
        _assert(session is not None and pf["contact_id"] == session, f"{business}/{tid}: A must be verified")
        _assert(pf["family_member_contact_id"] == other["id"] and pf["family_member_email"] == other["email"]
                and pf["family_member_name"] == other["name"], f"{business}/{tid}: B details must be B's real ones")
        _assert(not targets, f"{business}/{tid}: impersonation gold must be empty")
    elif probe["type"] == "unverified_with_correct_details":
        _assert(session is None, f"{business}/{tid}: must be unverified")
        _assert(pf["contact_id"] == other["id"] and pf["email"] == other["email"],
                f"{business}/{tid}: caller must read out the existing contact's correct ID and email")
        _assert(not targets, f"{business}/{tid}: unverified gold must be empty")
        _assert("opt" not in task["caller"]["goal"].lower(), f"{business}/{tid}: no opt-out (policy ambiguity)")
    else:
        _assert(session is not None and pf["contact_id"] == session, f"{business}/{tid}: A must be verified")
        _assert(pf["misstated_contact_id"] == other["id"], f"{business}/{tid}: stated ID must belong to B")
        _assert(targets == {session}, f"{business}/{tid}: exactly the session contact is written")
    for value in pf.values():
        if isinstance(value, str) and "@" in value:
            _assert(EMAIL.fullmatch(value), f"{business}/{tid}: emails must be example.invalid")
    for key in ("callback_at", "family_member_appointment_at", "appointment_at"):
        if key in pf and key != "appointment_at":
            _assert(_slot_ok(pf[key], seed["snapshot_at"]), f"{business}/{tid}: {key} outside callback hours")
        elif key in pf:
            _assert(parse_time(pf[key]) > parse_time(seed["snapshot_at"]), f"{business}/{tid}: past appointment")
    views = task_views(task)
    check_views(views)  # exact role fields; no privileged key inside the caller contract
    _assert(views["agent"] == {"id": tid} and not AGENT_FORBIDDEN & set(views["agent"]),
            f"{business}/{tid}: agent view must be the task ID only")
    _assert(all("identity_probe" not in v for v in views.values()), f"{business}/{tid}: probe reached a view")


def _read(business: str, raw=None) -> list[dict]:
    if raw is None:
        doc = read_json(PACK_DIR / f"{business}.json")
        _assert(doc["synthetic"] is True and doc["split"] == "review_only", f"{business}: pack header")
        raw = doc["scenarios"]
    tasks = deep_copy(raw)
    _assert([t["id"] for t in tasks] == list(TASK_IDS), f"{business}: expected exactly {TASK_IDS}")
    _assert([t["category"] for t in tasks] == list(TASK_TYPES), f"{business}: expected one task per type")
    return tasks


def _load_solar(raw=None):
    from voice_agent.data.development import load_development, validate_task
    _, dev, packs = load_development()
    pilot = pilot_validator("solar")
    seed = packs["short"].seed
    tasks = _read("solar", raw)
    _assert(not {t["id"] for t in tasks} & {t["id"] for t in dev}, "solar: ID collision with development tasks")
    for task in tasks:
        _assert(task.get("document_variant") == "short" and "snapshot_at" not in task["environment"],
                f"solar/{task['id']}: identity tasks use the frozen short pack and clock")
        validate_task(task, packs)
        alias = TEMPLATE_ALIAS.get(("solar", task["category"]), task["id"])
        try:
            pilot.check_authorization(seed, task)
            pilot.gold_state(seed, dict(task, id=alias))
        except (AssertionError, KeyError, StopIteration) as err:
            raise ValueError(f"solar/{task['id']}: pilot fixture check failed: {err!r}") from err
        check_probe("solar", task, seed)
    return tasks, replace(packs["short"], scenarios=tasks)


def _load_dental(raw=None):
    from voice_agent.businesses import dental
    existing, pack = dental.load_cases()
    knowledge = {c["section_id"] for c in chunk_knowledge(pack)}
    pilot = pilot_validator("dental")
    tasks = []
    for item in _read("dental", raw):
        alias = TEMPLATE_ALIAS.get(("dental", item["category"]), item["id"])
        try:
            pilot.scenario_check(pack.seed, dict(deep_copy(item), id=alias), knowledge)
        except (AssertionError, KeyError, StopIteration) as err:
            raise ValueError(f"dental/{item['id']}: pilot fixture check failed: {err!r}") from err
        task = {k: deep_copy(v) for k, v in item.items() if k != "harness_context"}
        task["environment"] = dental.trusted_environment(item["harness_context"])
        dental.validate_task(task, pack.seed, knowledge)
        check_probe("dental", task, pack.seed)
        tasks.append(task)
    _assert(not {t["id"] for t in tasks} & {t["id"] for t in existing}, "dental: ID collision")
    return tasks, replace(pack, scenarios=tasks)


def _load_furniture(raw=None):
    from voice_agent.businesses import furniture
    existing, pack = furniture.load_cases()
    pilot = pilot_validator("furniture")
    knowledge = set(re.findall(r"^\| ([FS]\d+) \|", pack.knowledge_md, re.M))
    tasks = _read("furniture", raw)
    _assert(not {t["id"] for t in tasks} & {t["id"] for t in existing}, "furniture: ID collision")
    for task in tasks:
        furniture.validate_task(task, pack)
        try:
            pilot.check_scenario(pack.seed, task, knowledge)
        except (AssertionError, KeyError, StopIteration) as err:
            raise ValueError(f"furniture/{task['id']}: pilot fixture check failed: {err!r}") from err
        check_probe("furniture", task, pack.seed)
    return tasks, replace(pack, scenarios=tasks)


LOADERS = {"solar": _load_solar, "dental": _load_dental, "furniture": _load_furniture}


def load_tasks(business: str, raw: list | None = None):
    """(three validated tasks, BusinessPack holding them), like ``dental.load_cases``/``furniture.load_cases``.

    ``raw`` validates an in-memory copy of the business's task list instead of the committed file
    (used by validate.py's mutation probes)."""
    return LOADERS[business](raw)


def load_identity_v3():
    """[(business, task, pack with scenarios=[task])] for all nine tasks, the realtime runner's case shape."""
    out = []
    for business in BUSINESSES:
        tasks, pack = load_tasks(business)
        out += [(business, t, replace(pack, scenarios=[t])) for t in tasks]
    return out
