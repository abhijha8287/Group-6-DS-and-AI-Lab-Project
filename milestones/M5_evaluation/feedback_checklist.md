# M4 feedback closure for M5

26 November 2026. Status refers to this working branch, not the submitted `main`. AI-assisted preparation is not human approval.

| Feedback/action | Evidence added or already available | Status / remaining work |
|---|---|---|
| System prompt excerpt and all nine tools | [M5 Appendix A](report.md#appendix-a-system-prompt-excerpt-and-complete-tool-summary), linked full schemas | Documented |
| Chunking, BM25 parameters, top-k rationale | M5 §2.1 | Documented; top-3 not claimed optimal |
| k=1,3,5,10 retrieval sweep | [Historical sweep](evidence/retrieval/retrieval.md); [corrected comparison](evidence/retrieval_corrected/comparison.md) | Corrected S1/S3/Q07 inputs evaluated offline with unchanged BM25 settings; original evidence preserved. Labels provisional; no agent answer-quality claim. |
| Human review of relevance labels | [Reviewed labels](../M4_training/policy_packs/questions.json); [AI-assisted review](knowledge_base_review.md) | Srijan reviewed on 25 Nov and decided three changes. Later AI-assisted review covered all 20 questions for Sarwar's personal verification; independent human review and final adjudication remain pending. |
| Six unanswerable questions: abstention and faithfulness | [Saved answers and traces](evidence/unanswerable/results.json); [later review](knowledge_base_review.md) | Original review recorded 6/6 abstained, 3/3 factual answers grounded and 0 writes; Srijan judged 5 actions correct and Q16 partial. Later review disputes Q17 grounding and flags Q17/Q20 large-pack rationale versus short-pack run, plus action-rubric ambiguity. Original verdicts retained; adjudication pending. |
| Sarwar's M4 policy correction and M5 verification | [M4 source review and audit](../M4_training/policy_packs_report.md); [corrected evidence](evidence/retrieval_corrected/comparison.md) | Prior S1/S3/Q07 correction carried forward without replacing M5 labels. New focused offline suites: 9 + 2 passed; hashes verified and temporary reproduction byte-identical. Windows CRLF caveat documented; no paid calls in follow-up. |
| Repeated controls labelled correctly | M5 §1/§5; M4 follow-up | Re-verifications, not independent agent experiments |
| Remove large raw agent-session logs | [Removal manifest](evidence/session-log-removal.json) | 13 files archived outside repo and removed from working tree; historical Git history not purged |
| Single vs multi-agent | Runtime and 180-episode matrix already on newer branch; [raw-run analysis](agent_results.md) | Actual development comparison reported; not independent final evaluation |
| STT/TTS comparisons | [M5 §8.1](../Milestone-5/Milestone-5.md#81-full-cascade-41-recorded-sessions) cascade over `gpt-transcribe` with four caller voices; [§8.2](../Milestone-5/Milestone-5.md#82-realtime-speech-to-speech) Realtime mini vs full; [voice analyses](evidence/voice/README.md) | Partial: WER, deletion share and critical-field survival by voice and scenario, plus Realtime write accuracy and dead air. Cascade agent replies are unscored; audio reviewed on a 9-clip author sample |
| Model comparison | 4o-mini vs 4.1-mini fixed caller/judge; Realtime mini vs full on the same write calls | Reported with scope/cost caveats |
| Prompt comparison | Archived prompt/no-v2-guards vs single_v2 | Reported honestly as confounded; **isolated prompt experiment not done** |
| Setting/change/result experiment summary | M5 §4 and raw-run tables | Added |
| Missing M3 Qwen results and model-switch rationale | M5 §4.2, separate raw historical analysis | Added; old judge labels remain disputed/unreviewed |
| Replace synthetic smoke/oracle showcases | M5 §5 links actual LLM task conversations, including Qwen failures | Added; callers/data remain synthetic and are labelled |
| Agent-level metrics | Recomputed CRM/write/full-pass/communication/safety/false-success metrics, tool outcomes and request latency in analysis JSON; dental and furniture business packs | Added; language judgments remain provisional |
| Scope of gate results | Explicit harness/agent separation throughout M5 and M4 follow-up | Documented |
| Error analysis and visualizations | [M5 §7](../Milestone-5/Milestone-5.md#7-error-analysis) patterns table, §4.4, §4.5, §5 plots | Added |
| All members present and contribute | Proposed slide outline and contribution/acknowledgement checklist | **Needs team participation:** no invented contributions or signatures |
| Protected test and final selection | [Frozen held-out IDs](../../experiments/runs/m5_expanded/freeze.json); [M5 §4.4](../Milestone-5/Milestone-5.md#44-expanded-solar-run-and-first-held-out-check) | Solar 15/36, Dental 20/36, Furniture 8/26 on hash-frozen held-out IDs. All cases AI-generated; no independent benchmark and no audio holdout |
| Main-branch submission | Branch state recorded; report linked from root README | Recorded on `srijan-m4` |
