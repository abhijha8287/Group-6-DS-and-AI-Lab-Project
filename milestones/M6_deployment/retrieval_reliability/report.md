# M6 offline retrieval reliability study

**Sarwar Karim Akhand · Completed 13 December 2026 (Asia/Kolkata) · Post-deadline follow-up to the 10 December M6 submission deadline**

## Motivation and method

The corrected M5 evaluator indexed every factual and policy chunk. The text, voice and v3.1 agent paths call the shared chunker, filter to `sourced_fact` before building BM25, and supply sandbox rules separately in the prompt. This study replays that index construction on each M4 Solar policy pack and passes the existing question text directly to search. It measures section retrieval with fixed queries. Tool query formulation, prompt handling and generated answers are outside its scope. [M5 corrected evidence](../../M5_evaluation/evidence/retrieval_corrected/comparison.md), [text path](../../../src/voice_agent/pipelines/episode.py), [voice path](../../../src/voice_agent/voice/session.py), [v3.1 path](../../../src/voice_agent/inference/prompt_v3_1.py), [search tool](../../../src/voice_agent/inference/crm.py).

The short and large standalone indices contain 15 and 53 chunks. Both agent-path indices contain the same five facts in the same order. The study uses the existing pack-specific relevance and required-section IDs from the provisional annotations. A question's cohort comes from its answerability and the kinds of its relevant sections in that pack. Q01–Q04 have factual canonical core in both packs. The expanded pack also credits policy evidence for each. [M4 annotations](../../M4_training/policy_packs/questions.json).

| Pack | Factual | Mixed factual-policy | Policy-only | Unanswerable | Fact recall / MRR eligible | Core fact eligible |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Short | 4 | 0 | 10 | 6 | 4 | 4 |
| Large | 0 | 4 | 10 | 6 | 4 | 4 |

For the matched index comparison, both rankings are scored against the same factual subset of each query's labels. Policy hits still occupy their original ranks in the standalone search. Core factual coverage uses the factual subset of required IDs. Each coverage metric averages the fraction of its eligible query's labels found by the cutoff. MRR averages the reciprocal rank of the first labelled hit in the full positive-score ranking, with zero for an eligible miss. Empty label sets are excluded from the corresponding metric. Ties retain input order, and a cutoff may have fewer results than requested. The historical all-label view of standalone retrieval uses its 14 answerable questions per pack.

## Default BM25 results

| Label scope | Pack | Index | Eligible n | R@1 | R@3 | R@5 | MRR | Core coverage @1 / @3 / @5 |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| Factual | Short | Agent facts | 4 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 / 1.0000 / 1.0000 |
| Factual | Short | All chunks | 4 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 / 1.0000 / 1.0000 |
| Factual | Large | Agent facts | 4 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 / 1.0000 / 1.0000 |
| Factual | Large | All chunks | 4 | 0.5000 | 1.0000 | 1.0000 | 0.7500 | 0.5000 / 1.0000 / 1.0000 |
| All annotated | Short | All chunks | 14 | 0.7381 | 0.8333 | 0.8690 | 0.9524 | 0.8571 / 0.9643 / 0.9643 |
| All annotated | Large | All chunks | 14 | 0.3133 | 0.7212 | 0.7845 | 1.0000 | 0.6071 / 0.8214 / 0.8571 |

The default all-chunk run reproduces the corrected M5 recall and core coverage at the shared cutoffs, and matches the stored top-10 section IDs and scores for all 40 pack-query pairs. In the large all-chunk index, S16 outranks F1 for Q01 (roof suitability and permission), and S19 outranks F2 for Q02 (blackout backup). The policy rows are relevant under the full labels. F1 and F2 are both rank 2 there and rank 1 in the agent index.

Q07 asks about supported actions and cancellation. Both standalone indices return S3 but miss the required S1 at every rank. Q07 is policy-only, so its incidental F5 hit in the agent index has no factual score. Q15 has no labelled answer evidence and still returns F5 first in the agent index. F5 discusses the cancellation dispute without establishing a refund amount. That hit alone gives no evidence about abstention.

## BM25 sensitivity

All 25 combinations of `k1 ∈ {0.5, 1.0, 1.5, 2.0, 2.5}` and `b ∈ {0, 0.25, 0.5, 0.75, 1}` were run on each index with baseline tokenization. The reference is `k1=1.5, b=0.75`. The ranges include the reference. Stability counts use all 20 queries and compare ordered lists of IDs. Top-five Jaccard compares sets.

| Index | Factual R@1 range | Factual MRR range | Same top 1 / ordered top 5 vs default (of 20) | Same full ranking (of 20) | Mean top-five Jaccard |
| --- | --- | --- | --- | --- | --- |
| Agent facts (both packs) | 1.00 | 1.0000 | 20 / 20 | 20 | 1.0000 |
| Short all chunks | 1.00 | 1.0000 | 16–20 / 10–20 | 8–20 | 0.9500–1.0000 |
| Large all chunks | 0.25–0.75 | 0.5833–0.8750 | 15–20 / 4–20 | 1–20 | 0.8214–1.0000 |

Factual Recall@3 and @5 and core factual coverage at those cutoffs were 1.00 in every run. On the large standalone index, factual Recall@1 was 0.25 for every `k1` at `b=0` or `0.25`. It reached 0.75 for four `k1` values at `b=1`, compared with 0.50 at the default. With all labels, standalone Recall@1 ranged from 0.6667 to 0.7381 on short and stayed at 0.3133 on large. Large all-label core coverage at rank 1 still varied from 0.3571 to 0.7500. The full grid with every metric and stability count is in [metrics.json](evidence/metrics.json).

## Negation

The baseline stopword list removes `no` and `not`. The experimental tokenizer protects `no`, `not`, `never`, `neither`, `nor`, `without`, `cannot` and `none` in both queries and chunks. Only the first two were previously removed. It retains the original token boundaries, so contractions such as `doesn't` still split into `doesn` and `t`. The experiment uses the stock BM25 scorer at the default parameters.

Every reported factual and all-label metric was unchanged on the benchmark. The large all-chunk index changed 19 of 20 full ordered lists and one ordered top-five list (unanswerable Q20, where S4 and S41 switched places). Each agent index changed one list. For policy-only Q06, the top hit shifted from F1 to F5, and F3 was added. Neither has a factual relevance label for that question.

Five separate AI-generated diagnostic cases with designed labels had Recall@1 of **0.40 → 0.60** and MRR of **0.70 → 0.80**. Recall@3 and @5 stayed at 1.00. NEG01 and NEG02 improved from rank 2 to 1 when the relevant chunk shared the restored term. NEG03 worsened from rank 1 to 2 because `no` matched the permit-application distractor while the renewal evidence used `without`. NEG04 was unchanged because `never` was already retained. NEG05 was unchanged at rank 2 with the contraction. [Diagnostic inputs](negation_diagnostics.json), [diagnostic results](evidence/negation_results.json).

## Limitations and future work

The fact-only result covers four provisional questions over five shared factual chunks for one business. Identical fact indices across the packs leave the effect of adding factual material untested. The policy prompts, retrieval beyond the annotated labels, response grounding and abstention need separate evaluation. The parameter findings are descriptive for this benchmark. Future work could use independently authored and reviewed questions across businesses, larger and more varied factual corpora, and offline traces of actual tool query wording and evidence use.

Codex assisted with implementation, tests, analysis, the synthetic diagnostic examples and drafting this report for Sarwar Karim Akhand. The analysis reused the existing benchmark annotations as supplied. The new diagnostics have no independent human validation. Production defaults, fixtures and historical evidence are outside this change.

## Reproduction

Run from the repository root with Python 3.10 or later and an available IANA time-zone database. The checked-in run used Ubuntu under WSL with Python 3.10.12. The following Bash commands create two new output directories and compare the results byte for byte. The study made zero paid or network requests and required no model downloads.

```bash
study_tmp=$(mktemp -d)
PYTHONHASHSEED=1 python3 scripts/evaluate_m6_retrieval.py --output "$study_tmp/run-a"
PYTHONHASHSEED=42 python3 scripts/evaluate_m6_retrieval.py --output "$study_tmp/run-b"
diff -r "$study_tmp/run-a" "$study_tmp/run-b"
python3 -m unittest discover -s tests -p test_m6_retrieval.py
python3 -m unittest discover -s tests
```

Both offline runs produced byte-identical artifacts. The [manifest](evidence/manifest.json) records raw input, implementation and output SHA-256 hashes, scoring settings and Python version. [Per-query rankings](evidence/rankings.jsonl) include ordered section IDs and scores, missing labels at each cutoff and across the full list, and per-query metrics. JSONL rows join to question text and cohort by pack and question ID in [metrics.json](evidence/metrics.json). The focused suite passed 9 tests. Full discovery ran 440 tests including those nine, with 432 passing and 8 skipped.
