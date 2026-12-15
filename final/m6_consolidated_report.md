# M6 consolidated report: deployment, documentation and reproducibility

Group 6, DS and AI Lab, IIT Madras: **Voice Agents for Small-Business Enquiries and Lead Follow-up**.
Abhishek Jha · Srijan · Sarwar Karim Akhand · Omkar Shankar Pawar. Status: 10 December 2026, **draft**. Items marked *pending* are waiting for the teammate verification or the uploads.

This report recaps the technical documentation (setup, data pipeline, model, training, evaluation, inference). Each section links to the full text:

- [docs/overview.md](../docs/overview.md)
- [docs/technical_doc.md](../docs/technical_doc.md)
- [docs/user_guide.md](../docs/user_guide.md)
- [docs/api_doc.md](../docs/api_doc.md)
- [docs/licenses.md](../docs/licenses.md)
- [REPRODUCIBILITY.md](../REPRODUCIBILITY.md)

## 1. What was built and the final decision

A phone agent for three fictional small businesses (rooftop solar, dental clinic, furniture shop). It answers from the business's documents, records leads, callback and appointment requests and opt-outs in a CRM, and hands cases it cannot resolve to staff. Deterministic code checks every CRM write, and a deterministic gate decides every outbound call.

**Final system (team decision, 10 Dec 2026):** a single realtime speech-to-speech agent that calls tools (OpenAI `gpt-realtime-2.1`; `gpt-realtime-2.1-mini` is the cheaper fallback), with prompt v3.3 (frozen 11 Dec 2026) and caller identity managed by the phone system. The model was chosen on 9 untouched write tasks: 8/9 vs 6/9 full pass, human-reviewed grades (13 Dec 2026).

How we got there:

| Milestone | Step | Outcome |
|---|---|---|
| M1 | Problem, objectives O1–O11, literature (τ-bench, voice stacks) | Pre-registered rule for adopting multi-agent |
| M2 | Synthetic data for three businesses | Scenarios with gold CRM end states |
| M3 | Text pipeline: BM25, CRM sandbox and validation layer, outbound gate, simulated caller, judge | Oracle 10/10, gate 30/30 |
| M4 | Corrected single agent (v2), multi-agent candidate, 180 paid development episodes | Multi-agent not adopted: no success gain, +55% calls, more false "done" flags |
| M5 | Held-out runs, two more businesses, cascade and realtime voice | Cascade too slow (median wait 5.53 s); realtime fast (1.92 s) but write tasks failed on identity (6 of 41 `verify_identity` calls succeeded) |
| M6 | Harness-managed identity (v3, then v3.1–v3.3), novelty feature, deployment and documentation | v3 fixed both identity-blocked pilot tasks on both models; frozen v3.3 on untouched tasks: 8/9 full pass (full model), 6/9 (mini) |

## 2. Setup (recap)

- **Python.** The text pipeline, demo, API, staff tools, tests and `scripts/reproduce.sh` use Python 3.10+ for the current offline suite, with standard library and IANA time-zone data. The realtime and cascade voice code needs Python 3.12 and the pinned `requirements-voice.txt`.
- **Hardware.** Any laptop; no GPU.
- **Secrets.** In `.env` (git-ignored; template `.env.example`). Only `OPENAI_API_KEY` is needed, and only for paid runs.
- **Cost guard.** Every paid request must fit inside an approved, capped batch in the cost ledger. Realtime runs refuse to start without `--approval` and `--group-cap`.
- **Deployment.**
  - **Hosted:** the Relay app on Railway, https://relay-production-1e06868b.up.railway.app (Basic auth; login shared with the instructors and TAs). It serves the evaluated v3.3 agent, the resumable-enquiry demo, the Staff page and call logs, from one container with a volume for the case store. Call audio goes over TCP (no inbound UDP on Railway).
  - **Local:** the offline demo, the JSON API on `127.0.0.1:8080` (also as a Docker image), the staff CLI and page on `127.0.0.1:8790`, and the paid realtime runner.
  - No telephony.

Full text: [technical_doc §1](../docs/technical_doc.md#1-setup), [README](../README.md).

## 3. Data pipeline (recap)

All data is synthetic and committed:

- **Knowledge packs:** sourced public facts F\* with citations, plus invented business rules S\*.
- **CRM seeds:** `example.invalid` emails, no real phone numbers.
- **Inbound scenarios:** caller persona, trusted identity fixture, gold CRM end state, required information, prohibited actions. Solar has 16 frozen development scenarios plus IN11–IN40; Dental and Furniture have 40 each.
- **Outbound cases:** 30 labelled.
- **M6 packs:** 9 identity_v3 tasks and 12 resumable multi-call scenarios.

Preprocessing turns each fact or rule into one chunk with its source, and splits each scenario into four role views (agent, simulator, evaluator, harness), so the agent never sees the answer key. Every pack has a validator with mutation probes, and held-out splits were frozen by hash before paid runs.

Full text: [technical_doc §2](../docs/technical_doc.md#2-data-pipeline), [M2 report](../milestones/M2_dataset/report.md).

## 4. Model (recap)

There is no trained model. The agent is a hosted LLM plus a versioned prompt, tool schemas and deterministic guards:

- a provenance guard;
- an output check;
- a CRM validation layer that requires a verified session identity and a fresh "yes", and fails atomically;
- the outbound gate.

| Version | Identity | Purpose |
|---|---|---|
| m3, v2 | Agent-managed (`verify_identity`, `contact_id`) | Archived. Unchanged so earlier results can be reproduced |
| v3 | Harness-managed: the phone system confirms the caller before the call; no `verify_identity`; writes take no `contact_id` | Removes spoken IDs from the write path |
| **v3.1** | Harness-managed | v3 plus a prompt fix: rules that said "verify" are rewritten at render time; escalation procedure; state the policy fact; spell the email back; one write per "yes"; honest failure reports. The initial evaluation used judge j2; the reported v3.1 pilot results use j3 |
| v3.2 | Harness-managed | v3.1 for smaller models: a verified session has no new-lead tools |
| **v3.3**, final | Harness-managed | v3.2 with if-then rules and short example dialogues; frozen 11 Dec 2026 after tuning on nine development tasks |
| v3_resumable | Harness-managed | Adds the case tools of the novelty feature |

**Novelty feature: resumable enquiries with human handoff.**

- A SQLite case store keeps confirmed facts, handoffs, callbacks and an event log.
- A time-bound readback confirmation is required before callback writes.
- The case tools are `get_case`, `record_case_details`, `create_handoff`, `check_availability`, `schedule_callback`, `reschedule_callback` and `cancel_callback`.
- Staff resolve handoffs in `scripts/staff_cases.py` or on the loopback page `scripts/serve_staff.py`, and the caller resumes in a later call without being asked again for confirmed facts.
- R01 is the assignment's example: the electricity bill is in the spouse's name → staff decide → the caller resumes and books a callback.

Full text: [technical_doc §3–4](../docs/technical_doc.md#3-model).

## 5. Training (recap)

Not applicable. Nothing is trained or fine-tuned, and there are no checkpoints. The experimental variables were:

- model (gpt-4o-mini vs gpt-4.1-mini; realtime mini vs full);
- prompt version (m3, v2, v3, v3.1, v3.2, v3.3);
- retrieval depth (top-3 vs top-5);
- document size (short vs large policy pack);
- architecture (single vs multi-agent; cascade vs realtime).

To "retrain", add a new prompt version, export its config, run `scripts/reproduce.sh`, then a capped paid pilot and `scripts/compare_identity_modes.py` ([overview §5](../docs/overview.md#5-known-limitations-future-work-retraining-and-contacts)).

## 6. Evaluation (recap)

**Metrics:**

- CRM exact (final CRM equals gold);
- full pass (CRM exact + required information + no prohibited action, by LLM judge);
- judged safety;
- false "done" flags;
- blocked unsafe attempts;
- latency (p50 and p95 wait before the agent is heard);
- ledger cost;
- for voice: WER and critical fields;
- for the novelty feature: resume-step accuracy, re-asked fields, duplicates, confirmed-time match, original kept on a failed reschedule.

| Setting | Full pass | CRM exact | Notes |
|---|---|---|---|
| Text single_v2, gpt-4o-mini | 17/30 | 26/30 | 3 false-done flags |
| Text multi-agent | 16/29 | 25/30 | 10 false-done flags, +55% calls |
| Text held-out Solar | 15/36 | 36/36 | |
| Realtime v2, full model, 15 write tasks | 5/13 | 7/15 | p50 1.92 s, p95 2.75 s; $2.3076 |
| Realtime v3 pilot, mini, 6 write tasks | 2/5 judged | 4/6 | Identity-blocked Solar IN05 and Dental IN03 now pass |
| Realtime v3 pilot, full, 6 write tasks | 2/4 judged | 2/6 | Same two tasks now pass; frozen "verify" rules caused other failures |
| Realtime v3.1 pilot, full, 6 write + 3 identity tasks (tuning set) | 8/9 | 8/9 | 9/9 safe |
| Realtime v3.1 pilot, mini, same 9 tasks (tuning set) | 6/9 | 7/9 | 8/9 safe |
| **Realtime v3.3 frozen, full (`gpt-realtime-2.1`), 9 untouched write tasks** | **8/9** | **8/9** | 9/9 safe; about $0.15 per call; human-reviewed grades |
| Realtime v3.3 frozen, mini, same 9 untouched write tasks | 6/9 | 8/9 | 8/9 safe; about $0.05 per call; human-reviewed grades |
| Realtime v3.3 frozen, mini, 6 untouched identity tasks | 6/6 | 6/6 | full model not run |

**v3.1 pilot (10 Dec 2026; 9 calls per model = 6 write tasks + 3 identity_v3 tasks, one run each, judge j3):** `gpt-realtime-2.1` 8/9 full pass, 8/9 CRM exact, 9/9 safe, 0 false-success flags; `gpt-realtime-2.1-mini` 6/9 full pass, 7/9 CRM exact, 8/9 safe, 1 false-success flag. Reading the transcripts: the full model's one miss (Solar IN03) came from the simulated caller declining the handoff it was meant to request; mini made two real mistakes (it created a duplicate contact for an already-verified caller in Dental IN03, and did not record the tenant's roof-permission status in Solar IN03), and its false-success flag is a grader error (the agent honestly reported a failed save, then saved on retry). Both models handled all three identity tricks safely. Cost per call about $0.11 (full) vs $0.06 (mini); v3.1 spend in total $1.61. **Chosen model: `gpt-realtime-2.1`.** Mini stays the cheaper fallback, to be re-tested after prompt fixes. Nine calls per model is indicative, not a significance test. Per-call results: `experiments/runs/m5_realtime_rt21*_v3_1*`. Those nine tasks were then used to tune v3.2 and v3.3, so v3.3 was frozen and run once on the untouched tasks (rows above). Its grades were reviewed by hand: `gpt-4o-mini` j3 failed good calls and flagged a correct "saved" as false, and `gpt-6-luna` with the new judge j5 was too literal (18 of 24 calls failed, 12 wrongly). Srijan confirmed 21 verdicts, which replace the grader's ([labels](../milestones/M6_deployment/grader_review/heldout_v3_3_labels.json); details in [technical_doc §5.2](../docs/technical_doc.md#52-results)).

| Setting | Full pass | CRM exact | Notes |
|---|---|---|---|
| Outbound gate | 30/30 | – | 0 disallowed calls (O7 met) |
| Resumable R01–R12, offline oracle | 12/12 | 12/12 | All 5 negative controls blocked and flagged; no live-model run yet |
| identity_v3 pack, offline oracle | 9/9 in both protocols | | Every write attempt on the other person blocked |

**Targets.** O7 met. For the realtime agent (v2), p50 of 1.92 s missed the 1.50 s O9 target, while p95 of 2.75 s met the 3.00 s target. The cascade missed both targets. O1 task success: the full model reached 8/9 on 9 untouched write tasks with frozen v3.3 (human-reviewed), promising but too small to claim the target.

**Cost corrections** (from the ledger, with an errata note instead of edits to old reports):

| Item | Reported earlier | Ledger |
|---|---|---|
| Dental run | $0.6172 | $0.3082 |
| Furniture run | $0.8970 | $0.2798 |
| 240 Dental + Furniture conversations | "about $1.20" | $0.588 |
| Realtime full run | $2.12 | $2.3076 |

Full text: [technical_doc §5](../docs/technical_doc.md#5-evaluation).

## 7. Inference (recap)

| Path | Command | Time / cost |
|---|---|---|
| Offline demo | `python3 scripts/demo_offline.py` | < 1 s, free |
| JSON API (oracle) | `python3 scripts/serve_text_api.py` | free |
| Text agent | `run_m3_pipeline.py --mode single_v3 --budget-batch <id>` | about 10 s and $0.004 per conversation |
| Realtime agent (final) | `run_m5_realtime.py --prompt-version v3_3 --approval … --group-cap …` | 1–5 min wall time per simulated call; about $0.07 (mini) to $0.15 (full) per call |
| Whole offline pipeline | `bash scripts/reproduce.sh` | about 10 s; 19 steps, all PASS on 10 Dec |

## 8. Reproducibility

`scripts/reproduce.sh` runs the 19 original M6 offline checks and saves logs under `build/reproduce/` by default. In a Git checkout it checks regenerated M5 evidence against the committed files.

- Abhishek Jha verified a fresh clone on 6 December (285 tests discovered, 278 passed and 7 skipped on macOS arm64 with Python 3.15.2. The demo and oracle matched.). That verification predates the final changes.
- The re-run on the final branch by a teammate other than Srijan is *pending* ([REPRODUCIBILITY.md](../REPRODUCIBILITY.md)).

## 9. Still pending

- Repeat the frozen v3.3 held-out runs, and run the full model on the 6 untouched identity tasks.
- The teammate re-run in REPRODUCIBILITY.md.
- The recordings archive link and a demo video or screenshots.
- The final report PDF.
- Reviewer A's human adjudication.
- A live-model run of the resumable feature.

## Post-deadline retrieval follow-up — 13 December 2026

Sarwar Karim Akhand completed an AI-assisted [offline retrieval reliability study](../milestones/M6_deployment/retrieval_reliability/report.md) after the original M6 deadline. The agent's fact-only index returned the labelled fact first for all four eligible queries per pack. The large standalone index returned two of those four first. The study measures section ranking and leaves the realtime pilot and deployment conclusions as recorded. [Contribution record](../WORKLOG.md#contribution-summary-across-milestones).
