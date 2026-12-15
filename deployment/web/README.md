# Relay: voice agent workspace

A separate Next.js 16 / React 19 application for small businesses to configure and test voice assistants. It is industry-neutral and does not replace the Vite/M4 demo in `deployment/app`.

**Current scope:** working local SaaS-style builder with browser-saved drafts and a real LiveKit session integration. Not a publicly deployable multi-tenant SaaS. Live calls are disabled by default and were not run during implementation.

## What works

- **Try the demo** home page (`/`, `components/demo.tsx`, logic in `lib/demo.ts`): a plain-language page for visitors. Pick one of the three demo businesses, then who to play: one of four **returning customers** (seed contacts whose evaluation scenarios fit a short story, e.g. solar's Anika C01, tenant Kiran C03, Pranav C07 wanting a refund, Samar C09 with new shade) or a **New caller** (no contact), see suggested things to say for that persona, tick one consent box and start a call. It always requests the evaluated mode (`evaluated_v3_3`), shows the live transcript, an End call button and a **What the agent saved** panel fed by the worker's `relay.saved` attribute. If `GET /api/session` reports voice off, unconfigured or `evaluated: false`, it shows "The demo isn't switched on here" instead of the call button.
- The builder below moved to **`/builder`** (the **Advanced** link) and is otherwise unchanged.
- New browser workspaces start with three editable fictional demo agents: SunGrid Rooftop Solar, BrightSmile Dental Studio and UrbanNest Furniture. Their M2 pilot knowledge is a review-pending snapshot, not live business policy; pilot tool actions are not available here. Existing saved drafts are unchanged, and new agents still start blank.
- Create up to 20 agent drafts; edit names, business information, instructions and greeting.
- Add plain-text business knowledge; no arbitrary URL crawling or file upload.
- Choose **single-agent cascade** or **GPT Realtime** and a supported voice.
- For the three demo businesses, optionally talk to the **evaluated agent** (mode `evaluated_v3_3`, off by default): the v3.3 GPT Realtime agent with CRM tools, a simulated phone-system caller check and a **Saved this call** panel. See [Evaluated agent mode](#evaluated-agent-mode-evaluated_v3_3).
- Save drafts and preferred engine explicitly in this browser; validate recovered data and preserve corrupted storage until explicit reset.
- Server-side room-scoped tokens, explicit worker dispatch, microphone consent, remote audio rendering and transient captions through LiveKit.
- Microphone mute, speaker-unlock control, end call, three-minute session deadline, and actual session metadata in page memory.
- Responsive workspace, keyboard controls and reduced-motion support. No fabricated calls or analytics.

## Run the workspace without paid calls

Node 24 is used for tests; Next.js itself requires a supported Node version. From this directory:

```sh
npm ci --ignore-scripts
cp .env.example .env.local
npm run dev
```

Open **http://127.0.0.1:3000/builder** (the home page `/` is the Try the demo page, which shows "The demo isn't switched on here" without voice). Keep `RELAY_VOICE_ENABLED=false`. Draft creation, knowledge, model selection and saving work without LiveKit or an API key. The setup guide explains why the call button is disabled.

If port 3000 is occupied:

```sh
RELAY_APP_ORIGIN=http://127.0.0.1:3001 npm run dev -- --port 3001
```

Use the exact configured loopback origin. Mutating session requests require a matching Origin and Host. `localhost` and `127.0.0.1` are different browser storage/origins.

## Voice architecture

```text
Next.js workspace ──POST /api/session──> token + explicit relay-voice dispatch config
       │
       └── microphone / playback / transcript ── LiveKit room ── Python worker
                                                                  ├─ cascade: Whisper → GPT-4o mini → TTS
                                                                  └─ realtime: OpenAI speech-to-speech
```

Next.js issues tokens and creates/deletes rooms. The separate Python worker owns long-running audio and model sessions. Do not run an agent inside a Next.js route or Server Action. LiveKit's React components own microphone publication, remote audio rendering, caption reception and browser speaker unlock. Provider keys stay out of the client bundle.

Both draft modes use the same generic business context and read-only `lookup_knowledge` tool. **Neither has CRM, appointments, consent-record updates or telephony tools.** The prompt forbids claiming those actions succeeded. This is not the Solar `single_v2` evaluated in M4; its fixtures and measured accuracy do not transfer to this new SDK agent.

| Mode | Configuration |
|---|---|
| Cascade | Silero VAD, `whisper-1`, `gpt-4o-mini-2024-07-18`, `tts-1` Alloy |
| GPT Realtime | `openai.realtime.RealtimeModel`; `RELAY_REALTIME_MODEL` defaults to `gpt-realtime`; Alloy/Coral/Sage |
| Captions | Cascade STT; Realtime additionally enables Whisper input transcription |
| Duration | Three-minute worker deadline and independent client timer |
| Retries | Provider connection options and text-client retries set to zero |
| Recordings | `record=False`; this app creates no audio recording or persistent transcript |

The Realtime default is a model alias, not an evaluation snapshot. Set a supported exact model ID before a formal comparison. Realtime transcription is another paid component. `tts-1` matches the existing pinned environment but is not a long-term deployment choice; the project voice report records its deprecation. Native Realtime vs cascade is an audio-architecture comparison, not single-vs-multi-agent evidence.

## Evaluated agent mode (`evaluated_v3_3`)

A separate, versioned mode that runs the agent the project evaluated, for the solar, dental and furniture demos only. The cascade and GPT Realtime draft modes above are unchanged (their metadata stays version 1; `relay_runtime.py` is untouched).

| | |
|---|---|
| Agent | Single GPT Realtime tool-calling agent, frozen prompt **v3.3** (`src/voice_agent/inference/prompt_v3_3.py`) |
| Reuse | `deployment/relay_evaluated.py` loads `agent_setup` from `scripts/run_m5_realtime.py` (prompt version `v3_3`) and runs tools through the harness's `run_tool` (ProvenanceGuard, then the business's CRM sandbox). Nothing is copied; tests check the prompt is byte-identical to the evaluation's. |
| Identity | Harness-managed. The session request carries the simulated phone-system result: a seed contact ID (confirmed caller) or `null` (unconfirmed). Next.js and the worker both validate it against the business's seed contacts. A confirmed caller gets no `verify_identity`, `find_lead` or `create_lead`, and write tools take no `contact_id`. |
| CRM | Relay harness `relay_h2` (see below): the business's persistent demo CRM (`deployment/relay_crm.py`), not a fresh seed. No test fixtures, so no forced failures. Availability comes from the Relay demo calendar. |
| Confirmation gate | As in the harness: each final caller transcript (all caller speech since the agent last spoke) and the agent's last spoken text go to `sandbox.on_caller_turn`. A write needs a question from the agent and a clear "yes". A tool call waits up to 5 s for a pending caller transcript; if none arrives, the write is refused. |
| Model | `RELAY_EVALUATED_MODEL` in the worker: `gpt-realtime-2.1` (default) or `gpt-realtime-2.1-mini`. Voice `marin`, input transcription `gpt-transcribe`, semantic VAD (eagerness auto), near-field noise reduction, 1200 max output tokens, up to 8 tool steps per turn (the harness's settings). |
| Records to the page | After each write tool the worker sets the agent participant attribute `relay.saved` (`{"version":1,"records":[...]}`); the page parses it strictly and shows **Saved this call**. Page memory only. |
| Limits | `record=False`, three-minute deadline, no retries; realtime only. |

Differences from the evaluation that cannot be removed in a live call: the caller is a person speaking (not a simulated text caller), so the gate sees the transcript rather than the exact words; the model answers and can be interrupted on its own (the harness was half-duplex); audio is 24 kHz WebRTC, not 8 kHz G.711; the greeting is spoken through a one-off instruction ("say exactly this greeting") because the harness only inserted it as text; LiveKit repairs malformed tool-argument JSON instead of returning `invalid_request`. Spoken emails must appear literally in the transcript (the v3.3 runs did not accept spelled-out emails), otherwise a new enquiry is refused as not from the conversation.

**Call flow and call logs.** For every evaluated call, the worker (`CallFlow` in `deployment/relay_evaluated.py`) records each step: caller and agent speech (with whether the confirmation gate counted the caller's turn as a yes, and whether the agent was interrupted), each tool call with arguments, the exact result the agent received, its time in ms, whether it was a CRM write, and whether the provenance guard blocked it, plus, for `search_docs`, the same BM25 search re-run with its scores (the agent itself only receives ids and texts, so nothing it sees changes). Events stream to the page on the LiveKit text-stream topic `relay.flow` and show as a timeline (`components/call-flow.tsx`, pure logic in `lib/call-flow.ts`) under the call on the demo page and in the builder; the tab keeps its last ten calls in `sessionStorage`. With `RELAY_SAVE_SESSIONS=true` (set it for the worker and for the web app), LiveKit's `on_session_end` hook saves `<room>.json` in `RELAY_SESSIONS_DIR` (default `recordings/relay-sessions/` at the repository root, ignored by Git): the timeline plus LiveKit's `SessionReport` (`ctx.make_session_report()`: chat history with tool calls, events, token usage, close reason). LiveKit Cloud's hosted Agent Observability would need a LiveKit Cloud URL; this setup uses the local server, so files are saved locally instead. `/sessions` lists saved calls and this tab's calls; `/sessions/<room>` shows one call (`lib/session-store.ts` reads the files and accepts only `relay-room-<uuid>` names).

**Enable it (paid; off by default).** Set `RELAY_EVALUATED_ENABLED=true` in **both** the worker environment (for `start_relay_local.sh`, the root `.env`) and `deployment/web/.env.local`, in addition to the normal voice setup below. Choose the assistant, then **Agent version → Evaluated agent · v3.3**, pick a **Caller**, accept consent and start the call. Every call costs money: estimated from the v3.3 evaluation calls in `experiments/cost_ledger.json`, about $0.09 per minute of conversation on `gpt-realtime-2.1` and $0.02 on the mini model, so roughly $0.10–0.40 and $0.03–0.12 for a full three-minute call. Relay does not charge the research ledger and has no dollar cap.

## Relay harness `relay_h2`/`relay_h3`: live clock, persistent demo CRM, demo calendar, registration, call memory

The worker runs the evaluated v3.3 agent with three demo-only harness changes. Each call records them in its call log (`harness`, `clock`, `crm`, `calendar`, `currentTime`). The v3.3 prompt template, tools and guards are unchanged. `EvaluatedCall`'s defaults are still exactly the evaluation's setup, and the offline evaluation scripts still use their frozen clock.

- **Live clock.** The v3.3 prompt's `Current time:` and the sandbox clock use the real Asia/Kolkata time when the call starts, not the frozen evaluation time (2 Nov 2026), so "tomorrow" and "next Monday" mean what the caller expects.
- **Persistent demo CRM.** Each business has one JSON file, `RELAY_CRM_DIR/<business>.json` (default `data/crm/`, hosted `/data/crm`, ignored by Git; a missing file means the seed). A call starts from it. After each write, the records the call added or changed are merged back by id, under a file lock. **http://127.0.0.1:3000/crm** shows every customer profile, appointment, callback request and handoff, highlights new rows and can reset a business to its seed. On the demo page, **CRM changes: before and after the call** lists what the last call added or changed.
- **Demo calendar.** `check_availability` and `check_appointment_availability` used to say "free" only for a slot listed in an evaluation task fixture. Relay has no fixtures, so dental and furniture never had a free slot. Now a slot is free if it is in the future, starts at or after 10:00, ends by 18:00 (30 minutes; the sourced S4 callback hours) and overlaps no active booking in the CRM. Dental appointments use the same hours; that is a demo choice, because the dental knowledge sources no appointment hours.
- **Custom callers.** On the demo page, **Create your own caller** adds a profile (name and an `@example.invalid` email) to the business's CRM. Such profiles, and leads an earlier call saved, show as **Your callers**, and the phone system can recognise them. `/api/session` accepts a non-seed caller only after `relay_crm.py contact` confirms it exists. The worker checks it again.

**`relay_h3` = `relay_h2` plus caller memory (what the worker runs now).** For a recognised caller, the harness appends one context block after the v3.3 prompt: their CRM profile and up to their last three calls (what the caller said, how the agent ended and what was saved). So "What did I talk about last time?" has an answer. When a call with a recognised caller ends, a short record of it is kept in the business's CRM file (`calls`, up to 60 per business). It appears under **Call history** on `/crm` and is cleared by Reset. Unconfirmed callers get no brief and leave no record, and a caller never hears another caller's history. The block tells the agent that history is not a yes to anything now. **Register a new identity** on the demo page takes a name, an `@example.invalid` email and optional business fields (solar: ownership, roof type, city, PIN, bill, timeline; dental: service, visit mode, timing; furniture: category, budget, PIN, timeline), checked against the values the sandboxes accept. The new customer's profile is in their brief on the first call.

**Staff confirm bookings.** An appointment or callback the agent saves has status `requested`; dental rule S3 says a request is not confirmed attendance, so the agent says it still needs staff confirmation. **Bookings to confirm** on the Staff page (`/staff`) lists every future requested appointment and callback of the three businesses. Staff confirm or decline each one once (`relay_crm.py decide`, `POST /api/crm {action: "decide"}`), with an optional note for the customer. The record gets status `confirmed` or `declined` and a `staff_decision` (decision, note, staff ID, time). A declined request frees its slot. The customer's next call brief lists their bookings with the current status and the note, so the agent can say "your appointment is confirmed". A call merges back only what changed since its own last save, so a decision made while that customer is on the phone is not overwritten.

The demo page also has a **Test script** section: concrete things to say for writes (SunGrid callback, BrightSmile appointment, the same slot twice, a new customer), the two-call staff handoff, and things the agent must refuse (out of scope, prompt injection, impersonation, other customers' data, no clear yes).

## Resumable enquiries (`resumable_v3`, novelty feature)

**http://127.0.0.1:3000/resumable** calls SunGrid Rooftop Solar's resumable-enquiry agent: prompt version `v3_resumable`, the case tools and `ResumableSandbox` checked by the offline scenarios R01–R12 (`milestones/M6_deployment/resumable/`). Unlike `evaluated_v3_3`, what the agent saves is **kept**: in the SQLite case store `RELAY_CASES_DB` (default `data/cases/solar.sqlite` at the repository root, ignored by Git, created from the resumable seed on first use). The worker (`deployment/relay_resumable.py`) and the **Staff page** at **http://127.0.0.1:3000/staff** share that file. The Staff page runs `deployment/relay_cases.py` with `RELAY_PYTHON`, else `.venv-voice/bin/python`, else `python3`. It lists handoffs, records a staff decision (once per handoff, refused if the case changed since you opened it), shows the callback calendar and can reset the demo cases.

The test from the assignment: play Meera (C13). Call 1: the bill is in your spouse's name. Confirm the details, agree to a staff review, hang up. On the Staff page, record which documents to bring. Call 2: the assistant shares the decision without asking for the bill details again. Ask for Friday at 3 pm, then say "Actually, make it 4". It reads back Friday at 4 pm and saves one callback after your yes.

It uses the same opt-ins as the evaluated mode (`RELAY_VOICE_ENABLED=true`, `RELAY_EVALUATED_ENABLED=true`, same model `RELAY_EVALUATED_MODEL`). It has two demo-only differences from the offline scenarios. The session clock is the real time in Asia/Kolkata. The harness also adds one context line naming today's weekday and date. Each call is a paid Realtime call, like the evaluated mode.

## Hosted deployment (Railway)

Live at **https://relay-production-1e06868b.up.railway.app** (Basic auth). One Railway service runs LiveKit, the worker, this app and Caddy in one container: [`deployment/Dockerfile.relay`](../Dockerfile.relay), [`deployment/start_relay_hosted.sh`](../start_relay_hosted.sh), [`deployment/Caddyfile.relay`](../Caddyfile.relay). Railway setup:

- a public domain on port `8080` (`PORT=8080`);
- a TCP proxy to container port `7881` (call audio, ICE over TCP; Railway has no inbound UDP);
- a volume mounted at `/data`;
- `RAILWAY_DOCKERFILE_PATH=deployment/Dockerfile.relay`.

Variables:

- `RELAY_VOICE_ENABLED=true`, `RELAY_EVALUATED_ENABLED=true`, `RELAY_SAVE_SESSIONS=true`;
- `RELAY_REQUIRE_AUTH=true`, `RELAY_BASIC_AUTH_USER`, `RELAY_BASIC_AUTH_PASSWORD`;
- `RELAY_PUBLIC_ORIGIN=true`, `RELAY_APP_ORIGIN=https://<domain>`, `LIVEKIT_PUBLIC_URL=wss://<domain>`;
- `LIVEKIT_URL=ws://127.0.0.1:7880`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` (any random pair: the container's own LiveKit uses them);
- `OPENAI_API_KEY`.

Redeploy with `railway up -s relay` from the repository root. Locally, leave the auth and public-origin variables unset: the app behaves exactly as before.

## Start the prepared local setup

On this machine, the local voice environment, LiveKit binary and ignored environment files have been prepared. From the repository root:

```sh
bash scripts/start_relay_local.sh
```

Open **http://127.0.0.1:3000/builder**, choose the solar, dental or furniture assistant, and click **Save changes**. Choose an engine, accept the audio-processing consent, then click **Start test call** and allow microphone access. Start with a short question; use **End call** before switching businesses or engines. Each call has a three-minute limit, not a dollar spending cap. OpenAI charges can apply. Ctrl+C in the launch terminal stops the services; logs are in `.tools/relay/`.

The launcher uses `OPENAI_API_KEY` from the ignored root `.env` (shell assignment syntax), local-only LiveKit development credentials, and `deployment/web/.env.local`. Do not expose these services publicly. It never starts a call on its own. Existing browser drafts take priority over demo presets; use a fresh browser profile/private window if you want the presets without changing your saved work.

## Enable a real call (explicit approval required)

**These steps can incur provider charges. Do not use them until a paid test is approved.** The old project's stopped voice batch and ledger approval do not authorize this new worker. This worker does **not** charge requests through the research ledger or enforce a dollar ceiling. A duration limit is not a financial cap. Review provider spend controls, use a dedicated restricted key where supported, and approve a new bounded test first.

From the repository root, reuse the existing isolated Python voice environment and local LiveKit binary:

```sh
# Install only if this environment does not already exist.
uv venv --python 3.12 .venv-voice
uv pip install --python .venv-voice/bin/python -r requirements-voice.txt

# Terminal 1: local server. Dev credentials are for loopback use only.
.tools/bin/livekit-server --dev --bind 127.0.0.1 --node-ip 127.0.0.1
```

Terminal 2, set worker variables in your shell or secret manager; never paste keys into source or a browser:

```sh
export LIVEKIT_URL=ws://127.0.0.1:7880
export LIVEKIT_API_KEY=devkey
export LIVEKIT_API_SECRET=secret
export RELAY_VOICE_ENABLED=true
# OPENAI_API_KEY must already be set securely in this shell.
.venv-voice/bin/python deployment/relay_agent.py start
```

The worker does not automatically load the project `.env` or the Next.js `.env.local`. Use your normal secret-loading method. Its startup refuses missing credentials or a disabled voice flag. Do not enable provider debug logging with private data.

Terminal 3, in `deployment/web`, set matching values in ignored `.env.local`:

```dotenv
RELAY_APP_ORIGIN=http://127.0.0.1:3000
RELAY_VOICE_ENABLED=true
LIVEKIT_URL=ws://127.0.0.1:7880
LIVEKIT_API_KEY=devkey
LIVEKIT_API_SECRET=secret
```

Then restart Next.js. Choose an engine, enter business name/knowledge, accept processing consent and explicitly start a test. Microphone permission is requested only on connection. Allow speaker audio if the browser requires it. End the call before switching engines. No fallback model or paid retry is selected automatically.

The app reports server configuration only; it cannot certify that a worker is connected. If no worker joins, it shows a waiting/error state rather than inventing an agent reply. Failed/ended sessions appear in page-memory history; a successful RTC connection alone is not task success. Provider/SDK privacy and retention policies still apply even when this application does not record.

## Security and persistence limits

- The session API deliberately accepts only the configured **loopback origin**, with same-origin JSON and a 32 KiB streamed body limit. It rejects unsupported modes, fields and oversized configurations. All browser configuration is revalidated by the server and worker.
- These Origin/Host checks are **not authentication**. A local program can spoof them. Do not expose the app or proxy it publicly. Authentication, tenant authorization, quotas and production abuse protection are not implemented.
- Browser join tokens are scoped to a random room/caller, expire after four minutes and allow microphone publishing, subscribing and no caller data publishing. **Deleting a room does not revoke its JWT**; a copied token can be replayed during its remaining validity. A production deployment needs an authenticated server-controlled session lifecycle and replay/revocation strategy.
- Room deletion validates the signed room token, caller identity prefix and room scope. Token minting/room failures do not echo credentials or request bodies.
- Worker and browser stop after a three-minute deadline; network shutdown/in-flight provider cleanup is not instantaneous. SDK connection recovery, signed-token replay or multiple local sessions can still affect spending; no hard account-dollar limit is claimed.
- Drafts use `localStorage`, not a database, and are accessible to other code/users of this browser profile. No cloud backup, tenant isolation or multi-device sync. Do not use private customer records, payment data or API keys in knowledge.
- Captions and history are transient. Browser refresh does not restore an active call or its transcript. A page-hide cleanup is best-effort; the worker deadline remains the fallback.

## Checks

```sh
# deployment/web
npm test
npm run typecheck
npm run build

# repository root
.venv-voice/bin/python -m unittest discover -s tests -v
.venv-voice/bin/python -m py_compile deployment/relay_agent.py deployment/relay_runtime.py deployment/relay_evaluated.py deployment/relay_resumable.py deployment/relay_cases.py
```

Unit tests use fixtures/mocks; they do not call LiveKit or OpenAI. Browser QA covers configuration, save/reload, engine switching, setup dialog and responsive layout. Actual microphone listening, Realtime/cascade conversations, interruptions and provider usage reconciliation require a separately approved live test.

## References

- [LiveKit Next.js starter](https://docs.livekit.io/frontends/start/starter-apps/react/)
- [Explicit agent dispatch](https://docs.livekit.io/agents/server/agent-dispatch/)
- [OpenAI Realtime plugin](https://docs.livekit.io/agents/models/realtime/plugins/openai/)
- [Product direction](PRODUCT.md) · [Design system](DESIGN.md)
