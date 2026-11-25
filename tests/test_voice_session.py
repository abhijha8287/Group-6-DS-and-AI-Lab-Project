import asyncio
import io
import json
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from voice_agent.models.budget import CostLedger
from voice_agent.models.llm import OpenAICompatibleClient
from voice_agent.voice.session import VoiceSession
from voice_agent.voice.speech import SpeechClient, SpeechError
from voice_agent.voice.transport import LiveVoicePeer


class Sandbox:
    def __init__(self):
        self.state, self.log = {"writes": []}, []
        self.prior = None

    def on_caller_turn(self, prior, text):
        self.prior = prior


class Agent:
    def greeting(self):
        return "Shall I save it?"

    def turn(self, text, sandbox, trace):
        sandbox.state["writes"].append("saved")
        trace.append({"type": "tool", "name": "save"})
        raise RuntimeError("private error")


class Ledger:
    def __init__(self, *args):
        self.calls = []

    def reserve_metered(self, *args):
        self.calls.append(("reserve", args))
        return "id"

    def reconcile_metered(self, *args):
        self.calls.append(("reconcile", args))

    def fail(self, *args, **kwargs):
        self.calls.append(("fail", args, kwargs))


class Response:
    def __init__(self, body):
        self.body = io.BytesIO(body)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def read(self, size):
        return self.body.read(size)


def wav(seconds=1):
    out = io.BytesIO()
    with wave.open(out, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(b"\0\0" * (16000 * seconds))
    return out.getvalue()


class VoiceTests(unittest.TestCase):
    def test_factory_requires_pinned_agent_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            client = OpenAICompatibleClient("gpt-4o-mini-2024-07-18", "https://api.openai.com/v1",
                                             "unused", budget=CostLedger(Path(tmp) / "ledger", "g__agent"))
            session = VoiceSession.create("single_v2", None, client, Path(tmp) / "session", task_id="IN01")
            self.assertEqual(session.agent.prompt_version, "v2")
            self.assertIsNotNone(session.sandbox.env)
            client.model = "gpt-4o-mini"
            with self.assertRaises(ValueError):
                VoiceSession.create("single_v2", None, client, Path(tmp) / "other")

    def test_tts_is_bounded_and_uses_utf8_estimate(self):
        with patch("voice_agent.voice.speech.CostLedger", Ledger):
            speech = SpeechClient("secret", "ledger", "batch")
        audio = b"\x01\x00" * 2400
        with patch("voice_agent.voice.speech._HTTP.open", return_value=Response(audio)):
            pcm, timing = speech.synthesize("hé", "nova")
        self.assertEqual(pcm, audio)
        self.assertEqual(speech.tts_budget.calls[0][1][1], 3)
        self.assertEqual(speech.tts_budget.calls[1][1], ("id", 3))
        self.assertIn("not_invoice", timing["billing_units"])
        with self.assertRaises(ValueError):
            speech.synthesize("a" * 2001)

    def test_truncated_tts_is_rejected_and_held_before_playback(self):
        for audio in (b"\x01\x00" * 960, bytes(4800), b"\x01" * 4801):
            with self.subTest(bytes=len(audio)):
                with patch("voice_agent.voice.speech.CostLedger", Ledger):
                    speech = SpeechClient("secret", "ledger", "batch")
                with patch("voice_agent.voice.speech._HTTP.open", return_value=Response(audio)):
                    with self.assertRaises(SpeechError):
                        speech.synthesize("Yes, I confirm that callback request.")
                self.assertEqual(speech.tts_budget.calls[-1][0], "fail")
                self.assertTrue(speech.tts_budget.calls[-1][2]["halt"])
                self.assertFalse(any(call[0] == "reconcile" for call in speech.tts_budget.calls))

    def test_newer_speech_models_come_from_group_and_use_json(self):
        from voice_agent.voice.speech import group_models
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "ledger.json"
            ledger.write_text(json.dumps({"batches": [{"id": "g__stt", "model": "gpt-transcribe"},
                                                      {"id": "g__tts", "model": "gpt-4o-mini-tts-2025-12-15"}]}))
            models = group_models(ledger, "g")
            self.assertEqual(models, {"stt_model": "gpt-transcribe", "tts_model": "gpt-4o-mini-tts-2025-12-15"})
            self.assertEqual(group_models(ledger, "other"), {"stt_model": "whisper-1", "tts_model": "tts-1"})
        with patch("voice_agent.voice.speech.CostLedger", Ledger):
            speech = SpeechClient("secret", "ledger", "batch", **models)
        sent = []
        def fake_open(request, timeout):
            sent.append(request.data)
            return Response(json.dumps({"text": "hello"}).encode())
        with patch("voice_agent.voice.speech._HTTP.open", side_effect=fake_open):
            text, _ = speech.transcribe(wav(2))
        self.assertEqual(text, "hello")
        self.assertIn(b"gpt-transcribe", sent[0])
        self.assertNotIn(b"verbose_json", sent[0])
        self.assertEqual(speech.stt_budget.calls[0][1][0], "gpt-transcribe")

    def test_failed_tool_state_and_trace_and_undelivered_consent(self):
        with tempfile.TemporaryDirectory() as tmp:
            sandbox = Sandbox()
            session = VoiceSession(Agent(), sandbox, None, Path(tmp) / "recording")
            session.greeting()
            session.resolve(False)
            with self.assertRaises(RuntimeError):
                session.turn("yes")
            data = json.loads((session.directory / "session.json").read_text())
            self.assertEqual(sandbox.prior, "")
            self.assertEqual(data["state"]["writes"], ["saved"])
            self.assertEqual(data["turns"][-1]["trace"][0]["name"], "save")
            self.assertNotIn("private error", json.dumps(data))

    def test_speech_reserves_before_network_and_uses_original_duration(self):
        with patch("voice_agent.voice.speech.CostLedger", Ledger):
            speech = SpeechClient("secret", "ledger", "batch")
        def open_(request, timeout):
            self.assertEqual(timeout, 30)
            self.assertEqual(speech.stt_budget.calls[0][0], "reserve")
            return Response(b'{"text":"hello", "duration":0}')
        with patch("voice_agent.voice.speech._HTTP.open", side_effect=open_):
            text, _ = speech.transcribe(wav(2))
        self.assertEqual(text, "hello")
        self.assertEqual(speech.stt_budget.calls[0][1][1], 3)
        self.assertEqual(speech.stt_budget.calls[1][1], ("id", 2))

    def test_bad_response_halts_and_validation_never_sends(self):
        with patch("voice_agent.voice.speech.CostLedger", Ledger):
            speech = SpeechClient("secret", "ledger", "batch")
        with patch("voice_agent.voice.speech._HTTP.open", return_value=Response(b"bad")):
            with self.assertRaises(SpeechError):
                speech.transcribe(wav())
        self.assertEqual(speech.stt_budget.calls[-1][0], "fail")
        self.assertTrue(speech.stt_budget.calls[-1][2]["halt"])
        with self.assertRaises(ValueError):
            speech.transcribe(wav(21))
        self.assertEqual(len(speech.stt_budget.calls), 2)

    def test_playout_requires_matching_caller_ack(self):
        async def run():
            with tempfile.TemporaryDirectory() as tmp:
                speech = SimpleNamespace(synthesize=lambda text, voice: (b"\x00\x00", {}))
                session = VoiceSession(Agent(), Sandbox(), speech, Path(tmp) / "recording")
                peer = LiveVoicePeer(session, "url", "key", "secret", "room")
                peer.rtc = SimpleNamespace(AudioFrame=lambda **kw: kw)
                class Source:
                    async def capture_frame(self, frame):
                        pass
                    async def wait_for_playout(self):
                        pass
                peer.source = Source()
                drained = asyncio.Event()
                async def publish(turn_id, status, text, phase):
                    if phase == "server_queue_drained":
                        drained.set()
                peer._event = publish
                def packet(turn_id, identity="caller"):
                    return SimpleNamespace(participant=SimpleNamespace(identity=identity),
                                           data=json.dumps({"status": "playback_ack", "turn_id": turn_id}).encode())
                turn = session.greeting()
                peer._on_data(packet(0))  # Early ack is ignored.
                task = asyncio.create_task(peer._speak(turn))
                await drained.wait()
                peer._on_data(packet(1))
                peer._on_data(packet(0, "other"))
                await asyncio.sleep(0)
                self.assertFalse(task.done())
                self.assertFalse(turn["delivered"])
                peer._on_data(packet(0))
                await task
                self.assertTrue(turn["delivered"])
                self.assertEqual(session.previous_delivered, turn["text"])
                self.assertEqual(session.record["events"][-1]["event"], "untrusted_client_playback_ack")
        asyncio.run(run())

    def test_close_waits_for_inflight_work(self):
        async def run():
            with tempfile.TemporaryDirectory() as tmp:
                session = VoiceSession(Agent(), Sandbox(), None, Path(tmp) / "recording")
                peer = LiveVoicePeer(session, "url", "key", "secret", "room")
                entered, release = asyncio.Event(), asyncio.Event()
                async def work():
                    entered.set()
                    await release.wait()
                    session.sandbox.state["writes"].append("done")
                peer._worker = asyncio.create_task(work())
                await entered.wait()
                closing = asyncio.create_task(peer.close())
                await asyncio.sleep(0)
                self.assertFalse(closing.done())
                release.set()
                await closing
                self.assertEqual(session.record["state"]["writes"], ["done"])
        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
