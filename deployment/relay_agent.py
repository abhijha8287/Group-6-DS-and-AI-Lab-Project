"""Explicitly dispatched Relay LiveKit worker; disabled unless opted in."""

import asyncio
import json
import logging
import os

from livekit.agents import Agent, AgentServer, AgentSession, APIConnectOptions, SessionConnectOptions, JobContext, cli, function_tool, room_io
from livekit.plugins import openai, silero

try:
    from .relay_runtime import build_prompt, lookup_knowledge, validate_metadata
except ImportError:
    from relay_runtime import build_prompt, lookup_knowledge, validate_metadata

logger = logging.getLogger("relay-voice")
server = AgentServer(max_retry=0)
NO_RETRIES = APIConnectOptions(max_retry=0)
CONNECTIONS = SessionConnectOptions(stt_conn_options=NO_RETRIES, llm_conn_options=NO_RETRIES,
                                    tts_conn_options=NO_RETRIES, max_unrecoverable_errors=1)


def require_configuration():
    if os.getenv("RELAY_VOICE_ENABLED", "").lower() != "true":
        raise RuntimeError("Relay voice is disabled; set RELAY_VOICE_ENABLED=true to opt in")
    missing = [key for key in ("OPENAI_API_KEY", "LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET")
               if not os.getenv(key, "").strip()]
    if missing:
        raise RuntimeError("Missing required environment variables: " + ", ".join(missing))


@server.rtc_session(agent_name="relay-voice")
async def relay_voice(ctx: JobContext):
    session = None
    try:
        require_configuration()
        config = validate_metadata(ctx.job.metadata)
        agent_config = config["agent"]

        @function_tool(name="lookup_knowledge")
        async def lookup_knowledge_tool(query: str) -> str:
            """Look up business information by keywords in the configured knowledge rows."""
            return lookup_knowledge(agent_config["knowledge"], query[:1000])

        async with asyncio.timeout(config["maxDurationSeconds"]):
            await ctx.connect()
            caller = await ctx.wait_for_participant()
            closed = asyncio.Event()

            def on_disconnect(participant):
                if participant.identity == caller.identity:
                    closed.set()

            ctx.room.on("participant_disconnected", on_disconnect)
            if caller.identity not in ctx.room.remote_participants:
                return
            if config["mode"] == "cascade":
                session = AgentSession(
                    vad=silero.VAD.load(),
                    stt=openai.STT(model="whisper-1", language="en"),
                    llm=openai.LLM(model="gpt-4o-mini-2024-07-18", store=False, max_retries=0),
                    tts=openai.TTS(model="tts-1", voice="alloy"),
                    conn_options=CONNECTIONS,
                )
            else:
                session = AgentSession(llm=openai.realtime.RealtimeModel(
                    model=os.getenv("RELAY_REALTIME_MODEL", "gpt-realtime"),
                    voice=agent_config["voice"],
                    input_audio_transcription={"model": "whisper-1"},
                    conn_options=NO_RETRIES,
                ), conn_options=CONNECTIONS)
            session.on("close", lambda _event: closed.set())
            await session.start(
                agent=Agent(instructions=build_prompt(config), tools=[lookup_knowledge_tool]),
                room=ctx.room,
                room_options=room_io.RoomOptions(participant_identity=caller.identity, close_on_disconnect=True),
                record=False,
            )
            if closed.is_set():
                return
            if agent_config["greeting"].strip():
                session.generate_reply(instructions=(
                    "Greet the caller, disclose that you are an AI voice assistant, "
                    "and use this configured greeting as appropriate: "
                    + json.dumps(agent_config["greeting"], ensure_ascii=False)
                ))
            else:
                session.generate_reply(instructions="Greet the caller and disclose that you are an AI voice assistant.")
            await closed.wait()
    except TimeoutError:
        logger.info("Relay session reached its duration limit")
    except Exception:
        logger.exception("Relay session failed")
    finally:
        try:
            if session is not None:
                await session.aclose()
        finally:
            ctx.shutdown("Relay session ended")


if __name__ == "__main__":
    require_configuration()
    cli.run_app(server)
