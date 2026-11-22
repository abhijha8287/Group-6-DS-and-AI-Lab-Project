# Cascaded voice development plan — Steps 15–17

## Authorization and scope

The user selected a **cascaded** voice path, a **local LiveKit server**, **up to $2 total** new API spend, and project-local installations. The $2 limit covers caller synthesis, STT, agent text calls and response TTS together, not $2 per component or session. Register one approval group `m4_voice_001` against this note in the canonical cost ledger. Preserve earlier charges and held failed requests. No held-out cases, outbound dialing, cloud services, shared-environment installs or credit purchases are authorized.

This prospective speech-development plan does not repair the old text comparison freeze. It uses the integrated text candidates as development implementations, not a held-out architecture selection. Human audio is not recorded automatically; automated evidence uses explicitly synthetic fixture speech only.

## Fixed initial configuration

- Python 3.12.11; LiveKit Server 1.13.11, loopback signaling/RTC; livekit-client 2.25.0.
- LiveKit Agents / Silero plugin / OpenAI plugin 1.8.13, isolated `.venv-voice`; exact installed packages recorded separately. The runtime uses LiveKit RTC and Silero directly, not LiveKit Inference.
- Inbound: LiveKit microphone/Opus transport decoded and resampled to 16 kHz mono signed PCM16. Silero VAD: speech minimum 0.05 s, silence minimum 0.55 s, prefix padding 0.5 s, activation threshold 0.5, maximum buffered speech 20 s. English, single caller, half duplex.
- STT: direct OpenAI `whisper-1`, English, verbose JSON, no prompt initially; at most 20 s per utterance. Compare empty prompt versus the fixed vocabulary prompt in `development.json` on the same 24 clips. This compares **settings**, not two STT models.
- Agent: direct OpenAI `gpt-4o-mini-2024-07-18`, temperature 0, 800 maximum output tokens, existing single_v2 or multi; short policy pack and BM25 top-3. Fresh synthetic CRM per session, existing identity/write validation. No judge calls in voice runs.
- TTS: direct OpenAI `tts-1`, initial voice alloy; compare alloy and nova on the same 12 texts. Raw PCM24 kHz mono16 returned, streamed through LiveKit. `tts-1` is deprecated and scheduled to shut down 6 January 2027: this is a time-limited development dependency, not the deployment choice.
- No API retries or replacement sessions after an uncertain failure. All API requests reserve durably before send. Whisper bound: ceil(input seconds)+1 reserved, ceil(input seconds) recorded. TTS: UTF-8 byte count times the published character rate is a conservative estimate, not a provider invoice.
- Limits: 12 caller turns, existing 8 shared model/tool steps per turn, 180 s room lifetime; only one room at once. Speech received during output is dropped and logged. Barge-in is not implemented.
- Playback: server queue drain is NOT caller delivery. Browser users must explicitly acknowledge hearing each reply. A matching acknowledgement enables subsequent confirmation handling; it remains an untrusted caller assertion. Disconnect, partial output or missing acknowledgement cannot silently authorize a later write.

## Comparisons and evidence

`development.json` defines 12 synthetic texts × clean/noisy variants = 24 clips, with frozen WER normalization and critical-field substring checks. Noise is seeded nominal 20 dB SNR; actual clipped SNR is recorded. Generate both TTS voices on the same text; use alloy clips for the two STT settings. Keep all started/failed calls, raw hypotheses, alignments, component timestamps and local audio. Do not change reference normalization after seeing results.

Prepare five scripted development conversations; initial live transport checks cover grounded answer/refusal, callback and opt-out, paired across both candidates (six sessions). Script completion is not proof of task success. Do not rerun failed cases automatically. Compare reference text and recognized speech separately before attributing CRM differences to speech.

Use `perf_counter_ns` for server component clocks. Report TTS first response byte separately from audio generation completion and network/playback. Synthetic receiver latency means caller source queue drain to first nonzero decoded remote frame on the same caller clock; it is NOT end of speech at a human mouth to audible speaker playback. Estimated VAD speech-end timestamps are explicitly estimates. No audio p50/p95 exists without samples and a stated boundary. Human listening/intelligibility, realistic accents, interruption reliability and speaker-audible latency remain pending until actually checked.

## Reproduction

```sh
uv venv --python 3.12 .venv-voice
uv pip install --python .venv-voice/bin/python -r requirements-voice.txt
npm ci --prefix deployment/app --ignore-scripts
.tools/bin/livekit-server --dev --bind 127.0.0.1 --node-ip 127.0.0.1
# One-time registration only, after review:
.venv-voice/bin/python scripts/approve_voice_budget.py --group-id m4_voice_001 --approval-reference milestones/M4_training/voice/plan.md
.venv-voice/bin/python scripts/serve_voice.py --group m4_voice_001
# Browser: http://127.0.0.1:8765 ; explicit recording consent and microphone action
# Separate terminal, do not run concurrently with a browser session:
.venv-voice/bin/python scripts/compare_speech.py --execute --group m4_voice_001
.venv-voice/bin/python scripts/run_voice_sessions.py --execute --group m4_voice_001
```

All audio, transcripts and session tokens stay in ignored `recordings/`. Submit only reviewed synthetic artifacts explicitly selected for release. Local dev credentials are public placeholders, not production secrets; never expose these ports to the network. No human naturalness rating or broad voice reliability claim is authorized by this plan.

## Official references checked before implementation

- https://docs.livekit.io/transport/self-hosting/local/
- https://docs.livekit.io/agents/logic/nodes/
- https://docs.livekit.io/agents/models/stt/plugins/openai/
- https://docs.livekit.io/agents/models/tts/plugins/openai/
- https://developers.openai.com/api/docs/guides/speech-to-text
- https://developers.openai.com/api/docs/guides/text-to-speech
- https://developers.openai.com/api/docs/pricing — Whisper $0.006/min; tts-1 $15/1M characters; gpt-4o-mini standard $0.15/$0.60 per1M input/output tokens.
