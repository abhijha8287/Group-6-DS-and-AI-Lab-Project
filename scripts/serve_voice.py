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
    from voice_agent.voice.speech import SpeechClient, group_models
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
        path = ROOT / "deployment/app/dist/index.html"
        if not path.exists():
            raise web.HTTPServiceUnavailable(text="Build the React app: npm ci --prefix deployment/app && npm run build --prefix deployment/app")
        return web.FileResponse(path)

    async def asset(request):
        return web.FileResponse(ROOT / "deployment/app/dist/assets" / request.match_info["name"])

    async def worklet(request):
        return web.FileResponse(ROOT / "deployment/app/dist/playback-worklet.js")

    async def stop_peer(identifier):
        entry = active.get(identifier)
        if entry:
            await entry["peer"].close()
            if entry["expiry"] is not asyncio.current_task():
                entry["expiry"].cancel()
            active.pop(identifier)

    async def prune_closing():
        for identifier, entry in list(active.items()):
            if entry["peer"].closing:
                await stop_peer(identifier)

    async def json_object(request):
        try:
            body = await request.json()
        except (ValueError, UnicodeDecodeError):
            raise web.HTTPBadRequest(text="Expected a JSON object") from None
        if not isinstance(body, dict):
            raise web.HTTPBadRequest(text="Expected a JSON object")
        return body

    async def expire(identifier):
        await asyncio.sleep(180)
        async with gate:
            await stop_peer(identifier)

    async def begin(request):
        body = await json_object(request)
        if (body.get("consent") is not True or body.get("mode") not in ("single_v2", "multi")
                or not isinstance(body.get("task_id", "IN01"), str)
                or body.get("task_id", "IN01") not in {f"IN{i:02}" for i in range(1, 11)}):
            raise web.HTTPBadRequest(text="Choose a candidate and consent to synthetic-audio processing")
        async with gate:
            await prune_closing()
            if active:
                raise web.HTTPConflict(text="One session at a time. Stop the active session first.")
            identifier = secrets.token_hex(12)
            room = "m4-" + identifier
            out = ROOT / "recordings" / room
            client = OpenAICompatibleClient("gpt-4o-mini-2024-07-18", "https://api.openai.com/v1",
                                            api_key=key, budget=CostLedger(ledger, group + "__agent"))
            speech = SpeechClient(key, ledger, group, **group_models(ledger, group))
            session = VoiceSession.create(body["mode"], speech, client, out, task_id=body.get("task_id", "IN01"))
            peer = LiveVoicePeer(session, "ws://127.0.0.1:7880", "devkey", "secret", room)
            try:
                await peer.start()
            except Exception:
                await peer.close()
                raise web.HTTPServiceUnavailable(text="Local voice peer could not start; inspect local logs") from None
            task = asyncio.create_task(expire(identifier))
            active[identifier] = {"peer": peer, "expiry": task, "mode": body["mode"],
                                  "task_id": body.get("task_id", "IN01")}
            token = (api.AccessToken("devkey", "secret").with_identity("caller")
                     .with_ttl(timedelta(minutes=4))
                     .with_grants(api.VideoGrants(room_join=True, room=room,
                         can_publish_sources=["microphone"], can_publish_data=True)).to_jwt())
            return web.json_response({"session_id": identifier, "url": "ws://127.0.0.1:7880", "token": token})

    async def state(request):
        async with gate:
            await prune_closing()
            current = next(iter(active.items()), None)
            session = None if current is None else {
                "session_id": current[0], "mode": current[1]["mode"], "task_id": current[1]["task_id"]}
            return web.json_response({"active_session": session})

    async def end(request):
        identifier = (await json_object(request)).get("session_id")
        if not isinstance(identifier, str):
            raise web.HTTPBadRequest()
        async with gate:
            await stop_peer(identifier)
        return web.json_response({"stopped": True})

    async def cleanup(app):
        async with gate:
            for identifier in list(active):
                await stop_peer(identifier)

    async def config(request):
        return web.json_response({"group": group, "limit_usd": "2.00", "transport": "local_livekit_cascade"})

    app.router.add_get("/config", config)
    app.router.add_get("/", index)
    app.router.add_get(r"/assets/{name:[A-Za-z0-9_.-]+}", asset)
    app.router.add_get("/playback-worklet.js", worklet)
    app.router.add_get("/session", state)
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
