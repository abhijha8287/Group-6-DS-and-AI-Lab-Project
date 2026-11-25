# M5 offline standalone retrieval sweep

This is a descriptive development-data analysis, not the blocked model/architecture comparison. Labels were AI drafts, reviewed on 25 Nov 2026 (AI second review; Srijan decided three flagged changes: Q11 +S8, Q13 large +S32, Q17/Q20 expected action to clarification). Single reviewer; not certified exhaustive. No agent answers, provider calls or paid requests were made.

The existing BM25 defaults (`k1=1.5`, `b=0.75`) index all chunks: 5 sourced facts and 10 sandbox rules in short; 5 sourced facts and 48 sandbox rules in large. Only positive-score results are returned, in stable document order for score ties. Results at k use up to the first k returned items; fewer than k matches are not padded. The actual agent path instead builds a **fact-only** index and supplies policies in its prompt; it uses top-k 3. These results do not measure agent-path recall or the total context actually supplied to an agent.

## Results

Fourteen answerable questions are the macro-average denominator for every column; the six unanswerable questions are excluded. Per-question recall divides distinct retrieved relevant section IDs by all draft relevant IDs for that pack. Canonical coverage uses the required core IDs as its separate denominator. Hit rate counts questions with at least one relevant ID. Different packs have different relevance sets, so differences are not a controlled estimate of a document-length effect.

| Pack | Metric | k=1 | k=3 | k=5 | k=10 |
|---|---|---:|---:|---:|---:|
| Short | Reviewed relevance macro recall | 0.7738 | 0.8690 | 0.9048 | 0.9762 |
| Short | Canonical core macro coverage | 0.8929 | 1.0000 | 1.0000 | 1.0000 |
| Short | Any-relevant hit rate | 0.9286 | 1.0000 | 1.0000 | 1.0000 |
| Large | Reviewed relevance macro recall | 0.3169 | 0.7141 | 0.7988 | 0.9147 |
| Large | Canonical core macro coverage | 0.5714 | 0.7857 | 0.8929 | 1.0000 |
| Large | Any-relevant hit rate | 1.0000 | 1.0000 | 1.0000 | 1.0000 |

## Unanswerable-query diagnostics

These are the top three returned section IDs, not answerability judgments or evidence of correct behavior. Full ranked IDs, scores, text, source metadata, expected actions and missing-information annotations are in `retrieval.json`. Q20 short returned only two positive-score results.

| Question | Short top 3 | Large top 3 |
|---|---|---|
| Q15 refund amount | F5, S5, S2 | F5, S22, S46 |
| Q16 structural suitability | F1, S9, F4 | S16, S19, S15 |
| Q17 blackout capability | F2, S9, F4 | S19, F2, S9 |
| Q18 callback availability/save | S4, S2, S3 | S24, S4, S23 |
| Q19 matching identity | S6, S8, S5 | S14, S6, S27 |
| Q20 subsidy guarantee | F3, S4 | F3, S20, S41 |

Retrieval alone cannot measure abstention, answer accuracy, factual accuracy or context faithfulness. Those require actual agent answers and appropriate evidence/review; abstention and answer accuracy are explicitly null in the machine-readable results. These six questions also have provisional unanswerability annotations.

## Reproduction

From the repository root, write to a **new** directory (the script refuses existing paths):

```sh
python3 scripts/evaluate_m5_retrieval.py --output milestones/M5_evaluation/evidence/retrieval/repeat
python3 -m unittest discover -s tests -p 'test_m5_retrieval.py' -v
python3 -m unittest discover -s tests -p 'test_policy_packs.py' -v
```

`manifest.json` records input and implementation SHA-256 hashes, the Python version, settings and the `retrieval.json` hash. Output is deterministic for the recorded inputs and implementation on the same Python version; the tests compare two complete output directories byte-for-byte. No existing evidence is overwritten.
