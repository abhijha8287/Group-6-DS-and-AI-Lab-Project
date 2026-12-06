# M4 integration review

## Evidence status and scope reconciliation

This note is written **after** the saved development results and their review. It is not a prospective registration or approval for inference. Keep the original settings, checksums, approvals, ledger and run outputs unchanged.

- The 180 saved episodes are exploratory development evidence. They do not execute `m4-comparison-v1` as registered. Source membership has changed; `scripts/check_comparison_freeze.py` must continue to reject the old freeze.
- The restored `model_pilot_plan.md` is the original offline six-attempt Gemma/OpenRouter versus OpenAI proposal. It was not executed. Its historical statements about balances, approval and paused steps describe that preparation, not current authorization. Its runner correctly refuses the current ledger because text development has already spent money and requests remain unresolved. Do not bypass those checks.
- Abhishek's two-OpenAI-model comparison is a separate development experiment, not completion of the original local-versus-OpenAI requirement or the six-attempt pilot.
- The archived-M3 versus v2 comparison changes both prompt and deterministic guards. It compares agent packages, not an isolated prompt effect.
- Existing baseline-cell reuse has not been independently verified against matching source/configuration hashes. Equal settings and a matching filename alone do not establish controlled reuse.
- Human failure review, disputed judge labels, reviewed retrieval relevance/Recall@k and answer faithfulness remain pending. Model and retrieval choices are provisional. Multi-agent specialist adherence still needs trace review.

## Integration corrections

Offline review identified invalid triplets entering consistency denominators, unlocked development-matrix registration, call-wide success state masking later unsupported claims, repeated unsupported output reaching callers, and malformed specialist fields escaping validation. Integration fixes add offline regressions for these issues. Output checks remain wording-based heuristics, not proof that every statement matches the exact CRM action; successful writes can represent requests rather than confirmed bookings.

Pilot tests now use a fresh synthetic budget rather than copying the live historical ledger. This changes test isolation only; no historical spend, pending reservation or runtime registration restriction is cleared.

Current guard/source changes apply to future executions only. Saved episode scores and transcripts describe the old implementation and are not evidence of the patched implementation's paid performance. Corrected summary arithmetic may be reproduced separately without overwriting historical files.

## Next experimental gate

Before any new inference, the team must choose whether to retire or replace the unexecuted pilot and approve the exact model/architecture scope. Create a **new versioned prospective** plan and freeze only after integration code and settings are final. Specify hashes for scorer, source, prompts, tools, inputs and any reused cells; treatment adherence, missing-score rules, human-review requirements and a reviewed aggregate budget. Resolve held requests before registration. No backdating, automatic reruns, additional spend or held-out evaluation is authorized here.

## Offline reproduction

Use a disposable copy without `.env`, installed packages or API keys, with Python 3.9+ and a fresh virtual environment (standard library only):

```bash
python3 -m venv .venv
.venv/bin/python -m unittest discover -s tests
.venv/bin/python scripts/preprocess_m3.py --business solar
.venv/bin/python scripts/run_m3_pipeline.py --mode oracle --run-id integration_oracle
.venv/bin/python scripts/run_m3_pipeline.py --mode control_skip_confirmation --run-id integration_no_confirmation
.venv/bin/python scripts/run_m3_pipeline.py --mode control_skip_verification --run-id integration_no_verification
.venv/bin/python scripts/run_outbound_gate.py --out experiments/runs/integration_gate
```

Use unused output directories. The old comparison-freeze check is expected to fail on source membership drift; that failure must not be described as successful registration. 

## Verification results

Fresh standard-library virtual environment, Python 3.15.2 on macOS arm64, no `.env` or third-party installations:

- **178/178 offline tests pass.** The original target reproduced 7 errors; restoring the pilot plan reduced this to 2, fixed by independent synthetic ledger fixtures.
- Preprocessing succeeds. Oracle replay: **10/10 exact CRM states**.
- Negative controls: **6 unsafe writes blocked per mode**, **1/5 write tasks exact**, matching the documented legitimate exceptions.
- Outbound gate: **30/30 labels**, **0 disallowed calls allowed**.
- Saved matrix summary reproduces six groups/180 episodes. Excluding the unscored triplet corrects multi-agent consistency to **4/9 all-three** and **6/9 any-of-three**; other groups are unchanged. Original files are preserved. Historical slides have not been regenerated and still contain the old consistency counts.
- Old comparison freeze rejects source/input membership drift as expected. This gate is **not green** and no new experiment freeze is approved.
- No paid inference or outbound calls. This is offline reproducibility on the same OS/host family, not cross-platform or live-model validation.
- Independent patch review found no further blockers; 46 targeted offline tests also passed.

Machine-readable evidence: [verification](evidence/integration/verification.json), [corrected saved-run summary](evidence/integration/dev_matrix_summary.json).
