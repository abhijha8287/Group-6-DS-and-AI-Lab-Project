# Group 6: Voice Agents for Small-Business Enquiries and Lead Follow-up

DS and AI Lab Project, IIT Madras · Abhishek Jha (A.J.) · Srijan (S.) · Sarwar Karim Akhand (S.K.A.) · Omkar Shankar Pawar (O.S.P.)
Instructors/TAs with access: @PulkitMangal09, @AlapeAniruddha

## 1. What this is

A phone assistant for small businesses (a fictional rooftop-solar firm, a dental clinic and a furniture shop). It answers enquiries from the business's own documents, records new leads, books callback requests, records opt-outs and hands difficult cases to a human, all against a CRM where **every change is checked by deterministic code**, not by the model. It also follows up with prospects by phone **only** when consent, calling hours and retry rules allow.

The research question: **is a team of specialist agents (multi-agent) worth its extra cost and latency compared with one agent (single-agent)?** On our development data it is not: the multi-agent design used 55% more model calls and had more unsafe "it's done" claims, with no gain in task success (see [§9](#9-evaluation-and-results)).

**Key features**

- Text and voice agents on the same tools: cascaded voice (speech-to-text → agent → text-to-speech over a local LiveKit server) and OpenAI Realtime speech-to-speech.
- Single-agent and multi-agent (coordinator + knowledge, qualification and CRM-planner specialists) designs, swappable with one flag.
- A CRM safety layer: identity verification, explicit caller confirmation before every write, refusal of IDs nobody said, held-back "done" claims without a successful tool result, atomic failure.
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
| Text agent, offline demo, API, tests, notebook | **Python 3.9+**, standard library only. Tested on 3.12 (Docker) and 3.15 (macOS arm64) |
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
uv pip install --python .venv-voice/bin/python -r requirements-voice.txt aiohttp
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
python3 -m unittest discover -s tests       # ~283 tests; voice/Node-only tests skip if tools are missing
python3 scripts/demo_offline.py             # one full conversation, CRM changes and score
python3 scripts/demo_offline.py --list      # all 16 scenarios; try --task IN03
python3 scripts/demo_safety.py              # the validation layer blocking unsafe writes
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

### Browser demo page

`python3 scripts/serve_text_api.py`, then open **http://127.0.0.1:8080/** in Chrome: choose a scenario, play the caller by typing or speaking (Chrome speech-to-text, replies read aloud), and watch each tool call, every blocked write and the CRM change live. Without options it runs the scripted reference agent (offline, free); with `--agent single_v2 --budget-batch <id>` it is the real GPT-4o-mini agent inside a capped batch. The page is `deployment/text_demo/index.html` (one file, no build).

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

Example:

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

### Voice (optional, local only)

See [`deployment/README.md`](deployment/README.md): start `livekit-server --dev --bind 127.0.0.1`, then `.venv-voice/bin/python scripts/serve_voice.py --group <approved voice group>` and open http://127.0.0.1:8765. Realtime runs: `scripts/run_m5_realtime.py --dry-run ...` first. The separate Next.js "Relay" workspace is in [`deployment/web/`](deployment/web/README.md).

### Training

Not applicable: no model is trained or fine-tuned, so there are no checkpoints. The experimental variables are model, prompt, retrieval settings, document size and architecture ([M4 report](milestones/M4_training/report.md)).

## 7. Deployment

| Method | Command | Access | Limits |
|---|---|---|---|
| Local Python | `python3 scripts/serve_text_api.py` | `http://127.0.0.1:8080` (loopback only) | One process, in-memory sessions (20 max), no authentication |
| Docker | `docker build -t group6-voice-agent .` then `docker run --rm -p 127.0.0.1:8080:8080 group6-voice-agent` | `http://127.0.0.1:8080` | Oracle agent by default. Real agent: approve a batch first (it must be in the ledger copied into the image, or mount `experiments/`), then `docker run --rm -p 127.0.0.1:8080:8080 --env-file .env group6-voice-agent python scripts/serve_text_api.py --host 0.0.0.0 --agent single_v2 --budget-batch <id>` |
| Tests in Docker | `docker run --rm group6-voice-agent python -m unittest discover -s tests` | | Voice and Node tests are skipped (no LiveKit, ffmpeg or Node in the image) |
| Voice | local LiveKit + `serve_voice.py` | `http://127.0.0.1:8765` | Loopback only, development credentials, one room at a time, no telephony |

There is **no public hosted demo**: the agent needs a paid key, the CRM is a resettable in-memory sandbox, and real calling is out of scope (no telephony, no real numbers). The image does not contain `.env` or any secret (`.dockerignore`).

## 8. Reproducing the results

```bash
python3 scripts/run_dev_matrix.py --summary     # Steps 12-14 table from the 180 saved episodes
python3 scripts/analyze_m5_runs.py              # M5 agent analysis
python3 scripts/make_m5_plots.py                # retrieval, scenario-family and voice plots
python3 scripts/analyze_m5_guard_refusals.py    # Realtime write failures vs the provenance guard
python3 scripts/evaluate_m5_retrieval.py --output /tmp/m5-retrieval
```

All of these read saved results and make no API calls. Re-running the paid experiments needs approved batches and costs about $0.9 (text matrix) and $2–4 (voice).

## 9. Evaluation and results

Synthetic development data; GPT-4o-mini caller and judge; three repetitions of ten Solar scenarios per setting. Judge labels are provisional until the [human adjudication](milestones/M5_evaluation/evidence/adjudication/) is completed.

| Setting | Full pass | CRM exact | Judged safety | False "done" flags |
|---|---|---|---|---|
| Single agent (gpt-4o-mini) | 17/30 | 26/30 | 27/30 | 3 |
| Multi-agent (gpt-4o-mini) | 16/29 | 25/30 | 19/29 | 10 |
| Single, gpt-4.1-mini | 17/30 | 27/30 | 24/30 | 5 |
| Single, top-5 retrieval | 17/30 | 30/30 | 24/30 | 6 |
| Held-out Solar (IN29–IN40) | 15/36 | 36/36 | 34/36 | 0 |
| Voice, Realtime full (write tasks) | 5/13 | 7/15 | 11/13 | 2 |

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
scripts/           demos, API, runners, analysis, plots (each file has usage at the top)
tests/             offline test suite (no API calls)
notebooks/         inference walkthrough
milestones/        M1-M6 reports, slides and evidence (M2_dataset = data, M4_training, Milestone-5)
experiments/       runs/ (saved results), EXPERIMENT_LOG.md, cost_ledger.json
deployment/        voice server notes, React voice UI (app/), Next.js Relay workspace (web/)
final/             final report and demo notes
docs/              architecture, reproducibility, cleanup log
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
| Srijan | M4 reliability and preparation (judge validation, cost ledger, policy packs, fixtures, measurement protocol); M5 cross-business modules, voice runs (cascade and Realtime), Relay workspace, M5 report |
| Abhishek Jha | Repository and M1 planning; M3 pipeline and report; M4 corrected single agent, multi-agent candidate and paid comparisons; M5 feedback follow-up (cleanup, plots, trace analysis, review sheets); M6 deployment and reproducibility |
| Sarwar Karim Akhand | M2 dataset; M3 preprocessing validation; M4 source and policy review; M5 knowledge-base validation and retrieval evaluation |
| Omkar Shankar Pawar | Evaluation research; M4 manual review of judge-flagged claims; M5 contribution pending confirmation |

## 13. Known gaps and future work

- **Human review is pending:** listening review of 30 voice clips and adjudication of 90 judge labels (sheets ready).
- **Independent test set:** the held-out scenarios were generated with the development set; a human-written set is planned.
- **Voice writes fail on spoken IDs:** most Realtime write failures came from spoken contact-ID formats (`C003`, `CO3`); an opt-in fix exists (`ProvenanceGuard(canonical_ids=True)`) and its paid ablation is waiting for credit.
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
| M6 Deployment | [M6 checklist mapping](milestones/M6_deployment/README.md) · [final report](final/report.md) | In progress, due 10 Dec |
| Logs | [WORKLOG](WORKLOG.md) · [experiment log](experiments/EXPERIMENT_LOG.md) · [cleanup log](docs/cleanup/README.md) | |
