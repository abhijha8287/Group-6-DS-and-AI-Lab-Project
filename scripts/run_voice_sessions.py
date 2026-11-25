"""Synthetic LiveKit development caller. No microphone and no calls without --execute."""
import argparse
import asyncio
from array import array
import io
import json
import os
from pathlib import Path
import sys
import time
import wave

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


BASE = "http://127.0.0.1:8765"  # local voice server; --port overrides

# Synthetic caller personas: gpt-4o-mini-tts voice plus a speaking-style instruction ("neutral" matches M4).
PERSONAS = {
    "neutral": ("nova", None),
    "indian_english": ("coral", "Speak with a natural Indian English accent at a moderate, conversational pace."),
    "fast_speller": ("ash", "Speak quickly and casually. Say names, IDs, numbers and email addresses fast, "
                            "without pausing between characters."),
    "hesitant_older": ("sage", "Speak slowly like an older caller, with natural hesitations and short pauses "
                               "in the middle of sentences."),
}


def pcm_wav(pcm, rate):
    out = io.BytesIO()
    with wave.open(out, "wb") as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(rate)
        stream.writeframes(pcm)
    return out.getvalue()


async def run_one(http, speech, group, out, mode, scenario, persona="neutral"):
    from livekit import rtc
    from voice_agent.utils.common import write_json
    # Check the server's approval before either side can spend against a different group.
    async with http.get(BASE + "/config") as response:
        if response.status != 200 or (await response.json()).get("group") != group:
            raise RuntimeError("Voice server approval group mismatch")
    # Prepare caller speech before the room can start paid agent speech: one ledger request at a time.
    caller_audio = []
    voice, style = PERSONAS[persona]
    if style and not speech.tts_model.startswith("gpt-4o-mini-tts"):
        raise RuntimeError("Styled personas need a gpt-4o-mini-tts group")
    preparation = {"status": "started", "mode": mode, "scenario": scenario["scenario_id"], "group": group,
                   "persona": persona, "voice": voice, "instructions": style, "calls": []}
    write_json(out / "preparation.json", preparation)
    try:
        for index, text in enumerate(scenario["caller_lines"]):
            pcm, timing = await asyncio.to_thread(speech.synthesize, text, voice, style)
            (out / f"caller-{index}.wav").write_bytes(pcm_wav(pcm, 24000))
            preparation["calls"].append({"text": text, "timing": timing, "duration_seconds": len(pcm) / 48000})
            write_json(out / "preparation.json", preparation)
            caller_audio.append(pcm)
        preparation["status"] = "completed"
    except Exception as err:
        preparation.update(status="failed", error_type=type(err).__name__)
        raise
    finally:
        write_json(out / "preparation.json", preparation)
    headers = {"Origin": BASE}
    async with http.post(BASE + "/session", json={"mode": mode, "consent": True, "task_id": scenario["source_scenario"]}, headers=headers) as res:
        if res.status != 200:
            raise RuntimeError("Local session creation failed")
        info = await res.json()
    room = rtc.Room()
    events = asyncio.Queue()
    audio_tasks = []
    received = bytearray()
    response_samples = 0
    response_nonzero = False
    receiver_progress = asyncio.Condition()
    first_response_ns = None
    caller_end_ns = None
    result = {"mode": mode, "scenario": scenario["scenario_id"], "source_scenario": scenario["source_scenario"],
              "persona": persona, "caller": f"scripted synthetic {voice} ({speech.tts_model}), not human", "status": "started", "events": [], "latency": [],
              "boundary": "caller local source queue drain to first nonzero received decoded PCM; not speaker-audible latency",
              "group": group, "human_listening": "pending", "reference_text_control": "not run"}

    def save():
        write_json(out / "result.json", result)

    async def receive(track):
        nonlocal first_response_ns, response_samples, response_nonzero
        stream = rtc.AudioStream(track, sample_rate=24000, num_channels=1)
        try:
            async for event in stream:
                data = bytes(event.frame.data)
                received.extend(data)
                values = array("h", data)
                async with receiver_progress:
                    response_samples += len(values)
                    response_nonzero = response_nonzero or bool(values and max(map(abs, values)) > 300)
                    receiver_progress.notify_all()
                if caller_end_ns is not None and first_response_ns is None and values and max(map(abs, values)) > 300:
                    first_response_ns = time.perf_counter_ns()
        finally:
            await stream.aclose()

    @room.on("track_subscribed")
    def subscribed(track, publication, participant):
        if participant.identity == "agent" and track.kind == rtc.TrackKind.KIND_AUDIO:
            audio_tasks.append(asyncio.create_task(receive(track)))

    @room.on("data_received")
    def data(packet):
        nonlocal response_samples, response_nonzero
        if packet.participant and packet.participant.identity == "agent":
            value = json.loads(packet.data)
            if value.get("phase") == "playout":
                response_samples, response_nonzero = 0, False
            result["events"].append({"received_ns": time.perf_counter_ns(), **value})
            events.put_nowait(value)
            save()

    async def wait_reply():
        while True:
            event = await asyncio.wait_for(events.get(), timeout=90)
            if event.get("phase") == "server_queue_drained":
                required = event.get("audio_samples")
                if type(required) is not int or required <= 0:
                    raise RuntimeError("Missing response audio boundary")
                async with receiver_progress:
                    await asyncio.wait_for(receiver_progress.wait_for(
                        lambda: response_nonzero and response_samples >= required), timeout=10)
                result["events"].append({"phase": "synthetic_receiver_ack", "turn_id": event["turn_id"],
                    "received_samples": response_samples, "required_samples": required,
                    "boundary": "decoded frame count and nonzero signal; intelligibility unreviewed"})
                # Receiver evidence is not human hearing or proof of intelligibility.
                await room.local_participant.publish_data(json.dumps({"status": "playback_ack", "turn_id": event["turn_id"],
                    "timestamp": time.perf_counter_ns(), "synthetic": True}).encode(), reliable=True,
                    destination_identities=["agent"])
                while True:
                    delivered = await asyncio.wait_for(events.get(), timeout=10)
                    if delivered.get("phase") == "listening" and delivered.get("turn_id") == event["turn_id"]:
                        return delivered

    save()
    try:
        await room.connect(info["url"], info["token"])
        source = rtc.AudioSource(24000, 1)
        track = rtc.LocalAudioTrack.create_audio_track("caller", source)
        await room.local_participant.publish_track(track, rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE))
        await wait_reply()
        for index, pcm in enumerate(caller_audio):
            first_response_ns = caller_end_ns = None
            for offset in range(0, len(pcm), 960):
                chunk = pcm[offset:offset + 960]
                await source.capture_frame(rtc.AudioFrame(data=chunk, sample_rate=24000, num_channels=1,
                                                         samples_per_channel=len(chunk) // 2))
            await source.wait_for_playout()
            caller_end_ns = time.perf_counter_ns()
            # Explicit silent tail lets VAD detect end-of-turn; the speech boundary excludes this tail.
            for _ in range(40):
                await source.capture_frame(rtc.AudioFrame(data=bytes(960), sample_rate=24000, num_channels=1, samples_per_channel=480))
            await source.wait_for_playout()
            reply = await wait_reply()
            result["latency"].append({"caller_line": index, "turn_id": reply["turn_id"],
                "caller_source_drained_ns": caller_end_ns, "first_nonzero_receiver_ns": first_response_ns,
                "seconds": (first_response_ns - caller_end_ns) / 1e9 if first_response_ns is not None else None})
            save()
        result["status"] = "completed_script_not_scored"
    except Exception as err:
        result["status"] = "failed"
        result["error_type"] = type(err).__name__
        raise
    finally:
        await room.disconnect()
        for task in audio_tasks:
            task.cancel()
        await asyncio.gather(*audio_tasks, return_exceptions=True)
        (out / "received-agent.wav").write_bytes(pcm_wav(bytes(received), 24000))
        async with http.post(BASE + "/stop", json={"session_id": info["session_id"]}, headers=headers) as res:
            result["stop_status"] = res.status
        save()


async def execute(args):
    import aiohttp
    from voice_agent.utils.common import load_env, write_json
    from voice_agent.voice.speech import SpeechClient, group_models
    from voice_agent.voice.metrics import latency_summary
    load_env()
    ledger_path = ROOT / "experiments/cost_ledger.json"
    speech = SpeechClient(os.environ.get("OPENAI_API_KEY"), ledger_path, args.group, **group_models(ledger_path, args.group))
    out = ROOT / "recordings" / args.run_id
    out.mkdir(parents=True, exist_ok=False)
    fixture = json.loads((ROOT / "milestones/M4_training/voice/development.json").read_text())
    results = []
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=120)) as http:
        planned = [(sc, mode, persona) for sc in fixture["conversations"] if sc["scenario_id"] in args.scenarios
                   for persona in args.personas for mode in ("single_v2", "multi")]
        for scenario, mode, persona in planned:
            folder = out / f"{scenario['scenario_id']}-{mode}-{persona}"
            folder.mkdir()
            halt = None
            try:
                await run_one(http, speech, args.group, folder, mode, scenario, persona)
            except Exception as err:  # record and continue; stop only when spending is halted
                print(f"{folder.name}: {type(err).__name__}", flush=True)
                if type(err).__name__ in ("SpeechError", "BudgetError"):
                    halt = err
            finally:
                result_path = folder / "result.json"
                results.append(json.loads(result_path.read_text()) if result_path.exists() else
                               {"status": "failed_before_live_connection", "mode": mode, "persona": persona,
                                "scenario": scenario["scenario_id"], "latency": []})
                print(f"{folder.name}: {results[-1]['status']}", flush=True)
                write_json(out / "summary.json", {"planned_sessions": len(planned),
                    "recorded_sessions": len(results), "unrecorded_sessions": len(planned) - len(results),
                    "results": results,
                    "live_receiver_latency": latency_summary([r["seconds"] for row in results for r in row["latency"] if r["seconds"] is not None]),
                    "human_listening": "pending", "speaker_audible_latency": None})
            if halt is not None:
                raise halt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--group")
    parser.add_argument("--run-id", default="m4_voice_sessions_001")
    parser.add_argument("--scenarios", nargs="+", choices=["grounded", "callback", "optout", "newlead", "refusal"],
                        default=["grounded", "callback", "optout"])
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--personas", nargs="+", choices=list(PERSONAS), default=["neutral"])
    args = parser.parse_args()
    if not args.execute:
        print(f"Plan: {len(args.scenarios)} scenarios x {len(args.personas)} personas x 2 agents = "
              f"{2 * len(args.scenarios) * len(args.personas)} live sessions. No calls made.")
        return
    if not args.group or not args.run_id or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-" for c in args.run_id):
        parser.error("Explicit approved group and a simple new run ID are required")
    global BASE
    BASE = f"http://127.0.0.1:{args.port}"
    asyncio.run(execute(args))


if __name__ == "__main__":
    main()
