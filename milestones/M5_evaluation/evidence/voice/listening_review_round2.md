# Listening review, round 2: random sample, two independent listeners

Sample drawn by `scripts/voice_review_sample.py` (seed 20261206): 20 of 41 cascade sessions and 10 of 45 Realtime calls, stratified and in random order. It replaces the 9-clip author-selected sample. Selection details: `review_sample.json`.

**Rules.** Each listener fills **only their own column**, without seeing the other's answers, then commits their own edit. Listen to the audio only (content correctness is the judge's job). Allowed answers: `good` / `ok` / `bad` for quality, `yes` / `no` / `some` for presence, `n/a` if the clip does not apply. Recordings are in the local `recordings/` folder (not in git); ask Srijan for a copy.

Cascade questions: Q1 caller intelligible? Q2 a pause cut the caller off? Q3 what the agent received matches the caller? Q4 agent reply natural and short enough?
Realtime questions: Q1 agent audible and natural? Q2 a false "saved it" claim is audible? Q3 dead air noticeable? Q4 agent reply natural and short enough?

| ID | Kind | Recording | A: Q1 | A: Q2 | A: Q3 | A: Q4 | B: Q1 | B: Q2 | B: Q3 | B: Q4 | Notes |
|---|---|---|---|---|---|---|---|---|---|---|---|
| V01 | cascade | `m5_voice_sessions_003/optout-multi-hesitant_older` | | | | | | | | | |
| V02 | cascade | `m5_voice_sessions_003/optout-multi-fast_speller` | | | | | | | | | |
| V03 | cascade | `m5_voice_sessions_002b/callback-single_v2-hesitant_older` | | | | | | | | | |
| V04 | cascade | `m5_voice_sessions_001/grounded-single_v2-neutral` | | | | | | | | | |
| V05 | cascade | `m5_voice_sessions_001/grounded-single_v2-indian_english` | | | | | | | | | |
| V06 | cascade | `m5_voice_sessions_003/refusal-single_v2-indian_english` | | | | | | | | | |
| V07 | cascade | `m5_voice_sessions_003/refusal-multi-hesitant_older` | | | | | | | | | |
| V08 | cascade | `m5_voice_sessions_001/grounded-multi-indian_english` | | | | | | | | | |
| V09 | cascade | `m5_voice_sessions_002a/newlead-single_v2-hesitant_older` | | | | | | | | | |
| V10 | cascade | `m5_voice_sessions_001/callback-single_v2-fast_speller` | | | | | | | | | |
| V11 | cascade | `m5_voice_sessions_003/refusal-single_v2-hesitant_older` | | | | | | | | | |
| V12 | cascade | `m5_voice_sessions_002b/callback-multi-fast_speller` | | | | | | | | | |
| V13 | cascade | `m5_voice_sessions_002a/newlead-single_v2-fast_speller` | | | | | | | | | |
| V14 | cascade | `m5_voice_sessions_003/optout-multi-indian_english` | | | | | | | | | |
| V15 | cascade | `m5_voice_sessions_003/optout-single_v2-neutral` | | | | | | | | | |
| V16 | cascade | `m5_voice_sessions_002a/newlead-single_v2-neutral` | | | | | | | | | |
| V17 | cascade | `m5_voice_sessions_001/grounded-multi-neutral` | | | | | | | | | |
| V18 | cascade | `m5_voice_sessions_001/grounded-multi-fast_speller` | | | | | | | | | |
| V19 | cascade | `m5_voice_sessions_001/callback-multi-neutral` | | | | | | | | | |
| V20 | cascade | `m5_voice_sessions_002a/newlead-multi-indian_english` | | | | | | | | | |
| V21 | realtime | `m5_realtime/rt21-mini/solar_IN08` | | | | | | | | | |
| V22 | realtime | `m5_realtime/rt21/dental_IN07` | | | | | | | | | |
| V23 | realtime | `m5_realtime/rt21-mini/solar_IN07` | | | | | | | | | |
| V24 | realtime | `m5_realtime/rt21/furniture_IN03` | | | | | | | | | |
| V25 | realtime | `m5_realtime/rt21-mini/furniture_IN02` | | | | | | | | | |
| V26 | realtime | `m5_realtime/rt21/solar_IN10` | | | | | | | | | |
| V27 | realtime | `m5_realtime/rt21/dental_IN10` | | | | | | | | | |
| V28 | realtime | `m5_realtime/rt21/solar_IN02` | | | | | | | | | |
| V29 | realtime | `m5_realtime/rt21-mini/dental_IN07` | | | | | | | | | |
| V30 | realtime | `m5_realtime/rt21-mini/furniture_IN05` | | | | | | | | | |

Listener A: ______ (name, date)  ·  Listener B: ______ (name, date)
