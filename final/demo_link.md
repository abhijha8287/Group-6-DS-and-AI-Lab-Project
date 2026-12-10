# Demo

There is no public hosted demo (the agent needs a paid key, the CRM is an in-memory sandbox, and real calls are out of scope). Everything below runs locally; see the [README](../README.md).

| Demo | Command | Key needed? |
|---|---|---|
| One full conversation with CRM changes and score | `python3 scripts/demo_offline.py --task IN05` | No |
| Local JSON API (try it with curl) | `python3 scripts/serve_text_api.py` → `http://127.0.0.1:8080` | No (oracle agent) |
| Same, in Docker | `docker build -t group6-voice-agent . && docker run --rm -p 127.0.0.1:8080:8080 group6-voice-agent` | No |
| Inference walkthrough with outputs | [`notebooks/01_inference_walkthrough.ipynb`](../notebooks/01_inference_walkthrough.ipynb) | No |
| Real text agent over the API | `python3 scripts/serve_text_api.py --agent single_v2 --budget-batch <id>` | Yes (capped) |
| Browser voice agent | [`deployment/README.md`](../deployment/README.md) | Yes |

Recorded calls and a video walkthrough: *pending (recordings are on Srijan's machine).*
