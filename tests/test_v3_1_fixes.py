"""Fixes found in the stopped v3.1 Realtime run (10 Dec 2026)."""

import asyncio
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from voice_agent.inference.agent import ProvenanceGuard  # noqa: E402

SPELLED = "Sure, it's k-i-r-a-n dot b at e-x-a-m-p-l-e dot i-n-v-a-l-i-d."


class SpelledEmailTest(unittest.TestCase):
    def test_spelled_email_accepted_only_when_enabled(self):
        on, off = ProvenanceGuard(spelled_emails=True), ProvenanceGuard()
        for guard in (on, off):
            guard.observe_caller(SPELLED)
        self.assertIsNone(on.unknown_field({"email": "kiran.b@example.invalid"}))
        self.assertEqual(off.unknown_field({"email": "kiran.b@example.invalid"}), "email")

    def test_wrong_or_invented_email_still_rejected(self):
        guard = ProvenanceGuard(spelled_emails=True)
        guard.observe_caller(SPELLED)
        self.assertEqual(guard.unknown_field({"email": "karan.b@example.invalid"}), "email")
        self.assertEqual(guard.unknown_field({"email": "pia@example.invalid"}), "email")
        # a dropped dot is a different address (seen in the 10 Dec run: kiranb@ for kiran.b@)
        self.assertEqual(guard.unknown_field({"email": "kiranb@example.invalid"}), "email")

    def test_contact_ids_unaffected(self):
        guard = ProvenanceGuard(spelled_emails=True)
        guard.observe_caller("my ID is c zero three")
        self.assertEqual(guard.unknown_field({"contact_id": "C03"}), "contact_id")


class ClosedSocketDiagnosticsTest(unittest.TestCase):
    def test_close_reason_is_recorded(self):
        try:
            import run_m5_realtime as rt
        except ImportError as err:  # needs the voice venv (aiohttp, audioop)
            self.skipTest(str(err))

        class Msg:
            class type:  # noqa: N801
                name = "CLOSE"
            data, extra = 1011, "internal error"

        class FakeWS:
            close_code = 1011

            def __aiter__(self):
                async def gen():
                    yield Msg()
                return gen()

            def exception(self):
                return None

        async def run():
            client = rt.Realtime(FakeWS())
            await client.reader
            return await client.events.get()

        event = asyncio.run(run())
        self.assertEqual(event["type"], "_closed")
        self.assertEqual(event["error"]["message_type"], "CLOSE")
        self.assertEqual(event["error"]["close_code"], 1011)


if __name__ == "__main__":
    unittest.main()


class PaidReasoningEffortTest(unittest.TestCase):
    def test_only_low_effort_is_allowed_for_paid_requests(self):
        from voice_agent.models.budget import BudgetError
        from voice_agent.models.llm import OPENAI_URL, _post
        payload = {"model": "gpt-6-luna", "messages": [{"role": "user", "content": "x"}],
                   "max_completion_tokens": 100, "service_tier": "default", "n": 1, "reasoning_effort": "high"}
        with self.assertRaisesRegex(BudgetError, "Remote calls require|reasoning_effort"):
            _post(OPENAI_URL, payload, {}, 5.0, budget=None)
