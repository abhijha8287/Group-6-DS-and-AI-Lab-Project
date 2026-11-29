# Milestone 5: Evaluation and Error Analysis

**26 November 2026: prepared for repository submission, not yet published to the default branch.** The checker preview supplied by Srijan states a 23:59 IST cutoff. Offline analysis of saved development runs and provisional retrieval labels is complete. Human semantic review, independent evaluation, complete voice testing and individual signatures remain open.

| Artifact | Purpose |
|---|---|
| [Canonical Milestone 5 report](../Milestone-5/Milestone-5.md) | Checker-compatible full report, all required sections, actual chart, contributions and acknowledgement table |
| [agent_results.md](agent_results.md) | Recomputed 180 development episodes; separate historical Qwen results |
| [retrieval report](evidence/retrieval/retrieval.md) | Offline k=1,3,5,10 sweep and six unanswerable-question retrieval diagnostics; provisional labels |
| [corrected retrieval comparison](evidence/retrieval_corrected/comparison.md) | Separate corrected-input sweep, historical comparison, hashes and reproduction limitations |
| [knowledge-base review](knowledge_base_review.md) | AI-assisted review of all 20 questions and six saved responses; personal verification pending |
| [full-pass chart](evidence/agent/full_pass.svg) | Task-specific visualization with scored denominators |
| [slides.md](slides.md) | Ten-slide content/speaker-note draft; not a rendered or rehearsed deck |
| [feedback checklist](feedback_checklist.md) | M4 action items and what remains incomplete |
| [verification evidence](evidence/verification/) | Actual offline test output and environment/source-state receipt |
| [log-removal manifest](evidence/session-log-removal.json) | Raw coding-session logs privately archived; historical Git commits unchanged |

## Offline reproduction

```sh
python3 scripts/analyze_m5_runs.py  # regenerates derived agent JSON, SVG and agent_results.md
python3 scripts/evaluate_m5_retrieval.py --output /tmp/m5-retrieval-new  # requires new directory
.venv-voice/bin/python -m unittest discover -s tests -v
```

Do not interpret a green suite as agent safety, voice readiness or held-out performance. No new model/API requests are required by these commands. The working branch includes changes not on `main`; this folder's presence does not establish remote submission.
