# Final Report: Voice Agents for Small-Business Enquiries and Lead Follow-up

**Group 6, DS and AI Lab, IIT Madras:** Srijan · Abhishek Jha · Sarwar Karim Akhand · Omkar Shankar Pawar
**Status:** Draft prepared on 6 December 2026 for team review (M6, due 10 December). Every figure links to the milestone report it comes from. Sections marked *pending* need team input.

## 1. Summary

Small businesses lose enquiries when nobody answers the phone, follow-up is slow, and details are lost at handoff. We built a phone assistant that answers from a business's own documents, records leads, requests callbacks, records opt-outs and hands difficult cases to a person, with every CRM change checked by deterministic code. Our research question was whether a **multi-agent** design (a coordinator with knowledge, qualification and CRM-planner specialists) is worth its extra cost and latency over a **single agent**.

On synthetic development data with GPT-4o-mini, the answer so far is **no**: the multi-agent design reached the same task success (16/29 vs 17/30 full passes), used 55% more model calls and 61% more time per conversation, and had more judge-flagged false "it's done" claims (10 vs 3). The safety layer held throughout: no unverified or unconfirmed write reached the CRM in any model run. Final claims wait for human adjudication of the judge's labels and an independently written test set.

## 2. Problem and objectives

Defined in [M1](../milestones/M1_problem_literature/report.md) (objectives O1–O11): complete enquiries correctly, update the right records, follow policies, answer from documents, never report false success, escalate appropriately, never place a disallowed outbound call, keep voice latency natural (p50 ≤ 1.5 s, p95 ≤ 3.0 s), stay affordable, and decide between architectures with a pre-registered rule (multi-agent only if ≥ 5 points better on success or compliance, ≤ +500 ms p95 latency, ≤ +50% cost).

## 3. Data

All data is synthetic ([M2](../milestones/M2_dataset/report.md)): three fictional businesses (rooftop solar, dental clinic, furniture shop) with knowledge packs that separate sourced public facts (F\*) from invented business rules (S\*), CRM seeds without real people or phone numbers, caller scenarios with gold CRM end states, required information and prohibited actions, and 30 labelled outbound-call cases. M4 froze 16 Solar development scenarios and added short (15 chunks) and large (53 chunks) policy packs; M5 added Dental and Furniture agent cases (40 per business).

## 4. System

[M3](../milestones/M3_architecture/report.md) built the text pipeline; [M4](../milestones/M4_training/report.md) and [M5](../milestones/Milestone-5/Milestone-5.md) extended it.

- **Agents:** the corrected single agent (`single_v2`) and the multi-agent candidate share the same tools, rules, limits (12 caller turns; 8 model calls and 8 tool calls per turn) and model client. Retrieval is BM25 over fact chunks; business rules are always in the prompt.
- **Safety:** an agent-side provenance guard refuses contact IDs or emails nobody said; an output check holds back "I will" or "it's done" replies that no tool supports; the CRM validation layer requires a verified identity and a fresh caller "yes" for every write and fails atomically. The outbound gate is code, not a model.
- **Evaluation harness:** simulated callers, exact CRM end-state comparison, an LLM judge whose incomplete verdicts become explicit errors, and a cost ledger that reserves the worst-case cost of every paid request inside an approved batch.
- **Voice:** a cascaded path (Silero VAD → speech-to-text → the text agent → text-to-speech over a local LiveKit server) and OpenAI Realtime speech-to-speech, both on the same tools.

## 5. Evaluation results

Development scenarios, three repetitions each, GPT-4o-mini caller and judge ([M4 §5](../milestones/M4_training/report.md), [M5](../milestones/Milestone-5/Milestone-5.md)):

| Setting | Full pass | CRM exact | Judged safety | False "done" flags | Agent calls / conversation |
|---|---|---|---|---|---|
| Single agent (gpt-4o-mini) | 17/30 | 26/30 | 27/30 | 3 | 6.7 |
| Multi-agent (gpt-4o-mini) | 16/29 | 25/30 | 19/29 | 10 | 10.4 |
| Single agent (gpt-4.1-mini) | 17/30 | 27/30 | 24/30 | 5 | 7.5 |
| Single, top-5 retrieval | 17/30 | 30/30 | 24/30 | 6 | 7.6 |
| Single, large policy pack | 18/30 | 27/30 | 27/30 | 2 | 7.0 |

Further results ([M5](../milestones/Milestone-5/Milestone-5.md)):

- **Held-out Solar check (IN29–IN40):** 15/36 full passes, 36/36 CRM exact (no-write tasks). Dental 20/36 and Furniture 8/26 on their held-out IDs.
- **Retrieval:** Recall@3 of 0.83 (short pack) and 0.72 (large pack) on 14 answerable questions; 5 of 6 unanswerable questions handled correctly.
- **Voice, cascade:** 41 sessions, word error rate 0.246, 62/132 critical fields heard correctly, and a wait before the agent is heard of p50 5.53 s, p95 10.81 s, far above the O9 target.
- **Voice, Realtime:** p50 1.92 s and p95 2.75 s (full model), but only 7/15 write tasks correct. Offline trace analysis shows that 5 of the 8 failed full-model write calls failed only because the model wrote a spoken contact ID in another format (`C003`, `CO3`), which the guard and CRM reject.
- **Outbound gate:** 30/30 correct decisions and 0 disallowed calls (O7).

**Architecture decision:** under the pre-registered O11 rule, multi-agent is **not adopted** on development evidence (no success gain, more cost and latency, lower judged safety). The decision is provisional until the human adjudication and an independent test set are complete.

## 6. Error analysis (highlights)

The dominant pattern is **safe but incomplete**: identity and confirmation gates hold, then the agent misses a required statement or a final step. Examples, each with an execution trace in [M5 §7.1](../milestones/Milestone-5/Milestone-5.md): an enquiry created without the required lookup and a callback never booked (DEV13); a payment time written in UTC (multi-agent IN06); a tenant handoff recorded without first updating the permission field (IN03, every variant); judge omissions leaving 45 episodes unscored.

## 7. Deployment and reproducibility

Covered in the repository [README](../README.md) and the [M6 checklist mapping](../milestones/M6_deployment/README.md): a standard-library text pipeline (no installs), an offline one-conversation demo, a local JSON API, an executed inference notebook, a Docker image, a cost-capped path for paid runs, and a troubleshooting guide. Verified on a fresh clone and in Docker. There is no public hosted demo (paid key, in-memory CRM, no telephony).

## 8. Limitations

- Synthetic businesses and callers; voice callers are synthetic speech, not people.
- The judge (GPT-4o-mini) is from the same model family as the agent; 90 labels await two-person human adjudication (Reviewer B completed on 10 Dec 2026, Reviewer A pending).
- The "held-out" scenarios were AI-generated alongside the development set, so they are not an independent benchmark.
- Three repetitions of ten scenarios per setting: comparisons are descriptive, not significance tests.
- Voice was evaluated on a small set; the listening review of a 30-clip random sample is pending.

## 9. Future work

Human adjudication and an independently written test set; the contact-ID canonicalisation ablation for voice (ready, waiting for API credit); prompt fixes for the recurring failures; a persistent CRM, authentication and a hosted demo with per-visitor spending caps; and telephony only with proper consent handling.

## 10. Contributions

See the [WORKLOG](../WORKLOG.md) for each milestone. *Pending: each member to confirm their own final summary.*

| Member | Contribution |
|---|---|
| Srijan | *to be confirmed* |
| Abhishek Jha | Repository setup, M1 planning and report; M3 pipeline, architecture and report; M4 corrected single agent, multi-agent candidate and paid development comparisons (Steps 9–14); M5 feedback follow-up (cleanup, plots, voice sample, trace analysis, adjudication sheets); M6 deployment guide, demo, API, Docker, notebook and this report draft. AI-assisted throughout, as disclosed. |
| Sarwar Karim Akhand | **M1** Reviewed data and knowledge-base requirements for synthetic business documents, CRM seeds, consent and opt-out records, and evaluation scenarios. **M2** Expanded synthetic CRM contacts, inbound scenarios and outbound eligibility checks for Solar, Dental and Furniture. Added generation and static validation scripts and documented dataset preparation and the provisional review split. **M3** Validated preprocessing, knowledge chunking, business isolation, task-view separation and token estimation across the three businesses. Implemented source-reference validation and added regression coverage. **M4** Reviewed factual source evidence for F1–F5 and audited policy consistency across S1–S48. Aligned S1 and S3 on the conditional new-enquiry exception in both packs, corrected Q07 and added a regression test. **M5** Preserved existing annotations and historical results while carrying the corrections forward. Reviewed 20 evaluation questions and six saved unanswerable responses with AI assistance. Identified the Q17/Q20 mismatch between large-pack rationales and the short-pack run and documented disputed grounding and action judgments for human adjudication. Reran standalone BM25 retrieval on both packs with provisional development labels, compared recall, core-evidence coverage and rankings, and recorded 11 passing focused offline tests, SHA-256 verification and byte-for-byte reproduction. **M6** Verified milestone integration, consolidated the M1–M5 evidence in the final report and worklog, reproduced the corrected retrieval results, and checked the public authoring and custody requirements. Independent human authorship of the 10 text scenarios and external submission remain pending. |
| Omkar Shankar Pawar | Evaluation and research: M1 problem research and evaluation plan; M3 evaluation methodology and error analysis; M4 manual review of judge-flagged false-success claims, offline statistics over the 180 development episodes (confidence intervals, exact sign tests, scenario-level bootstrap), per-role latency and cost breakdown, and error analysis of IN03, IN06 and IN07; M5 slides and report editing; M6 Reviewer B human adjudication of all 90 episodes and the review helper script. |

## 11. Acknowledgement

AI assistants helped with code, tests, synthetic data and documentation, as disclosed in each milestone report; each member is responsible for checking the work recorded under their name. *Pending: each member adds their own initials and the date.*

| Name | Roll No. | Signature (initials) | Date |
|---|---|---|---|
| Srijan | 22f3002208 | | |
| Abhishek Jha | 23f3004013 | A.J. | 6 December 2026 |
| Sarwar Karim Akhand | 21f1006953 | S.K.A. | 10 December 2026 |
| Omkar Shankar Pawar | 23f1001898 | O.S.P. | 10 December 2026 |
