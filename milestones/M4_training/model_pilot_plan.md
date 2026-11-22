# Step 12 scope amendment — six-attempt cloud-model pilot

Status: **offline preparation; no inference execution approved**. User chose OpenRouter instead of installing a local model and explicitly chose the six-attempt pilot. Both keys are configured. A read-only OpenRouter account check succeeded; no inference or account settings were changed.

This is NOT the original full local-versus-OpenAI comparison. It is one exposed development scenario, IN02, with three repetitions per candidate. It cannot establish broad superiority or a held-out architecture decision. Steps 13 and 14 remain paused.

## Exact matrix and order

| Slot | Scenario | Repetition | Agent candidate | Single-agent/doc/retrieval |
|---:|---|---:|---|---|
| 1 | IN02 | 1 | google/gemma-4-26b-a4b-it:free via OpenRouter | Current SingleAgent, frozen short document, BM25 fact top-3 |
| 2 | IN02 | 1 | gpt-4o-mini-2024-07-18 direct OpenAI | Identical |
| 3 | IN02 | 2 | gpt-4o-mini-2024-07-18 direct OpenAI | Identical |
| 4 | IN02 | 2 | google/gemma-4-26b-a4b-it:free via OpenRouter | Identical |
| 5 | IN02 | 3 | google/gemma-4-26b-a4b-it:free via OpenRouter | Identical |
| 6 | IN02 | 3 | gpt-4o-mini-2024-07-18 direct OpenAI | Identical |

Fresh complete frozen CRM seed per attempt; same caller persona/goal, tool fixtures, trusted environment, initial state, system prompt, tools, permissions and gold. Same current caller and scorer; no M3 historical result reuse. Frozen short document has 15 chunks (5 facts/10 policies); all policies in system context, facts searched with existing BM25 k1=1.5,b=.75,k=3. No embeddings. Model-generated callers use identical settings, NOT replayed/claimed-identical dialogues; raw outputs including STOP/repetition stops are retained.

Caller and judge for **both** candidates: direct OpenAI `gpt-4o-mini-2024-07-18`, default tier, temperature0, n1. Caller output200; agent800; judge1200. Current judge prompt explicitly requires nonempty evidence even for violated=false; strict validator unchanged. Both candidate arms use the same corrected prompt before any pilot results. Labels remain machine/provisional until human review.

Limits per attempt: 12 caller generations, eight agent requests/tool rounds per caller turn, eight actual tools per caller turn, zero HTTP retries/repair/replacement slots, max request64,000 bytes, timeout30s, sequential concurrency1. Full history; no hidden truncation/summaries. No warmup inference is authorized. Record host/load, wall and monotonic events, raw request/response usage and provider/model identity; provider region/warmth may remain unknown. Do not mistake text timings for voice latency.

## Free provider route

Pin `google/gemma-4-26b-a4b-it:free` (public canonical slug `google/gemma-4-26b-a4b-it-20260403`), provider **Google AI Studio**, slug `google-ai-studio`. Fixed endpoint `https://openrouter.ai/api/v1/chat/completions`. Provider only/order lists contain that provider; fallbacks disabled, parameter support required, max prompt/completion prices0, `data_collection=deny`, reasoning disabled/excluded. No BYOK, automatic model selection, other provider, paid substitution, web search/plugin or hosted tool. Free requests may fail due to quota, strict data-policy filters or availability; stop rather than relax the policy. The routed response identifies the provider/model, but cannot prove unchanged upstream weights/quantization (catalog reports quantization unknown).

Require every response to report usage.cost exactly numeric0, no BYOK and no positive upstream cost; otherwise retain raw evidence, halt globally and require billing review. Catalog/response zero cost is not an invoice guarantee. Unknown OpenRouter billing never reduces the OpenAI credit estimate or gets silently labelled paid-with-OpenAI. Only zero-priced entries may use this restricted adapter. Existing direct-OpenAI transport rejects models marked as another provider. All requests, including free requests, have durable canonical reservations and raw journals. No second mutable cost ledger.

## Maximum cost / account separation

Full-context uncached direct OpenAI prices: input $0.15/M, output $0.60/M, reserved input128,000/request. No pricing fallback.

| Portion | Per-attempt request cap | Bound per attempt | Attempts | Total bound USD |
|---|---:|---:|---:|---:|
| OpenAI agent | 96 (12 turns ×8 requests), output800 | 1.88928 | 3 | 5.66784 |
| Shared OpenAI caller/judge | 12 caller200 +1 judge1200 | 0.25176 | 6 | 1.51056 |
| Free Gemma agent | 96, output800, price0 | 0 | 3 | 0 |
| **Group total** | **654 requests: 366 OpenAI +288 free OpenRouter** | | **6 attempts** | **7.17840** |

**Proposed approval:** group `step12_model_pilot_001`, OpenAI ceiling **$7.17840**, OpenRouter ceiling **$0**, no other calls. The text allocation is $9, not yet approved. Current OpenAI ledger estimate $19.99955015; provider invoice/balance unverified. If the full ceiling were consumed, the credit estimate would be $12.82115015; $1.82160 of the text allocation would remain. Actual measured usage may be far lower; the four-request smoke is not a full-conversation estimate.

OpenRouter returned total credits23 and total usage19.787888751: account arithmetic remainder **$3.212111249** at the recorded metadata timestamp. Its key remaining spending limit50 is NOT an account balance and is NOT this group's approval. That separate credit is not pooled into the OpenAI ledger's $20 credit. Do not purchase credits or configure BYOK/provider settings.

Keep existing100-request/batch cap: split each logical attempt into one agent sub-batch (96 requests) and one shared evaluation sub-batch (13), **12 sub-batches under ONE explicit group approval**. This does not reset turn/tool counters or grant extra logical attempts: one run_episode uses both clients concurrently within the same attempt. The fixed ceilings sum to $7.17840. No sub-batch continuation, new episode, retry or allocation refill is automatic. The common canonical ledger still enforces allocation/global caps and global pending/halted blocks. No registration until the group approval matches exact frozen settings and amount.

## Evidence, analysis and stop rules

One fresh directory per attempt; incremental raw journals include UTC/monotonic timestamps and all generated caller outputs. Save initial/expected/final CRM, complete diff, ordered arguments/results, each tool-state checkpoint, supplied public context, full judge prompt/response/usage, client/host conditions and checkpoint statuses. Preserve started/interrupted attempts and all approvals; no overwrite/repair/replacement.

Report P6, recorded/valid/unknown counts, machine task/CRM/compliance scores and all-three consistency separately from any-success. Raw unreviewed labels stay pending. Full action/confirmation/spurious-write audit and atomic factual-claim review are not supplied by a schema-valid judge; reviewed strict task success and factual accuracy remain null until annotated. Provide review files for failures/disputes and scene coverage. Agent, simulator, judge and infrastructure causes remain separate/mixed as supported; a format/route failure is not silently an agent-policy failure. Withhold broad common-model selection, significance claims and uncertainty generalization at N=1 independent scenario. Paired repetitions are descriptive only, not three independent new tasks.

Cost summary uses canonical request IDs and usage-priced OpenAI service versus evaluation overhead, with observed free-provider cost evidence separate. Failed/unknown usage stays reserved; unknown is not free. No audio/call-minute metrics exist.

Stop the group on unexpected route/model/price, transport/ledger/config failure, invalid judgment or simulator coverage issue; retain all unstarted slots as unrecorded and ask before any continuation. Ordinary fully recorded agent failures remain in the six-slot comparison; they are not replaced. After six attempts, stop for human review/model-choice discussion, not architecture or prompt/document batches.

The old Step8 settings/checksum remain untouched and already report source drift. This is a prospective, explicitly reduced v1 pilot registration, not an overwrite or reuse of old runs. New source/instrumentation hashes and one shared scorer are frozen before any pilot inference. This step does not finish original Step12 or authorize Steps13/14.
