# Demo

There is no public hosted demo: the agent needs a paid key, the CRM is an in-memory sandbox, and real calls are out of scope. Everything below runs locally; see the [README](../README.md) and the [user guide](../docs/user_guide.md).

| Demo | Command | Key needed? |
|---|---|---|
| **Relay voice workspace (main app):** configure a business assistant and talk to it by microphone | `bash scripts/start_relay_local.sh` → `http://127.0.0.1:3000` ([setup](../deployment/web/README.md)). The script is in commit `9f44a9a` on branch `srijan-m5`, not yet merged | Yes for calls (paid); no for configuring only |
| One full conversation with CRM changes and score | `python3 scripts/demo_offline.py --task IN05` | No |
| Local JSON API (try it with curl) | `python3 scripts/serve_text_api.py` → `http://127.0.0.1:8080` | No (oracle agent) |
| Same, in Docker | `docker build -t group6-voice-agent . && docker run --rm -p 127.0.0.1:8080:8080 group6-voice-agent` | No |
| Staff handoff queue (resumable enquiries) | `python3 scripts/staff_cases.py init && python3 scripts/serve_staff.py` → `http://127.0.0.1:8790` | No |
| Resumable enquiries, all 12 scenarios | `python3 scripts/run_resumable.py --mode offline --out build/resumable` | No |
| Inference walkthrough with outputs | [`notebooks/01_inference_walkthrough.ipynb`](../notebooks/01_inference_walkthrough.ipynb) | No |
| Evaluated realtime CRM agent (simulated callers) | `.venv-voice/bin/python scripts/run_m5_realtime.py --prompt-version v3_1 --dry-run …` | Yes (approved cap) |

- **Recordings** of the evaluated calls: *pending upload* (the archive exists locally; recordings are not in git). <!-- TODO recordings link --> Link: `RECORDINGS_LINK_PENDING`
- **Video walkthrough:** *pending*. <!-- TODO demo video link -->
