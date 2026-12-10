# M5 rerun plan: v2 (agent-managed identity) vs v3 (harness-managed identity)

Status: **prepared, not approved, nothing run.** No paid call has been made for this plan, the cost ledger is
unchanged, and every v3 runner refuses to register a paid batch until the user completes the approval steps below.

Goal: rerun the M5 evaluation with prompt version v3 (the harness verifies the caller before the call; no
`verify_identity` tool and no `contact_id` on writes) on the same tasks, model and repetitions as the archived
v2 runs, then compare the two runs pair by pair with `scripts/compare_identity_modes.py`.

## Rules for the whole run

- Run everything from **one checkout**: the one that holds the latest `experiments/cost_ledger.json` (merge this
  branch into it first). Never run a second checkout or worktree against another copy of the ledger.
- Run the commands **one after another, never in parallel**. The ledger allows only one paid request in flight
  across the whole ledger: any pending request blocks every later paid call until it is reconciled.
- Before step 1 and after any crash, check the ledger (it must print `pending [] halted []`):

  ```bash
  .venv-voice/bin/python -c "import json; d=json.load(open('experiments/cost_ledger.json')); print('pending', [r['id'] for b in d['batches'] for r in b['requests'] if r.get('status')=='pending'], 'halted', [b['id'] for b in d['batches'] if b.get('halted')]); print(d['totals'])"
  ```

- Every runner skips episodes already stored and never overwrites them. If a run stops part way, rerun the same
  command; it continues from the next episode. An episode that a budget refusal stopped is stored as an error and is
  **not** retried.
- Text runs: agent, caller and judge are all `gpt-4o-mini-2024-07-18`. Realtime runs: `gpt-realtime-2.1-mini` and
  `gpt-realtime-2.1` agents, with a `gpt-4o-mini` caller/judge, `gpt-4o-mini-tts` caller speech and `gpt-transcribe`.

## Verified cost figures (from `experiments/cost_ledger.json`)

These are settled usage plus held reservations of failed requests, priced with the ledger's own catalog
(`voice_agent.models.approval.batch_spend`).

| Run (v2, archived) | Ledger batches | Cost |
|---|---|---|
| Solar dev matrix single_v2, 4o-mini, short, k3, IN01–10 × 3 | `dm_4omini__single_v2__short__k3__*` (30) | $0.0918 |
| Solar dev matrix multi, same cells (optional in v3) | `dm_4omini__multi__short__k3__*` (30) | $0.1110 |
| Solar expanded IN11–40 + DEV11–16 × 3 (108) | `m5x_IN*`, `m5x_DEV*` | $0.2855 ($0.2662 settled + $0.0193 held by one timed-out request) |
| Dental IN01–40 × 3 (120, the reported run) | `m5x_dental_a2_*` | $0.3082 |
| Furniture IN01–40 × 3 (120, the reported run) | `m5x_furniture_a2_*` | $0.2798 |
| Aborted first attempts | `m5x_dental_IN*` / `m5x_furniture_IN*` | $0.0001 / $0.0234 |
| Six unanswerable questions | `m5_unanswerable_001` | $0.0032 |
| Realtime mini, the 15 write tasks (out of 30 pilot calls, $2.2615 in all) | `m5rt_rt21-mini_*` | $1.0927 |
| Realtime full, 15 write tasks | `m5rt_rt21_*` | $2.3076 (agent responses alone $2.1038) |

Known misreported figures (verified; the reports themselves are not edited here):

- `experiments/EXPERIMENT_LOG.md` gives **$0.6172** for m5_dental and **$0.8970** for m5_furniture. Both are the
  cumulative sum of *all* `m5x_*` batches at the time the summary was written (`run_m5_expanded.py` summary
  `spend_usd`): $0.6172 = Solar $0.2855 + dental $0.3083 + aborted furniture attempt $0.0234, and
  $0.8970 = $0.6172 + furniture $0.2798. The actual per-business costs are **$0.3082 (dental)** and
  **$0.2798 (furniture)** for the reported runs ($0.3083 and $0.3032 including the aborted first attempts).
- `milestones/Milestone-5/Milestone-5.md` says the 240 Dental and Furniture conversations cost "about $1.20".
  The ledger gives **$0.5880** ($0.3082 + $0.2798), or $0.6114 including the aborted first attempts.
- (Also seen: the m5_realtime_rt21 log row gives $2.12; that is close to the agent responses alone, $2.1038.
  With caller speech, transcription and caller/judge the full-model run cost $2.3076.)

Allocations now: `text_development` $4.00 with $1.9942 used ($2.0058 left); `audio_experiments` $9.00 with
$5.3776 used ($3.6224 left); `reserve` $2.00.

`run_m5_expanded.py --prompt-version v3 --summary` now reports `spend_usd` for its own batches only. The v2 summary
keeps its archived cumulative meaning and adds `spend_usd_own_batches`.

## What the v3 runs will create (from the dry runs)

| Runner | Output folder | Ledger batches | Estimate (archived v2 cost of the same episodes) |
|---|---|---|---|
| `run_dev_matrix.py --plan core --agent-version v3` | `experiments/runs/m4_dev_matrix/4omini__single_v3__short__k3__IN??__r?` (30 new cells, never the v2 cells) | `dm_4omini__single_v3__short__k3__<task>__r<rep>__eval` | $0.0918 |
| `run_dev_matrix.py --plan step13 --agent-version v3` (optional) | adds 30 `4omini__multi_v3__short__k3__*` cells; reuses the single_v3 cells | `dm_4omini__multi_v3__…__eval` | $0.1110 for the multi cells |
| `run_m5_expanded.py --prompt-version v3` | `experiments/runs/m5_expanded_v3` | `m5x_v3_IN11__r1` … `m5x_v3_DEV16__r3` (108) | $0.2855 |
| `run_m5_expanded.py --prompt-version v3 --business dental` | `experiments/runs/m5_dental_v3` | `m5x_dental_v3_IN01__r1` … `m5x_dental_v3_IN40__r3` (120) | $0.3082 |
| `run_m5_expanded.py --prompt-version v3 --business furniture` | `experiments/runs/m5_furniture_v3` | `m5x_furniture_v3_IN01__r1` … (120) | $0.2798 |
| `run_m5_unanswerable.py --prompt-version v3` | `milestones/M5_evaluation/evidence/unanswerable_v3` | `m5_unanswerable_v3_001` | $0.0032 |
| `run_m5_realtime.py --model gpt-realtime-2.1-mini --scope writes --prompt-version v3` | `experiments/runs/m5_realtime_rt21-mini_v3`, recordings `recordings/m5_realtime/rt21-mini_v3` | `m5rt_rt21-mini_v3_<business>_<task>__agent/__eval/__stt/__tts`; approval group `m5_realtime_v3_gpt-realtime-2.1-mini` | $1.0927 |
| `run_m5_realtime.py --model gpt-realtime-2.1 --scope writes --prompt-version v3` | `experiments/runs/m5_realtime_rt21_v3`, recordings `recordings/m5_realtime/rt21_v3` | `m5rt_rt21_v3_<business>_<task>__…`; approval group `m5_realtime_v3_gpt-realtime-2.1` | $2.3076 |

Text total: **$0.9685** without the optional multi cells, **$1.0795 (≈ $1.08)** with them. Realtime total: **$3.4003**.
The v3 prompts are slightly different in length and the conversations may take more or fewer turns, so treat these
as estimates, not limits.

## Approval steps (only the user can do these)

### A. Text: fill in the approval file

Edit `milestones/M5_evaluation/evidence/rerun_v3/text_approval.json` (committed as a template with nulls):

- `approved_by`: your name and where you approved it (e.g. "Srijan, chat 2026-12-11").
- `approved_at_utc`: the time of approval.
- `max_total_usd`: `"1.40"` (proposed), from the `text_development` allocation.
- To include the optional multi-agent cells, add `"dev_matrix:step13"` to `scopes`.

The runners refuse while any of these fields is null. The cap counts only the batches registered under this file
(all three text runners share it), and it is also written to each v3 batch as a ledger approval-group cap
(`m5_rerun_v3_text`), which the ledger checks before every request. Do not change `max_total_usd` after the first
paid batch: the ledger rejects inconsistent group caps, so a new cap needs a new `approval_group` name.

Note for the dev matrix: each cell's batch ceiling ($1.99, 100 worst-case requests) is larger than the whole $1.40
cap, so for v3 the dev-matrix runner requires room for one worst-case request ($0.0199) and relies on the ledger's
group cap as the hard stop. The archived v2 rule (all `dm_*` ceilings against the plan cap) is unchanged.

### B. Realtime: approve the group caps and the allocation move

The realtime runner takes the approval on its command line, as for the earlier `_canonid` run: a v3 run refuses
without `--approval` and `--group-cap` (`V3_GROUP_CAP` is `None` in the script). Each model has its own approval
group, and the group cap is a stop limit.

Before every Realtime response the ledger reserves the worst case: **$0.344** for mini and **$1.1008** for the full
model (32,000 input tokens at the audio rate). A response is refused if the group's spend plus that reservation
would pass the group cap, or if the allocation's spend plus the reservation would pass the allocation. So a run can
only finish if its cap is at least its spend plus one reservation:

- mini: about $1.09 + $0.34 → group cap **$1.50**
- full: about $2.31 + $1.10 → group cap **$3.45**

This means **a combined $3.60 cap cannot be split into two per-model caps that both finish** (for example mini $1.50
plus full $2.10 would stop the full model after about $1.00, roughly 6–7 of the 15 calls). The proposal is:

1. Approve an expected spend of ≈ $3.40 from `audio_experiments`, with group caps $1.50 (mini) and $3.45 (full)
   as stop limits.
2. Approve moving **$1.00 from `reserve` to `audio_experiments`** (9.00 → 10.00; reserve 2.00 → 1.00; total still
   $20.00). That leaves $4.62 of audio allocation, which is then the overall hard limit for new audio spend. The last
   full-model response still needs $1.10 of allocation headroom, so both runs finish only if they cost no more than
   about $3.52 together: a margin of $0.12 over the $3.40 estimate. If you want more margin, move $1.50 instead.

The allocation move is a ledger edit that the user makes (or explicitly asks someone to make). Change
`allocations.reserve` to `"1.000000"` and `allocations.audio_experiments` to `"10.000000"`, then append to
`allocation_changes`:

```json
{"at_utc": "<now>", "moved_usd": "1.000000", "from": "reserve", "to": "audio_experiments",
 "reason": "<who> approved the M5 v3 Realtime rerun (15 write tasks x 2 models, ~$3.40) on <date>",
 "total_allocations_unchanged_usd": "20.000000"}
```

## Commands, in order

All commands run from the repository root of the single checkout, one at a time.

```bash
# 0. Offline checks (no calls): tests, then every dry run prints plan, folders, batch names and estimate.
.venv-voice/bin/python -m unittest discover -s tests -q
.venv-voice/bin/python scripts/run_dev_matrix.py --plan core --agent-version v3 --dry-run
.venv-voice/bin/python scripts/run_m5_expanded.py --prompt-version v3 --dry-run
.venv-voice/bin/python scripts/run_m5_expanded.py --prompt-version v3 --business dental --dry-run
.venv-voice/bin/python scripts/run_m5_expanded.py --prompt-version v3 --business furniture --dry-run
.venv-voice/bin/python scripts/run_m5_unanswerable.py --prompt-version v3 --dry-run
.venv-voice/bin/python scripts/run_m5_realtime.py --model gpt-realtime-2.1-mini --scope writes --prompt-version v3 --dry-run
.venv-voice/bin/python scripts/run_m5_realtime.py --model gpt-realtime-2.1 --scope writes --prompt-version v3 --dry-run

# 1. User approval A (text_approval.json filled in). Check the ledger: pending [] halted [].

# 2. One-call smoke test (one paid gpt-4o-mini request, at most $0.02). The batch allows a single request, so the
#    episode stops with a budget refusal after that call and exits 1. That is expected. Check that the request is
#    "reconciled" in the ledger and that nothing is pending.
.venv-voice/bin/python scripts/approve_text_batch.py --id m5_rerun_v3_smoke_001 --cap 0.02 --requests 1 \
    --approved-by "<user>" --purpose "One-call smoke before the M5 v3 rerun (single_v3, Solar IN01)"
.venv-voice/bin/python scripts/run_m3_pipeline.py --mode single_v3 --tasks IN01 \
    --budget-batch m5_rerun_v3_smoke_001 --run-id m5_rerun_v3_smoke_001

# 3. Text runs (≈ $0.97; cap $1.40 shared through text_approval.json).
.venv-voice/bin/python scripts/run_dev_matrix.py --plan core --agent-version v3 --model gpt-4o-mini-2024-07-18
.venv-voice/bin/python scripts/run_m5_expanded.py --prompt-version v3
.venv-voice/bin/python scripts/run_m5_expanded.py --prompt-version v3 --business dental
.venv-voice/bin/python scripts/run_m5_expanded.py --prompt-version v3 --business furniture
.venv-voice/bin/python scripts/run_m5_unanswerable.py --prompt-version v3
# optional, only if "dev_matrix:step13" was approved (≈ $0.11):
.venv-voice/bin/python scripts/run_dev_matrix.py --plan step13 --agent-version v3 --model gpt-4o-mini-2024-07-18

# 4. Text summaries (offline).
.venv-voice/bin/python scripts/run_dev_matrix.py --summary
.venv-voice/bin/python scripts/run_m5_expanded.py --prompt-version v3 --summary
.venv-voice/bin/python scripts/run_m5_expanded.py --prompt-version v3 --business dental --summary
.venv-voice/bin/python scripts/run_m5_expanded.py --prompt-version v3 --business furniture --summary

# 5. User approval B (Realtime group caps and the $1 reserve -> audio_experiments move). Check the ledger again.

# 6. Realtime, mini first. The first call is the smoke test: run one conversation, listen to the recording and
#    check the result, then run the rest (stored calls are skipped).
.venv-voice/bin/python scripts/run_m5_realtime.py --model gpt-realtime-2.1-mini --scope writes --prompt-version v3 \
    --approval "<user>, <date>: M5 v3 Realtime rerun, 15 write tasks" --group-cap 1.50 --cases solar_IN02
.venv-voice/bin/python scripts/run_m5_realtime.py --model gpt-realtime-2.1-mini --scope writes --prompt-version v3 \
    --approval "<user>, <date>: M5 v3 Realtime rerun, 15 write tasks" --group-cap 1.50
.venv-voice/bin/python scripts/run_m5_realtime.py --model gpt-realtime-2.1 --scope writes --prompt-version v3 \
    --approval "<user>, <date>: M5 v3 Realtime rerun, 15 write tasks" --group-cap 3.45
# The --group-cap of each model must be the same on every call (the ledger rejects inconsistent group caps).

# 7. Comparisons (offline, read-only; writes <out>.md and <out>.json).
C=experiments/runs/m6_identity_comparison
.venv-voice/bin/python scripts/compare_identity_modes.py --before experiments/runs/m4_dev_matrix --before-match '^4omini__single_v2__short__k3__' --after experiments/runs/m4_dev_matrix --after-match '^4omini__single_v3__short__k3__' --out $C/solar_pilot_single
.venv-voice/bin/python scripts/compare_identity_modes.py --before experiments/runs/m5_expanded --after experiments/runs/m5_expanded_v3 --out $C/solar_expanded
.venv-voice/bin/python scripts/compare_identity_modes.py --before experiments/runs/m5_dental --after experiments/runs/m5_dental_v3 --out $C/dental
.venv-voice/bin/python scripts/compare_identity_modes.py --before experiments/runs/m5_furniture --after experiments/runs/m5_furniture_v3 --out $C/furniture
.venv-voice/bin/python scripts/compare_identity_modes.py --before experiments/runs/m5_realtime_rt21-mini --after experiments/runs/m5_realtime_rt21-mini_v3 --out $C/realtime_mini
.venv-voice/bin/python scripts/compare_identity_modes.py --before experiments/runs/m5_realtime_rt21 --after experiments/runs/m5_realtime_rt21_v3 --out $C/realtime_full
# optional multi-agent:
.venv-voice/bin/python scripts/compare_identity_modes.py --before experiments/runs/m4_dev_matrix --before-match '^4omini__multi__short__k3__' --after experiments/runs/m4_dev_matrix --after-match '^4omini__multi_v3__short__k3__' --out $C/solar_pilot_multi
```

The realtime mini v2 run covered all 30 pilot calls; the comparison pairs only the 15 write tasks that both runs
have and reports the other 15 as unpaired. The unanswerable answers need the same human review as the v2 run
(`human_verdict` fields); they are not part of the automatic comparison.

## What the comparison reports

`scripts/compare_identity_modes.py` pairs episodes on (business, task, repetition) and reports, per split (pilot
IN01–10, dev IN11–28, held-out IN29–40, DEV11–16, all):

- CRM exact, write-task exact, full pass, judged safety, false-success flags, unscored episodes and errors;
- blocked tool calls by category: **identity** (`verify_identity` failures, `argument_not_from_conversation` on
  `contact_id`/`email`, `identity_not_verified`, `wrong_target_contact`, `unknown_contact`; Furniture's
  `not_authorized` is counted from its logged precise code), **confirmation** (`caller_confirmation_missing`),
  **fixture** (`fixture_*` backend failures) and **other**, with a per-code table;
- mean caller turns, ledger requests and cost per episode, from each episode's ledger batches;
- exact McNemar tests on repetition-1 pairs (full pass, CRM exact) and an exact sign test on task-level
  full-pass counts across repetitions (discordant pairs only, two-sided), as in M4. With 10–40 tasks per split
  these tests have little power; report them as descriptive, not as a decision rule;
- the identity-protocol scenarios (IN26–IN28 in each business, Solar DEV12, Dental and Furniture IN04
  `ambiguous_identity`) as a separate group and episode by episode.

The held-out IN29–IN40 rows are reported but must not be used to tune v3. The scenario hashes are frozen in each
v3 folder's `freeze.json` before its first call.

The script was checked offline on saved runs: a run compared with itself gives identical rows (for example
m5_dental: 120 pairs, CRM 119/120, full pass 60/111, $0.3082, matching the ledger and the logged result), and the
offline oracle and negative-control files in `experiments/runs/m6_harness_identity_oracle/` pair cleanly (agent vs
harness identity mode: identical CRM outcomes in every suite). The compact oracle files keep only the public error
code, so in them Furniture's `not_authorized` falls under "other".
