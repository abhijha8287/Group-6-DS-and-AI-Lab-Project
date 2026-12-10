"""Bounded direct OpenAI speech requests with durable reservations."""
from __future__ import annotations

import io
import json
from pathlib import Path
import math
import time
import urllib.request
import uuid
import wave

from voice_agent.models.budget import CostLedger


class SpeechError(RuntimeError):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise SpeechError("Speech redirects are disabled")


_HTTP = urllib.request.build_opener(_NoRedirect())


VOICES = ("alloy", "ash", "coral", "echo", "nova", "sage", "shimmer")


class SpeechClient:
    def __init__(self, api_key, ledger_path, group, stt_model="whisper-1", tts_model="tts-1", *, max_concurrent=1):
        if not api_key:
            raise ValueError("API key required")
        self._key = api_key
        self.stt_model, self.tts_model = stt_model, tts_model
        extra = {} if max_concurrent == 1 else {"max_concurrent": max_concurrent}  # default: unchanged call
        self.stt_budget = CostLedger(ledger_path, group + "__stt", **extra)
        self.tts_budget = CostLedger(ledger_path, group + "__tts", **extra)

    def _request(self, endpoint, body, content_type, budget, model, reserved, settled, limit):
        request = urllib.request.Request(
            "https://api.openai.com/v1/audio/" + endpoint, data=body, method="POST",
            headers={"Authorization": "Bearer " + self._key, "Content-Type": content_type})
        request_id = budget.reserve_metered(model, reserved, len(body))
        start = time.perf_counter_ns()
        try:
            with _HTTP.open(request, timeout=30) as response:
                first = response.read(1)
                first_ns = time.perf_counter_ns()
                raw = first + response.read(limit + 1)
                if not first or len(raw) > limit:
                    raise SpeechError("Invalid speech response size")
                if endpoint == "transcriptions":
                    parsed = json.loads(raw)
                    if not isinstance(parsed, dict) or not isinstance(parsed.get("text"), str):
                        raise SpeechError("Invalid transcription response")
                elif len(raw) % 2 or len(raw) < 4800 or not any(raw):
                    # Reject unusable/truncated output before it can enter a live turn.
                    raise SpeechError("Invalid or too-short PCM response")
            budget.reconcile_metered(request_id, settled)
        except Exception as err:
            try:
                budget.fail(request_id, type(err).__name__, halt=True)
            except Exception:
                pass  # A pending reservation still blocks later paid calls.
            raise SpeechError("Speech request failed; usage remains held") from None
        return raw, {"request_id": request_id, "started_ns": start, "first_byte_ns": first_ns,
                     "completed_ns": time.perf_counter_ns()}

    def transcribe(self, wav_bytes, prompt=None):
        if not isinstance(wav_bytes, bytes) or len(wav_bytes) > 640_100:
            raise ValueError("Invalid WAV size")
        try:
            with wave.open(io.BytesIO(wav_bytes), "rb") as audio:
                frames = audio.getnframes()
                if (audio.getnchannels(), audio.getsampwidth(), audio.getframerate(), audio.getcomptype()) != (1, 2, 16000, "NONE"):
                    raise ValueError("WAV must be mono PCM16 at 16 kHz")
                if not 0 < frames <= 320000 or len(audio.readframes(frames)) != frames * 2:
                    raise ValueError("Invalid WAV duration or data")
        except (wave.Error, EOFError) as exc:
            raise ValueError("Invalid WAV") from exc
        if prompt is not None and (not isinstance(prompt, str) or len(prompt) > 2000):
            raise ValueError("Invalid prompt")
        boundary = "voice-" + uuid.uuid4().hex
        parts = []
        def field(name, value):
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
        field("model", self.stt_model)
        # verbose_json is whisper-1 only; newer transcribe models return plain json with "text".
        field("response_format", "verbose_json" if self.stt_model == "whisper-1" else "json")
        field("language", "en")
        if prompt:
            field("prompt", prompt)
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="utterance.wav"\r\nContent-Type: audio/wav\r\n\r\n'.encode() + wav_bytes + b"\r\n")
        parts.append(f"--{boundary}--\r\n".encode())
        seconds = max(1, math.ceil(frames / 16000))
        raw, timing = self._request("transcriptions", b"".join(parts), "multipart/form-data; boundary=" + boundary,
                                    self.stt_budget, self.stt_model, seconds + 1, seconds, 1_000_000)
        return json.loads(raw)["text"], timing

    def synthesize(self, text, voice="alloy", instructions=None):
        if not isinstance(text, str) or not text or len(text) > 2000 or voice not in VOICES:
            raise ValueError("Invalid speech text or voice")
        if instructions is not None and (not self.tts_model.startswith("gpt-4o-mini-tts")
                                         or not isinstance(instructions, str) or len(instructions) > 500):
            raise ValueError("Speaking-style instructions need gpt-4o-mini-tts and at most 500 characters")
        units = len(text.encode("utf-8"))
        payload = {"model": self.tts_model, "voice": voice, "input": text, "response_format": "pcm"}
        if instructions:
            payload["instructions"] = instructions
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        pcm, timing = self._request("speech", body, "application/json", self.tts_budget,
                                    self.tts_model, units, units, 12_000_000)
        timing["billing_units"] = "utf8_bytes_upper_bound_estimate_not_invoice"
        return pcm, timing


def group_models(ledger_path, group):
    """STT/TTS models recorded on an approved voice group's ledger batches."""
    # Unregistered groups fall back to the M4 defaults; their budget reservations still fail closed.
    try:
        batches = {b["id"]: b for b in json.loads(Path(ledger_path).read_text())["batches"]}
    except (OSError, ValueError, KeyError, TypeError):
        batches = {}
    return {"stt_model": batches.get(group + "__stt", {}).get("model", "whisper-1"),
            "tts_model": batches.get(group + "__tts", {}).get("model", "tts-1")}
