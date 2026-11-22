"""Offline checks for the explicitly gated synthetic caller CLI."""
import io
from pathlib import Path
import runpy
import sys
import unittest
from unittest.mock import patch
import wave

ROOT = Path(__file__).resolve().parents[1]
H = runpy.run_path(str(ROOT / "scripts/run_voice_sessions.py"))


class VoiceHarnessTests(unittest.TestCase):
    def test_pcm_recording_format(self):
        data = H["pcm_wav"](bytes(480), 24000)
        with wave.open(io.BytesIO(data), "rb") as audio:
            self.assertEqual((audio.getnchannels(), audio.getsampwidth(), audio.getframerate()), (1, 2, 24000))
            self.assertEqual(audio.getnframes(), 240)

    def test_default_is_plan_only(self):
        with patch.object(sys, "argv", ["run_voice_sessions.py"]), patch("asyncio.run") as execute:
            H["main"]()
        execute.assert_not_called()

    def test_execution_rejects_output_traversal_before_calls(self):
        with patch.object(sys, "argv", ["run_voice_sessions.py", "--execute", "--group", "test", "--run-id", "../escape"]), patch("asyncio.run") as execute:
            with self.assertRaises(SystemExit):
                H["main"]()
        execute.assert_not_called()
