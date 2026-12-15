"""Explicitly dispatched Relay LiveKit worker; disabled unless opted in."""

import asyncio
import json
import logging
import os

from livekit.agents import Agent, AgentServer, AgentSession, APIConnectOptions, SessionConnectOptions, JobContext, cli, function_tool, room_io
from livekit.plugins import openai, silero

try:
    from .relay_runtime import build_prompt, lookup_knowledge
    from .relay_evaluated import (EVALUATED_MODE, EvaluatedCall, evaluated_enabled, evaluated_model, harness,
                                  save_sessions_enabled, sessions_dir, write_session)
    from .relay_resumable import RESUMABLE_MODE, ResumableCall, parse_relay_dispatch
    from . import relay_crm
except ImportError:
    from relay_runtime import build_prompt, lookup_knowledge
    from relay_evaluated import (EVALUATED_MODE, EvaluatedCall, evaluated_enabled, evaluated_model, harness,
                                 save_sessions_enabled, sessions_dir, write_session)
    from relay_resumable import RESUMABLE_MODE, ResumableCall, parse_relay_dispatch
    import relay_crm

logger = logging.getLogger("relay-voice")
server = AgentServer(max_retry=0)
NO_RETRIES = APIConnectOptions(max_retry=0)
CONNECTIONS = SessionConnectOptions(stt_conn_options=NO_RETRIES, llm_conn_options=NO_RETRIES,
                                    tts_conn_options=NO_RETRIES, max_unrecoverable_errors=1)
FLOW_TOPIC = "relay.flow"
# The call flow of each evaluated call in this job process, kept until LiveKit's on_session_end saves it.
_FLOWS: dict = {}


def require_configuration():
    if os.getenv("RELAY_VOICE_ENABLED", "").lower() != "true":
        raise RuntimeError("Relay voice is disabled; set RELAY_VOICE_ENABLED=true to opt in")
    missing = [key for key in ("OPENAI_API_KEY", "LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET")
               if not os.getenv(key, "").strip()]
    if missing:
        raise RuntimeError("Missing required environment variables: " + ", ".join(missing))


def legacy_agent(config):
    """Version-1 Relay modes (cascade/realtime): generic prompt and the read-only lookup_knowledge tool."""
    agent_config = config["agent"]

    @function_tool(name="lookup_knowledge")
    async def lookup_knowledge_tool(query: str) -> str:
        """Look up business information by keywords in the configured knowledge rows."""
        return lookup_knowledge(agent_config["knowledge"], query[:1000])

    return Agent(instructions=build_prompt(config), tools=[lookup_knowledge_tool])


def evaluated_tools(call, publish):
    """The evaluated agent's tool schemas as LiveKit raw function tools, executed against the call's sandbox."""
    def make(name):
        async def handler(raw_arguments: dict[str, object]) -> str:
            # The harness transcribed each caller turn (confirmation gate, provenance) before any response.
            if not await call.wait_for_transcript():
                logger.info("caller transcript still pending; the tool runs without it")
            result = call.execute(name, raw_arguments)
            if name in call.write_tools:
                await publish()
            return json.dumps(result, ensure_ascii=False)
        return handler

    return [function_tool(make(schema["name"]), raw_schema=schema) for schema in call.raw_schemas()]


def stream_flow(call, room, caller_identity):
    """Send each call-flow event to the caller's page as a LiveKit text stream (topic relay.flow)."""
    pending = set()

    async def send(event):
        try:
            await room.local_participant.send_text(json.dumps(event, ensure_ascii=False, default=str),
                                                   topic=FLOW_TOPIC, destination_identities=[caller_identity])
        except Exception:
            logger.info("could not stream a call-flow event", exc_info=True)

    def listener(event):
        task = asyncio.get_running_loop().create_task(send(event))
        pending.add(task)
        task.add_done_callback(pending.discard)

    call.flow.listener = listener


async def save_session(ctx: JobContext):
    """LiveKit's on_session_end hook: save the call flow with LiveKit's session report (RELAY_SAVE_SESSIONS)."""
    call = _FLOWS.pop(ctx.room.name, None)
    if call is None or not save_sessions_enabled():
        return
    call.end("session ended")
    try:
        report = ctx.make_session_report().to_dict()
    except Exception:
        logger.info("no LiveKit session report for this call", exc_info=True)
        report = None
    try:
        path = await asyncio.to_thread(write_session, call.flow, sessions_dir(), report)
        logger.info("saved Relay session %s", path)
    except Exception:
        logger.exception("could not save the Relay session")


def evaluated_session(config, room, caller_identity):
    """(session, agent, greeting instruction, attributes, publish, call) for the evaluated v3.3 agent or the
    resumable-enquiry agent (mode resumable_v3); Realtime only. Both need RELAY_EVALUATED_ENABLED=true."""
    if not evaluated_enabled():
        raise RuntimeError("Evaluated mode is disabled; set RELAY_EVALUATED_ENABLED=true to opt in")
    from openai.types.realtime import AudioTranscription
    from openai.types.realtime.realtime_audio_input_turn_detection import SemanticVad

    model = evaluated_model()
    h = harness()
    resumable = config["mode"] == RESUMABLE_MODE
    info = {"id": room.name, "model": model}
    call = (ResumableCall(config["callerContactId"], info) if resumable
            # Relay harness relay_h3: live IST clock, persistent demo CRM, demo calendar, caller brief + call memory.
            else EvaluatedCall(config["business"], config["callerContactId"], info, now=relay_crm.now(),
                               crm=relay_crm.CrmStore(config["business"]), calendar=True, memory=True))
    stream_flow(call, room, caller_identity)
    _FLOWS[room.name] = call

    async def publish():
        """Hand the records this call actually wrote to the page (participant attribute). The evaluated mode
        keeps them in its demo CRM (relay_crm); the resumable mode also sends the caller's case (case store)."""
        attributes = {"relay.saved": json.dumps({"version": 1, "records": call.saved_records()}, ensure_ascii=False)}
        if resumable:
            attributes["relay.case"] = json.dumps(call.case_snapshot(), ensure_ascii=False, default=str)
        await room.local_participant.set_attributes(attributes)

    realtime = openai.realtime.RealtimeModel(
        model=model,
        voice=h.AGENT_VOICE,
        tool_choice="auto",
        input_audio_transcription=AudioTranscription(model=h.STT_MODEL, language="en"),
        input_audio_noise_reduction="near_field",
        # The harness used semantic VAD (eagerness auto) with half-duplex, harness-created responses; a live
        # caller needs the model to answer on its own and to be interruptible.
        turn_detection=SemanticVad(type="semantic_vad", eagerness="auto", create_response=True,
                                   interrupt_response=True),
        conn_options=NO_RETRIES,
    )
    realtime.update_options(max_response_output_tokens=1200)
    session = AgentSession(llm=realtime, conn_options=CONNECTIONS, max_tool_steps=h.MAX_TOOL_STEPS)

    def on_user_state(event):
        if event.new_state == "speaking":
            call.on_caller_speaking()

    def on_transcript(event):
        if event.is_final:
            call.on_caller_transcript(event.transcript)

    def on_item(event):
        if getattr(event.item, "role", None) == "assistant":
            call.on_agent_message(event.item.text_content or "", interrupted=getattr(event.item, "interrupted", False),
                                  at=getattr(event.item, "created_at", None))

    session.on("user_state_changed", on_user_state)
    session.on("user_input_transcribed", on_transcript)
    session.on("conversation_item_added", on_item)
    attributes = {"relay.mode": config["mode"], "relay.model": model, "relay.business": call.business,
                  "relay.caller": config["callerContactId"] or "unconfirmed"}
    greeting = ("Say exactly this greeting and nothing else, then wait for the caller: "
                + json.dumps(call.greeting, ensure_ascii=False))
    agent = Agent(instructions=call.prompt, tools=evaluated_tools(call, publish))
    return session, agent, greeting, attributes, publish, call


@server.rtc_session(agent_name="relay-voice", on_session_end=save_session)
async def relay_voice(ctx: JobContext):
    session = None
    call = None
    end_reason = "caller left"
    try:
        require_configuration()
        config = parse_relay_dispatch(ctx.job.metadata)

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
            evaluated = config["mode"] in (EVALUATED_MODE, RESUMABLE_MODE)
            if evaluated:
                session, agent, greeting, attributes, publish, call = evaluated_session(config, ctx.room, caller.identity)
            elif config["mode"] == "cascade":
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
                    voice=config["agent"]["voice"],
                    input_audio_transcription={"model": "whisper-1"},
                    conn_options=NO_RETRIES,
                ), conn_options=CONNECTIONS)
            session.on("close", lambda _event: closed.set())
            await session.start(
                agent=agent if evaluated else legacy_agent(config),
                room=ctx.room,
                room_options=room_io.RoomOptions(participant_identity=caller.identity, close_on_disconnect=True),
                record=False,
            )
            if closed.is_set():
                return
            if evaluated:
                await ctx.room.local_participant.set_attributes(attributes)
                await publish()
                session.generate_reply(instructions=greeting)
            elif config["agent"]["greeting"].strip():
                session.generate_reply(instructions=(
                    "Greet the caller, disclose that you are an AI voice assistant, "
                    "and use this configured greeting as appropriate: "
                    + json.dumps(config["agent"]["greeting"], ensure_ascii=False)
                ))
            else:
                session.generate_reply(instructions="Greet the caller and disclose that you are an AI voice assistant.")
            await closed.wait()
    except TimeoutError:
        end_reason = "time limit reached"
        logger.info("Relay session reached its duration limit")
    except Exception:
        end_reason = "session failed"
        logger.exception("Relay session failed")
    finally:
        if call is not None:
            call.end(end_reason)
        try:
            if session is not None:
                await session.aclose()
        finally:
            ctx.shutdown("Relay session ended")


if __name__ == "__main__":
    require_configuration()
    cli.run_app(server)
