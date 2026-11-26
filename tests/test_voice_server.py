import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

try:
    from aiohttp.test_utils import TestClient, TestServer
    from livekit import api
except ImportError:
    TestClient = TestServer = api = None


class TransportCloseTests(unittest.IsolatedAsyncioTestCase):
    async def test_failed_close_can_retry(self):
        from voice_agent.voice.transport import LiveVoicePeer
        session = Mock()
        session.finish.side_effect = [RuntimeError("failed"), None]
        peer = LiveVoicePeer(session, "", "", "", "")
        self.assertFalse(peer.closing)
        with self.assertRaises(RuntimeError):
            await peer.close()
        self.assertTrue(peer.closing)
        await peer.close()
        await peer.close()
        self.assertEqual(session.finish.call_count, 2)


class Peer:
    instances = []

    def __init__(self, *args):
        self.closing = False
        self.closed = False
        self.fail_close = False
        self.close_started = asyncio.Event()
        self.release_close = asyncio.Event()
        self.release_close.set()
        self.instances.append(self)

    async def start(self):
        pass

    async def close(self):
        self.close_started.set()
        await self.release_close.wait()
        if self.fail_close:
            raise RuntimeError("close failed")
        self.closing = self.closed = True


class Ledger:
    def __init__(self, *args):
        self.limits = {}


@unittest.skipUnless(TestClient and api, "optional aiohttp and livekit dependencies required")
class VoiceServerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from scripts import serve_voice
        Peer.instances = []
        self.patches = [
            patch.dict("os.environ", {"OPENAI_API_KEY": "fake"}),
            patch("voice_agent.utils.common.load_env"),
            patch("voice_agent.models.budget.CostLedger", Ledger),
            patch("voice_agent.models.llm.OpenAICompatibleClient"),
            patch("voice_agent.voice.speech.SpeechClient"),
            patch("voice_agent.voice.session.VoiceSession.create", return_value=object()),
            patch("voice_agent.voice.transport.LiveVoicePeer", Peer),
            patch.object(api, "AccessToken"),
        ]
        for item in self.patches:
            item.start()
            self.addCleanup(item.stop)
        api.AccessToken.return_value.with_identity.return_value.with_ttl.return_value.with_grants.return_value.to_jwt.return_value = "fake-token"
        app = serve_voice.make_app("test", port=8765)
        self.client = TestClient(TestServer(app))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)
        self.headers = {"Host": "127.0.0.1:8765", "Origin": "http://127.0.0.1:8765"}

    async def start(self, **overrides):
        body = {"consent": True, "mode": "multi", "task_id": "IN02"}
        body.update(overrides)
        return await self.client.post("/session", json=body, headers=self.headers)

    async def state(self):
        response = await self.client.get("/session", headers=self.headers)
        return await response.json()

    async def test_start_conflict_stop_and_repeat(self):
        self.assertEqual(await self.state(), {"active_session": None})
        response = await self.start()
        self.assertEqual(response.status, 200)
        identifier = (await response.json())["session_id"]
        expected = {"active_session": {"session_id": identifier, "mode": "multi", "task_id": "IN02"}}
        self.assertEqual(await self.state(), expected)
        self.assertEqual((await self.start()).status, 409)
        self.assertEqual(await self.state(), expected)
        for _ in range(2):
            response = await self.client.post("/stop", json={"session_id": identifier}, headers=self.headers)
            self.assertEqual(await response.json(), {"stopped": True})
        self.assertTrue(Peer.instances[0].closed)
        self.assertEqual(await self.state(), {"active_session": None})

    async def test_prune_waits_for_close_before_replacing(self):
        await self.start()
        peer = Peer.instances[0]
        peer.closing = True
        peer.release_close.clear()
        pending = asyncio.create_task(self.start())
        await peer.close_started.wait()
        self.assertFalse(pending.done())
        peer.release_close.set()
        self.assertEqual((await pending).status, 200)
        self.assertTrue(peer.closed)
        self.assertEqual(len(Peer.instances), 2)

    async def test_get_prunes_closing_peer(self):
        await self.start()
        Peer.instances[0].closing = True
        self.assertEqual(await self.state(), {"active_session": None})
        self.assertTrue(Peer.instances[0].closed)

    async def test_failed_close_keeps_session(self):
        identifier = (await (await self.start()).json())["session_id"]
        peer = Peer.instances[0]
        peer.fail_close = True
        response = await self.client.post("/stop", json={"session_id": identifier}, headers=self.headers)
        self.assertEqual(response.status, 500)
        self.assertEqual((await self.state())["active_session"]["session_id"], identifier)
        peer.fail_close = False

    async def test_same_origin_and_invalid_bodies(self):
        for path in ("/session", "/stop"):
            response = await self.client.post(path, json={}, headers={"Host": self.headers["Host"]})
            self.assertEqual(response.status, 403)
            for data in ("{", "[]", "null"):
                response = await self.client.post(path, data=data, headers={**self.headers, "Content-Type": "application/json"})
                self.assertEqual(response.status, 400)
        self.assertEqual((await self.start(task_id=[])).status, 400)

    async def test_react_build_assets_and_missing_build_message(self):
        from scripts import serve_voice
        with tempfile.TemporaryDirectory() as directory, patch.object(serve_voice, "ROOT", Path(directory)):
            response = await self.client.get("/", headers=self.headers)
            self.assertEqual(response.status, 503)
            self.assertIn("npm run build", await response.text())
            dist = Path(directory) / "deployment/app/dist"
            (dist / "assets").mkdir(parents=True)
            (dist / "index.html").write_text('<div id="root"></div>')
            (dist / "assets/app-test.js").write_text("export const ready = true;")
            (dist / "playback-worklet.js").write_text("// worklet")
            for path in ("/", "/assets/app-test.js", "/playback-worklet.js"):
                response = await self.client.get(path, headers=self.headers)
                self.assertEqual(response.status, 200)
                self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
                self.assertEqual(response.headers["Cache-Control"], "no-store")
                if path.endswith(".js"):
                    self.assertIn("javascript", response.content_type)
            response = await self.client.get("/assets/../../experiments/cost_ledger.json", headers=self.headers)
            self.assertEqual(response.status, 404)

    async def test_expiry_closes_and_removes_session(self):
        import scripts.serve_voice as server
        real_sleep = asyncio.sleep
        wake = asyncio.Event()

        async def sleep(delay):
            if delay == 180:
                await wake.wait()
            else:
                await real_sleep(delay)

        with patch.object(server.asyncio, "sleep", sleep):
            await self.start()
            peer = Peer.instances[0]
            wake.set()
            await asyncio.wait_for(peer.close_started.wait(), 1)
            self.assertEqual(await self.state(), {"active_session": None})
            self.assertTrue(peer.closed)
