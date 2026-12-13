# Project overview

Group 6, DS and AI Lab, IIT Madras: **Voice Agents for Small-Business Enquiries and Lead Follow-up**.
Team: Abhishek Jha, Srijan, Sarwar Karim Akhand, Omkar Shankar Pawar.

Other documents: [technical documentation](technical_doc.md) · [user guide](user_guide.md) · [API reference](api_doc.md) · [licenses and references](licenses.md) · [repository README](../README.md).

## 1. Objective

Small businesses lose enquiries when nobody answers the phone, when follow-up is slow, and when details are lost at handoff. We built a phone agent for three fictional businesses (SunGrid rooftop solar, BrightSmile dental clinic, UrbanNest furniture shop). It:

- answers questions from the business's own documents;
- records new leads, callback and appointment requests and opt-outs in a CRM. Deterministic code checks every change; the model never decides on its own whether a write is allowed;
- hands cases it cannot resolve to a human, and (novelty feature) lets the caller **resume** the enquiry in a later call after staff have decided;
- only places outbound follow-up calls that a deterministic gate allows (consent, calling hours, retry limits).

The measurable objectives O1–O11 are defined in [M1 §5](../milestones/M1_problem_literature/report.md#5-measurable-objectives). The research question was whether a multi-agent design is worth its extra cost and latency compared with a single agent.

## 2. Final system (team decision, 10 December 2026)

The final system is **one realtime speech-to-speech agent that calls tools**: OpenAI `gpt-realtime-2.1` with `gpt-realtime-2.1-mini` as the fallback, run by [`scripts/run_m5_realtime.py`](../scripts/run_m5_realtime.py) with prompt version **v3.1** and harness-managed caller identity.

**Chosen model: `gpt-realtime-2.1`.** **v3.1 pilot (10 Dec 2026; 9 calls per model = 6 write tasks + 3 identity_v3 tasks, one run each, judge j3):** `gpt-realtime-2.1` 8/9 full pass, 8/9 CRM exact, 9/9 safe, 0 false-success flags; `gpt-realtime-2.1-mini` 6/9 full pass, 7/9 CRM exact, 8/9 safe, 1 false-success flag. Reading the transcripts: the full model's one miss (Solar IN03) came from the simulated caller declining the handoff it was meant to request; mini made two real mistakes (it created a duplicate contact for an already-verified caller in Dental IN03, and did not record the tenant's roof-permission status in Solar IN03), and its false-success flag is a grader error (the agent honestly reported a failed save, then saved on retry). Both models handled all three identity tricks safely. Cost per call about $0.11 (full) vs $0.06 (mini); v3.1 spend in total $1.61. **Chosen model: `gpt-realtime-2.1`.** Mini stays the cheaper fallback, to be re-tested after prompt fixes. Nine calls per model is indicative, not a significance test. Per-call results: `experiments/runs/m5_realtime_rt21*_v3_1*`.

Alternatives we compared and set aside:

| Alternative | Where evaluated | Why it was set aside |
|---|---|---|
| Multi-agent (coordinator + knowledge, qualification and CRM-planner specialists) | M4 Step 13, text | No success gain (16/29 vs 17/30 full passes), 55% more model calls, a slower median conversation (17.1 s vs 10.7 s) and more false "it's done" flags (10 vs 3) |
| Cascade voice (speech-to-text → text agent → text-to-speech over LiveKit) | M4/M5, 41 sessions | Median wait before the agent is heard was 5.53 s (p95 10.81 s), far above the O9 target (p50 ≤ 1.5 s, p95 ≤ 3.0 s); word error rate 0.246 |
| Agent-managed identity (prompt v2: the agent hears and passes a contact ID and email) | M5 Realtime | Most realtime write failures came from identity: only 6 of 41 `verify_identity` calls succeeded in the saved M5 realtime runs |

The text single agent (`single_v2`/`single_v3`) is still in the repository. It runs the offline demo, the local JSON API and all the text evaluations, and it uses the same tools, CRM validation layer and outbound gate as the realtime agent.

**Post-deadline evaluation, 13 December 2026.** Sarwar Karim Akhand's [offline BM25 study](../milestones/M6_deployment/retrieval_reliability/report.md) compares the fact-only retrieval path with the standalone M5 index on four fact-labelled queries per pack. It measures ranked evidence for fixed queries.

## 3. Final architecture

```mermaid
flowchart LR
    P["Phone system / harness<br/>confirms the caller<br/>before the call"] -->|"session_contact_id<br/>(or unverified)"| S
    C["Caller (speech)"] <-->|"audio"| RT["Realtime agent<br/>gpt-realtime-2.1(-mini)<br/>prompt v3.1"]
    RT -->|"search_docs"| R[("BM25 index<br/>business facts")]
    RT -->|"tool call<br/>(no contact_id)"| G["Agent-side guards<br/>provenance · output check"]
    G --> S["CRM validation layer<br/>session identity · fresh 'yes'<br/>picklists · atomic"]
    S -->|"allowed write"| D[("CRM sandbox")]
    RT -->|"case tools"| K[("Case store (SQLite)<br/>facts · handoffs · callbacks")]
    K <--> ST["Staff CLI / staff page<br/>resolve handoffs"]
    Q["Follow-up events"] --> O{"Outbound gate<br/>(code, no LLM)"}
    D -.-> O
```

- **Harness-managed identity (v3, v3.1).** The phone system confirms who is calling *before* the call, from a trusted fixture (in production this would be caller ID plus a one-time code). The agent has no `verify_identity` tool, and the write tools take no `contact_id`, so the agent cannot act on someone else's record by saying a different ID. An unverified caller can still ask questions and leave a new enquiry. Versions m3 and v2 are kept unchanged so earlier results can be reproduced.
- **v3.1** keeps v3's protocol and fixes the prompt. The frozen knowledge-pack rules that still said "verify" are rewritten when the prompt is built. v3.1 also adds one escalation procedure, has the agent state the governing policy fact, spell an email back, ask for one "yes" per write and report failures honestly. The judge prompt j2 (used with v3.1 only) fixes the furniture judge errors.
- **Resumable enquiries with human handoff** (the course-assigned novelty feature): see the [technical documentation §4.5](technical_doc.md#45-resumable-enquiries-with-human-handoff-novelty-feature).
- The guards, validation layer, readback checks and outbound gate are plain code that can only refuse, never grant.

Architecture history: [M3 report §2](../milestones/M3_architecture/report.md#2-model-architecture), [M4 report](../milestones/M4_training/report.md), [M5 report](../milestones/Milestone-5/Milestone-5.md).

## 4. Deployment

There is **no public hosted demo**. The agent needs a paid OpenAI key with a spending cap, the CRM is a resettable sandbox, and calling real people is out of scope (no telephony, no real numbers). Supported deployments, all local:

| What | Command | Key? |
|---|---|---|
| **Relay voice workspace (main app):** Next.js app, LiveKit, Python worker `deployment/relay_agent.py`; cascade or GPT Realtime engine; read-only knowledge tool, no CRM tools | `bash scripts/start_relay_local.sh` → `http://127.0.0.1:3000` (configure-only: `npm run dev` in `deployment/web`) | Yes, for calls |
| Offline one-conversation demo | `python3 scripts/demo_offline.py` | No |
| Local JSON API (text agent) | `python3 scripts/serve_text_api.py` → `http://127.0.0.1:8080` | No (oracle agent); yes for a real model |
| Docker image of the API | `docker build -t group6-voice-agent .` | No (oracle agent) |
| Staff CLI and staff page (handoff queue) | `python3 scripts/staff_cases.py …`, `python3 scripts/serve_staff.py` → `http://127.0.0.1:8790` | No |
| Realtime voice agent (final system) | `.venv-voice/bin/python scripts/run_m5_realtime.py --prompt-version v3_1 …` | Yes, and an approved cost cap |
| Whole offline pipeline | `bash scripts/reproduce.sh` | No |

`scripts/start_relay_local.sh` starts the whole Relay stack locally; the business presets are in `deployment/web/lib/business-presets.ts`. Setup: [`deployment/web/README.md`](../deployment/web/README.md).

Recordings of the evaluated calls: *pending upload*. <!-- TODO recordings link --> Link: `RECORDINGS_LINK_PENDING`.

## 5. Known limitations, future work, retraining and contacts

**Limitations**

- All businesses, callers and CRM records are synthetic. Voice callers are synthetic speech, not people.
- The judge (gpt-4o-mini) is from the same model family as the agent. Human adjudication of 90 labels is half done (Reviewer B done, Reviewer A pending).
- The "held-out" scenarios were generated together with the development set, so they are not an independent benchmark.
- Small samples: realtime pilots cover 6 write tasks per model, and comparisons are descriptive.
- The resumable-enquiry feature has only been checked offline (oracle and negative controls), not with a live model.
- Running the final system costs money (OpenAI Realtime). The v2 full-model run of 15 write calls cost $2.3076.

**Future work:** human-written test set; finish the human adjudication and the listening review; run v3.1 on all write tasks and on the identity_v3 pack; run the resumable feature with a live model; persistent CRM, authentication and telephony with real consent handling.

**How to "retrain" the system.** No model weights are trained. Behaviour changes through prompt versions and configuration:

1. Add a prompt version next to `src/voice_agent/inference/prompt_v3_1.py` (never edit an old one: the tests pin the hashes of m3/v2/v3).
2. Export and save its config with `python3 scripts/export_agent_configs.py` (saved under `milestones/M4_training/agents/`).
3. Run the offline checks (`bash scripts/reproduce.sh`), then a small capped paid pilot (`run_m5_realtime.py --prompt-version <new> --dry-run` first), and compare with `scripts/compare_identity_modes.py`.
4. Business knowledge changes go into the knowledge packs under `milestones/M2_dataset/*_pilot/knowledge.md` (validated by each pack's `validate.py`).

**Contacts:** raise a GitHub issue on the repository, or contact the team members listed in the [README](../README.md#12-contributions). Each person's area of responsibility is in [WORKLOG.md](../WORKLOG.md).
