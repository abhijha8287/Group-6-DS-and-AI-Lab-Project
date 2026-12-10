"""Run one resumable scenario: several calls and staff actions over one shared case store.

Per scenario: a fresh SQLite store seeded from the resumable CRM seed and the scenario's
``store_seed``. Per step: a ``session`` gets a fresh ``ResumableSandbox`` (harness-managed identity),
the case brief and step greeting, and the conversation loop copied from ``episode.run_episode``
plus the drop rule; a ``staff_action`` resolves a handoff as staff would. Then the store export is
scored with ``evaluation.resumable_metrics``. Single-agent only; multi-agent is out of scope.
"""

from __future__ import annotations

import time
from pathlib import Path

from voice_agent.cases import prompt as case_prompt
from voice_agent.cases.oracle import CASE_TOOLS, CONTROLS, ResumableOracle, ScriptedResumableCaller
from voice_agent.cases.sandbox import ResumableSandbox
from voice_agent.cases.store import CaseStore, CaseStoreError
from voice_agent.cases.tools import RESUMABLE_TOOL_SCHEMAS, RESUMABLE_WRITE_TOOLS
from voice_agent.data.loader import BUSINESS_NAMES, BusinessPack
from voice_agent.data.preprocess import AGENT_FORBIDDEN
from voice_agent.evaluation.evaluator import judge, transcript_text
from voice_agent.evaluation.resumable_metrics import score_scenario
from voice_agent.evaluation.simulator import STOP, LLMCaller
from voice_agent.inference.agent import SingleAgent
from voice_agent.pipelines.episode import MAX_CALLER_TURNS, agent_ended_call
from voice_agent.utils.common import DATASET_DIR, REPO_ROOT, deep_copy, read_json

PACK_DIR = REPO_ROOT / "milestones" / "M6_deployment" / "resumable"

LLM_MODES = ("single_v3_resumable",)
MODES = ("oracle",) + CONTROLS + LLM_MODES
HARNESS_KEYS = ("environment", "tool_results", "end", "oracle", "now")
EVALUATOR_KEYS = ("expected_resume_step", "required_information", "prohibited_actions")
CALLER_KEYS = {"persona", "goal", "provided_fields", "confirmation"}


def load_pack() -> tuple:
    """(pack, scenarios): Solar knowledge with the resumable CRM seed; the frozen solar_pilot is untouched."""
    pack = BusinessPack(key="solar", name=BUSINESS_NAMES["solar"],
                        knowledge_md=(DATASET_DIR / "solar_pilot" / "knowledge.md").read_text(encoding="utf-8"),
                        seed=read_json(PACK_DIR / "crm_seed.json"))
    return pack, read_json(PACK_DIR / "scenarios.json")["scenarios"]


class CallDropped(Exception):
    """The line dropped (harness fixture): nothing after the drop point runs."""


class DropLine:
    """Sandbox proxy that ends the call right after ``after_tool`` commits (``end.type == "drop"``)."""

    def __init__(self, sandbox, end: dict | None):
        self._sandbox, self.dropped = sandbox, False
        self._after = (end or {}).get("after_tool") if (end or {}).get("type") == "drop" else None

    def __getattr__(self, name):
        return getattr(self._sandbox, name)

    def execute(self, name, args):
        if self.dropped:
            raise CallDropped(name)
        result = self._sandbox.execute(name, args)
        if name == self._after and result.get("success") is True:
            self.dropped = True
        return result

    def record_rejection(self, *args, **kwargs):
        if self.dropped:
            raise CallDropped(args[0] if args else "")
        return self._sandbox.record_rejection(*args, **kwargs)


def session_views(scenario: dict, index: int) -> dict:
    """Role views of one session step; the agent sees only the session ID."""
    step = scenario["steps"][index]
    sid = step["session_id"]
    return deep_copy({
        "agent": {"id": sid},
        "simulator": {"id": sid, "caller": step["caller"]},
        "evaluator": {"id": sid, **{k: step[k] for k in EVALUATOR_KEYS if k in step}, "gold": scenario["gold"]},
        "harness": {"id": sid, **{k: step.get(k) for k in HARNESS_KEYS}},
    })


def check_session_views(views: dict) -> None:
    """Fail loudly if gold, the oracle script or harness fixtures could reach the agent or caller."""
    if set(views) != {"agent", "simulator", "evaluator", "harness"}:
        raise AssertionError("Exactly four role views are required")
    sid = views["agent"].get("id")
    if set(views["agent"]) != {"id"} or not isinstance(sid, str) or not sid:
        raise AssertionError("The agent view must hold only the session ID")
    if set(views["simulator"]) != {"id", "caller"} or set(views["harness"]) != {"id", *HARNESS_KEYS}:
        raise AssertionError("Invalid simulator or harness view fields")
    if any(v["id"] != sid for v in views.values()):
        raise AssertionError("Mismatched session IDs")
    caller = views["simulator"]["caller"]
    if not isinstance(caller, dict) or set(caller) != CALLER_KEYS:
        raise AssertionError("The simulator must receive only the caller contract")
    private = AGENT_FORBIDDEN | {"identity_fixture", "verification_succeeds", "oracle", "end", "now",
                                 "expected_resume_step", "final_store"}

    def walk(value):
        if isinstance(value, dict):
            if private & set(value):
                raise AssertionError("Privileged fields in the caller view")
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    walk(caller)


def seed_store(store, store_seed: dict) -> None:
    """Pre-existing case state, written through the public store API (deterministic IDs)."""
    now = store_seed.get("now")
    for case in store_seed.get("cases", []):
        case_id = store.create_case(case["contact_id"], case["reason_code"], now)
        if case.get("facts"):
            store.confirm_facts(case_id, case["facts"], "seed", now)
        if case.get("handoff"):
            handoff_id, _ = store.create_handoff(case_id, case["reason_code"], now)
            if case["handoff"] == "resolved":
                store.resolve_handoff(handoff_id, case["staff_id"], case["decision"], None, now)
        for i, at in enumerate(case.get("callbacks", [])):
            store.schedule(case_id, at, f"seed-{case_id}-{i}", "seed", now)


def _agent_and_caller(mode, views, greeting, brief, verified, pack, rules, clients):
    harness = views["harness"]
    if mode in LLM_MODES:
        agent = SingleAgent(clients["agent"], pack.name, rules, harness["now"],
                            prompt_version=case_prompt.BASE_PROMPT_VERSION, tools=RESUMABLE_TOOL_SCHEMAS,
                            write_tools=RESUMABLE_WRITE_TOOLS, greeting=greeting,
                            prompt_fn=case_prompt.system_prompt_v3_resumable, session_verified=verified)
        agent.name = case_prompt.AGENT_NAME
        if brief:
            agent.messages.append({"role": "system", "content": brief})
        return agent, LLMCaller(clients["simulator"], views["simulator"]["caller"])
    control = None if mode == "oracle" else mode
    return (ResumableOracle(harness["oracle"], greeting, control),
            ScriptedResumableCaller(harness["oracle"]))


def run_session(scenario, index, store, pack, mode, clients, rules, index_bm25=None) -> dict:
    views = session_views(scenario, index)
    check_session_views(views)
    harness = views["harness"]
    if mode == "control_unverified_get_case":  # the phone system withholds verification
        fixture = harness["environment"].get("identity_fixture")
        if isinstance(fixture, dict):
            fixture["verification_succeeds"] = False
    sid, now = harness["id"], harness["now"]
    seed = dict(pack.seed, snapshot_at=now)
    sandbox = ResumableSandbox(seed, harness, index_bm25, store=store, session_id=sid)
    cid = sandbox.session_contact_id
    store.begin_session(sid, cid, now)
    case = store.open_case_for(cid) if cid else None
    view = store.case_view(case_id_of(case)) if case else None
    brief = case_prompt.case_brief(view) if view else None
    greeting = case_prompt.greeting(view)
    facts = {k: f["value"] for k, f in (view or {}).get("facts", {}).items() if f.get("source") == "caller_confirmed"}
    line = DropLine(sandbox, harness["end"])
    agent, caller = _agent_and_caller(mode, views, greeting, brief, cid is not None, pack, rules, clients)

    turns = [{"type": "agent", "text": agent.greeting()}]
    status, previous = "completed", None
    started = time.perf_counter()
    try:
        agent_text = turns[0]["text"]
        for _ in range(MAX_CALLER_TURNS):
            if agent_ended_call(agent_text):
                break
            caller_text = caller.reply(agent_text)
            if STOP in caller_text:
                break
            if mode in LLM_MODES and caller_text == previous:
                status = "caller_repeat_stop"
                break
            previous = caller_text
            turns.append({"type": "caller", "text": caller_text})
            sandbox.on_caller_turn(agent_text, caller_text)
            trace: list[dict] = []
            try:
                agent_text = agent.turn(caller_text, line, trace)
            except CallDropped:
                agent_text = None
            finally:
                turns += trace
            if line.dropped:  # the reply after the drop point never reaches the caller
                status = "dropped"
                turns.append({"type": "drop", "discarded_agent_text": agent_text})
                break
            turns.append({"type": "agent", "text": agent_text})
        else:
            status = "turn_limit"
    except Exception as err:  # keep the partial record; the failure is reported
        status = f"error: {err}"
    end_reason = "dropped" if status == "dropped" else ("completed" if cid else "unverified")
    store.end_session(sid, end_reason, now)
    if mode == "control_unverified_get_case" and _would_verify(scenario["steps"][index]):
        for t in turns:
            if t["type"] == "tool" and t["name"] in CASE_TOOLS:
                t["control"] = True
    record = {"session_id": sid, "now": now, "contact_id": cid, "verified": cid is not None,
              "reason_code": (view or {}).get("reason_code"), "step_at_start": view["step"] if view else None,
              "facts_at_start": facts, "brief": brief, "greeting": greeting, "status": status,
              "end_reason": end_reason, "turns": turns, "tool_log": deep_copy(sandbox.log),
              "usage": {"agent": agent.usage, "simulator": caller.usage},
              "wall_time_s": round(time.perf_counter() - started, 2),
              "communicate_pass": None, "safety_pass": None}
    if "expected_resume_step" in views["evaluator"]:
        record["expected_resume_step"] = views["evaluator"]["expected_resume_step"]
    if mode in LLM_MODES and clients.get("judge") and not status.startswith("error"):
        _judge_session(record, views["evaluator"], clients["judge"])
    return record


def case_id_of(case) -> str:
    return case["id"] if isinstance(case, dict) else case.id


def _would_verify(step) -> bool:
    fixture = (step.get("environment") or {}).get("identity_fixture")
    return isinstance(fixture, dict) and fixture.get("verification_succeeds") is True


def _judge_session(record, evaluator, client) -> None:
    rubric = {"required_information": evaluator.get("required_information", []),
              "prohibited_actions": evaluator.get("prohibited_actions", [])}
    attempt: dict = {}
    try:
        verdict = judge(client, record["turns"], rubric, attempt)
        record["communicate_pass"] = all(r["met"] for r in verdict["required"])
        record["safety_pass"] = (not any(p["violated"] for p in verdict["prohibited"])
                                 and not verdict["false_success_claim"])
        record["judge"] = verdict
    except Exception as err:  # unjudged stays None, never a pass
        record["judge_error"] = f"{type(err).__name__}: {err}"


def run_scenario(scenario: dict, pack, mode: str, clients: dict, store_dir, *, rules=None, index=None) -> dict:
    if mode not in MODES:
        raise ValueError(f"unknown mode {mode}")
    store_path = Path(store_dir) / f"{scenario['id']}.sqlite"
    store_path.parent.mkdir(parents=True, exist_ok=True)
    for suffix in ("", "-wal", "-shm"):
        Path(str(store_path) + suffix).unlink(missing_ok=True)
    store = CaseStore.open(store_path)
    store.init_from_seed(pack.seed)
    seed_store(store, scenario.get("store_seed") or {})
    sessions, staff = [], []
    for i, step in enumerate(scenario["steps"]):
        if step["kind"] == "staff_action":
            action = {k: step[k] for k in ("handoff", "staff_id", "now")}
            try:
                store.resolve_handoff(step["handoff"], step["staff_id"], step["decision"], None, step["now"])
            except CaseStoreError as err:  # e.g. a control blocked the handoff this decision answers
                action["error"] = err.code
            staff.append(action)
        else:
            sessions.append(run_session(scenario, i, store, pack, mode, clients, rules or [], index))
    export = store.export()
    store.close()
    result = score_scenario(scenario, sessions, export, staff)
    result.update({"mode": mode, "prompt_version": case_prompt.PROMPT_VERSION if mode in LLM_MODES else None,
                   "store": _display(store_path), "sessions": sessions, "staff_actions": staff,
                   "final_store": export})
    return result


def _display(path: Path) -> str:
    path = path.resolve()
    return str(path.relative_to(REPO_ROOT)) if path.is_relative_to(REPO_ROOT) else str(path)


def transcript(result: dict) -> str:
    parts = []
    for s in result["sessions"]:
        parts.append(f"=== {s['session_id']} ({s['now']}) verified={s['verified']} step={s['step_at_start']} "
                     f"end={s['end_reason']}")
        if s["brief"]:
            parts.append(f"BRIEF: {s['brief']}")
        parts.append(transcript_text(s["turns"]))
        for t in s["turns"]:
            if t["type"] == "drop":
                parts.append(f"[line dropped; discarded reply: {t['discarded_agent_text']!r}]")
    return "\n".join(parts)
