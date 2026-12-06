# Local voice development

M4 now has a loopback-only React + Vite voice workspace. Production deployment, persistent CRM and telephony remain M6 work.

## Setup

Use the repository root. Python 3.12 is recommended for the pinned voice wheels. The standard-library text pipeline still works without any voice packages.

```sh
uv venv --python 3.12 .venv-voice
uv pip install --python .venv-voice/bin/python -r requirements-voice.txt
npm ci --prefix deployment/app --ignore-scripts
npm run build --prefix deployment/app
```

A native LiveKit Server **1.13.11** is installed at `.tools/bin/livekit-server` on the development machine (ignored by Git). It was built from `github.com/livekit/livekit-server@v1.13.11` with Go into project-local tool/cache directories; no shared Homebrew installation was performed. Binary hash and installed Python packages are in [voice manifests](../milestones/M4_training/voice/pre_execution_manifest_v2.json). A new machine needs its own server binary from the [official local-server instructions](https://docs.livekit.io/transport/self-hosting/local/); do not assume the binary is committed.

## Run

The existing `m4_voice_001` budget group is already registered. **Do not register it again or create a replacement approval.** Its $2 cap covers speech, synthetic caller generation and agent text together. Remaining authorization is not a claim about the provider account balance.

```sh
# Terminal 1 — local test credentials only, never expose to the network
.tools/bin/livekit-server --dev --bind 127.0.0.1 --node-ip 127.0.0.1
# Terminal 2 — OPENAI_API_KEY comes from the ignored .env, never the browser
.venv-voice/bin/python scripts/serve_voice.py --group m4_voice_001
```

Open **http://127.0.0.1:8765** (use that exact host, not `localhost`). Choose the architecture and fixture scenario. Accept the recording/processing disclosure, then start the microphone. Use synthetic names and reserved `example.invalid` emails only. Replies use an AI-generated voice. Listening resumes automatically after the browser renders the reply and allows an output-latency margin. Wait for the green **Listening** status before speaking again; no per-reply button is required. Barge-in is not supported. If browser audio is blocked or suspended, acknowledgement is withheld rather than inferred from the server timer.

Only one room can run at a time. New turns stop at the 180-second deadline or the 12-turn limit; an already-running model/tool call is awaited during shutdown so partial CRM effects are retained. Use **End conversation** to stop the room. After a refresh or failed connection, the page discovers an open room through `GET /session` and shows **End previous session**, so the server handle is not lost. Closed peers are pruned before a new session starts; healthy rooms are not silently replaced. Then stop the two local processes with Ctrl-C. API/network/budget failures are not retried automatically.

The page is local development only: public `devkey`/`secret` placeholders, no public authentication, no production data, and no telephony. Tokens are short-lived room-scoped and stay in the browser. The API key never leaves the Python process except on direct authenticated OpenAI requests.

## Frontend development and checks

The React source is in `deployment/app/src/`; the Python server serves the compiled `deployment/app/dist/`. Rebuild after frontend edits. Restart the Python server after backend changes. A missing build produces an explicit build instruction instead of a broken page.

For hot reload, keep the Python server on port 8765 and run `npm run dev --prefix deployment/app`. Open **http://127.0.0.1:5173**; the Vite proxy forwards only that exact frontend origin as the trusted backend origin. The production-style build needs no separate Node server.

```sh
npm test --prefix deployment/app
npm run build --prefix deployment/app
.venv-voice/bin/python -m unittest discover -s tests
```

Session recovery tests stub speech, model and RTC clients; they make no paid calls. Acknowledgement still uses the shared browser audio-output gate and canonical transcript deduplication. Remote audio uses LiveKit’s audio-context/plugin bridge with a muted media element to start browser decoding; the SDK owns the only speaker-output graph. A local oscillator alone does not test this WebRTC path.

## Evidence and current stop boundary

The approved comparison completed. The six-session live batch stopped after the fourth attempt timed out on an unusable 40-ms synthetic TTS input. **No automatic rerun or replacement is authorized by these instructions.** Review the preserved failure and ask before continuing with a new run ID; the existing $2 cap remains in force.

- [Voice results and remaining completion gates](../milestones/M4_training/voice/report.md)
- [Prospective scope, prices and measurement boundaries](../milestones/M4_training/voice/plan.md)
- Comparison recordings: `recordings/m4_speech_comparison_001/`
- Synthetic caller/receiver recordings: `recordings/m4_voice_sessions_001/`
- Per-room state and tool traces: `recordings/m4-*/session.json`

Audio and local transcripts are ignored by Git. Review before sharing. Server queue drain, client acknowledgement, HTTP first-byte time and physical audible playback are different measurements. Neither synthetic transport evidence nor script completion is a human quality rating or a task-success guarantee. Automatic browser acknowledgement measures output-graph progress, not OS speaker volume, intelligibility, or proof that a person heard the reply.
