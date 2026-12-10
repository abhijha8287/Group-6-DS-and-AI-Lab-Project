# M6: Deployment and Reproducibility

Due 10 December 2026. Branch `abhishek-m6` (prepared by Abhishek Jha, AI-assisted). The main guide is the repository [README](../../README.md); this page maps the course checklist to where each item is covered and records how it was verified.

## Checklist mapping

| # | Checklist item | Where | Status |
|---|---|---|---|
| 1 | Description, key features, architecture diagram | README §1–2 | ✅ |
| 2 | Python/version, OS/hardware, virtual environment, dependencies | README §3–4; `requirements.txt` (standard library only), `requirements-voice.txt` (pinned) | ✅ |
| 3 | Environment variables, `.env.example`, API-key instructions | README §4 "Configuration and secrets"; [`.env.example`](../../.env.example); `scripts/approve_text_batch.py` for capped paid runs | ✅ |
| 4 | Dataset sources, access, format, preprocessing, sample data | README §5; [M2 report](../M2_dataset/report.md); all data is synthetic and committed | ✅ |
| 5 | Start the application, backend commands, example requests, expected outputs | README §6: offline demo, local JSON API (`scripts/serve_text_api.py`) with curl examples and responses, evaluation runner, voice | ✅ |
| 6 | Training, inference, checkpoints, runtime and outputs | README §6 ("Training: not applicable", inference commands, ~10 s/17 s per conversation); [notebook](../../notebooks/01_inference_walkthrough.ipynb) | ✅ |
| 7 | clone → setup → run → test; minimal example; verified on a clean setup | README §4 and §6 Quick start; `scripts/demo_offline.py`; clean-clone check below | ✅ (see evidence) |
| 8 | Deployment method, ports, endpoints, Dockerfile, hosting limits | README §7; [`Dockerfile`](../../Dockerfile), [`.dockerignore`](../../.dockerignore) | ✅ (no public hosting, reasons stated) |
| 9 | Evaluation dataset, metrics, reproduction steps, limitations | README §8–9; [M5 report](../Milestone-5/Milestone-5.md) | ✅ |
| 10 | Folder structure, key files | README §10 | ✅ |
| 11 | Common issues and fixes | README §11 (10 real issues met during the project) | ✅ |
| 12 | Team contributions | README §12; [WORKLOG](../../WORKLOG.md) | 🟡 Srijan's and Sarwar's M6 WORKLOG entries, final-report contribution rows and signatures pending |
| 13 | Known gaps and enhancements | README §13; [final report](../../final/report.md) | ✅ |

## What was added for M6

| File | Purpose |
|---|---|
| `scripts/demo_offline.py` | Minimal working example: one conversation end to end, no key, prints transcript, CRM changes and score |
| `scripts/serve_text_api.py` | Local JSON API (standard library): sessions, messages, CRM summary; offline oracle or a real agent |
| `scripts/approve_text_batch.py` | Registers one capped, approved paid batch in the cost ledger |
| `notebooks/01_inference_walkthrough.ipynb` + `scripts/build_notebook.py` | Executed inference notebook (built without Jupyter) |
| `Dockerfile`, `.dockerignore` | Image with the text pipeline, demo, API and tests; no secrets |
| `tests/test_m6_deployment.py` | Demo and API tests, including a provider failure returning 502 |
| `README.md`, `.env.example` | Rewritten as the deployment guide; variables reduced to the ones the code reads |

## Verification

| Check | Result |
|---|---|
| Offline test suite (macOS, Python 3.15.2) | 283 run, all pass, 7 skipped (voice/Node tools) |
| Docker image (`python:3.12-slim`, 373 MB) | Tests: 283 run, all pass, 8 skipped (adds `ffmpeg`); offline demo passes; API reachable on `127.0.0.1:8080` from the host |
| Clean clone (fresh `git clone` into an empty folder, new venv, README commands only) | See [`evidence/clean_setup.log`](evidence/clean_setup.log) |
| Real LLM through the API | Not re-run for M6: the OpenAI account had no credit on 6 Dec. The same agent code path is covered by the 180 paid M4 episodes and by offline tests with a scripted model |

Found and fixed while verifying: a speech test required `ffmpeg` without saying so (now skipped when it is missing, and listed in the README), and `.env.example` listed six variables the code never reads.

## Hosting decision

No public deployment: the agent needs a paid key, the CRM is an in-memory sandbox, and calling real people is out of scope. The Docker image and the local API are the supported deployment; a hosted demo would need authentication, a spending cap per visitor and a persistent store (listed as future work).
