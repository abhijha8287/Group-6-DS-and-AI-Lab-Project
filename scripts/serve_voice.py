"""Loopback-only M4 voice demo. Real API calls require an approved ledger group."""
import argparse
import asyncio
from datetime import timedelta
import os
from pathlib import Path
import secrets
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def make_app(group, port=8765):
    from aiohttp import web
    from livekit import api
    from voice_agent.models.budget import CostLedger
    from voice_agent.models.llm import OpenAICompatibleClient
    from voice_agent.utils.common import load_env
    from voice_agent.voice.session import VoiceSession
    from voice_agent.voice.speech import SpeechClient
    from voice_agent.voice.transport import LiveVoicePeer

    load_env()
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        raise ValueError("OPENAI_API_KEY is required; its value will not be logged")
    ledger = ROOT / "experiments/cost_ledger.json"
    # Validate registration before exposing a page which can start paid work.
    CostLedger(ledger, group + "__agent").limits
    origin = f"http://127.0.0.1:{port}"
    active = {}
    gate = asyncio.Lock()

    @web.middleware
    async def local_only(request, handler):
        if request.host != f"127.0.0.1:{port}":
            raise web.HTTPForbidden(text="Use the exact loopback URL")
        if request.method == "POST":
            if request.headers.get("Origin") != origin or request.content_type != "application/json":
                raise web.HTTPForbidden(text="Same-origin JSON requests required")
        response = await handler(request)
        response.headers.update({"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                                 "Referrer-Policy": "no-referrer"})
        return response

    app = web.Application(middlewares=[local_only], client_max_size=4096)

    async def index(request):
        return web.FileResponse(ROOT / "deployment/app/index.html")

    async def sdk(request):
        path = ROOT / "deployment/app/node_modules/livekit-client/dist/livekit-client.umd.js"
        if not path.exists():
            raise web.HTTPServiceUnavailable(text="Install the pinned browser dependency first")
        return web.FileResponse(path)

    async def stop_peer(identifier):
        async with gate:
            entry = active.get(identifier)
            if entry:
                await entry["peer"].close()
                active.pop(identifier, None)

    async def expire(identifier):
        await asyncio.sleep(180)
        await stop_peer(identifier)

    async def begin(request):
        body = await request.json()
        if (body.get("consent") is not True or body.get("mode") not in ("single_v2", "multi")
                or body.get("task_id", "IN01") not in {f"IN{i:02}" for i in range(1, 11)}):
            raise web.HTTPBadRequest(text="Choose a candidate and consent to synthetic-audio processing")
        async with gate:
            if active:
                raise web.HTTPConflict(text="One session at a time. Stop the active session first.")
            identifier = secrets.token_hex(12)
            room = "m4-" + identifier
            out = ROOT / "recordings" / room
            client = OpenAICompatibleClient("gpt-4o-mini-2024-07-18", "https://api.openai.com/v1",
                                            api_key=key, budget=CostLedger(ledger, group + "__agent"))
            speech = SpeechClient(key, ledger, group)
            session = VoiceSession.create(body["mode"], speech, client, out, task_id=body.get("task_id", "IN01"))
            peer = LiveVoicePeer(session, "ws://127.0.0.1:7880", "devkey", "secret", room)
            try:
                await peer.start()
            except Exception:
                await peer.close()
                raise web.HTTPServiceUnavailable(text="Local voice peer could not start; inspect local logs") from None
            task = asyncio.create_task(expire(identifier))
            active[identifier] = {"peer": peer, "expiry": task}
            token = (api.AccessToken("devkey", "secret").with_identity("caller")
                     .with_ttl(timedelta(minutes=4))
                     .with_grants(api.VideoGrants(room_join=True, room=room,
                         can_publish_sources=["microphone"], can_publish_data=True)).to_jwt())
            return web.json_response({"session_id": identifier, "url": "ws://127.0.0.1:7880", "token": token})

    async def end(request):
        identifier = (await request.json()).get("session_id")
        if not isinstance(identifier, str):
            raise web.HTTPBadRequest()
        entry = active.get(identifier)
        if entry:
            entry["expiry"].cancel()
        await stop_peer(identifier)
        return web.json_response({"stopped": True})

    async def cleanup(app):
        for entry in list(active.values()):
            entry["expiry"].cancel()
            await entry["peer"].close()
        active.clear()

    async def config(request):
        return web.json_response({"group": group, "limit_usd": "2.00", "transport": "local_livekit_cascade"})

    app.router.add_get("/config", config)
    app.router.add_get("/", index)
    app.router.add_get("/livekit.js", sdk)
    app.router.add_post("/session", begin)
    app.router.add_post("/stop", end)
    app.on_cleanup.append(cleanup)
    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--group", required=True)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("Use an unprivileged valid port")
    from aiohttp import web
    web.run_app(make_app(args.group, args.port), host="127.0.0.1", port=args.port, access_log=None)


if __name__ == "__main__":
    main()
