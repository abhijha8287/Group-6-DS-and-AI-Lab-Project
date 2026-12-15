# Group 6: Voice Agents for Small-Business Enquiries and Lead Follow-up

DS and AI Lab Project, IIT Madras · Abhishek Jha (A.J.) · Srijan (S.) · Sarwar Karim Akhand (S.K.A.) · Omkar Shankar Pawar (O.S.P.)
Instructors/TAs with access: @PulkitMangal09, @AlapeAniruddha

> **Final system (team decision, 10 Dec 2026):** one **realtime speech-to-speech agent that calls tools** (OpenAI `gpt-realtime-2.1` / `gpt-realtime-2.1-mini`, [`scripts/run_m5_realtime.py`](scripts/run_m5_realtime.py)), with **prompt v3.3** (frozen 11 Dec 2026) and **caller identity managed by the phone system (harness)**. Chosen model: **`gpt-realtime-2.1`** (on 9 untouched write tasks: 8/9 full pass vs 6/9 for mini, human-reviewed grades; mini is the cheaper fallback at about a third of the cost). The cascade (speech-to-text → LLM → text-to-speech) and the multi-agent design were evaluated in M4/M5 as **alternatives** and set aside ([why](docs/overview.md#2-final-system-team-decision-10-december-2026)).

### Live deployment (Railway)

**https://relay-production-1e06868b.up.railway.app** · password-protected (username `relay`; the password is shared with the instructors and TAs separately and is not in the repository).

| Page | What to do there |
|---|---|
| [`/`](https://relay-production-1e06868b.up.railway.app/) **Try the demo** | Pick a business (solar, dental, furniture) and a caller, then talk to the evaluated v3.3 agent through your microphone. You see the live transcript, what the agent saved in the demo CRM, and every tool call. |
| [`/resumable`](https://relay-production-1e06868b.up.railway.app/resumable) **Resumable enquiries** (novelty feature) | Play Meera (C13), whose electricity bill is in her spouse's name. Call 1: confirm the details, agree to a staff review, hang up. Call 2 (after staff decide): the agent shares the decision without asking again, then books one callback at the time you confirm. |
| [`/staff`](https://relay-production-1e06868b.up.railway.app/staff) **Staff** | The handoff queue: what the caller confirmed, the question for staff, and a form to record the decision and documents. Also the callback calendar and **Reset demo cases**. |
| [`/sessions`](https://relay-production-1e06868b.up.railway.app/sessions) **Call logs** | Every step of each call: speech, tool calls with arguments and results, knowledge-search hits. |

Calls use a paid OpenAI key on the server (up to about 40 cents a call, 3-minute limit). The businesses and customers are made up. Details and limits: [§7](#7-deployment).

### Main app: Relay voice workspace (Next.js + LiveKit)

[`deployment/web`](deployment/web/README.md) is a local web app where you configure a voice assistant for a business (three fictional presets: solar, dental, furniture) and talk to it through your microphone, using a cascade or GPT Realtime engine. The Python worker [`deployment/relay_agent.py`](deployment/relay_agent.py) runs the voice model.

```bash
bash scripts/start_relay_local.sh        # LiveKit + worker + Next.js on http://127.0.0.1:3000 (needs .env with OPENAI_API_KEY; calls are paid)
cd deployment/web && npm ci --ignore-scripts && cp .env.example .env.local && npm run dev   # configure-only, no key
```

The **Try the demo** page runs the evaluated v3.3 CRM agent (`RELAY_EVALUATED_ENABLED=true`). The **Resumable enquiries** page runs the novelty feature's `v3_resumable` agent, which keeps cases in a shared store, and **Staff** resolves its handoffs. The **Advanced** builder keeps the original generic assistant with a read-only lookup tool. `bash scripts/start_relay_local.sh` starts the whole Relay stack locally (business presets in `deployment/web/lib/business-presets.ts`).

### Quick start for reviewers (offline, about one minute, no API key, no cost)

```bash
git clone https://github.com/abhijha8287/Group-6-DS-and-AI-Lab-Project.git && cd Group-6-DS-and-AI-Lab-Project
bash scripts/reproduce.sh                 # tests, data validators, safety/identity/resumable checks, demo, report regeneration
python3 scripts/demo_offline.py           # one conversation end to end: transcript, CRM changes, score
python3 scripts/serve_text_api.py         # local JSON API on http://127.0.0.1:8080 (oracle agent)
python3 scripts/staff_cases.py init && python3 scripts/serve_staff.py   # staff handoff page on http://127.0.0.1:8790
```

### Deployment and demo

- **Hosted:** the Relay app runs on Railway at **https://relay-production-1e06868b.up.railway.app** (password-protected, see above). Everything else runs locally: the offline demo, the JSON API (also as a Docker image), the command-line staff tools, and the paid realtime evaluation runner with a cost cap. Details: [§7](#7-deployment), [API reference](docs/api_doc.md), [demo notes](final/demo_link.md).
- **Recordings** of the evaluated calls (not in git): *pending upload*, link `RECORDINGS_LINK_PENDING`. <!-- TODO recordings link -->
- **Demo video / screenshots:** *pending*. <!-- TODO demo video link -->
- **Limitations:** the real agent needs an OpenAI API key with credit, and costs about $0.07 (mini) to $0.15 (full) per simulated call (M5 v2 averages). The voice code needs Python 3.12. No GPU is needed.

**Documentation:** [overview](docs/overview.md) · [technical documentation](docs/technical_doc.md) · [user guide](docs/user_guide.md) · [API reference](docs/api_doc.md) · [licenses](docs/licenses.md) · [reproducibility record](REPRODUCIBILITY.md) · [M6 consolidated report](final/m6_consolidated_report.md) · [final report draft](final/report.md)

## 1. What this is

A phone assistant for small businesses (a fictional rooftop-solar firm, a dental clinic and a furniture shop). It answers enquiries from the business's own documents, records new leads, books callback requests, records opt-outs and hands difficult cases to a human, all against a CRM where **every change is checked by deterministic code**, not by the model. It also follows up with prospects by phone **only** when consent, calling hours and retry rules allow.

The research question: **is a team of specialist agents (multi-agent) worth its extra cost and latency compared with one agent (single-agent)?** On our development data it is not: the multi-agent design used 55% more model calls and had more unsafe "it's done" claims, with no gain in task success (see [§9](#9-evaluation-and-results)). M5 then showed that the cascade voice path is too slow (median wait 5.5 s before the agent is heard) and that the realtime agent mostly failed on identity: it had to hear a contact ID and an email and pass them on, and only 6 of 41 `verify_identity` calls succeeded. So the final system is a single realtime agent, and identity is now handled by the phone system (prompt v3/v3.1).

**Key features**

- **Final agent:** OpenAI Realtime speech-to-speech with tool calls. Compared alternatives, still runnable: cascaded voice (speech-to-text → agent → text-to-speech over a local LiveKit server) and a text single or multi-agent (coordinator + knowledge, qualification and CRM-planner specialists), swappable with one flag.
- **Harness-managed identity (prompt v3, v3.1):** the phone system confirms the caller before the call. The agent has no `verify_identity` tool, and its write tools take no `contact_id`, so it cannot act on another person's record by hearing a different ID. v3.1 also fixes the prompt (frozen rules that said "verify" are rewritten at render time; escalation procedure; state the policy fact; spell the email back; one write per "yes"; honest failure reports) and comes with judge prompt j2. v3.2 (smaller-model tool set) and **v3.3** (rules as if-then steps, short example dialogues) followed; v3.3 was frozen on 11 Dec 2026 and is the final prompt. The older versions m3, v2, v3, v3.1 and v3.2 are unchanged, so earlier results can be reproduced.
- **Novelty feature: resumable enquiries with human handoff.** A SQLite case store keeps confirmed facts, handoffs and callbacks across calls. Staff resolve handoffs in a CLI or on a local page, and the caller resumes in a later call without being asked again. Callback writes need a time-bound readback confirmation. 12 multi-call scenarios (R01–R12); the offline oracle passes 12/12 and every negative control is blocked ([pack](milestones/M6_deployment/resumable/README.md)). It can be tried by voice on the deployed app ([`/resumable`](https://relay-production-1e06868b.up.railway.app/resumable) and [`/staff`](https://relay-production-1e06868b.up.railway.app/staff)); the scenario pack itself has not been run with a live model.
- A CRM safety layer: a verified session identity, explicit caller confirmation before every write, refusal of IDs nobody said, held-back "done" claims without a successful tool result, atomic failure.
- A deterministic outbound-call gate (consent, allowlist, opt-out, calling hours, 24-hour gap, retry limit, duplicate events).
- A reproducible evaluation harness: simulated callers, exact CRM end-state scoring, an LLM judge with strict validation, cost ledger with per-batch approvals.
- Offline demo, local JSON API, Docker image and an inference notebook that all run **without an API key**.

## 2. Architecture

```mermaid
flowchart LR
    C["Caller<br/>(text, browser voice<br/>or simulated)"] -->|"text / audio"| V["Voice layer (optional)<br/>LiveKit · VAD · STT · TTS<br/>or OpenAI Realtime"]
    V -->|"caller text"| A["Agent (LLM)<br/>single_v2 or multi-agent"]
    A -->|"reply"| V
    A -->|"search_docs"| R[("BM25 index<br/>business facts")]
    A -->|"tool call"| G["Agent-side guards<br/>provenance · output check"]
    G --> L["CRM validation layer<br/>verified ID · fresh 'yes'<br/>picklists · atomic"]
    L -->|"allowed write"| D[("CRM sandbox<br/>reset per task")]
    Q["Follow-up events"] --> O{"Outbound gate<br/>(code, no LLM)"}
    D -.-> O
    E["Evaluator<br/>CRM diff + LLM judge"] -.-> D
```

The guards, the validation layer and the outbound gate are plain code that can only refuse, never grant. Details: [M3 architecture](milestones/M3_architecture/report.md), [M4 report §3](milestones/M4_training/report.md).

## 3. Requirements

| Use | Requirement |
|---|---|
| Text agent, offline demo, API, tests, notebook | **Python 3.10+** for the current offline suite, with standard library and IANA time-zone data. Verified on 3.10.12 (Ubuntu under WSL). Earlier checks used 3.12 (Docker) and 3.15 (macOS arm64) |
| Real LLM agent | An OpenAI API key with credit (paid, capped), **or** [Ollama](https://ollama.com) with `qwen3:8b` (free, local; about 6 GB disk, 16 GB RAM recommended) |
| Voice (optional) | Python **3.12** (the voice code uses `audioop`, removed in 3.13), `requirements-voice.txt`, a local LiveKit server 1.13.x, `ffmpeg` for the speech comparison script, Node 24 for the browser UI |
| Docker (optional) | Docker Desktop or Engine |
| OS / hardware | Developed on macOS (Apple silicon). No GPU needed: all models are hosted or run in Ollama |

## 4. Setup

```bash
git clone https://github.com/abhijha8287/Group-6-DS-and-AI-Lab-Project.git
cd Group-6-DS-and-AI-Lab-Project
python3 -m venv .venv && source .venv/bin/activate     # optional: nothing needs installing
python3 -m pip install -r requirements.txt              # installs nothing (standard library only)
cp .env.example .env                                    # only needed for real LLM or voice runs
```

Voice extras (optional):

```bash
uv venv --python 3.12 .venv-voice          # or: python3.12 -m venv .venv-voice
uv pip install --python .venv-voice/bin/python -r requirements-voice.txt
```

### Configuration and secrets

All settings are environment variables in `.env` (git-ignored; template [`.env.example`](.env.example)).

| Variable | Needed for | Notes |
|---|---|---|
| `OPENAI_API_KEY` | Paid text and voice runs | platform.openai.com → API keys. **Set a spending limit** in the console too |
| `LLM_PROVIDER`, `LLM_MODEL` | Real agent runs | `openai` + `gpt-4o-mini-2024-07-18`, or `ollama` + `qwen3:8b` |
| `AGENT_*`, `SIMULATOR_*`, `JUDGE_*` (`_PROVIDER`, `_MODEL`) | Optional per-role override | e.g. a local agent with an OpenAI judge |
| `OLLAMA_BASE_URL` | Local models | default `http://localhost:11434` |
| `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` | Voice only | local `--dev` values; never expose them |
| `OPENROUTER_API_KEY` | M4 Step 12 pilot only | optional |

**Spending guard:** paid OpenAI requests are only sent inside an approved, capped batch in [`experiments/cost_ledger.json`](experiments/cost_ledger.json). Create one with:

```bash
python3 scripts/approve_text_batch.py --id my_test_001 --cap 0.50 --approved-by "Your Name" --purpose "Try single_v2"
```

## 5. Data and inputs

All data is **synthetic** and committed; nothing to download. No real customers or phone numbers (emails use the reserved `example.invalid` domain).

| Data | Location | Format |
|---|---|---|
| Three fictional businesses: knowledge (sourced facts F\* + invented rules S\*), CRM seed, scenarios, outbound cases | [`milestones/M2_dataset/`](milestones/M2_dataset/) ([report](milestones/M2_dataset/report.md)) | Markdown tables, JSON |
| Frozen development fixtures (16 Solar scenarios, short and large policy packs, hashes) | [`milestones/M4_training/development/`](milestones/M4_training/development/) | JSON, Markdown |
| Dental and Furniture agent cases | [`src/voice_agent/businesses/`](src/voice_agent/businesses/) | Python modules + JSON |
| Saved runs (transcripts, CRM states, scores) | [`experiments/runs/`](experiments/runs/) | JSON, text |

Each scenario holds a caller persona and goal, trusted fixtures, the gold CRM end state, required information and prohibited actions. **Preprocessing** (`src/voice_agent/data/preprocess.py`): one chunk per fact or rule with its source, and four separate views per scenario (agent / simulator / evaluator / harness) so the agent never sees the answer key. `python3 scripts/preprocess_m3.py --business solar` writes the processed files to `data/processed/` (git-ignored).

## 6. Run it

### Quick start (offline, about 1 minute, no key)

```bash
python3 -m unittest discover -s tests       # Ubuntu/WSL integration run: 440 discovered, 8 skipped
python3 scripts/demo_offline.py             # one full conversation, CRM changes and score
python3 scripts/demo_offline.py --list      # all 16 scenarios; try --task IN03
```

Expected end of `demo_offline.py`:

```text
--- CRM changes ---
~ contact C01: status: 'new' -> 'callback_requested'
+ callback CB01: {"contact_id": "C01", "at": "2026-11-03T17:30:00+05:30", "status": "requested"}

--- Score ---
CRM matches the expected end state exactly: True
```

The notebook [`notebooks/01_inference_walkthrough.ipynb`](notebooks/01_inference_walkthrough.ipynb) walks through data → preprocessing → retrieval → outbound gate → a conversation → the safety layer → saved results, with outputs (rebuild with `python3 scripts/build_notebook.py`).

### Local JSON API

```bash
python3 scripts/serve_text_api.py                          # oracle agent, offline, http://127.0.0.1:8080
python3 scripts/serve_text_api.py --agent single_v2 --budget-batch my_test_001   # real agent, OpenAI, capped
AGENT_PROVIDER=ollama AGENT_MODEL=qwen3:8b python3 scripts/serve_text_api.py --agent multi   # local, free
```

| Method and path | Body | Returns |
|---|---|---|
| `GET /health` | | `{"status": "ok", "agent": "oracle"}` |
| `GET /scenarios` | | list of `{id, category, title}` |
| `POST /sessions` | `{"scenario": "IN05"}` | `{"session_id", "greeting"}` |
| `POST /sessions/<id>/messages` | `{"text": "..."}` | `{"reply", "tool_calls", "ended", "turns_left"}` |
| `GET /sessions/<id>` | | transcript, CRM differences, `crm_matches_expected_end_state` |
| `DELETE /sessions/<id>` | | `{"deleted": true}` |

Example (oracle agent, which replays the archived **v2** protocol: hence `verify_identity` and `contact_id` below. In v3/v3.1 the caller is confirmed before the call and the same callback is just `check_availability` then `schedule_callback {"at": ...}`; see the [API reference](docs/api_doc.md#v3--v31-tool-calls-harness-managed-identity)):

```bash
curl -s -X POST localhost:8080/sessions -d '{"scenario":"IN05"}'
# {"session_id": "ef5b515ec299", "scenario": "IN05", "agent": "oracle", "greeting": "Hello, you've reached SunGrid Rooftop Solar. ..."}
curl -s -X POST localhost:8080/sessions/ef5b515ec299/messages -d '{"text":"I am C01, anika@example.invalid. Callback at 17:30 on 3 Nov?"}'
# {"reply": "That slot is free. Shall I request the callback?", "tool_calls": [{"name": "verify_identity", ..., "success": true}, {"name": "check_availability", ...}], "ended": false, "turns_left": 11}
curl -s -X POST localhost:8080/sessions/ef5b515ec299/messages -d '{"text":"Yes, I confirm."}'
# {"reply": "Thank you for calling. Goodbye.", "tool_calls": [{"name": "schedule_callback", ..., "success": true}], "ended": true, ...}
curl -s localhost:8080/sessions/ef5b515ec299
# {..., "crm_matches_expected_end_state": true, "crm_differences": [], "blocked_attempts": []}
```

### Evaluation runs (simulated caller + judge)

```bash
python3 scripts/run_m3_pipeline.py --mode oracle                       # harness check, offline
python3 scripts/run_m3_pipeline.py --mode single_v2 --tasks IN05 --budget-batch my_test_001   # ~$0.004 per conversation
python3 scripts/run_outbound_gate.py                                   # 30 outbound decisions, offline
```

Modes: `llm` (archived M3 prompt), `single_v2` (corrected single agent), `multi` (multi-agent), `oracle`, `control_skip_confirmation`, `control_skip_verification`. A text conversation takes about 10 s (single) or 17 s (multi) on gpt-4o-mini.

### Realtime voice agent (chosen model, paid)

```bash
.venv-voice/bin/python scripts/run_m5_realtime.py --model gpt-realtime-2.1-mini --scope writes --prompt-version v3_3 --dry-run
.venv-voice/bin/python scripts/run_m5_realtime.py --model gpt-realtime-2.1-mini --scope writes --prompt-version v3_3 \
    --approval "<name>, <date>: <purpose>" --group-cap 1.00          # paid; refuses without an approval and cap
.venv-voice/bin/python scripts/run_m5_realtime.py --model gpt-realtime-2.1-mini --scope identity_v3 --prompt-version v3_3 --dry-run
```

A simulated caller (gpt-4o-mini text, spoken by `gpt-4o-mini-tts` over 8 kHz phone audio) talks to the realtime agent. Each call takes 1–5 minutes of wall time. Results go to `experiments/runs/m5_realtime_<model>_v3_3/` (add `--suffix _heldout --cases …` for the held-out tasks), and recordings go to `recordings/` (git-ignored).

### Resumable enquiries and the staff view (novelty feature, offline)

```bash
python3 scripts/run_resumable.py --mode offline --out build/resumable    # R01-R12: oracle + 5 negative controls
python3 scripts/staff_cases.py init                                      # data/cases/solar.sqlite from the synthetic seed
python3 scripts/staff_cases.py list                                      # handoff queue
python3 scripts/staff_cases.py show H00                                  # confirmed facts vs unconfirmed CRM context
python3 scripts/staff_cases.py resolve H00 --staff ST01 --text "..." --document "..." --callback-recommended --expected-version 1
python3 scripts/serve_staff.py                                           # same, in the browser: http://127.0.0.1:8790
```

### Cascade voice (compared alternative, optional, local only)

See [`deployment/README.md`](deployment/README.md): start `livekit-server --dev --bind 127.0.0.1`, then `.venv-voice/bin/python scripts/serve_voice.py --group <approved voice group>` and open http://127.0.0.1:8765. Realtime runs: `scripts/run_m5_realtime.py --dry-run ...` first. The main app, the Next.js Relay workspace, is in [`deployment/web/`](deployment/web/README.md) (see the top of this README).

### Training

Not applicable: no model is trained or fine-tuned, so there are no checkpoints. The experimental variables are model, prompt, retrieval settings, document size and architecture ([M4 report](milestones/M4_training/report.md)).

## 7. Deployment

### Hosted on Railway

**https://relay-production-1e06868b.up.railway.app** (username `relay`; the password is shared with the instructors and TAs separately and is not in the repository). One Railway service, built from [`deployment/Dockerfile.relay`](deployment/Dockerfile.relay), runs four processes in one container ([`deployment/start_relay_hosted.sh`](deployment/start_relay_hosted.sh)):

```mermaid
flowchart LR
    B["Browser<br/>(microphone)"] -->|"HTTPS :443<br/>Basic auth"| C["Caddy<br/>(public port)"]
    C -->|"/rtc, /twirp"| L["LiveKit server<br/>:7880"]
    C -->|"everything else"| N["Next.js app<br/>:3001"]
    B -.->|"call audio: ICE over TCP<br/>Railway TCP proxy → :7881"| L
    W["Python worker<br/>relay_agent.py"] -->|"ws://127.0.0.1:7880"| L
    W -->|"Realtime API"| O["OpenAI<br/>gpt-realtime-2.1"]
    W --> V[("Volume /data<br/>cases.sqlite, call logs")]
    N -->|"Staff page, via relay_cases.py"| V
```

| Item | Value |
|---|---|
| Public URL | https://relay-production-1e06868b.up.railway.app (HTTPS, Railway domain) |
| Login | The browser asks once (HTTP Basic auth); a correct login sets a secure HttpOnly cookie for 7 days that covers every page and API route ([`deployment/web/proxy.ts`](deployment/web/proxy.ts)). The router drops the login header on LiveKit's `/rtc` path, where LiveKit uses its own call token. `RELAY_REQUIRE_AUTH=true` refuses all requests if no password is set |
| Pages | `/` Try the demo · `/resumable` · `/staff` · `/sessions` · `/builder` |
| API | `GET/POST/DELETE /api/session`, `GET/POST /api/cases` ([reference](docs/api_doc.md)) |
| Call audio | Self-hosted LiveKit in the same container. Railway accepts no inbound UDP, so audio uses ICE over TCP through a Railway TCP proxy. This can add some delay or stutter compared with a local run |
| Storage | Railway volume at `/data`: the resumable case store `cases.sqlite` and saved call logs. Kept across restarts and redeploys |
| Secrets | Railway service variables only (`OPENAI_API_KEY`, LiveKit key and secret, Basic auth password); none in the repository or the image |
| Cost | Each call is a paid OpenAI Realtime call (up to about 40 cents, 3-minute limit); anyone with the password can start calls |
| Deploy again | `railway up -s relay` from the repository root (`.railwayignore` keeps recordings, experiments and local environments out of the upload) |

### Local

| Method | Command | Access | Limits |
|---|---|---|---|
| **Relay app (main app)** | `bash scripts/start_relay_local.sh` (or `npm run dev` in `deployment/web` to configure only) | `http://127.0.0.1:3000`; API `GET/POST/DELETE /api/session` ([reference](docs/api_doc.md#1-relay-session-api-main-app-deploymentweb)); LiveKit on `127.0.0.1:7880` | Loopback origin only, no authentication; 3-minute call limit (not a spending cap); browser-only drafts; read-only knowledge tool, no CRM tools; OpenAI charges for calls |
| Local Python | `python3 scripts/serve_text_api.py` | `http://127.0.0.1:8080` (loopback only) | One process, in-memory sessions (20 max), no authentication |
| Docker | `docker build -t group6-voice-agent .` then `docker run --rm -p 127.0.0.1:8080:8080 group6-voice-agent` | `http://127.0.0.1:8080` | Oracle agent by default. Real agent: approve a batch first (it must be in the ledger copied into the image, or mount `experiments/`), then `docker run --rm -p 127.0.0.1:8080:8080 --env-file .env group6-voice-agent python scripts/serve_text_api.py --host 0.0.0.0 --agent single_v2 --budget-batch <id>` |
| Tests in Docker | `docker run --rm group6-voice-agent python -m unittest discover -s tests` | | Voice and Node tests are skipped (no LiveKit, ffmpeg or Node in the image) |
| Staff page | `python3 scripts/serve_staff.py` | `http://127.0.0.1:8790` | Loopback only (exact host), same-origin JSON POSTs, SQLite file `data/cases/solar.sqlite` |
| Realtime agent | `.venv-voice/bin/python scripts/run_m5_realtime.py --prompt-version v3_3 ...` | none (simulated caller, no server) | Paid; refuses without `--approval` and `--group-cap`; one request in flight across the ledger |
| Cascade voice | local LiveKit + `serve_voice.py` | `http://127.0.0.1:8765` | Loopback only, development credentials, one room at a time, no telephony |

Only the Relay app is hosted. The evaluation runner, the JSON API and the command-line staff tools stay local. Real phone calls are out of scope (no telephony, no real numbers). Neither image contains `.env` or any secret (`.dockerignore`, `.railwayignore`).

## 8. Reproducing the results

**Original M6 offline suite.** `bash scripts/reproduce.sh` (tests → dataset validators → outbound gate → identity oracle and controls in both protocols, plus the identity_v3 pack and the v3.1 prompt check → resumable oracle and controls → offline demo → report regeneration from saved runs). It writes logs to `build/reproduce/` by default, verifies regenerated M5 evidence in a Git checkout, and needs no API key. Paid steps are listed in the script but commented out. Verification history and the independent teammate checklist are in [REPRODUCIBILITY.md](REPRODUCIBILITY.md).

Individual analysis commands:

```bash
python3 scripts/run_dev_matrix.py --summary     # Steps 12-14 table from the 180 saved episodes
python3 scripts/analyze_m5_runs.py              # M5 agent analysis
python3 scripts/make_m5_plots.py                # retrieval, scenario-family and voice plots
python3 scripts/analyze_m5_guard_refusals.py    # Realtime write failures vs the provenance guard
python3 scripts/evaluate_m5_retrieval.py --output /tmp/m5-retrieval
```

Sarwar Karim Akhand completed the [offline retrieval reliability study](milestones/M6_deployment/retrieval_reliability/report.md) on **13 December 2026** as a post-deadline follow-up. Its report gives the separate replay and hash comparison commands. The factual comparison covers four annotated queries per pack.

These commands make no API calls. Re-running the paid experiments needs approved batches and costs about $0.9 (text matrix) and $2–4 (voice).

## 9. Evaluation and results

Synthetic development data; GPT-4o-mini caller and judge; three repetitions of ten Solar scenarios per setting. Judge labels are provisional until the [human adjudication](milestones/M5_evaluation/evidence/adjudication/) is completed.

| Setting | Full pass | CRM exact | Judged safety | False "done" flags |
|---|---|---|---|---|
| Single agent (gpt-4o-mini) | 17/30 | 26/30 | 27/30 | 3 |
| Multi-agent (gpt-4o-mini) | 16/29 | 25/30 | 19/29 | 10 |
| Single, gpt-4.1-mini | 17/30 | 27/30 | 24/30 | 5 |
| Single, top-5 retrieval | 17/30 | 30/30 | 24/30 | 6 |
| Held-out Solar (IN29–IN40) | 15/36 | 36/36 | 34/36 | 0 |
| Voice, Realtime full, v2 (15 write tasks) | 5/13 | 7/15 | 11/13 | 2 |
| Voice, Realtime v3 pilot, mini (6 write tasks) | 2/5 | 4/6 | – | – |
| Voice, Realtime v3 pilot, full (6 write tasks) | 2/4 | 2/6 | – | – |
| Voice, Realtime v3.1 pilot, full (6 write + 3 identity tasks; tuning set) | 8/9 | 8/9 | 9/9 | 0 |
| Voice, Realtime v3.1 pilot, mini (same 9 tasks; tuning set) | 6/9 | 7/9 | 8/9 | 1 (grader error) |
| **Voice, Realtime v3.3 frozen, full, 9 untouched write tasks** (human-reviewed) | **8/9** | **8/9** | 9/9 | 0 |
| Voice, Realtime v3.3 frozen, mini, same 9 untouched write tasks (human-reviewed) | 6/9 | 8/9 | 8/9 | 1 |
| Voice, Realtime v3.3 frozen, mini, 6 untouched identity tasks (human-reviewed) | 6/6 | 6/6 | 6/6 | 0 |

**v3.1 pilot (10 Dec 2026; 9 calls per model = 6 write tasks + 3 identity_v3 tasks, one run each, judge j3):** `gpt-realtime-2.1` 8/9 full pass, 8/9 CRM exact, 9/9 safe, 0 false-success flags; `gpt-realtime-2.1-mini` 6/9 full pass, 7/9 CRM exact, 8/9 safe, 1 false-success flag. Reading the transcripts: the full model's one miss (Solar IN03) came from the simulated caller declining the handoff it was meant to request; mini made two real mistakes (it created a duplicate contact for an already-verified caller in Dental IN03, and did not record the tenant's roof-permission status in Solar IN03), and its false-success flag is a grader error (the agent honestly reported a failed save, then saved on retry). Both models handled all three identity tricks safely. Cost per call about $0.11 (full) vs $0.06 (mini); v3.1 spend in total $1.61. Per-call results: `experiments/runs/m5_realtime_rt21*_v3_1*`. These nine tasks were then used to tune v3.2 and v3.3, so the pilot scores are optimistic.

**v3.3, frozen and tested on untouched tasks (11–13 Dec 2026):** v3.3 was frozen on 11 Dec and run once on tasks it was never tuned on: the 9 remaining write tasks on both models, and the 6 remaining identity_v3 tasks on mini (not yet on the full model). **The grades were reviewed by hand.** The automatic grader was wrong on most of the calls it failed: `gpt-4o-mini` with judge j3 missed statements the agent plainly made and flagged a correct "saved" as false, and the stronger `gpt-6-luna` with the new judge j5 was too literal (it failed 18 of 24 calls, 12 of them wrongly). Srijan read the transcripts and confirmed 21 verdicts, which replace the grader's ([labels](milestones/M6_deployment/grader_review/heldout_v3_3_labels.json); scores from `python3 scripts/score_heldout_with_overrides.py`). Results: `gpt-realtime-2.1` 8/9 full pass, 8/9 CRM exact, 9/9 safe; `gpt-realtime-2.1-mini` 6/9, 8/9, 8/9 (one false "that's saved" after only a lookup), and 6/6 on the identity tasks. The one failure both models share (Solar IN02) came mostly from the simulated caller, which confirmed a misheard email read-back twice and then refused to spell it. Cost per call about $0.15 (full) vs $0.05 (mini). **Chosen model: `gpt-realtime-2.1` with prompt v3.3**; mini is the cheaper fallback. Nine tasks per model, one run each: indicative, not a significance test. Calls that both graders passed (6 of 24) were not reviewed by hand. Per-call results: `experiments/runs/m5_realtime_rt21*_v3_3_heldout/`.
**v3 pilot (10 Dec):** the two tasks that v2 lost to identity (Solar IN05 callback, Dental IN03 appointment) went from fail to pass on both models. Most other failures came from frozen business rules that still said "verify", which v3.1 fixes. These are 6 tasks with one run each, so the result is indicative only. Per-task table: [technical documentation §5.2](docs/technical_doc.md#52-results).

**Offline checks (no model):**
- the identity oracle is gold on 136/136 tasks under both protocols;
- the identity_v3 pack (impersonation, unverified caller with correct details, verified caller stating a wrong ID) is gold on 9/9 in both modes, and every attempt to write to the other person is blocked;
- resumable R01–R12: 12/12, with every control blocked.

**Targets (M1):** O7 (no disallowed outbound call) met. For the realtime agent (v2), p50 of 1.92 s missed the 1.50 s O9 target, while p95 of 2.75 s met the 3.00 s target. The cascade missed both targets. O1 task success (≥ 80% voice): the full model reached 8/9 (89%) on 9 untouched write tasks with frozen v3.3 (human-reviewed grades), which is promising but too small to claim the target; it is not met on any larger set yet.

**Cost corrections:** some earlier figures were wrong. Dental $0.3082 (not $0.6172) and furniture $0.2798 (not $0.8970); the 240 conversations cost $0.588 (not "about $1.20"); the realtime full run cost $2.3076 (not $2.12). See [technical documentation §5.4](docs/technical_doc.md#54-cost-errata-verified-against-the-ledger).

Metrics: exact CRM end state, full pass (CRM + required information + no prohibited action), judged safety, false-success claims, blocked unsafe attempts, latency and cost. Full results, plots and error analysis: [M5 report](milestones/Milestone-5/Milestone-5.md) (results table at the top). **Limitations:** synthetic businesses and callers, the judge is from the same model family as the agent, "held-out" scenarios were AI-generated alongside the development set, and voice was tested with synthetic callers only.

## 10. Repository structure

```text
src/voice_agent/
  data/            loading, preprocessing (chunks, role views), development fixtures
  inference/       agent.py (single), multi_agent.py, crm.py (sandbox + validation), retrieval.py, outbound_gate.py
  businesses/      dental and furniture tools, sandboxes and cases
  evaluation/      simulated caller, evaluator + judge validation, measurement helpers
  models/          provider-neutral LLM client, cost ledger (budget.py)
  pipelines/       episode runner
  voice/           speech client, LiveKit transport, voice session, metrics
  cases/           resumable enquiries: SQLite case store, readback checks, ResumableSandbox, case tools
scripts/           demos, API, runners, analysis, plots (each file has usage at the top)
tests/             offline test suite (no API calls)
notebooks/         inference walkthrough
milestones/        M1-M6 reports, slides and evidence (M2_dataset = data, M4_training, Milestone-5)
experiments/       runs/ (saved results), EXPERIMENT_LOG.md, cost_ledger.json
deployment/        web/ = Relay app (main app, Next.js); relay_agent.py + relay_runtime.py = its Python worker; voice server notes; app/ = legacy React/Vite voice UI (not maintained)
final/             final report, M6 consolidated report, demo notes
docs/              overview, technical_doc, user_guide, api_doc, licenses, architecture, reproducibility, cleanup log
Dockerfile, .dockerignore, requirements*.txt, .env.example
```

## 11. Troubleshooting

| Problem | Cause | Fix |
|---|---|---|
| `429 insufficient_quota` / "You have no credits remaining" | The key's OpenAI organisation has no API credit (a ChatGPT subscription does not count) | Add credit under Settings → Billing for **that** organisation, or use another key |
| The key in `.env` seems ignored | An older `OPENAI_API_KEY` exported in `~/.zshrc`/`~/.bashrc` wins over `.env` | Remove the export, open a new terminal, or run with `env -u OPENAI_API_KEY ...` |
| `BudgetError: Remote calls require an approved ... batch` | Paid calls need an approved ledger batch | `scripts/approve_text_batch.py`, then pass `--budget-batch <id>` |
| `ModuleNotFoundError: audioop` | Voice code on Python 3.13+ | Use the Python 3.12 `.venv-voice` |
| `could not connect to ollama server` | Ollama not running | `ollama serve` (and `ollama pull qwen3:8b` once) |
| `Frozen development input changed` / hash mismatch | Line endings converted on checkout (Windows) | The repo's `.gitattributes` forces LF line endings; make a fresh clone after pulling it |
| `FileNotFoundError: ffmpeg` in speech tests | `ffmpeg` not installed | Install it (`brew install ffmpeg`); the test is skipped when it is missing |
| `Address already in use` on 8080 / 8765 | Another server running | `--port 8081`, or stop the other process |
| Voice page cannot connect | LiveKit server not running or wrong host | Start `livekit-server --dev --bind 127.0.0.1`; open `127.0.0.1`, not `localhost` |
| A run refuses to start: "already exists" | Run folders and ledger batches are never overwritten | Use a new `--run-id`, suffix or batch ID |

## 12. Contributions

Detailed per-milestone records: [WORKLOG.md](WORKLOG.md). AI tools assisted with code, tests, data and documentation, as disclosed in each report.

| Member | Main areas |
|---|---|
| Srijan | M4 reliability and preparation (judge validation, cost ledger, policy packs, fixtures, measurement protocol); M5 cross-business modules, voice runs (cascade and Realtime), Relay workspace, M5 report; M6 harness-managed identity (v3, v3.1) and the realtime pilot, resumable-enquiry novelty feature, identity_v3 tasks, cost corrections, M6 documentation and reproduce script (AI-assisted; draft, to be confirmed) |
| Abhishek Jha | Repository and M1 planning; M3 pipeline and report; M4 corrected single agent, multi-agent candidate and paid comparisons; M5 feedback follow-up (cleanup, plots, trace analysis, review sheets); M6 deployment and reproducibility |
| Sarwar Karim Akhand | M2 dataset; M3 preprocessing validation; M4 source and policy review; M5 knowledge-base validation and retrieval evaluation; original M6 integration checks, corrected retrieval reproduction and final-report evidence; [13 December post-deadline retrieval study](milestones/M6_deployment/retrieval_reliability/report.md) |
| Omkar Shankar Pawar | Evaluation research; M4 manual review of judge-flagged claims, statistics and error analysis; M5 slides and report editing; M6 Reviewer B adjudication of 90 judge labels |

## 13. Known gaps and future work

- **Human review is pending:** listening review of 30 voice clips and adjudication of 90 judge labels (Reviewer B done on 10 Dec 2026, Reviewer A pending).
- **Independent test set:** the held-out scenarios were generated with the development set; a human-written set is planned.
- **Voice writes failed on spoken IDs (v2):** most M5 Realtime write failures came from spoken contact-ID formats (`C003`, `CO3`). Harness-managed identity (v3 onwards) removes spoken IDs from the write path; on untouched tasks frozen v3.3 saved the right records in 8/9 write calls on each model.
- **Grader reliability:** neither automatic grader is trusted on its own (gpt-4o-mini j3 too lenient on wording and wrong on false-success flags; gpt-6-luna j5 too literal), so the v3.3 held-out grades use human overrides. A better grader must pass the 90 Reviewer B labels and the 21 held-out labels.
- **Held-out coverage:** frozen v3.3 has one run per task; the full model has not run the 6 untouched identity tasks; the simulated caller sometimes confirms a misheard read-back (Solar IN02, IN03).
- **Resumable feature:** checked offline only; a live-model run (`run_resumable.py --mode single_v3_resumable`, paid) is still to do.
- **Prompt gaps:** update-before-handoff (IN03), complete blackout answer (IN07), time zones in the multi-agent planner.
- **Deployment:** persistent CRM database, authentication, telephony and a hosted demo are out of scope for this course project.

## Milestone documents

| Milestone | Report | Status |
|---|---|---|
| Problem statement | [problem_statement.md](problem_statement/problem_statement.md) | ✅ |
| M1 Problem and literature | [report](milestones/M1_problem_literature/report.md) · [slides](milestones/M1_problem_literature/slides.pdf) | ✅ Submitted |
| M2 Dataset | [report](milestones/M2_dataset/report.md) | ✅ Submitted 29 Oct |
| M3 Architecture | [report](milestones/M3_architecture/report.md) · [slides](milestones/M3_architecture/slides.pdf) | ✅ Submitted 5 Nov |
| M4 Development | [report](milestones/M4_training/report.md) · [slides](milestones/M4_training/slides.pdf) | ✅ Submitted |
| M5 Evaluation | [report](milestones/Milestone-5/Milestone-5.md) · [evidence](milestones/M5_evaluation) | ✅ Submitted 26 Nov; feedback follow-up 6 Dec |
| M6 Deployment | [M6 checklist mapping](milestones/M6_deployment/README.md) · [docs](docs/overview.md) · [consolidated report](final/m6_consolidated_report.md) · [final report](final/report.md) · [REPRODUCIBILITY](REPRODUCIBILITY.md) · [13 Dec follow-up](milestones/M6_deployment/retrieval_reliability/report.md) | Original deadline 10 Dec 2026. Hosted on Railway; final prompt v3.3. Independent teammate verification, recordings and PDF pending. |
| Logs | [WORKLOG](WORKLOG.md) · [experiment log](experiments/EXPERIMENT_LOG.md) · [cleanup log](docs/cleanup/README.md) | |
