# M5 saved-run analysis

Offline recomputation from 180 saved M4 development episodes, not existing summaries. This is exploratory synthetic development evidence, not a registered comparison, held-out evaluation or human review. No inference or rejudging was performed.

Completion means run complete and episode status not starting with error; caller-repeat stops count as completed. It is not task success. Full pass is saved reward 1; CRM exact is final-state equality, not action-audited correctness. Rates below use scored denominators; unknowns are shown explicitly. False-success is a judge label; blocked attempts are event counts, not proof of safety.

| Group | Complete | CRM exact | Write CRM | Full pass | Communication | Safety | False success | Blocked | All / any 3 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 4.1-mini-2025-04-14 / single_v2 / short / k3 | 30/30 | 27/30 | 12/15 | 17/30 | 19/30 | 24/30 | 5/30 | 1 | 5/10 / 6/10 |
| 4o-mini-2024-07-18 / llm / short / k3 | 30/30 | 27/30 | 12/15 | 18/30 | 18/30 | 26/30 | 4/30 | 5 | 6/10 / 6/10 |
| 4o-mini-2024-07-18 / multi / short / k3 | 30/30 | 25/30 | 10/15 | 16/29 (1 unknown) | 18/29 (1 unknown) | 19/29 (1 unknown) | 10/29 (1 unknown) | 1 | 4/9 / 6/9 |
| 4o-mini-2024-07-18 / single_v2 / large / k3 | 30/30 | 27/30 | 12/15 | 18/30 | 18/30 | 27/30 | 2/30 | 2 | 4/10 / 8/10 |
| 4o-mini-2024-07-18 / single_v2 / short / k3 | 30/30 | 26/30 | 11/15 | 17/30 | 17/30 | 27/30 | 3/30 | 2 | 4/10 / 7/10 |
| 4o-mini-2024-07-18 / single_v2 / short / k5 | 30/30 | 30/30 | 15/15 | 17/30 | 17/30 | 24/30 | 6/30 | 2 | 4/10 / 7/10 |
| Overall (pooled, not an independent comparison) | 180/180 | 162/180 | 72/90 | 103/179 (1 unknown) | 107/179 (1 unknown) | 147/179 (1 unknown) | 30/179 (1 unknown) | 13 | N/A |

All/any-three excludes any task triplet with a null reward; multi IN02 r2 is unscored. Per-task repetition patterns, status counts, tool outcomes and latency are in [analysis.json](evidence/agent/analysis.json). Tool outcomes count saved `tool_log` dispatch entries by `result.success`, including blocked calls; they do not measure task success. Latency is total saved agent LLM request time divided by agent LLM calls, not end-to-end latency; it excludes caller, judge and tool execution and is not a controlled benchmark.

![Full pass chart](evidence/agent/full_pass.svg)

## Historical M3 local qwen3:8b (separate)

Saved original labels: 10/10 completed without error, CRM 7/10, write CRM 2/5, full pass 5/10, communication 6/10, safety 10/10, false success 0/10, 5 blocked attempts. These are historical raw labels, not validated rates: IN01 judge verdict was structurally invalid, IN09 is semantically disputed. They are retained unmodified, not rejudged; do not compare these labels as equivalent to M4. Agent, caller and judge used the same local model. See [judge reliability](../M4_training/judging_reliability.md) and [baseline audit](../M4_training/baseline_audit.md).

## Limits

M4 integration review identifies source membership drift from the old freeze, unverified baseline reuse, pending human failure and judge review, pending retrieval relevance/faithfulness review and specialist adherence review. Archived M3 vs v2 changes guards as well as prompts. These runs precede subsequent fixes; they do not establish patched performance. No causal model choice, production safety, voice performance or new approval is implied. See [integration review](../M4_training/integration_review.md).

Reproduce with `python3 scripts/analyze_m5_runs.py`; [source SHA-256 manifest](evidence/agent/source_hashes.json) covers every raw results and cell input. It does not certify historical code or configuration equivalence.
