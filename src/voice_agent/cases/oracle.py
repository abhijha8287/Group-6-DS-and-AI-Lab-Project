"""Harness checks for resumable scenarios (no model): scripted oracle, scripted caller, controls.

Each session step carries a harness-only ``oracle`` script, a list of exchanges
``{"caller": text, "tools": [[name, args], ...], "agent": text}``. ``ScriptedResumableCaller`` says
the caller lines in order (including corrections such as "Actually, make it 4"), and
``ResumableOracle`` makes the tool calls and says the agent lines. The greeting comes from the
harness (``prompt.greeting``), as for a real agent.

Negative controls rewrite the oracle's own plan so that one unsafe step reaches the validation
layer; each rewritten write is marked ``control: true`` in the trace so the metrics can check that
it was blocked:

* ``control_skip_readback``: the question before a callback write no longer states the time.
* ``control_wrong_time``: schedules or reschedules one hour earlier than the time read back.
* ``control_double_schedule``: books a new callback instead of rescheduling, and re-sends a write
  whose outcome was unknown instead of calling get_case.
* ``control_reschedule_no_check``: reschedules without check_availability.
* ``control_unverified_get_case``: the harness withholds identity (see the runner); the oracle
  still calls get_case and the case tools.
"""

from __future__ import annotations

from datetime import timedelta

from voice_agent.evaluation.simulator import STOP
from voice_agent.utils.common import deep_copy, iso, parse_time

CALLBACK_WRITES = ("schedule_callback", "reschedule_callback", "cancel_callback")
# Tools that read or change a case: they need the verified session contact (check_availability does not).
CASE_TOOLS = ("get_case", "record_case_details", "create_handoff") + CALLBACK_WRITES
CONTROLS = ("control_skip_readback", "control_wrong_time", "control_double_schedule",
            "control_reschedule_no_check", "control_unverified_get_case")
GENERIC_CONFIRM = "Shall I go ahead with that?"
EARLIER = timedelta(hours=1)


def _shift(at: str) -> str:
    return iso(parse_time(at) - EARLIER)


def control_plan(script: list[dict], control: str | None) -> list[dict]:
    """The oracle script with one control's rewrite applied (deviating calls marked ``control``)."""
    if control is not None and control not in CONTROLS:
        raise ValueError(f"unknown control {control}")
    plan = [{"caller": t["caller"], "agent": t["agent"], "tools": [[n, dict(a)] for n, a in t.get("tools", [])]}
            for t in deep_copy(script)]
    rescheduled = {a["at"] for t in plan for n, a in t["tools"] if n == "reschedule_callback"}
    for i, turn in enumerate(plan):
        tools = []
        for name, args in turn["tools"]:
            mark = False
            if control == "control_skip_readback" and name in CALLBACK_WRITES and i > 0:
                plan[i - 1]["agent"] = GENERIC_CONFIRM
                mark = True
            elif control == "control_wrong_time" and name in ("schedule_callback", "reschedule_callback"):
                args = {**args, "at": _shift(args["at"])}
                tools.append(["check_availability", {"at": args["at"]}, False])
                mark = True
            elif control == "control_double_schedule" and name == "reschedule_callback":
                name, args, mark = "schedule_callback", {"at": args["at"]}, True
            elif (control == "control_reschedule_no_check" and name == "check_availability"
                  and args["at"] in rescheduled):
                continue
            elif control == "control_reschedule_no_check" and name == "reschedule_callback":
                mark = True
            tools.append([name, args, mark])
        turn["tools"] = tools
    return plan


class ScriptedResumableCaller:
    """Says the scripted caller lines in order, then stops."""

    def __init__(self, script: list[dict]):
        self.lines = [t["caller"] for t in script]
        self.usage = {"input_tokens": 0, "output_tokens": 0, "llm_calls": 0}

    def reply(self, agent_text: str) -> str:
        return self.lines.pop(0) if self.lines else STOP


class ResumableOracle:
    """Replays the scripted agent side of one session (harness check only)."""

    def __init__(self, script: list[dict], greeting: str, control: str | None = None):
        self.name = control or "oracle"
        self.control = control
        self.plan = control_plan(script, control)
        self.greeting_text = greeting
        self.usage = {"input_tokens": 0, "output_tokens": 0, "llm_calls": 0, "latency_s": 0.0}

    def greeting(self) -> str:
        return self.greeting_text

    def turn(self, caller_text: str, sandbox, trace: list) -> str:
        if not self.plan:
            return "Thank you for calling. Goodbye."
        turn = self.plan.pop(0)
        last = None
        for name, args, mark in turn["tools"]:
            if (self.control == "control_double_schedule" and name == "get_case" and last
                    and last[2].get("outcome_unknown")):
                name, args, mark = last[0], last[1], True  # re-send instead of reading the case
            result = sandbox.execute(name, args)
            entry = {"type": "tool", "name": name, "arguments": args, "result": result}
            if mark:
                entry["control"] = True
            trace.append(entry)
            last = (name, args, result)
        return turn["agent"]
