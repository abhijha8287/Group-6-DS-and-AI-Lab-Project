"""Half-duplex LiveKit room peer. No LiveKit imports occur until start()."""
from __future__ import annotations

import asyncio
import io
import json
import time
import wave


class LiveVoicePeer:
    def __init__(self, session, url, api_key, api_secret, room_name):
        self.session, self.url = session, url
        self.api_key, self.api_secret, self.room_name = api_key, api_secret, room_name
        self.room = self.source = self.vad = self.vad_stream = None
        self._closing = False
        self._closed = False
        self._busy = True
        self._worker = self._audio_task = self._vad_task = self._timer = None
        self._close_lock = asyncio.Lock()
        self._ready = asyncio.Event()
        self._ack_turn = None
        self._ack_event = None
        self._overlap_logged = False

    @property
    def closing(self):
        return self._closing

    async def start(self):
        from livekit import api, rtc
        from livekit.plugins import silero
        self.rtc = rtc
        self.vad = await asyncio.to_thread(silero.VAD.load, sample_rate=16000, max_buffered_speech=20.0)
        self.room = rtc.Room()

        @self.room.on("track_published")
        def published(publication, participant):
            if participant.identity == "caller" and publication.kind == rtc.TrackKind.KIND_AUDIO:
                publication.set_subscribed(True)

        @self.room.on("track_subscribed")
        def subscribed(track, publication, participant):
            if participant.identity == "caller" and track.kind == rtc.TrackKind.KIND_AUDIO and self._audio_task is None:
                self._audio_task = asyncio.create_task(self._audio(track))
                if self._worker is None:
                    self._worker = asyncio.create_task(self._greet())

        @self.room.on("participant_disconnected")
        def left(participant):
            if participant.identity == "caller" and not self._closing:
                asyncio.create_task(self.close())

        @self.room.on("disconnected")
        def disconnected(_reason):
            if not self._closing:
                asyncio.create_task(self.close())

        self.room.on("data_received", self._on_data)

        token = (api.AccessToken(self.api_key, self.api_secret).with_identity("agent")
                 .with_grants(api.VideoGrants(room_join=True, room=self.room_name)).to_jwt())
        await self.room.connect(self.url, token, rtc.RoomOptions(auto_subscribe=False))
        self.source = rtc.AudioSource(24000, 1)
        self.output_publication = await self.room.local_participant.publish_track(
            rtc.LocalAudioTrack.create_audio_track("agent", self.source))
        self._ready.set()
        for participant in self.room.remote_participants.values():
            if participant.identity == "caller":
                for publication in participant.track_publications.values():
                    if publication.kind == rtc.TrackKind.KIND_AUDIO:
                        publication.set_subscribed(True)
        self._timer = asyncio.create_task(self._deadline())

    def _on_data(self, packet):
        if packet.participant is None or packet.participant.identity != "caller" or len(packet.data) > 2048:
            return
        try:
            value = json.loads(packet.data)
            if (isinstance(value, dict) and value.get("status") == "playback_ack"
                    and type(value.get("turn_id")) is int and value["turn_id"] == self._ack_turn
                    and self._ack_event is not None and not self._closing):
                self.session.log("untrusted_client_playback_ack", turn_id=value["turn_id"],
                                 client_timestamp=value.get("timestamp"))
                self._ack_event.set()
        except (ValueError, UnicodeError):
            pass

    async def _deadline(self):
        await asyncio.sleep(180)
        await self.close()

    async def _event(self, turn_id, status, text, phase):
        if not self._closing:
            event_type = "caller" if phase in ("stt", "transcript") else "agent"
            await self.room.local_participant.publish_data(json.dumps({"turn_id": turn_id, "status": status,
                                                                        "text": text, "phase": phase,
                                                                        "type": event_type,
                                                                        "audio_samples": getattr(self, "_output_samples", None) if phase == "server_queue_drained" else None}),
                                                           reliable=True, destination_identities=["caller"])

    async def _greet(self):
        try:
            await self._ready.wait()
            if self._closing:
                return
            await asyncio.wait_for(self.output_publication.wait_for_subscription(), timeout=10)
            if self._closing:
                return
            turn = self.session.greeting()
            await self._speak(turn)
        except Exception as err:
            self.session.record["status"] = "error"
            self.session.log("runtime_error", error_type=type(err).__name__)
            if self.session.pending is not None:
                self.session.resolve(False)
            asyncio.create_task(self.close())
        finally:
            self._busy = False
            if not self._closing and self.session.record["status"] == "running":
                await self._event(len(self.session.record["turns"]) - 1, "listening", "", "listening")

    async def _speak(self, turn):
        await self._event(turn["turn_id"], "processing", turn["text"], "reply")
        pcm, timing = await asyncio.to_thread(self.session.speech.synthesize, turn["text"], self.session.voice)
        turn["timing"]["tts"] = timing
        self._output_samples = len(pcm) // 2
        (self.session.directory / f'output-{turn["turn_id"]}.pcm').write_bytes(pcm)
        self.session.save()
        if self._closing:
            self.session.resolve(False)
            return
        await self._event(turn["turn_id"], "speaking", turn["text"], "playout")
        turn["timing"]["playout_started_ns"] = time.perf_counter_ns()
        for offset in range(0, len(pcm), 960):
            if self._closing:
                self.session.resolve(False)
                return
            data = pcm[offset:offset + 960]
            await self.source.capture_frame(self.rtc.AudioFrame(data=data, sample_rate=24000,
                                                                 num_channels=1, samples_per_channel=len(data) // 2))
        await self.source.wait_for_playout()
        turn["timing"]["server_queue_drained_ns"] = time.perf_counter_ns()
        self.session.save()
        self._ack_turn = turn["turn_id"]
        self._ack_event = asyncio.Event()
        try:
            await self._event(turn["turn_id"], "awaiting_ack", turn["text"], "server_queue_drained")
            await asyncio.wait_for(self._ack_event.wait(), timeout=30)
            delivered = not self._closing
        except asyncio.TimeoutError:
            delivered = False
        finally:
            self._ack_turn = None
            self._ack_event = None
        self.session.resolve(delivered)
        if not delivered:
            raise RuntimeError("Playback was not acknowledged")
        turn["timing"]["client_ack_received_ns"] = time.perf_counter_ns()
        self.session.save()
        await self._event(turn["turn_id"], "delivered", turn["text"], "playback_ack")

    async def _audio(self, track):
        stream = self.rtc.AudioStream(track, sample_rate=16000, num_channels=1, capacity=50)
        try:
            async for event in stream:
                if self._closing:
                    break
                if self._busy:
                    if not self._overlap_logged:
                        self.session.log("input_dropped_busy")
                        self._overlap_logged = True
                    continue
                self._overlap_logged = False
                if self.vad_stream is None:
                    self.vad_stream = self.vad.stream()
                    self._vad_task = asyncio.create_task(self._vad_events(self.vad_stream))
                self.vad_stream.push_frame(event.frame)
        finally:
            await stream.aclose()

    async def _vad_events(self, stream):
        from livekit.agents.vad import VADEventType
        try:
            async for event in stream:
                if event.type != VADEventType.END_OF_SPEECH:
                    continue
                self._busy = True
                self.vad_stream = None
                detected_ns = time.perf_counter_ns()
                vad_timing = {"vad_end_detected_ns": detected_ns,
                              "estimated_speech_end_ns": detected_ns - int(event.silence_duration * 1_000_000_000),
                              "vad_silence_seconds": event.silence_duration}
                self.session.log("vad_end_detected", **vad_timing)
                if event.speech_duration > 20:
                    self.session.log("utterance_dropped_too_long")
                    self._busy = False
                    return
                pcm = b"".join(bytes(frame.data) for frame in event.frames)
                if len(pcm) > 640000 or not pcm:
                    self.session.log("utterance_dropped_too_long")
                    self._busy = False
                    return
                self._worker = asyncio.create_task(self._turn(pcm, vad_timing))
                return
        finally:
            await stream.aclose()

    async def _turn(self, pcm, vad_timing):
        try:
            buf = io.BytesIO()
            with wave.open(buf, "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(16000)
                wav.writeframes(pcm)
            audio = buf.getvalue()
            turn_id = len(self.session.record["turns"])
            (self.session.directory / f"input-{turn_id}.wav").write_bytes(audio)
            await self._event(turn_id, "processing", "", "stt")
            text, timing = await asyncio.to_thread(self.session.speech.transcribe, audio, self.session.stt_prompt)
            if self._closing:
                return
            await self._event(turn_id, "processing", text, "transcript")
            turn = await asyncio.to_thread(self.session.turn, text)
            turn["timing"].update(vad_timing)
            turn["timing"]["stt"] = timing
            self.session.save()
            if self._closing:
                self.session.resolve(False)
                return
            await self._speak(turn)
        except Exception as err:
            self.session.record["status"] = "error"
            self.session.log("runtime_error", error_type=type(err).__name__)
            if self.session.pending is not None:
                self.session.resolve(False)
            asyncio.create_task(self.close())
        finally:
            self._busy = False
            if not self._closing and self.session.record["status"] == "running":
                await self._event(len(self.session.record["turns"]) - 1, "listening", "", "listening")

    async def close(self):
        async with self._close_lock:
            if self._closed:
                return
            self._closing = True
            self._ready.set()
            if self._ack_event is not None:
                self._ack_event.set()
            current = asyncio.current_task()
            if self._timer and self._timer is not current:
                self._timer.cancel()
            if self.vad_stream is not None:
                await self.vad_stream.aclose()
                self.vad_stream = None
            if self._audio_task and self._audio_task is not current:
                self._audio_task.cancel()
                await asyncio.gather(self._audio_task, return_exceptions=True)
            if self._worker and self._worker is not current:
                await asyncio.gather(self._worker, return_exceptions=True)
            if self.room is not None:
                await self.room.disconnect()
            self.session.finish()
            self._closed = True
