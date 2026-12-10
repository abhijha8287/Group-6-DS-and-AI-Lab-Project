"""Synchronous, checkpointed turn core independent of LiveKit."""
from __future__ import annotations

import copy
from datetime import datetime, timezone
import time
from pathlib import Path

from voice_agent.data.loader import load_business
from voice_agent.data.preprocess import chunk_knowledge, task_views
from voice_agent.inference.agent import SingleAgent
from voice_agent.inference.crm import CRMSandbox
from voice_agent.inference.multi_agent import MultiAgent
from voice_agent.inference.retrieval import BM25Index
from voice_agent.models.budget import CostLedger
from voice_agent.models.llm import OpenAICompatibleClient
from voice_agent.utils.common import write_json


class VoiceSession:
    def __init__(self, agent, sandbox, speech, recording_dir, *, voice="alloy", stt_prompt=None):
        if voice not in ("alloy", "nova"):
            raise ValueError("Invalid voice")
        self.agent, self.sandbox, self.speech = agent, sandbox, speech
        self.directory = Path(recording_dir)
        self.directory.mkdir(parents=True, exist_ok=False)
        self.voice, self.stt_prompt = voice, stt_prompt
        self.record = {"status": "running", "turns": [], "events": [], "state": sandbox.state, "tool_log": sandbox.log,
                       "initial_state": copy.deepcopy(sandbox.state), "started_ns": time.perf_counter_ns(),
                       "started_at_utc": datetime.now(timezone.utc).isoformat()}
        self.previous_delivered = ""
        self.pending = None
        sandbox.checkpoint = lambda _: self.save()
        self.save()

    @classmethod
    def create(cls, mode, speech, client, out_dir, *, task_id=None, voice="alloy", stt_prompt=None):
        if mode not in ("single_v2", "multi", "single_v3", "multi_v3"):
            raise ValueError("Invalid mode")
        version = "v3" if mode.endswith("_v3") else "v2"
        identity_mode = "harness" if version == "v3" else "agent"
        pack = load_business("solar")
        chunks = chunk_knowledge(pack)
        index = BM25Index([c for c in chunks if c["kind"] == "sourced_fact"])
        harness = task_views(pack.scenario(task_id))["harness"] if task_id else {}
        sandbox = CRMSandbox(pack.seed, harness, index, identity_mode=identity_mode)
        verified = sandbox.session_contact_id is not None if identity_mode == "harness" else None
        if (not isinstance(client, OpenAICompatibleClient) or client.model != "gpt-4o-mini-2024-07-18"
                or client.base_url != "https://api.openai.com/v1" or client.role != "AGENT"
                or not isinstance(client.budget, CostLedger)):
            raise ValueError("Voice requires a budgeted direct OpenAI gpt-4o-mini-2024-07-18 AGENT client")
        rules = [c for c in chunks if c["kind"] == "sandbox_rule"]
        agent = (MultiAgent(client, pack.name, rules, pack.seed["snapshot_at"], version, session_verified=verified)
                 if mode.startswith("multi") else
                 SingleAgent(client, pack.name, rules, pack.seed["snapshot_at"], prompt_version=version,
                             session_verified=verified))
        session = cls(agent, sandbox, speech, out_dir, voice=voice, stt_prompt=stt_prompt)
        session.record["configuration"] = {"mode": mode, "prompt_version": version, "identity_mode": identity_mode,
            "task_id": task_id, "model": client.model,
            "business_clock": pack.seed["snapshot_at"], "stt": getattr(speech, "stt_model", "whisper-1"), "stt_prompt": stt_prompt,
            "tts": getattr(speech, "tts_model", "tts-1"), "voice": voice, "retrieval_top_k": 3, "half_duplex": True}
        session.save()
        return session

    def save(self):
        self.record["state"] = self.sandbox.state
        self.record["tool_log"] = self.sandbox.log
        write_json(self.directory / "session.json", self.record)

    def log(self, event, **details):
        self.record["events"].append({"event": event, "at_ns": time.perf_counter_ns(), **details})
        self.save()

    def greeting(self):
        if self.pending is not None or self.record["turns"]:
            raise RuntimeError("Session already started")
        turn = {"turn_id": 0, "raw_transcript": None, "text": self.agent.greeting(), "trace": [],
                "delivered": False, "timing": {}}
        self.record["turns"].append(turn)
        self.pending = turn
        self.save()
        return turn

    def turn(self, transcript):
        if self.pending is not None:
            raise RuntimeError("Previous reply is not resolved")
        if not isinstance(transcript, str) or not transcript.strip():
            raise ValueError("Empty transcript")
        if sum(t["raw_transcript"] is not None for t in self.record["turns"]) >= 12:
            raise RuntimeError("Turn limit reached")
        turn = {"turn_id": len(self.record["turns"]), "raw_transcript": transcript, "text": None,
                "trace": [], "delivered": False, "timing": {"agent_started_ns": time.perf_counter_ns()}}
        self.record["turns"].append(turn)
        self.pending = turn
        self.save()
        try:
            self.sandbox.on_caller_turn(self.previous_delivered, transcript)
            turn["text"] = self.agent.turn(transcript, self.sandbox, turn["trace"])
            return turn
        except Exception as err:
            turn["error_type"] = type(err).__name__
            self.record["status"] = "error"
            raise
        finally:
            turn["timing"]["agent_completed_ns"] = time.perf_counter_ns()
            self.save()

    def resolve(self, delivered):
        if self.pending is None:
            raise RuntimeError("No pending reply")
        self.pending["delivered"] = bool(delivered)
        if delivered:
            self.previous_delivered = self.pending["text"]
        else:
            # A caller response cannot confirm a question it did not hear.
            self.previous_delivered = ""
        self.pending = None
        self.save()

    def finish(self, status="closed"):
        self.record.setdefault("closed_ns", time.perf_counter_ns())
        if self.record["status"] == "running":
            self.record["status"] = status
        self.save()
