# Work Log and Individual Contributions

Updated at every milestone. Each member records their **own** entries.

## Work Division

| Member | Area | Main work | Objectives owned | Lead milestone |
|---|---|---|---|---|
| **Srijan** | Backend + agentic AI | CRM sandbox API, validation layer, single-agent and multi-agent versions, tools, prompts | O2, O3, O5 | M3, M4 |
| **Abhishek Jha** | Voice, telephony + outbound | LiveKit pipeline, speech-to-text and text-to-speech, latency tuning, telephony, website-form trigger, task queue, outbound gate, deployment | O7, O8, O9, O10 | M6 (and the telephony part of M4) |
| **Sarwar Karim Akhand** | Data + knowledge base | Three fictional businesses (documents, policies, qualification rules), CRM seed data, consent and opt-out records, the ~120 test conversations with expected CRM end states, the 30 outbound checks, document retrieval setup | O4 (data side) | M2 |
| **Omkar Shankar Pawar** | Evaluation + research | Simulated callers, automated test harness, metrics and scoring with an LLM judge, latency and cost tracking, statistical comparison of single vs multi-agent, error analysis, keeping the report and literature up to date | O1, O6, O11 | M5 |

Objective IDs (O1–O11) refer to Section 5 of the [M1 report](milestones/M1_problem_literature/report.md#5-measurable-objectives).

**Weekly pairings:**
- Abhishek + Srijan: connecting speech to the agent
- Srijan + Sarwar: CRM data model and test data
- Srijan + Omkar: logs and traces the evaluation needs

Every member presents their own area at each milestone review and commits from their own account.

## Milestone 1: Problem Statement and Literature Review (due 22 Oct 2026)

| Member | Contributions | Approx. hours |
|---|---|---|
| Abhishek Jha (A.J.) | Created the repository and structure; drafted the problem statement, scope, stakeholders and objectives; coordinated the M1 report; proposed the work division; prepared the review slides | 4–5 |
| Srijan (S.) | Contributed to the voice-agent proposal, backend workflow and single-agent vs multi-agent comparison | |
| Sarwar Karim Akhand (S.K.A.) | Helped define requirements for synthetic business documents, CRM seeds, consent and opt-out records, and evaluation scenarios. | |
| Omkar Shankar Pawar (O.S.P.) | Conducted research on the problem statement and evaluation of single-agent vs. multi-agent systems using automated tests, performance metrics, cost and latency tracking, and error analysis.| |

## Milestone 2: Dataset and Data Preparation (due 29 Oct 2026)

Status: dataset preparation submission in progress; generated expansions remain review-only. See the [M2 report](milestones/M2_dataset/report.md) for validation scope, pending work and acknowledgement details. Hours are not estimated retrospectively.

| Member | Contributions | Approx. hours |
|---|---|---|
| Srijan (S.) | Coordinated AI-assisted pilot authoring and independent review; checked source/knowledge and CRM/tool contracts; addressed dental fixture-validation defects with negative controls; organized the WIP m2 branch; prepared milestone documentation and contribution/acknowledgement updates. Pilot work is recorded in commits 25ad148 and 2efa053. | Not recorded |
| Abhishek Jha (A.J.) | Planned the M2 work division, formats and timeline; reviewed the dataset, validation results and M2 report; coordinated submission and repository updates. No data-generation code authored; no blanket approval of every generated record. | 4–5 |
| Sarwar Karim Akhand (S.K.A.) | Expanded synthetic CRM contacts, inbound enquiry scenarios and outbound eligibility checks for Solar, Dental and Furniture. Implemented generation and static validation scripts, created a provisional review-split manifest, and documented dataset preparation (commits `4fad21f` and `f2bd392`). | Not recorded |
| Omkar Shankar Pawar (O.S.P.) | M2 contribution details awaiting the member's confirmation. | Not recorded |

AI tools assisted authoring, implementation, review and documentation. Generated data, static validation and AI acceptance do not constitute runtime evaluation or blanket human approval. Members remain responsible for verifying the recorded work and limitations.

### Meetings / decisions

| Date | Attendees | Decisions |
|---|---|---|
| 29 Oct 2026 | Srijan; Abhishek's authorization reported by Srijan | Record Srijan's acknowledgement and an explicitly labelled authorized proxy acknowledgement for Abhishek. Keep roll numbers and other members' signatures pending until supplied; do not imply a meeting or personal signature occurred. |
| 29 Oct 2026 | Abhishek | Abhishek confirmed his M2 contribution and replaced the proxy acknowledgement with his personal signature. |

## Milestone 3: Model Architecture and End-to-End Pipeline (due 5 Nov 2026)

Status: text-mode pipeline implemented and verified on 10 solar development tasks; paid-provider run pending API keys. See the [M3 report](milestones/M3_architecture/report.md).

| Member | Contributions | Approx. hours |
|---|---|---|
| Srijan (S.) | Architecture review preparation for slides 4–8 and their speaker notes: caller-to-CRM data flow, component inputs and outputs, model messages and tool-call flow, single-agent baseline vs planned multi-agent design, and architecture trade-offs including BM25 retrieval and deterministic validation/outbound gates. | 2 |
| Abhishek Jha (A.J.) | Planned M3 and allocated tasks; designed the architecture and drew the data-flow, evaluation-harness and single vs multi-agent diagrams; researched LLM provider options and costs and led the paid-key decision; directed and reviewed the AI-assisted implementation of the text-mode pipeline (preprocessing, BM25 retrieval, CRM sandbox and validation layer, outbound gate, provider-neutral LLM client, single agent, simulated caller, evaluator, 17 tests); ran the outbound-gate, oracle, negative-control and local LLM verification runs; wrote the M3 report. | 6–7 |
| Sarwar Karim Akhand (S.K.A.) | Validated preprocessing, knowledge chunking, business isolation, task-view separation and token estimation across Solar, Dental and Furniture. Implemented source-reference validation and added regression coverage. The milestone suite passed 24/24 tests. | 2–3 |
| Omkar Shankar Pawar (O.S.P.) | Developed evaluation methodologies, analyzed pipeline results, and conducted error analysis to assess model performance and identify areas for improvement. | 4–5 |

## Milestone 4: Development and Experimental Preparation (due 19 Nov 2026)

Status: partial milestone; text reliability, development fixtures, measurement planning and two bounded paid diagnostics are documented. Multi-agent, voice, controlled comparisons and protected held-out evaluation remain incomplete. See the [M4 report](milestones/M4_training/report.md) and [dated progress/evidence](milestones/M4_training/progress.md). The latest saved offline suite records 124 passed, zero skipped; it was not rerun for this documentation update.

| Member | Contributions | Approx. hours |
|---|---|---|
| Srijan (S.) | Directed the AI-assisted M4 workflow and scope decisions; selected local LiveKit with direct OpenAI Realtime as the future voice direction; approved two capped read-only text diagnostics; selected development-only preparation and deferred protected holdout; requested preparation of the M4 report, worklog and his acknowledgement. Selected policy self-review, but that review remains pending. Implementation, tests, fixtures, technical reviews and document drafts were AI-assisted, not claimed as manually authored code. | Not recorded |
| Abhishek Jha (A.J.) | Steps 9–10 and 12–14 on branch `abhishek-m4` (22 Nov 2026): directed and reviewed the AI-assisted corrected single agent (prompt v2, provenance guard, output check) and multi-agent candidate (coordinator + knowledge, qualification and CRM-planner specialists), 25 new tests and saved prompt/config artifacts; found and fixed four defects via smoke runs; set up the OpenAI key/credit and diagnosed the quota failure; approved each paid batch and the model-selection rule; ran the development matrix (180 episodes, about $0.90); prepared the voice cost/time proposal, the M4 report update and slides. Confirmed by Abhishek on 6 Dec 2026. | 8–10 |
| Sarwar Karim Akhand (S.K.A.) | Reviewed F1–F5 source evidence and audited policy consistency across S1–S48. Aligned the S1/S3 new-enquiry exception across both policy packs, updated Q07 and added a focused regression test (commit `ab9117e`). | Not recorded |
| Omkar Shankar Pawar (O.S.P.) | Reviewed by hand the judge-flagged false-success claims in the Step 12–14 development runs and recorded where I agreed or disagreed with the gpt-4o-mini judge. Wrote an offline analysis script over the 180 saved episodes that adds confidence intervals, exact sign tests on the paired comparisons and a scenario-level bootstrap. Broke down per-role latency and cost to explain the multi-agent design's extra calls and time. Did the error analysis of the recurring IN03, IN06 and IN07 failures. | Not recorded |

### Decisions and acknowledgement

- **19 Nov 2026:** Srijan requested the M4 report, worklog update and his own member acknowledgement. His initials **S.** are entered at his explicit request in the [M4 acknowledgement table](milestones/M4_training/report.md#12-member-acknowledgement); this was assistant-entered, not a personal Git commit or whole-team approval.
- Saved diagnostics consumed their approvals: the first failed strict judge validation; the second passed a read-only diagnostic. Both remain in the evidence, with cumulative application usage-priced cost estimate **$0.00044985**, not verified provider billing. No further paid batch is authorized.
- Human judge adjudications, source/policy/relevance review, other members' contributions/signatures and final submission verification remain pending. No hours, meetings, completed human reviews or other members' signatures are inferred from AI-generated artifacts.

Historical milestone entries are unchanged. AI tools assisted code, tests, synthetic data, reviews and documentation; passing checks and AI review do not constitute human semantic approval or completed voice/architecture evaluation.

## Milestone 5: Evaluation and Error Analysis (due 26 Nov 2026)

Status: Prepared for repository submission with AI assistance. See the [M5 report](milestones/Milestone-5/Milestone-5.md), [feedback checklist](milestones/M5_evaluation/feedback_checklist.md). The checker preview shared by Srijan specifies **26 November 2026, 23:59 IST**, on the default branch. Srijan carried out the human review of the relevance labels and of the six abstention answers on 25 Nov; individual signatures remain pending.

| Member | Evidence-backed contribution/status | Approx. hours |
|---|---|---|
| Srijan (S.) | Set the M5 scope from the M4 feedback, supplied the deadline and checker preview, and approved every paid batch (six unanswerable questions ~$0.003; Solar development and held-out runs; dental and furniture; cascade voice; Realtime mini and full). Personally reviewed all 20 relevance labels and decided the 3 flagged changes; personally reviewed the six abstention answers and judged 5 correct, 1 partial, relabelling Q17/Q20 to clarification. Under that direction AI tools wrote the code, runs, analysis scripts, evidence and drafts. | Not recorded |
| Abhishek Jha (A.J.) | No separate M5 work inside the 22–26 Nov submission window. M5 work done after the deadline, in response to the review, is recorded in "M5 feedback follow-up, 6 December 2026" below. Confirmed by Abhishek on 6 Dec 2026. | See follow-up (6–7) |
| Sarwar Karim Akhand (S.K.A.) | Integrated the S1/S3/Q07 corrections into both knowledge packs and preserved M5 annotations and historical results. Evaluated 20 retrieval questions and reviewed six unanswerable responses. Identified the Q17/Q20 mismatch between large-pack rationales and the short-pack run and analyzed disputed grounding and action judgments. Regenerated standalone BM25 results for both packs and compared recall, core-evidence coverage and rankings. Verified reproducibility with SHA-256 checks and a byte-identical rerun. All 11 focused offline tests passed. | Not recorded |
| Omkar Shankar Pawar (O.S.P.) | Helped prepare the M5 slides (`milestones/M5_evaluation/slides.md`) and reviewed and helped edit the M5 report. | 2–3 |

### Submission preparation, 26 November 2026

- Added the full report at `milestones/Milestone-5/Milestone-5.md`, matching the checker preview's path convention. The old report path links to it.
- Added explicit Evaluation Setup, Evaluation Metrics, Quantitative Results, Evaluation Visualizations, Qualitative Results, Error Analysis, Observations & Limitations and Acknowledgement sections.
- Embedded the actual saved full-pass chart. Kept provisional labels, invalid-judgment denominators, unscored calls, unscored voice replies and AI assistance explicit.
- Added the required Name / Roll No. / Signature table using existing recorded roll numbers. Srijan's entry is filled; the other three remain pending, and prior M4 initials are not reused.
- Kept the offline evidence and reproduction scripts with the submission. Relay remains a separate local prototype, with paid calls disabled by default, and no claim that it achieved the reported research scores.
- Added the business modules (dental, furniture) with their own tools, sandboxes, cases and oracles; the deterministic oracle completes all 40 cases per business, and both were run to a hash-frozen held-out split (20/36, 8/26).
- Added the cascade voice runs (41 recorded sessions, four caller voices) and the Realtime harness with its mini and full runs; the Realtime ledger cost was overstated 5× and corrected. The cascade agent replies were not judged.
- Rewrote the report's error analysis around the observed patterns and its speech section around the new measurements, including the 34 judge-unscored calls. Srijan listened to nine clips (six cascade, three Realtime) and the verdicts are saved in `evidence/voice/listening_review.md`; that sample is what the report claims, not coverage of all 41 sessions.
- Fixed the browser delivery boundary: a reply is only acknowledged once frames have actually left the speaker graph (AudioWorklet counter plus a `PlaybackGate`), so elapsed silence can no longer acknowledge a stalled reply. Client regression tests cover it in `deployment/app/voice-client.test.mjs`. The earlier M4 slide binaries and the ledger edits are also in this branch rather than left pending.

### M5 feedback follow-up, 6 December 2026 (after the M5 deadline; branch `abhishek-m6-cleanup`)

| Member | Contribution | Approx. hours |
|---|---|---|
| Abhishek Jha (A.J.) | Repository cleanup from the M5 review: archived the remaining raw agent-conversation exports, both failed parallel-attempt runs and a stray PowerPoint lock file outside the repository with a hash manifest (`docs/cleanup/`); added `.gitattributes` to stop line-ending hash mismatches; updated the README status table; fixed the last broken report link. Evaluation follow-up: seeded stratified random voice-review sample (30 clips, two independent listeners, agreement script); retrieval, scenario-family and voice-architecture plots and a reconciled voice-number table; offline trace analysis showing that 5/8 failed full-model Realtime write calls failed only on spoken contact-ID format (`C003`, `CO3`) under the provenance guard; human adjudication sheets for 90 episodes (45 unscored, 45 false-success flags); M5 report summary table, section order, consolidated environment and trace evidence. AI-assisted; listening and adjudication themselves are still to be done by people. Confirmed by Abhishek on 6 Dec 2026. | 6–7 |

## Milestone 6: Deployment and Documentation (due 10 Dec 2026)

Status: deployment guide, offline demo, local JSON API, Docker image, executed notebook and final report draft prepared (PR #7); see the [M6 checklist mapping](milestones/M6_deployment/README.md). Each member adds their own row.

| Member | Contributions | Approx. hours |
|---|---|---|
| Srijan (S.) | **DRAFT, to be confirmed by Srijan.** Branch `m6-identity-resumable` (10 Dec 2026), AI-assisted under his direction: harness-managed caller identity, prompt v3 (commit `c586010`): the harness confirms the caller before the call, no `verify_identity`, no `contact_id` on writes; m3/v2 kept byte-identical; prompt v3.1 and judge prompt j2 (`d2bfe11`) after the v3 pilot; approved and ran the paid v3 Realtime pilot (6 write tasks on gpt-realtime-2.1-mini and gpt-realtime-2.1, caps $1.00 / $2.50; `ab40164`), in which the two identity-blocked tasks went from fail to pass on both models; the course-assigned novelty feature, resumable enquiries with human handoff (SQLite case store, readback confirmation, ResumableSandbox, case tools, staff CLI and page, 12 scenarios R01–R12, runner, metrics; offline oracle 12/12, all negative controls blocked; `6eacea6`, `73daa8c`, `039c910`); the identity_v3 pack (9 tasks; `9f48ff3`); the v2-vs-v3 rerun plan and the verified cost corrections (`ed997eb`); M6 documentation (docs/overview, technical_doc, user_guide, api_doc, licenses), README update, `scripts/reproduce.sh`, REPRODUCIBILITY.md template, consolidated report, final-report update. Reran the v3.1 pilot: *pending*. | __ h (to fill) |
| Abhishek Jha (A.J.) | Merged the M4, M5 and feedback branches into `main` (PRs #4–#6), resolving the PR #4 conflict; rewrote the README as the deployment and reproducibility guide (requirements, secrets, data, run steps with example requests and outputs, Docker, troubleshooting, contributions, limitations); added the offline demo, the local JSON API, the capped paid-batch helper, the Dockerfile, the executed inference notebook and their tests; verified a clean clone and the Docker image; drafted the final report and the M6 checklist mapping. AI-assisted; confirmed by Abhishek on 6 Dec 2026. | 7–8 |
| Sarwar Karim Akhand (S.K.A.) | Verified M4, M5 and PR #7 integration into `main`. Reproduced the corrected standalone BM25 results and consolidated technical contributions and evaluation evidence in the [final report](final/report.md#a-contributions). Validated documentation links and repository consistency. Passed 36 focused offline tests. The full offline suite on a copy of the committed files under Linux passed 277 tests with 8 skipped. **Post-deadline follow-up completed 13 December 2026.** Implemented an AI-assisted [offline retrieval reliability study](milestones/M6_deployment/retrieval_reliability/report.md) comparing agent fact-only and standalone BM25 on the existing M4 questions. Ran 25 parameter settings per index, tested negation on the benchmark and separate AI-generated diagnostics, and verified byte-identical results across two offline runs. Passed 9 focused tests. Full discovery passed 432 tests with 8 skipped. | |
| Omkar Shankar Pawar (O.S.P.) | Completed the Reviewer B human adjudication of all 90 episodes (45 with no valid judge verdict, 45 judge-flagged false-success claims) and read each transcript against its rubric, labelled communicate, safety and false_success, and wrote a note for every item, without seeing Reviewer A's sheet. Built `scripts/review_b_helper.py`, an offline helper that shows one item at a time with tool results and "it's done" claims highlighted and writes the answers into the sheet. Agreement (Cohen's kappa) is pending Reviewer A's sheet. Signed 10 Dec 2026. | 3 |

Srijan's draft contribution entry above remains for him to confirm. The 10 December v3.1 pilot results are available in the [final report](final/report.md#5-evaluation-and-analysis-m5-m6-pilots).

## Contribution summary across milestones

Built only from the entries above and the git history. "To confirm" means the member has not confirmed it, or that no WORKLOG or commit record supports more detail. Hours are the members' own figures where given.

| Member | M1 | M2 | M3 | M4 | M5 | M6 |
|---|---|---|---|---|---|---|
| Srijan (S.) | Voice-agent proposal, backend workflow, single vs multi-agent comparison | AI-assisted pilot authoring and review, dental fixture fixes, M2 documentation (`25ad148`, `2efa053`) | Architecture slides 4–8 and notes (2 h) | Directed the M4 reliability work: judge validation, cost ledger, policy packs, fixtures, measurement protocol; two capped diagnostics | Scope, every paid batch approved, human review of relevance labels and abstentions; cross-business modules, cascade and realtime voice runs, Relay, M5 report | Harness identity v3/v3.1 and j2, v3 realtime pilot, resumable-enquiry novelty feature, identity_v3 pack, cost corrections, M6 docs and reproduce script (**draft, to confirm**; hours to fill) |
| Abhishek Jha (A.J.) | Repository, problem statement, objectives, M1 report and slides (4–5 h) | M2 planning and review (4–5 h) | Architecture, diagrams, provider decision, directed the text pipeline, verification runs, M3 report (6–7 h) | Corrected single agent v2, multi-agent candidate, 180-episode development matrix, M4 report and slides (8–10 h) | Feedback follow-up: cleanup, plots, voice review sample, trace analysis, adjudication sheets (6–7 h) | Merges, README deployment guide, offline demo, JSON API, Docker, notebook, clean-clone verification, final report draft (7–8 h) |
| Sarwar Karim Akhand (S.K.A.) | Data and knowledge-base requirements | Expanded contacts, scenarios, outbound cases, split manifest, static checks (`4fad21f`, `f2bd392`) | Preprocessing validation, chunking, business isolation, 24 tests (2–3 h) | Policy review S1–S48, F1–F5 sources, S1/S3 fix, Q07 (`ab9117e`) | Policy corrections in both packs, retrieval evaluation, Q17/Q20 findings, 11 tests | Verified milestone integration, reproduced corrected M5 retrieval and consolidated final-report evidence. **Post-deadline, 13 Dec 2026.** Completed the offline BM25 reliability study, parameter sweep, negation diagnostics and reproducibility checks. |
| Omkar Shankar Pawar (O.S.P.) | Research on the problem and evaluation | To confirm (no M2 record) | Evaluation methodology, error analysis (4–5 h) | Manual review of judge-flagged claims, statistics script, latency/cost breakdown, IN03/IN06/IN07 error analysis | M5 slides and report editing (2–3 h) | Reviewer B adjudication of 90 episodes, `review_b_helper.py` (3 h) |
