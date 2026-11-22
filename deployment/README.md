# Local voice development

M4 now has a loopback-only browser demo. Production deployment, persistent CRM and telephony remain M6 work.

## Setup

Use the repository root. Python 3.12 is recommended for the pinned voice wheels. The standard-library text pipeline still works without any voice packages.

```sh
uv venv --python 3.12 .venv-voice
uv pip install --python .venv-voice/bin/python -r requirements-voice.txt
npm ci --prefix deployment/app --ignore-scripts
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

Open **http://127.0.0.1:8765** (use that exact host, not `localhost`). Choose the architecture and fixture scenario. Accept the recording/processing disclosure, then start the microphone. Use synthetic names and reserved `example.invalid` emails only. Replies use an AI-generated voice. After each complete reply, press **I heard the reply · continue** before speaking again. Barge-in is not supported.

Only one room can run at a time. New turns stop at the 180-second deadline or the 12-turn limit; an already-running model/tool call is awaited during shutdown so partial CRM effects are retained. Stop the room with the page button, then stop the two local processes with Ctrl-C. API/network/budget failures are not retried automatically.

The page is local development only: public `devkey`/`secret` placeholders, no public authentication, no production data, and no telephony. Tokens are short-lived room-scoped and stay in the browser. The API key never leaves the Python process except on direct authenticated OpenAI requests.

## Evidence and current stop boundary

The approved comparison completed. The six-session live batch stopped after the fourth attempt timed out on an unusable 40-ms synthetic TTS input. **No automatic rerun or replacement is authorized by these instructions.** Review the preserved failure and ask before continuing with a new run ID; the existing $2 cap remains in force.

- [Voice results and remaining completion gates](../milestones/M4_training/voice/report.md)
- [Prospective scope, prices and measurement boundaries](../milestones/M4_training/voice/plan.md)
- Comparison recordings: `recordings/m4_speech_comparison_001/`
- Synthetic caller/receiver recordings: `recordings/m4_voice_sessions_001/`
- Per-room state and tool traces: `recordings/m4-*/session.json`

Audio and local transcripts are ignored by Git. Review before sharing. Server queue drain, client acknowledgement, HTTP first-byte time and physical audible playback are different measurements. Neither synthetic transport evidence nor script completion is a human quality rating or a task-success guarantee.
