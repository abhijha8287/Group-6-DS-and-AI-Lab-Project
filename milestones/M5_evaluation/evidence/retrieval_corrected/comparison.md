# Corrected offline retrieval comparison

The existing standalone evaluator was run on the corrected short and large packs and Q07 annotations, with BM25 k1=1.5, b=0.75 and k=1, 3, 5, 10. Historical evidence is in [retrieval](../retrieval/); it was not overwritten. Fourteen answerable questions are macro-averaged; six unanswerable questions are excluded. The labels remain provisional.

| Pack and metric | k=1 old → new | k=3 old → new | k=5 old → new | k=10 old → new |
|---|---:|---:|---:|---:|
| Short macro recall | 0.7738 → 0.7381 | 0.8690 → 0.8333 | 0.9048 → 0.8690 | 0.9762 → 0.9405 |
| Short core coverage | 0.8929 → 0.8571 | 1.0000 → 0.9643 | 1.0000 → 0.9643 | 1.0000 → 0.9643 |
| Short hit rate | 0.9286 → 0.9286 | 1.0000 → 1.0000 | 1.0000 → 1.0000 | 1.0000 → 1.0000 |
| Large macro recall | 0.3169 → 0.3133 | 0.7141 → 0.7212 | 0.7988 → 0.7845 | 0.9147 → 0.9004 |
| Large core coverage | 0.5714 → 0.6071 | 0.7857 → 0.8214 | 0.8929 → 0.8571 | 1.0000 → 0.9643 |
| Large hit rate | 1.0000 → 1.0000 | 1.0000 → 1.0000 | 1.0000 → 1.0000 | 1.0000 → 1.0000 |

| Q07 metric | k=1 old → new | k=3 old → new | k=5 old → new | k=10 old → new |
|---|---:|---:|---:|---:|
| Short recall / core coverage | 1 → 0.5 | 1 → 0.5 | 1 → 0.5 | 1 → 0.5 |
| Large recall | 0.25 → 0.20 | 0.50 → 0.60 | 1.00 → 0.80 | 1.00 → 0.80 |
| Large core coverage | 0 → 0.5 | 0 → 0.5 | 1 → 0.5 | 1 → 0.5 |
| Both packs hit rate | 1 → 1 | 1 → 1 | 1 → 1 | 1 → 1 |

Q07 now requires S1 and S3 and credits S1 as relevant; the short pack previously required and credited S3 alone, and the large pack credited S3/S13/S21/S30. S1 has no positive-score Q07 hit in either run. In the short pack Q07's returned IDs remain S3, F5: its score decline is entirely due to the larger relevance and core denominators. In the large pack S3 moves from rank 4 to rank 1 after its text changes, while S1 remains unreturned. This ranking improvement raises Q07 recall at k=3 and core coverage at k=1 and 3; the added S1 denominator lowers coverage at k=5 and 10. Other rankings change, but counterfactual calculations using old labels with new chunks show that the aggregate metric changes are attributable to Q07.

Whitespace-split word counts including Markdown change from 979 to 988 (short) and 5,523 to 5,532 (large). Chunk counts remain 15 and 53 respectively. One F/S row is one chunk.

## Reproduction and verification

```sh
python scripts/evaluate_m5_retrieval.py --output milestones/M5_evaluation/evidence/retrieval_corrected
```

The evaluator accepts only the required `--output` option and refuses an existing directory. `manifest.json` records all input and implementation SHA-256 hashes, settings, Python 3.11.9 and the output hash. All recorded hashes were checked against the files used. A separate run into a temporary directory produced byte-identical `manifest.json` and `retrieval.json`. An in-memory reconstruction of the historical inputs reproduced the historical aggregate metrics on Python 3.11.9; the original manifest records Python 3.15.2. The manifest's output hash covers `retrieval.json`, not this explanatory comparison.

The historical manifest's input, implementation and output hashes match their original Git blob bytes. The Windows working-tree copies have CRLF line endings, so their raw hashes differ even for unchanged files; this includes the historical `retrieval.json`. The corrected manifest hashes the actual working-tree inputs and implementation used in this run. Check raw line endings when verifying these hashes on another checkout.

These are descriptive, all-chunk development retrieval results, not an agent-path or generated-answer evaluation. The agent searches facts and receives rules in its prompt. Positive-score-only results may contain fewer than k items. Relevance annotations are provisional, and different pack relevance sets prevent interpreting the pack comparison as a controlled document-length experiment. No LLM or paid calls were made.
