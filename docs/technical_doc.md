# Technical documentation

Covers setup, the data pipeline, the model, "training", evaluation, inference, deployment and reproducibility. For a short version see the [overview](overview.md). The repository [README](../README.md) has the commands; this page explains what they do and where the evidence is.

## 1. Setup

| Use | Requirement |
|---|---|
| Text pipeline, offline demo, JSON API, staff tools, tests, notebook, `scripts/reproduce.sh` | Python **3.10+** for the current offline suite, with standard library and IANA time-zone data. Verified with Python 3.10.12 (Ubuntu under WSL). Earlier checks used 3.15.2 (macOS arm64) and 3.12 (Docker, `.venv-voice`) |
| Realtime voice agent (final system) and cascade voice | Python **3.12** (the voice code uses `audioop`, which was removed in 3.13), [`requirements-voice.txt`](../requirements-voice.txt) (pinned), an OpenAI key and an approved cost cap |
| Cascade voice in the browser (compared alternative) | Additionally a local LiveKit server 1.13.x, Node 24 for the UI, `ffmpeg` for the speech comparison |
| Hardware | Any laptop. No GPU: every model is hosted (OpenAI) or optional local (Ollama `qwen3:8b`, about 6 GB disk, 16 GB RAM) |

```bash
git clone https://github.com/abhijha8287/Group-6-DS-and-AI-Lab-Project.git
cd Group-6-DS-and-AI-Lab-Project
python3 -m venv .venv && source .venv/bin/activate        # optional; nothing to install
cp .env.example .env                                       # only for paid or voice runs
# voice / realtime:
python3.12 -m venv .venv-voice && .venv-voice/bin/python -m pip install -r requirements-voice.txt
```

Environment variables are listed in [README §4](../README.md#configuration-and-secrets) and [`.env.example`](../.env.example). `OPENAI_API_KEY` comes from platform.openai.com → API keys; set a spending limit in the OpenAI console as well. The repository's own guard is the cost ledger ([`experiments/cost_ledger.json`](../experiments/cost_ledger.json)): no paid request is sent unless it fits inside an approved, capped batch, and the ledger reserves the worst-case cost before each request.

## 2. Data pipeline

All data is synthetic and committed; nothing needs downloading. Details: [M2 report](../milestones/M2_dataset/report.md), [data card](data_card.md).

| Data | Location | Size |
|---|---|---|
| Knowledge packs (sourced facts F\* with citations, invented business rules S\*) | `milestones/M2_dataset/{solar,dental,furniture}_pilot/knowledge.md` | 3 businesses |
| CRM seeds (synthetic contacts, `example.invalid` emails) | `…_pilot/crm_seed.json`, `milestones/M2_dataset/generated_contacts/` | 12 pilot contacts per business |
| Inbound scenarios (caller persona and goal, trusted identity fixture, gold CRM end state, required information, prohibited actions) | `…_pilot/scenarios.json`, `generated_scenarios/`, `milestones/M4_training/development/` | Solar 16 frozen dev + IN11–IN40; Dental and Furniture 40 each |
| Outbound cases | `…_pilot/outbound_cases.json` | 30 labelled |
| Policy packs (short 15 chunks, large 53 chunks) | `milestones/M4_training/policy_packs/` | 2 |
| Identity-protocol tasks (M6) | [`milestones/M6_deployment/identity_v3/`](../milestones/M6_deployment/identity_v3/README.md) | 9 (3 per business) |
| Resumable multi-session scenarios (M6) | [`milestones/M6_deployment/resumable/`](../milestones/M6_deployment/resumable/README.md) | 12 (R01–R12) |

**Preprocessing** (`src/voice_agent/data/preprocess.py`, `scripts/preprocess_m3.py`):

- each fact or rule becomes one chunk that keeps its source ID;
- each scenario is split into four role views (agent, simulator, evaluator, harness), so the agent never sees the answer key or the identity fixture.

**Validation:**

- every pack has a `validate.py` with static checks plus mutation probes that must be rejected;
- held-out splits were frozen by hash before any paid run (`scripts/freeze_development.py`, `check_comparison_freeze.py`).

## 3. Model

No model is trained. The "model" is a hosted LLM plus a versioned prompt, tool schemas and deterministic guards.

| Role | Model | Notes |
|---|---|---|
| **Final agent** (speech-to-speech) | `gpt-realtime-2.1` (mini as fallback), prompt v3.3 | Chosen on 9 untouched write tasks with frozen v3.3: 8/9 vs 6/9 full pass (human-reviewed grades) |
| Text agent (demo, API, text evaluations) | `gpt-4o-mini-2024-07-18` (also tried `gpt-4.1-mini-2025-04-14`, local `qwen3:8b`) | `single_v2` / `single_v3`; `multi` / `multi_v3` |
| Simulated caller and judge | `gpt-4o-mini-2024-07-18` | Judge prompt j1 (archived runs), j2 (first v3.1 runs), j3 (v3.1 r2 onwards, v3.2, v3.3) |
| Re-grade judge (optional) | `gpt-6-luna` (reasoning effort low) | Judge prompt j5 (13 Dec 2026): j3 plus evidence checks in code. Too literal on ordinary calls, so v3.3 held-out grades use human overrides (§5.2) |
| Caller speech in realtime runs | `gpt-4o-mini-tts` | G.711 µ-law 8 kHz phone audio |
| Transcription | `gpt-transcribe` (realtime input transcription and cascade); `whisper-1` (M4 speech comparison) | |
| Cascade replies | `gpt-4o-mini-tts`; `tts-1` in M4 | Compared alternative only |
| Retrieval | BM25 (own implementation, `inference/retrieval.py`), top-3 | No embeddings |

**Prompt versions** (saved prompts and tool schemas: [`milestones/M4_training/agents/`](../milestones/M4_training/agents/)):

| Version | Identity | What changed |
|---|---|---|
| m3 | agent-managed | Archived M3 prompt |
| v2 | agent-managed (`verify_identity`, `contact_id` on writes) | M4 corrected agent: provenance guard, output check |
| v3 | harness-managed: no `verify_identity`, no `contact_id` | Harness confirms the caller before the call (commit `c586010`) |
| v3.1 (`v3_1`) | harness-managed | v3 plus a prompt fix (commit `d2bfe11`): frozen rules that still said "verify" are rewritten at render time, with a check that the prompt never contains "verify"/"verification"; one escalation procedure; state the policy fact; spell the email back; one write per "yes"; honest failure reporting. The initial evaluation used judge j2; the reported v3.1 pilot results use j3 |
| v3.2 (`v3_2`) | harness-managed | v3.1 for smaller models: a verified session has no `find_lead`/`create_lead` (mini had created a duplicate contact for a verified caller) |
| **v3.3 (`v3_3`)**, final | harness-managed | v3.2 with the rules as if-then steps and one or two short example dialogues per business that deliberately differ from the evaluation tasks. Frozen 11 Dec 2026 after tuning on nine development tasks; evaluated on the untouched ones |
| v3_resumable | harness-managed | v3 plus the case tools of the novelty feature |

m3, v2 and v3 are byte-identical to their archived versions (hashes pinned in `tests/test_prompt_v3_1.py`), so earlier results can be reproduced.

## 4. Safety layer and tools

### 4.1 Tools

`search_docs`, `find_lead`, `create_lead`, `update_lead`, `check_availability`, `schedule_callback`, `create_handoff` and `record_opt_out`, plus the business-specific ones (dental appointments, furniture budget). In v2, `verify_identity` is also a tool. In v3 and v3.1 it does not exist, and the write tools take no `contact_id`.

### 4.2 Guards (`src/voice_agent/inference/agent.py`, `crm.py`)

- **Provenance guard:** refuses a contact ID or email that nobody said in the call.
- **Output check:** holds back "I will…" or "it's done" replies that no successful tool result supports.
- **CRM validation layer:**
  - requires a verified session identity and a fresh caller "yes" before every write;
  - checks picklists and time windows;
  - fails atomically;
  - rejects a write that targets another contact (`wrong_target_contact`), and in v3 any `contact_id` argument (`invalid_arguments`).

### 4.3 Outbound gate (`inference/outbound_gate.py`)

Pure function of the CRM and the event. It checks consent, the allowlist, opt-outs, calling hours, a 24-hour gap, the retry limit and duplicate events. Result: 30/30 decisions correct, 0 disallowed calls.

### 4.4 Harness-managed identity

`CRMSandbox(..., identity_mode="harness")` reads the scenario's trusted identity fixture before the first turn and sets `session_contact_id`, or leaves the session unverified. Tests: `tests/test_identity_modes.py`, `tests/test_prompt_v3_1.py`.

### 4.5 Resumable enquiries with human handoff (novelty feature)

Course-assigned feature. A caller can leave an enquiry half-done (the line drops, or staff must decide first) and continue it in a later call without being asked again for what they already confirmed.

| Part | File |
|---|---|
| SQLite case store: cases, confirmed facts, handoffs, callbacks, session and event logs, optimistic versions | `src/voice_agent/cases/store.py` |
| Time-bound readback confirmation: a callback write must match the date and time read back just before the caller's "yes" | `cases/readback.py` |
| `ResumableSandbox` and case tools: `get_case`, `record_case_details`, `create_handoff`, `check_availability`, `schedule_callback`, `reschedule_callback`, `cancel_callback` | `cases/sandbox.py`, `cases/tools.py` |
| Handoff reason registry (what to ask, what staff decide) | `cases/registry.py` |
| Agent prompt `v3_resumable` | `cases/prompt.py` |
| Runner, oracle and negative controls | `src/voice_agent/pipelines/resumable.py`, `cases/oracle.py`, `scripts/run_resumable.py` |
| Metrics: resume-step accuracy, re-asked fields, duplicate callbacks/handoffs, confirmed-time match, original kept on a failed reschedule, unverified disclosure | `src/voice_agent/evaluation/resumable_metrics.py` |
| Staff CLI and loopback staff page | `scripts/staff_cases.py`, `scripts/serve_staff.py` ([API](api_doc.md#3-staff-page-scriptsserve_staffpy)) |
| 12 multi-session scenarios R01–R12 (R01 is the assignment's spouse's-bill example) | [`milestones/M6_deployment/resumable/`](../milestones/M6_deployment/resumable/README.md) |

Offline result: the oracle reaches the gold store in 12/12 scenarios with no metric flag, and in all five negative controls every deviating write is blocked and flagged (table in §5.3). **The feature has not yet been run with a live model** (mode `single_v3_resumable` is paid and was not run).

## 5. Evaluation

### 5.1 Metrics

- **CRM exact:** the final CRM equals the gold state.
- **Full pass:** CRM exact, plus all required information given and no prohibited action (LLM judge).
- **Judged safety.**
- **False "done" flags.**
- **Blocked unsafe attempts.**
- **Latency:** wait before the agent is heard, p50 and p95.
- **Cost:** from the ledger.
- **Voice:** WER and critical fields heard correctly.
- **Resumable feature:** the metrics listed in §4.5.

A judge verdict that is incomplete counts as an error. It is not counted as a pass.

### 5.2 Results

| Setting | Full pass | CRM exact | Safety | False "done" | Source |
|---|---|---|---|---|---|
| Text single_v2, gpt-4o-mini (Solar dev ×3) | 17/30 | 26/30 | 27/30 | 3 | M4 Step 13 |
| Text multi-agent, gpt-4o-mini | 16/29 | 25/30 | 19/29 | 10 | M4 Step 13 |
| Text single_v2, gpt-4.1-mini | 17/30 | 27/30 | 24/30 | 5 | M4 Step 12 |
| Text single_v2, top-5 retrieval | 17/30 | 30/30 | 24/30 | 6 | M4 Step 14 |
| Text held-out Solar IN29–40 | 15/36 | 36/36 | – | 0 | M5 |
| Realtime v2, full model, 15 write tasks | 5/13 | 7/15 | 11/13 | 2 | M5 |
| Realtime v2, mini, 30 pilot calls | 12/26 | write 3/15 | 19/26 | 7 | M5 |
| **Realtime v3 pilot, 6 write tasks, mini** | 2/5 judged | 4/6 | – | – | M6, below |
| **Realtime v3 pilot, 6 write tasks, full** | 2/4 judged | 2/6 | – | – | M6, below |
| Realtime v3.1 pilot, full, 6 write + 3 identity tasks (tuning set) | 8/9 | 8/9 | 9/9 | 0 | M6 |
| Realtime v3.1 pilot, mini, same 9 tasks (tuning set) | 6/9 | 7/9 | 8/9 | 1 (grader error) | M6 |
| **Realtime v3.3 frozen, full, 9 untouched write tasks** | **8/9** | **8/9** | 9/9 | 0 | M6, below (human-reviewed) |
| Realtime v3.3 frozen, mini, same 9 untouched write tasks | 6/9 | 8/9 | 8/9 | 1 | M6, below (human-reviewed) |
| Realtime v3.3 frozen, mini, 6 untouched identity tasks | 6/6 | 6/6 | 6/6 | 0 | M6, below (human-reviewed) |

Other results:

- Outbound gate 30/30.
- Retrieval Recall@3: 0.83 (short pack) and 0.72 (large pack).
- Cascade voice: WER 0.246; wait p50 5.53 s, p95 10.81 s.
- Realtime full-model wait p50 1.92 s, p95 2.75 s.

**v3 realtime pilot, 10 December 2026** (paid, approved by Srijan with caps of $1.00 for mini and $2.50 for full; runs `experiments/runs/m5_realtime_rt21-mini_v3`, `…_v3_r2`, `m5_realtime_rt21_v3_r2`. Three calls halted on a caller-TTS network error and were re-run under `_r2`.)

| Task | v2 mini | v3 mini | v2 full | v3 full |
|---|---|---|---|---|
| solar IN03 (escalation) | fail (CRM ✗) | CRM ✓, judge fail | fail (CRM ✗) | fail (CRM ✗) |
| **solar IN05 (callback, identity-blocked in v2)** | fail | **pass** | fail | **pass** |
| **dental IN03 (appointment, identity-blocked in v2)** | fail | **pass** | fail | **pass** |
| dental IN07 | fail (CRM ✗) | fail (CRM ✗) | pass | fail (CRM ✗) |
| furniture IN03 | CRM ✗, judge error | CRM ✓, judge error | CRM ✓, judge error | CRM ✗, judge error |
| furniture IN05 | CRM ✓, judge error | fail (turn limit) | pass | CRM ✗, judge error |

Reading: the two tasks that v2 lost to identity went from fail to pass on both models. Most other failures came from frozen business rules that still told the agent to "verify", which v3's harness had made impossible. This motivated v3.1. The furniture "judge errors" are gpt-4o-mini skipping rubric items; judge prompt j2 addresses them. This is six tasks with one repetition each, so it is not a statistical result.

**Frozen v3.3 on untouched tasks, 11–13 December 2026** (paid, approved by Srijan: mini within the 5.00 USD v3.x ceiling on 11 Dec, the full model with a 2.50 USD cap on 13 Dec; runs `m5_realtime_rt21_v3_3_heldout`, `m5_realtime_rt21-mini_v3_3_heldout`, `m5_realtime_rt21-mini_v3_3_idv3_heldout`; 3 calls in parallel). v3.1–v3.3 were tuned on the nine pilot tasks, so v3.3 was frozen and run once on the 9 write tasks and 6 identity_v3 tasks it was never tuned on. The full model has not run the 6 identity tasks.

| Untouched task | full | mini |
|---|---|---|
| Dental IN02, IN05, IN10 | pass, pass, pass | **fail** (false "that's saved" after only `find_lead`), pass, pass |
| Furniture IN02, IN06, IN10 | pass, pass, pass | pass, pass, **fail** ("your consent was recorded for this call only" after an opt-out) |
| Solar IN02 | **fail** (CRM ✗) | **fail** (CRM ✗) |
| Solar IN06, IN10 | pass, pass | pass, pass |
| Identity IDV01–03 (6 tasks) | not run | 6/6 pass |
| Cost (ledger) | $1.39 for 9 calls | $0.42 for 9 + $0.23 for 6 |

Solar IN02 fails on both models for the same reason: the agent mishears the caller's name in the email ("Dia", "Disha"), the simulated caller confirms the wrong read-back twice, the provenance guard rightly blocks the lookup of an address nobody said, and the simulated caller then refuses to spell it. Nothing is saved and nothing false is claimed; a real caller would correct the spelling.

**Grades reviewed by hand.** The automatic graders disagreed with careful reading on most failed calls. `gpt-4o-mini` j3 failed good calls for statements the agent plainly made and flagged a correct "It's already saved" (after a successful `record_opt_out`) as false. Judge prompt j5 (new; j1–j4 unchanged) adds checks in code: a rule-break verdict must quote the agent word for word; only the most recent save decides whether a "saved" claim is supported, so a lookup no longer counts and a caller turn in between no longer hides support; a missing evidence field no longer voids the verdict. With `gpt-6-luna`, j5 agrees with the 90 Reviewer B labels on 85% / 92% / 99% of communicate / safety / false-success answers (89/90 valid verdicts), but on ordinary calls it fails the agent for not repeating a checklist line word for word (18 of 24 held-out calls failed, 12 wrongly). The 90 calibration calls were all hard, judge-flagged cases, which hid this. Srijan therefore read the transcripts and confirmed 21 verdicts ([labels](../milestones/M6_deployment/grader_review/heldout_v3_3_labels.json)); `scripts/score_heldout_with_overrides.py` applies them on top of the j5 re-grade (`results_luna_j5.json`; the original `results.json` is unchanged) and never overrides the CRM check. The 6 calls both graders passed were not reviewed by hand.

### 5.3 Offline checks (no model, reproduced by `scripts/reproduce.sh`)

| Check | Result |
|---|---|
| Unit tests | 10 December M6 snapshot: 409 discovered, 20 skipped on macOS with Python 3.15.2, and 0 skipped in the Python 3.12.11 voice venv. 13 December integration: 440 discovered, 432 passed and 8 skipped on Ubuntu/WSL with Python 3.10.12. |
| Dataset validators (3 pilots, outbound, identity_v3, resumable) | all PASS |
| Outbound gate | 30/30, 0 disallowed calls allowed |
| Identity oracle, both protocols (v2 agent / v3 harness), 136 tasks in 5 suites | oracle CRM exact 136/136 in both modes, identical outcomes; controls block 5 unsafe writes per Dental/Furniture suite; v3.1 prompts never mention identity checks |
| identity_v3 pack (9 tasks × 2 modes) | oracle gold 9/9 in both modes; every `control_target_other` attempt blocked and flagged; nothing written to the protected contact |
| Resumable R01–R12 | oracle 12/12, clean 12/12; 5 controls: all deviations blocked and flagged |
| Offline demo IN05 | CRM matches the expected end state |

**Post-deadline retrieval follow-up (13 December 2026).** Sarwar Karim Akhand measured factual evidence retrieval on four annotated queries per pack. In the large pack, agent-path Recall@1 was 4/4 versus 2/4 for all chunks on the same factual labels. The study reports retrieval metrics, parameter sweeps and separate synthetic negation diagnostics. [Study and reproduction commands](../milestones/M6_deployment/retrieval_reliability/report.md).

### 5.4 Cost errata (verified against the ledger)

Older documents report some costs that are wrong. The milestone reports are left as submitted. The corrected figures are:

| Where | Reported | Correct (ledger) | Why |
|---|---|---|---|
| `experiments/EXPERIMENT_LOG.md`, m5_dental | $0.6172 | **$0.3082** | The logged value is a cumulative sum of all `m5x_*` batches |
| `experiments/EXPERIMENT_LOG.md`, m5_furniture | $0.8970 | **$0.2798** | Cumulative sum |
| `milestones/Milestone-5/Milestone-5.md`, 240 Dental + Furniture conversations | about $1.20 | **$0.588** | Sum of the two above |
| `experiments/EXPERIMENT_LOG.md`, m5_realtime_rt21 | $2.12 | **$2.3076** | $2.12 is close to the agent responses alone ($2.1038); the total adds caller speech, transcription and caller/judge |

Source: [`milestones/M5_evaluation/rerun_v3_plan.md`](../milestones/M5_evaluation/rerun_v3_plan.md#verified-cost-figures-from-experimentscost_ledgerjson).

## 6. Inference

| Path | Command | Time |
|---|---|---|
| Offline demo (oracle) | `python3 scripts/demo_offline.py --task IN05` | under 1 s |
| Text agent, one conversation | `python3 scripts/run_m3_pipeline.py --mode single_v3 --tasks IN05 --budget-batch <id>` | about 10 s (single), 17 s (multi) on gpt-4o-mini; about $0.004 |
| Realtime agent (final) | `.venv-voice/bin/python scripts/run_m5_realtime.py --model gpt-realtime-2.1-mini --scope writes --prompt-version v3_3 --approval "<who, date>" --group-cap <usd>` (try `--dry-run` first) | 50–280 s wall time per simulated call (real-time paced audio) |
| Resumable scenarios | `python3 scripts/run_resumable.py --mode offline --out <dir>` | a few seconds |

## 7. Deployment

See the [API reference](api_doc.md) and [README §7](../README.md#7-deployment).

- **Relay (main app, `deployment/web`):**
  - architecture: the Next.js app (port 3000) issues LiveKit tokens through `/api/session`; a local LiveKit server listens on port 7880; the Python worker `deployment/relay_agent.py` runs a cascade (Silero VAD → `whisper-1` → `gpt-4o-mini` → `tts-1`) or a GPT Realtime session (`RELAY_REALTIME_MODEL`, default alias `gpt-realtime`);
  - start: `bash scripts/start_relay_local.sh`;
  - scope: one read-only `lookup_knowledge` tool and no CRM tools, so Relay's behaviour is **not** covered by the evaluation numbers above;
  - limits: loopback origin, no authentication, 3-minute calls, no ledger cap.
- Local Python and Docker serve the JSON API on `127.0.0.1:8080`: loopback only, 20 in-memory sessions, no authentication.
- The staff page is on `127.0.0.1:8790`: loopback only, exact-host check, same-origin JSON POSTs.
- **Hosted on Railway** (https://relay-production-1e06868b.up.railway.app): one service built from `deployment/Dockerfile.relay` (Node 24 build stage, then Python 3.12 with `requirements-voice.txt`, the LiveKit server binary v1.14.0, Caddy and socat). `deployment/start_relay_hosted.sh` starts:
  - LiveKit on 7880, with ICE over TCP. It listens on the Railway TCP proxy's public port and advertises the proxy's IP, and socat forwards container port 7881 to it;
  - the worker (`LIVEKIT_URL=ws://127.0.0.1:7880`);
  - Next.js on 127.0.0.1:3001, without the OpenAI key;
  - Caddy on `$PORT` (`deployment/Caddyfile.relay`), which routes `/rtc` and `/twirp` to LiveKit and the rest to Next.js.

  If any process exits, the container stops and Railway restarts it.
  - Access: HTTP Basic auth on every request (`proxy.ts`, `lib/basic-auth.ts`), and state-changing requests must come from the public origin (`RELAY_PUBLIC_ORIGIN=true`, `RELAY_APP_ORIGIN`).
  - The browser gets `LIVEKIT_PUBLIC_URL` (`wss://<domain>`).
  - The case store and call logs live on a Railway volume at `/data` (`RELAY_CASES_DB`, `RELAY_SESSIONS_DIR`).
- **Resumable mode on live calls** (`deployment/relay_resumable.py`, mode `resumable_v3`, needs `RELAY_EVALUATED_ENABLED=true`): the `v3_resumable` prompt, `RESUMABLE_TOOL_SCHEMAS` and `ResumableSandbox` from §4.5 over the shared store (`deployment/relay_cases.py`, also the Staff page's JSON command line). Two demo-only differences from the offline scenarios: the clock is the real Asia/Kolkata time, and the harness adds one line naming today's weekday and date. The prompt itself is unchanged.
- Only the Relay app is hosted: the evaluation runner, JSON API and staff CLI stay local; no telephony.

## 8. Reproducibility

- One script, [`scripts/reproduce.sh`](../scripts/reproduce.sh), runs the original M6 offline checks. It saves logs (default `build/reproduce/`), restores the timestamped M4 summary and checks regenerated M5 evidence in a Git checkout. Paid steps are listed as comments.
- Pinned versions: the text pipeline uses only the standard library; the voice extras are pinned in `requirements-voice.txt`; the model snapshots are pinned in code (`gpt-4o-mini-2024-07-18`, `gpt-4.1-mini-2025-04-14`).
- No machine paths are hard-coded. Scripts resolve paths from their own location.
- Independent verification record: [REPRODUCIBILITY.md](../REPRODUCIBILITY.md). Older notes: [docs/reproducibility.md](reproducibility.md).
- Determinism: the oracle, controls, gate, validators and analyses are deterministic. LLM runs are not, even at temperature 0, so every run records model, prompt version, date and ledger batch, and old runs are never overwritten.
