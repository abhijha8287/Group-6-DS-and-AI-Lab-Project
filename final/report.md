# Final Report: Voice Agents for Small-Business Enquiries and Lead Follow-up

**Group 6, DS and AI Lab, IIT Madras**

| Name | Roll No. |
|---|---|
| Srijan | 22f3002208 |
| Abhishek Jha | 23f3004013 |
| Sarwar Karim Akhand | 21f1006953 |
| Omkar Shankar Pawar | 23f1001898 |

Repository: https://github.com/abhijha8287/Group-6-DS-and-AI-Lab-Project

**Status:** draft. Abhishek Jha started it on 6 December 2026; it was updated on 10 December 2026 with the final system decision, harness-managed identity (v3, v3.1) and the resumable-enquiry feature, and on 13 December 2026 with the frozen prompt v3.3 evaluated on untouched tasks and the human review of its grades. The PDF is not built yet. <!-- TODO build PDF into final/ or Reports/ --> Every figure links to the document it comes from, and the figures match the [README](../README.md) and [docs/](../docs/overview.md).

## Abstract

Small businesses lose enquiries to unanswered calls, slow follow-up and details lost at handoff. We built and evaluated a voice agent for three fictional businesses (rooftop solar, dental clinic, furniture shop). It answers from the business's documents, records leads, callbacks, appointments and opt-outs in a CRM, and hands hard cases to people. Deterministic code checks every CRM write, and a code-only gate decides every outbound call. We evaluated with simulated callers, exact CRM end-state scoring and an LLM judge.

On synthetic development data, a multi-agent design gave no success gain over a single agent (16/29 vs 17/30 full passes) and used 55% more model calls, so it was not adopted. A cascaded voice pipeline was too slow (median 5.53 s before the agent was heard). A realtime speech-to-speech agent was much faster (p50 1.92 s, missing the 1.50 s O9 target; p95 2.75 s, meeting the 3.00 s target), but most of its write tasks failed because it had to hear and pass on a contact ID and email: only 6 of 41 identity checks succeeded. We therefore moved identity to the phone system (prompt v3). In a small pilot this turned both identity-blocked tasks from fail to pass on both realtime models. The remaining failures, caused by business rules that still asked the agent to verify identity, led to prompt v3.1, tuned further into v3.2 and v3.3 on nine development tasks. Frozen v3.3, run once on 9 write tasks it was never tuned on, reached 8/9 full passes with `gpt-realtime-2.1` and 6/9 with the mini model (grades reviewed by hand, because the automatic graders were unreliable), so the full model was chosen. We also added the course-assigned novelty feature, resumable enquiries with human handoff, which passes all 12 offline scenarios with every unsafe deviation blocked. The final system is a single realtime tool-calling agent.

## 1. Introduction

Problem, scope and the objectives O1–O11 are defined in [M1](../milestones/M1_problem_literature/report.md). The objectives are to:

- complete enquiries correctly and update the right records;
- follow policies and answer from documents;
- never report false success, and escalate appropriately;
- never place a disallowed outbound call;
- keep voice latency natural (p50 ≤ 1.5 s, p95 ≤ 3.0 s) and stay affordable;
- decide between architectures with a rule fixed in advance: multi-agent only if it is ≥ 5 points better on success or compliance, adds ≤ 500 ms p95 latency and ≤ 50% cost.

Research question: is a multi-agent design worth its extra cost and latency compared with a single agent? A second question appeared during the project: which voice architecture can do CRM writes safely and fast enough?

## 2. Literature review (M1)

Summary of [M1 §7](../milestones/M1_problem_literature/report.md#7-literature-review-and-existing-solutions):

- **Task-oriented dialogue datasets** (MultiWOZ [1], SGD [2], SpokenWOZ [3]) score slot mentions, not database side effects. SpokenWOZ shows large drops from ASR errors.
- **τ-bench [4] and τ²-bench [5]** gave us the evaluation method: a simulated user, a gold database end state and pass^k.
- **Tool use** follows ReAct [6] and function calling [7, 8].
- **Grounding** uses retrieval [10]. LLM-as-judge [12] needs validation, so we treat incomplete verdicts as errors.
- **Multi-agent.** Frameworks such as AutoGen [14] and MetaGPT [15] exist. Practitioner reports [16–18] and failure studies [19] warned that coordination overhead often outweighs specialisation, which our M4 result confirms.
- **Voice.** Cascaded pipelines (Whisper [20], LiveKit [24]) give control over tool calls but add latency. End-to-end speech models (Moshi [21]) are fast but harder to constrain. OpenAI's realtime models offered both tool calls and low latency, which is why we tested them in M5.
- **Regulation.** Outbound calling needs consent and calling-hour rules [22], so these are enforced by code.

Gap: no public benchmark combines voice, business-policy grounding and stateful CRM writes with a verifiable end state.

## 3. Dataset and methodology (M2–M3)

**Data** ([M2](../milestones/M2_dataset/report.md)). Everything is synthetic:

- three fictional businesses;
- knowledge packs that separate sourced public facts (F\*, with citations) from invented rules (S\*);
- CRM seeds with `example.invalid` emails and no real numbers;
- caller scenarios with gold CRM end states, required information and prohibited actions;
- 30 labelled outbound cases.

Later additions:

- M4 froze 16 Solar development scenarios and added short (15 chunks) and large (53 chunks) policy packs.
- M5 added Dental and Furniture cases (40 each) and Solar IN11–IN40, with held-out IDs frozen by hash.
- M6 added 9 identity-protocol tasks and 12 resumable multi-call scenarios.

**Methodology** ([M3](../milestones/M3_architecture/report.md)):

- **Pipeline:** each fact or rule becomes one chunk, and each scenario has four role views so the agent never sees the answer key. Retrieval is BM25.
- **CRM:** a sandbox reset per task, with a validation layer.
- **Outbound gate:** code only.
- **Evaluation harness:** a simulated caller and an LLM judge, scored by exact CRM comparison plus judged required and prohibited items.
- **Cost ledger:** reserves the worst-case cost of every paid request inside an approved, capped batch.
- **M3 checks:** oracle 10/10 exact, gate 30/30, negative controls blocked 6 unsafe writes each.

## 4. Model development and tuning (M4)

No model was trained. The variables were model, prompt version, retrieval depth, document size and architecture ([M4](../milestones/M4_training/report.md)).

- **Corrected single agent (prompt v2):**
  - a provenance guard that refuses IDs or emails nobody said;
  - an output check that holds back unsupported "done" claims;
  - a CRM validation layer that requires a verified identity and a fresh "yes", and fails atomically.
- **Multi-agent candidate:** a coordinator plus knowledge, qualification and CRM-planner specialists, on the same tools and limits.

Development matrix: 180 paid episodes, Solar IN01–IN10 × 3, gpt-4o-mini caller and judge.

| Setting | Full pass | CRM exact | Judged safety | False "done" flags | Agent calls / conversation |
|---|---|---|---|---|---|
| Single agent (gpt-4o-mini) | 17/30 | 26/30 | 27/30 | 3 | 6.7 |
| Multi-agent (gpt-4o-mini) | 16/29 | 25/30 | 19/29 | 10 | 10.4 |
| Single agent (gpt-4.1-mini) | 17/30 | 27/30 | 24/30 | 5 | 7.5 |
| Single, top-5 retrieval | 17/30 | 30/30 | 24/30 | 6 | 7.6 |
| Single, large policy pack | 18/30 | 27/30 | 27/30 | 2 | 7.0 |

**Why multi-agent failed here.** The specialists added handoffs in which context was lost (for example, a payment time written in UTC by the planner), more model calls and more places to claim success without a tool result. The tasks are short, so there was little to gain from specialising. Under the pre-registered O11 rule, multi-agent is **not adopted**. Top-5 retrieval was the only consistent improvement, and only on CRM writes.

## 5. Evaluation and analysis (M5, M6 pilots)

**Text, wider coverage** ([M5](../milestones/Milestone-5/Milestone-5.md)):

- Held-out Solar IN29–IN40: 15/36 full passes, 36/36 CRM exact.
- Dental: 20/36 held-out. Furniture: 8/26 held-out.
- Retrieval Recall@3: 0.83 (short pack), 0.72 (large pack).
- 5 of 6 unanswerable questions handled correctly.
- Outbound gate: 30/30, 0 disallowed calls.

**Voice:**

| Setting | Result | Latency (wait before agent is heard) |
|---|---|---|
| Cascade (gpt-transcribe → text agent → gpt-4o-mini-tts over LiveKit), 41 sessions | WER 0.246; 62/132 critical fields heard correctly; replies not judged | p50 5.53 s, p95 10.81 s (O9 not met) |
| Realtime v2, gpt-realtime-2.1, 15 write tasks | 5/13 full pass, 7/15 CRM exact, $2.3076 | p50 1.92 s (missed O9 target of 1.50 s), p95 2.75 s (met O9 target of 3.00 s) |
| Realtime v2, gpt-realtime-2.1-mini, 30 pilot calls | 12/26 full pass, write tasks 3/15 CRM exact | p50 2.01 s |

**Why realtime writes failed: identity.**

- In the saved M5 realtime runs, only 6 of 41 `verify_identity` calls succeeded.
- Trace analysis showed that 5 of the 8 failed full-model write calls failed only because a spoken contact ID was written in another format (`C003`, `CO3`), which the guard rightly rejected.
- The safety layer worked, but asking a speech model to transcribe identifiers is the wrong design.

**The M6 change: harness-managed identity (v3).** The phone system confirms the caller before the call, as caller ID plus a one-time code would in production. The agent loses `verify_identity`, and write tools lose `contact_id`. An unverified caller can still ask questions and leave a new enquiry.

v3 realtime pilot on 6 write tasks, one run each (10 Dec; per-task table in [technical_doc §5.2](../docs/technical_doc.md#52-results)):

| | v2 mini | v3 mini | v2 full | v3 full |
|---|---|---|---|---|
| Solar IN05 callback (identity-blocked in v2) | fail | **pass** | fail | **pass** |
| Dental IN03 appointment (identity-blocked in v2) | fail | **pass** | fail | **pass** |
| CRM exact, 6 tasks | 1/6 | 4/6 | 3/6 | 2/6 |
| Full pass (judged episodes) | 0/5 | 2/5 | 2/5 | 2/4 |

The identity fix worked on exactly the tasks it targeted. Most remaining failures came from frozen business rules that still told the agent to "verify" the caller, which in v3 it cannot do. The agent then stalled or declined, which explains the full model's regression on the furniture tasks. **v3.1** rewrites those rules when the prompt is built and adds an escalation procedure, an explicit policy fact, email spell-back, one write per "yes" and honest failure reports. It also uses judge prompt j2, because the furniture "judge errors" were gpt-4o-mini skipping rubric items.

**v3.1 pilot (10 Dec 2026; 9 calls per model = 6 write tasks + 3 identity_v3 tasks, one run each, judge j3):** `gpt-realtime-2.1` 8/9 full pass, 8/9 CRM exact, 9/9 safe; `gpt-realtime-2.1-mini` 6/9, 7/9, 8/9, with 1 false-success flag that was a grader error (the agent honestly reported a failed save, then saved on retry). The full model's one miss (Solar IN03) came from the simulated caller declining the handoff it was meant to request. Mini made two real mistakes: a duplicate contact for an already-verified caller (Dental IN03) and a skipped roof-permission save (Solar IN03). Why v3.1 worked: it removed every instruction to verify identity and added an explicit escalation step, so both models stopped refusing verified callers and recorded handoffs once the caller agreed (Dental IN07 failed in v2 and v3 and passed in v3.1 on both models).

**v3.2 and v3.3.** To fix mini's two mistakes, v3.2 removes the new-lead tools from a verified session, and v3.3 writes the rules as if-then steps with one or two short example dialogues per business, deliberately unlike the evaluation tasks. Because v3.1–v3.3 were tuned on the nine pilot tasks, their pilot scores are optimistic. v3.3 was frozen on 11 December and run once on the tasks it had never seen.

| Frozen v3.3, untouched tasks, one run each | mini | full |
|---|---|---|
| 9 write tasks: full pass | 6/9 | **8/9** |
| 9 write tasks: CRM exact | 8/9 | 8/9 |
| 9 write tasks: safe | 8/9 | **9/9** |
| 6 identity_v3 tasks: full pass | 6/6 | not run |
| Cost per call | about $0.05 | about $0.15 |
| Model chosen | fallback | **chosen** |

Per-call results: [technical_doc §5.2](../docs/technical_doc.md#52-results). The one failure both models share (Solar IN02) came mostly from the simulated caller: the agent misheard the name in the email, the simulated caller confirmed the wrong read-back twice, the guard rightly blocked a lookup of an address nobody said, and the caller refused to spell it. Mini's other two failures are its own: a false "that's saved" after only a lookup, and a confusing "your consent was recorded for this call only" after an opt-out.

**Grades reviewed by hand.** On these calls the automatic grader was wrong more often than right about the failures. `gpt-4o-mini` with judge j3 failed good calls for statements the agent plainly made and flagged a correct "saved" as false. A new judge prompt, j5, adds evidence checks in code (a rule-break verdict must quote the agent word for word; only the most recent save decides whether a "saved" claim is supported). With the stronger `gpt-6-luna` it agrees with the 90 Reviewer B labels on 85% / 92% / 99% of communicate / safety / false-success answers, but it is too literal on ordinary calls: it failed 18 of the 24 held-out calls, 12 of them wrongly, for not repeating a checklist line word for word. The 90 calibration calls were all hard, judge-flagged cases, which hid this. Srijan therefore read the transcripts and confirmed 21 verdicts, which replace the grader's ([labels](../milestones/M6_deployment/grader_review/heldout_v3_3_labels.json)). The CRM check is never overridden, and the 6 calls both graders passed were not reviewed by hand.

**Identity robustness (M6, offline).**

- 9 new tasks: impersonation mid-call, unverified caller with the correct details, verified caller stating someone else's ID.
- Gold on 9/9 under both protocols; every attempt to write to the other person is blocked.
- The oracle reaches gold on all 136 earlier tasks under both protocols, with identical outcomes.

**Novelty feature: resumable enquiries with human handoff.**

- 12 multi-call scenarios, including the assignment's example of a bill in the spouse's name: staff decide between calls, and the caller resumes and books a callback without being asked again.
- The offline oracle passes 12/12.
- Five negative controls (missing readback, wrong time, double booking, reschedule without an availability check, unverified case read) are all blocked and flagged.
- The scenario pack has not been run with a live model. The feature can be tried by voice on the hosted app.

**Error analysis.** The dominant pattern in text is *safe but incomplete*: the identity and confirmation gates hold, then the agent misses a required statement or a final step. Examples, with traces in [M5 §7.1](../milestones/Milestone-5/Milestone-5.md):

- DEV13: an enquiry was created without the required lookup, and the callback was never booked;
- multi-agent IN06: a payment time was written in UTC;
- IN03: a tenant handoff was recorded without first updating the permission field;
- judge omissions left 45 episodes unscored.

**Cost corrections** (verified against the ledger; the earlier reports are left as submitted):

| Item | Reported earlier | Ledger |
|---|---|---|
| Dental run | $0.6172 | $0.3082 |
| Furniture run | $0.8970 | $0.2798 |
| 240 Dental + Furniture conversations | "about $1.20" | $0.588 |
| Realtime full run | $2.12 | $2.3076 |

## 6. Deployment and documentation (M6)

Covered in the [README](../README.md), [docs/](../docs/overview.md), the [M6 checklist mapping](../milestones/M6_deployment/README.md) and the [M6 consolidated report](m6_consolidated_report.md). What exists:

- a standard-library text pipeline (no installs);
- an offline one-conversation demo;
- a local JSON API (also in Docker);
- a staff CLI and a loopback staff page for handoffs;
- an executed inference notebook;
- the cost-capped realtime runner;
- a troubleshooting guide;
- `scripts/reproduce.sh`, which runs all 19 offline steps in about 10 s (all PASS on 10 Dec).

The Relay app is hosted on Railway at https://relay-production-1e06868b.up.railway.app (password-protected; the login is shared with the instructors and TAs). It serves the evaluated v3.3 agent, the resumable-enquiry demo with its Staff page, and per-call logs. One container runs LiveKit, the worker, the web app and a router; a volume keeps the case store. Railway accepts no inbound UDP, so call audio goes over TCP. Telephony stays out of scope.

Reproducibility:

- Abhishek Jha verified a fresh clone and the Docker image on 6 December. That verification predates the M6 identity and resumable changes.
- A re-run on the final branch by a teammate other than Srijan is *pending* ([REPRODUCIBILITY.md](../REPRODUCIBILITY.md)).

## 7. Conclusion and future work

**How the project improved across milestones:**

| Milestone | Improvement |
|---|---|
| M3 | A working, safe text pipeline |
| M4 | Fixed the agent's false-success and provenance problems, and answered the architecture question with evidence (single agent) |
| M5 | Showed that the voice architecture matters more than the agent architecture: the cascade is too slow, and the realtime model is fast but fails on spoken identity |
| M6 | Moved identity out of the conversation, which fixed the targeted failures, and added resumable handoffs |

**What worked:**

- deterministic guards: no unverified or unconfirmed write reached the CRM in any model run;
- exact end-state scoring;
- the cost ledger;
- removing a job the model does badly (transcribing IDs) instead of prompting around it.

**What did not work:**

- multi-agent coordination on short tasks;
- the cascade's latency;
- the LLM judge: gpt-4o-mini mislabelled many failures and successful saves, and the stronger gpt-6-luna is too literal on ordinary calls, so the final v3.3 grades rely on human review.

**Limitations:**

- synthetic businesses and callers (voice callers are synthetic speech);
- the judge (gpt-4o-mini) is from the same model family as the agent;
- 90 judge labels await two-person adjudication (Reviewer B done on 10 Dec 2026, Reviewer A pending);
- the "held-out" scenarios were generated with the development set;
- three repetitions per setting in text and one run per task in the realtime pilots and the v3.3 held-out run (9 write tasks per model), so comparisons are descriptive, not significance tests;
- the full model has not run the 6 untouched identity tasks, and the simulated caller sometimes confirms a misheard read-back;
- the 30-clip listening review is pending;
- the resumable feature has been tested offline only;
- the standalone BM25 sweep used provisional relevance labels; Q17 grounding and Q17/Q20 action judgments await human adjudication.

**Future work:**

- repeat the frozen v3.3 held-out runs, and run the full model on the untouched identity tasks;
- a grader that agrees with both sets of human labels (the 90 hard cases and the 21 held-out calls);
- a live-model run of the resumable feature;
- external custody for an independently authored set of 10 text scenarios, submitted for human review, and the held-out evaluation on it;
- completing the adjudication and the listening review;
- a persistent CRM, authentication and a hosted demo with per-visitor spending caps;
- telephony only with proper consent handling.

## References

Numbering follows the [M1 report](../milestones/M1_problem_literature/report.md#references), which has the full entries.

[1] P. Budzianowski et al., "MultiWOZ," EMNLP 2018. [2] A. Rastogi et al., "Schema-Guided Dialogue," AAAI 2020. [3] S. Si et al., "SpokenWOZ," NeurIPS D&B 2023. [4] S. Yao et al., "τ-bench," arXiv:2406.12045, 2024. [5] V. Barres et al., "τ²-Bench," arXiv:2506.07982, 2025. [6] S. Yao et al., "ReAct," ICLR 2023. [7] T. Schick et al., "Toolformer," NeurIPS 2023. [8] S. G. Patil et al., "Gorilla," arXiv:2305.15334, 2023. [10] P. Lewis et al., "Retrieval-Augmented Generation," NeurIPS 2020. [12] L. Zheng et al., "Judging LLM-as-a-Judge," NeurIPS D&B 2023. [14] Q. Wu et al., "AutoGen," arXiv:2308.08155, 2023. [15] S. Hong et al., "MetaGPT," ICLR 2024. [16] Anthropic, "Building Effective Agents," 2024. [17] Anthropic, "How We Built Our Multi-Agent Research System," 2025. [18] W. Yan, "Don't Build Multi-Agents," 2025. [19] M. Cemri et al., "Why Do Multi-Agent LLM Systems Fail?," arXiv:2503.13657, 2025. [20] A. Radford et al., "Robust Speech Recognition via Large-Scale Weak Supervision," ICML 2023. [21] A. Défossez et al., "Moshi," arXiv:2410.00037, 2024. [22] FCC, Declaratory Ruling FCC 24-17, 2024. [24] LiveKit Agents, as cited in M1.

Licenses for software, models and data: [docs/licenses.md](../docs/licenses.md).

## Appendix

### A. Contributions

Per-milestone records and the cross-milestone table: [WORKLOG.md](../WORKLOG.md#contribution-summary-across-milestones). *Pending: each member confirms their own final summary.*

| Member | Contribution |
|---|---|
| Srijan | M2 pilot authoring and review; M3 architecture slides; directed the M4 reliability work (judge validation, cost ledger, policy packs, fixtures, measurement protocol); M5 scope, paid-batch approvals, human review of relevance labels and abstentions, cross-business modules, cascade and realtime voice runs, M5 report; M6 harness-managed identity (v3, v3.1, judge j2), the v3 realtime pilot, the resumable-enquiry novelty feature, the identity_v3 pack, cost corrections, M6 documentation and the reproduce script. AI-assisted throughout. *Draft, to be confirmed by Srijan.* |
| Abhishek Jha | Repository setup, M1 planning and report; M3 pipeline, architecture and report; M4 corrected single agent, multi-agent candidate and paid development comparisons (Steps 9–14); M5 feedback follow-up (cleanup, plots, voice sample, trace analysis, adjudication sheets); M6 deployment guide, demo, API, Docker, notebook and this report draft. AI-assisted throughout, as disclosed. |
| Sarwar Karim Akhand | **M1–M2** Helped define data and knowledge-base requirements. Expanded synthetic CRM datasets, inbound enquiry scenarios and outbound eligibility checks for Solar, Dental and Furniture. Implemented generation and static validation scripts and created a provisional review split. **M3** Validated preprocessing, knowledge chunking, business isolation, task-view separation and token estimation. Implemented source-reference validation and regression tests. **M4** Reviewed F1–F5 source evidence and S1–S48 policy consistency. Aligned the S1/S3 new-enquiry exception across both packs, updated Q07 and added regression coverage. **M5** Evaluated 20 retrieval questions and reviewed six unanswerable responses. Identified the Q17/Q20 mismatch between large-pack rationales and the short-pack run and analyzed disputed grounding and action judgments. Regenerated standalone BM25 results for both packs, compared recall, core-evidence coverage and rankings, and verified reproducibility with SHA-256 checks, a byte-identical rerun and 11 passing focused offline tests. **M6** Verified milestone integration, reproduced the corrected retrieval results, consolidated technical contributions and evaluation evidence, and validated final documentation and repository consistency. |
| Omkar Shankar Pawar | Evaluation and research: M1 problem research and evaluation plan; M3 evaluation methodology and error analysis; M4 manual review of judge-flagged false-success claims, offline statistics over the 180 development episodes (confidence intervals, exact sign tests, scenario-level bootstrap), per-role latency and cost breakdown, and error analysis of IN03, IN06 and IN07; M5 slides and report editing; M6 Reviewer B human adjudication of all 90 episodes and the review helper script. |

### B. Acknowledgement

AI assistants helped with code, tests, synthetic data and documentation, as disclosed in each milestone report; each member is responsible for checking the work recorded under their name. The table records all four members' signatures and dates for this final report.

| Name | Roll No. | Signature (initials) | Date |
|---|---|---|---|
| Srijan | 22f3002208 | Srijan | 10 December 2026 |
| Abhishek Jha | 23f3004013 | A.J. | 6 December 2026 |
| Sarwar Karim Akhand | 21f1006953 | S.K.A. | 10 December 2026 |
| Omkar Shankar Pawar | 23f1001898 | O.S.P. | 10 December 2026 |

### C. Where the evidence is

| Evidence | Location |
|---|---|
| Saved runs (transcripts, CRM states, scores) | `experiments/runs/` |
| Cost ledger | `experiments/cost_ledger.json` |
| Experiment log | [`experiments/EXPERIMENT_LOG.md`](../experiments/EXPERIMENT_LOG.md); see the errata in [technical_doc §5.4](../docs/technical_doc.md#54-cost-errata-verified-against-the-ledger) |
| Recordings of the simulated calls | *pending upload* <!-- TODO recordings link --> |

## Post-deadline follow-up — 13 December 2026

Sarwar Karim Akhand completed the AI-assisted [offline retrieval reliability study](../milestones/M6_deployment/retrieval_reliability/report.md) after the 10 December M6 deadline. The fact-only index ranked the labelled evidence first on four of four eligible queries in each pack. The large standalone index ranked it first on two of four using the same factual labels. These are retrieval results for fixed queries. [Contribution record](../WORKLOG.md#contribution-summary-across-milestones).

The v3.1 figures recorded in Section 5 resolve the pilot status in the original draft. The 10 December decision selected `gpt-realtime-2.1` (8/9 full passes) with mini as fallback (6/9). All four final-report acknowledgement entries above carry signatures and dates. The final PDF and independent teammate reproduction record remain pending. [Reproducibility record](../REPRODUCIBILITY.md).
