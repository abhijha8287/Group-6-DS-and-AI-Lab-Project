# Licenses and references

## 1. This repository

Code, synthetic data and documentation: **MIT License**, © 2026 Group 6, DS and AI Lab, IIT Madras ([LICENSE](../LICENSE)).

## 2. Data

All data is **synthetic** and written for this project. Nothing comes from real customers:

- the businesses (SunGrid Rooftop Solar, BrightSmile Dental, UrbanNest Furniture) are fictional;
- contacts are invented names with `example.invalid` emails (a reserved domain);
- there are no real phone numbers;
- the voice callers are synthetic speech from `gpt-4o-mini-tts`.

The knowledge packs separate:

- **F\* (sourced facts):** short facts paraphrased from public web pages, each with its citation in the pack. Sources used:
  - solarsquare.in (home page, cancellation policy; the subsidy page returned 404 and is not used as evidence);
  - toothmate.co.in (home page, refund policy);
  - ikea.com/in (customer-service FAQ, return policy).

  Only short factual statements are used, as background for the fictional businesses. No page text or images are redistributed. A formal source-rights review was listed as pending in M2 and was not done.
- **S\* (business rules):** invented by the team.

Recordings of the simulated calls are not in git (`.gitignore` excludes `recordings*/`). They will be shared as an archive. <!-- TODO recordings link --> Link: *pending upload*.

## 3. Models and services

All models are used through their providers' APIs under the providers' terms. No weights are redistributed and none were fine-tuned.

| Model / service | Provider | Use | Terms |
|---|---|---|---|
| `gpt-realtime-2.1`, `gpt-realtime-2.1-mini` | OpenAI | Final speech-to-speech agent | OpenAI API terms and usage policies |
| `gpt-realtime` (alias; Relay default, `RELAY_REALTIME_MODEL`) | OpenAI | Relay app, realtime engine | OpenAI API terms |
| `gpt-4o-mini-2024-07-18` | OpenAI | Text agent, simulated caller, judge | OpenAI API terms |
| `gpt-4.1-mini-2025-04-14` | OpenAI | M4 model comparison | OpenAI API terms |
| `gpt-4o-mini-tts`, `tts-1` | OpenAI | Caller speech; cascade replies | OpenAI API terms (disclose that the voice is AI-generated) |
| `gpt-transcribe`, `whisper-1` | OpenAI | Speech-to-text | OpenAI API terms |
| `qwen3:8b` via Ollama | Alibaba Qwen (Apache 2.0); Ollama (MIT) | M3 local verification run | Apache 2.0 |
| Silero VAD (via `livekit-plugins-silero`) | Silero | Voice activity detection in the cascade | MIT |
| Gemma (planned M4 pilot via OpenRouter) | Google | Prepared, **not run** | Gemma terms |

## 4. Software dependencies

The text pipeline uses the Python standard library only (PSF License).

| Package (pinned) | License | Where |
|---|---|---|
| `livekit-agents==1.8.13`, `livekit-plugins-openai==1.8.13`, `livekit-plugins-silero==1.8.13` | Apache 2.0 | `requirements-voice.txt` |
| `aiohttp==3.14.5` | Apache 2.0 | `requirements-voice.txt` |
| LiveKit server 1.13.x (binary, not vendored) | Apache 2.0 | Local voice server |
| `livekit-client`, `@livekit/components-react`, `livekit-server-sdk` | Apache 2.0 | `deployment/app`, `deployment/web` |
| React, React DOM, Next.js, Vite, TypeScript, lucide-react | MIT (TypeScript: Apache 2.0; lucide: ISC) | `deployment/app`, `deployment/web` |
| `python:3.12-slim` Docker base image | PSF and Debian package licenses | `Dockerfile` |

## 5. References

The literature review is in [M1 §3](../milestones/M1_problem_literature/report.md), and the [final report](../final/report.md#references) lists all references. The main ones that shaped the design:

- Yao et al., *τ-bench: A Benchmark for Tool-Agent-User Interaction in Real-World Domains* (2024), and the τ²/voice variants: the role-separated simulated caller, gold database end state and pass^k ([alignment notes](../milestones/M2_dataset/TAU_VOICE_ALIGNMENT.md)).
- Robertson and Zaragoza, *The Probabilistic Relevance Framework: BM25 and Beyond* (2009): retrieval.
- OpenAI Realtime API documentation: the speech-to-speech agent and semantic VAD.
- LiveKit Agents documentation: the cascade voice pipeline.
