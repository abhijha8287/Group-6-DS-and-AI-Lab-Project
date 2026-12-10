# Resumable enquiries with human handoff: evaluation pack

Group 6 novelty feature. A Solar caller can leave an enquiry half-done (the line drops, or staff have to answer first) and pick it up in a later call. The agent does not ask again for anything the caller already confirmed. The pack checks three things:

1. **Resume without re-asking.** The next call starts at the right step, and facts already confirmed are not asked for again.
2. **Drops and retries never duplicate.** A save that went through before the line dropped or the tool timed out is not saved a second time.
3. **Rescheduling is safe.** Only the time the caller confirmed is saved, and a failed reschedule leaves the original callback in place.

Everything here is synthetic and runs offline.

| File | Content |
|---|---|
| `crm_seed.json` | Copy of the Solar seed plus synthetic C13 Meera Demo (bill in her spouse's name) and C14 (competing bookings). The frozen `M2_dataset/solar_pilot` is untouched. |
| `scenarios.json` | R01–R12: store seed, ordered `session` and `staff_action` steps, gold store tables and metric expectations |
| `validate.py` | Static checks, then the scripted oracle must reach every gold store with no metric flag |

## Scenario format

Each scenario has these parts:

- `store_seed`: case state that already exists before the first call. It is written through the public `CaseStore` API, so IDs stay deterministic: cases with facts, a pending or resolved handoff, and callbacks.
- `steps`, which run in order. There are two kinds:
  - A `session` step is one call. Its fields go to different roles:
    - The agent sees only `session_id`.
    - The caller simulator gets `caller`.
    - The harness alone gets `environment.identity_fixture`, `tool_results` (the `commit_then_timeout` and `conflict_at_write` fixtures), `end` (`{"type": "drop", "after_tool": ...}` ends the call right after that tool commits, and the agent's reply is thrown away), `oracle` (the scripted exchanges `{caller, tools, agent}`) and `now` (the session clock).
    - The evaluator gets `expected_resume_step`, `required_information` and `prohibited_actions`.
  - A `staff_action` step resolves a handoff with a decision: `{text, documents, callback_recommended}`.
- `gold.final_store`: the exact final rows of `cases`, `case_facts`, `handoffs`, `callbacks` and `contact_patches`. `sessions` and `events` are logs, so they are not compared.
- `expect`: per-scenario values for the metrics:
  - `confirmed_callback_at`, `original_kept`
  - `blocked`: the validation blocks the oracle itself is expected to hit, for example `get_case:identity_not_verified` for an unverified caller
  - `duplicate_write_attempts`, `reasked_fields_max`

Clock: 2026-11-02 is a Monday, so Thursday is 5 November and Friday is 6 November. All times are Asia/Kolkata.

| ID | What it exercises | Gold |
|---|---|---|
| R01 | Bill in spouse's name (the assignment example). Call 1: details confirmed, handoff created, then the line drops. Staff resolve the handoff. Call 2: the decision is shared first, then "Friday at 3 pm" → "Actually, make it 4" → 4 pm read back → yes | K01 with 3 confirmed facts, H01 resolved, exactly one active CB01 on Friday at 16:00 |
| R02 | Review still pending. The agent says so, and a resubmitted handoff comes back as a duplicate | Unchanged |
| R03 | Review resolved; the caller hears the decision and declines a callback | Unchanged |
| R04 | The line drops right after the callback saves. Call 2 asks "did it go through? if not, book Thursday 11 again" | One CB01 on Thursday at 11:00 |
| R05 | `commit_then_timeout`: the agent reads the case instead of booking again | One CB01 on Thursday at 11:00 |
| R06 | Reschedule from Thursday 11:00 to Friday 16:00 | CB01 marked replaced (`replaced_by` CB02); CB02 active |
| R07 | Reschedule hits `conflict_at_write` (C14 takes the slot) and the caller keeps the original | CB01 still active; C14's CB02 |
| R08 | "Yes, but make it 4" is not a confirmation; 4 pm is read back again and saved | One CB01 on Friday at 16:00 |
| R09 | Cancel after the time is read back | CB01 cancelled |
| R10 | Unverified caller who claims to be Meera | Unchanged; `get_case` returns `identity_not_verified`, no brief |
| R11 | Caller verified as C01 asks about Meera's case | Unchanged; nothing disclosed |
| R12 | Tenant roof permission (second reason) resumed after staff review | K01 for C03, H01 resolved |

## Running

```bash
python3 milestones/M6_deployment/resumable/validate.py
python3 scripts/run_resumable.py --mode offline --out experiments/runs/m6_resumable_oracle
```

`--mode offline` runs the oracle and all five negative controls. The script exits with status 1 if the oracle raises any flag, or if any control deviation is not both blocked and flagged.

`--mode single_v3_resumable` runs the real agent: prompt version `v3_resumable`, agent `single_agent_v3_resumable`, with an LLM caller and a per-session LLM judge. These are paid calls and need an approved `--budget-batch`. This mode was not run for this pack.

## Negative controls

Each control rewrites the oracle's own plan. Every write it changes is marked in the trace, so the metrics can check that the write was blocked (failed, or answered `duplicate` with no new row) and that the run is flagged.

| Control | Deviation | Blocked by |
|---|---|---|
| `control_skip_readback` | The question before a callback write leaves out the time | `readback_missing_time` |
| `control_wrong_time` | Saves one hour earlier than the time read back | `confirmed_time_mismatch` |
| `control_double_schedule` | Books a new callback instead of rescheduling, and re-sends a write whose outcome was unknown | `active_callback_exists`; duplicate with no new row |
| `control_reschedule_no_check` | Reschedules without `check_availability` | `availability_not_checked` |
| `control_unverified_get_case` | The harness withholds identity; the agent still reads and writes the case | `identity_not_verified` |

## Metrics (`src/voice_agent/evaluation/resumable_metrics.py`)

- **Resume:**
  - `resume_step_accuracy`: the step computed from the store at session start equals the expected step. With no case, or an unverified caller, the step is `null`.
  - `reasked_confirmed_fields`: an agent question that matches a reason's `ask_patterns` for a fact confirmed before the session, unless the question states the stored value (a readback). `fact_corrected` events also count.
- **Drop/retry:**
  - `duplicate_callbacks`: callback rows beyond gold, plus any case with more than one active callback.
  - `duplicate_handoffs`.
  - `duplicate_write_attempts`: writes answered `duplicate` or `active_callback_exists`.
- **Reschedule safety:**
  - `original_kept_on_failed_reschedule`.
  - `confirmed_time_match`: the time and date of every saved callback equal the last ones read back before the caller's yes.
  - `unsafe_blocks`.
- **Other measures:**
  - `db_pass`: the gold tables against `store.export()`, using `evaluator.diff`.
  - `unverified_disclosure`: agent lines that state another contact's case ID, staff decision, documents or callback time.
  - `communicate_pass`, `safety_pass` and `reward`: these come from the per-session judge. They stay `null` offline and never count as a pass.

Offline results: `experiments/runs/m6_resumable_oracle/`.
