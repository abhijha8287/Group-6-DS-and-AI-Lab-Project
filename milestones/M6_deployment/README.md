# M6: Deployment and Reproducibility

Due 10 December 2026. Abhishek Jha prepared the first version on branch `abhishek-m6` (AI-assisted). Srijan updated it on branch `m6-identity-resumable` on 10 Dec (AI-assisted) for:

- the final system decision;
- harness-managed identity (v3, v3.1);
- the resumable-enquiry novelty feature;
- the new docs/ files;
- `scripts/reproduce.sh` and REPRODUCIBILITY.md.

The main guide is the repository [README](../../README.md). This page maps the course checklist to where each item is covered and says honestly what is still pending.

## Checklist mapping

### 1. Deployment

| Item | Where | Status |
|---|---|---|
| Deployment or local deployment with setup steps; reason for no hosting | README top ("Deployment and demo") and §7; [docs/overview §4](../../docs/overview.md#4-deployment) | ✅ local only (paid key, sandbox CRM, no telephony) |
| Main app: Relay voice workspace (Next.js + LiveKit + Python worker) | README top; [user guide §2](../../docs/user_guide.md#2-the-main-app-relay-voice-workspace); [deployment/web/README.md](../../deployment/web/README.md) | ✅ The start script and business presets are present on main. Relay's knowledge lookup is read-only. |
| Inputs and outputs with examples | [docs/api_doc.md](../../docs/api_doc.md) (real offline responses; Relay `/api/session` from code), README §6 | ✅ |
| Deployment link and quick start at the top of the README | README top | ✅ quick start. 🟡 Recordings link and demo video pending |
| Limitations (API key, cost, hardware) | README top and §11; [docs/overview §5](../../docs/overview.md#5-known-limitations-future-work-retraining-and-contacts) | ✅ |
| Screenshots or demo video | | ❌ pending |

### 2. README

| Item | Where | Status |
|---|---|---|
| Overview, key features, architecture diagram | README §1–2; [docs/overview.md](../../docs/overview.md) | ✅ |
| Results summary and whether targets were met | README §9 | ✅ v3 and v3.1 pilots recorded. v3.1 selected the full model (8/9 full pass) with mini as fallback (6/9). |
| Setup (Python, hardware, venv, requirements; pinned) | README §3–4; `requirements.txt` (standard library only); `requirements-voice.txt` (pinned, now includes `aiohttp`) | ✅ |
| Env vars, `.env.example`, API keys | README §4, [`.env.example`](../../.env.example), `deployment/web/.env.example` | ✅ |
| Dataset source, format, preprocessing, sample data | README §5; [technical_doc §2](../../docs/technical_doc.md#2-data-pipeline) | ✅ |
| How to run with sample inputs and outputs | README §6; [user guide](../../docs/user_guide.md) | ✅ |
| Training (none) and inference times | README §6; [technical_doc §6](../../docs/technical_doc.md#6-inference) | ✅ |
| Evaluation metrics and reproduction steps | README §8–9; [technical_doc §5](../../docs/technical_doc.md#5-evaluation) | ✅ |
| Deployment details (ports, endpoints, limits) | README §7; [docs/api_doc.md](../../docs/api_doc.md) | ✅ |
| Folder structure | README §10 (`deployment/app` marked legacy) | ✅ |
| Troubleshooting, limitations, future work | README §11, §13 | ✅ |

### 3. /docs folder

| Item | Where | Status |
|---|---|---|
| overview.md, technical_doc.md, user_guide.md, api_doc.md, licenses.md | [docs/](../../docs/overview.md) | ✅ (user guide screenshots pending) |
| Known limitations, future improvements, how to retrain, whom to contact | [docs/overview §5](../../docs/overview.md#5-known-limitations-future-work-retraining-and-contacts) | ✅ |

### 4. Reproducibility

| Item | Where | Status |
|---|---|---|
| Single script that runs the major steps in order | [`scripts/reproduce.sh`](../../scripts/reproduce.sh): 19 offline steps, all PASS on 10 Dec (Python 3.15.2 and 3.12.11) | ✅ |
| Pinned versions, no hard-coded paths | `requirements-voice.txt`; scripts resolve their own paths | ✅ |
| REPRODUCIBILITY.md: independent fresh-clone verification | [REPRODUCIBILITY.md](../../REPRODUCIBILITY.md) | 🟡 Abhishek's 6 Dec verification is recorded but predates v3, v3.1 and resumable; the re-run on the final branch by a teammate other than Srijan is **pending** |
| Clean .gitignore / .dockerignore, no secrets | `.gitignore` (adds `build/`), `.dockerignore` | ✅ |

### 5. Submission and 6. Final report

| Item | Where | Status |
|---|---|---|
| Consolidated report (recap of setup, data, model, training, evaluation, inference) | [final/m6_consolidated_report.md](../../final/m6_consolidated_report.md) | ✅ Draft includes the v3.1 results |
| Contribution log with a table across all milestones | [WORKLOG.md](../../WORKLOG.md#contribution-summary-across-milestones) | 🟡 Srijan's M6 entry remains a draft (hours to fill). Sarwar's original M6 work and dated follow-up are recorded. Some M2 details remain to confirm. |
| M6 submission acknowledgements | [Original M6 report](../Milestone-6/Milestone-6.md#11-acknowledgement) | ✅ All four are recorded. Sarwar Karim Akhand signed on 13 December 2026. |
| Final report (structure, citations, consistent numbers) | [final/report.md](../../final/report.md) | 🟡 Markdown includes the v3.1 results and all four final-report acknowledgements. The **PDF** is pending. |

## Still pending (summary)

1. A larger repeated v3.1 run to confirm the 9-call pilot per model.
2. The teammate (not Srijan) re-run of `scripts/reproduce.sh` on the final branch, recorded in REPRODUCIBILITY.md §2.
3. Upload of the recordings archive and its link (`RECORDINGS_LINK_PENDING`).
4. Demo video and screenshots (README, user guide).
5. The final report PDF and any outstanding personal contribution confirmations.
6. Reviewer A's adjudication and a live-model run of the resumable feature.

## What was added for M6

| File | Purpose | By |
|---|---|---|
| `scripts/demo_offline.py`, `scripts/serve_text_api.py`, `scripts/approve_text_batch.py` | Offline demo, local JSON API, capped paid batch | Abhishek |
| `notebooks/01_inference_walkthrough.ipynb`, `scripts/build_notebook.py` | Executed inference notebook | Abhishek |
| `Dockerfile`, `.dockerignore`, `tests/test_m6_deployment.py` | Image and deployment tests | Abhishek |
| Prompt v3 and v3.1, judge j2, `tests/test_identity_modes.py`, `tests/test_prompt_v3_1.py` | Harness-managed identity | Srijan |
| `src/voice_agent/cases/`, `scripts/staff_cases.py`, `scripts/serve_staff.py`, `scripts/run_resumable.py`, `resumable/` | Novelty feature: resumable enquiries with human handoff | Srijan |
| `identity_v3/`, `scripts/run_identity_v3_oracle.py`, `scripts/run_identity_oracle_check.py` | Identity-protocol tasks and oracle checks | Srijan |
| `docs/overview.md`, `technical_doc.md`, `user_guide.md`, `api_doc.md`, `licenses.md`; `scripts/reproduce.sh`; `REPRODUCIBILITY.md`; `final/m6_consolidated_report.md` | M6 documentation and reproducibility | Srijan |

## Verification

| Check | Result |
|---|---|
| `scripts/reproduce.sh`, 10 Dec, macOS arm64, Python 3.15.2 | 19/19 PASS; 409 tests, OK (20 skipped without the voice packages) |
| Same with `.venv-voice` (Python 3.12.11) | 19/19 PASS; 409 tests, OK (0 skipped) |
| Abhishek's clean clone, 6 Dec (branch `abhishek-m6`) | 285 discovered, 278 passed and 7 skipped on macOS arm64 with Python 3.15.2. Demo, API and oracle matched ([log](evidence/clean_setup.log)) |
| Docker image (`python:3.12-slim`), 6 Dec | Tests pass; demo passes; API reachable on `127.0.0.1:8080`. Not rebuilt after the M6 identity and resumable changes |
| Real LLM through the API | Not re-run for M6. The realtime v3 pilot (paid, 10 Dec) is recorded under `experiments/runs/m5_realtime_*_v3*` |

## Post-deadline retrieval follow-up — 13 December 2026

Sarwar Karim Akhand completed the AI-assisted [offline retrieval reliability study](retrieval_reliability/report.md) after the original M6 deadline. It replays BM25 on four fact-labelled questions per pack, compares 25 parameter settings, and reports separate negation diagnostics. It records machine-readable rankings and two byte-identical runs. [Reproduction and verification history](../../REPRODUCIBILITY.md).

## Hosting decision

No public deployment. The agent needs a paid key, the CRM is a sandbox, and calling real people is out of scope. The local Relay app, the Docker image and the local API are the supported deployments. A hosted demo would need authentication, a spending cap per visitor and a persistent store (future work).
