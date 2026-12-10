# Demo

There is no public hosted demo (the agent needs a paid key, the CRM is an in-memory sandbox, and real calls are out of scope). Everything below runs locally; see the [README](../README.md).

| Demo | Command | Key needed? |
|---|---|---|
| One full conversation with CRM changes and score | `python3 scripts/demo_offline.py --task IN05` | No |
| The validation layer blocking unsafe writes | `python3 scripts/demo_safety.py` | No |
| **Browser page**: talk to the agent (type or speak), see tool calls and the CRM live | `python3 scripts/serve_text_api.py` → open `http://127.0.0.1:8080/` | No (scripted agent); yes for the real agent |
| Local JSON API (try it with curl) | `python3 scripts/serve_text_api.py` → `http://127.0.0.1:8080` | No (oracle agent) |
| Same, in Docker | `docker build -t group6-voice-agent . && docker run --rm -p 127.0.0.1:8080:8080 group6-voice-agent` | No |
| Inference walkthrough with outputs | [`notebooks/01_inference_walkthrough.ipynb`](../notebooks/01_inference_walkthrough.ipynb) | No |
| Real text agent over the API | `python3 scripts/serve_text_api.py --agent single_v2 --budget-batch <id>` | Yes (capped) |
| Browser voice agent | [`deployment/README.md`](../deployment/README.md) | Yes |

Presentation demo, step by step: [`demo_script.md`](demo_script.md). Slides: [`slides.pdf`](slides.pdf) ([`slides.pptx`](slides.pptx)).

Recorded voice calls (cascade and Realtime, about 460 MB) are kept locally and not in git; the demo plays `recordings/m5_realtime/rt21/furniture_IN05/conversation.wav`. Ask Abhishek or Srijan for a copy.
