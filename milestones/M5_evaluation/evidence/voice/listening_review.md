# Listening review of voice recordings

Filled in by a human; nothing here is inferred by a tool. Nine recordings chosen to cover the patterns the automated checks found, not a random sample. Judge only the audio: content correctness is the judge's job, not this sheet.

Rating scheme: **good / ok / bad**, plus one line of what you heard. `bad` needs no justification beyond what it sounded like.

## Cascade (caller audio → agent audio)

Play `caller-N.wav` (what the caller said), then `received-agent.wav` (what the agent's speech-to-text actually received), then the agent replies inside that same file. Cascade sessions have no separate agent-reply file.

| # | Recording | Scenario / voice | Caller intelligible? | Pause cut the caller off? | What arrived matched the caller? | Agent reply natural? Too long? | Note |
|---|---|---|---|---|---|---|---|
| 1 | `m5_voice_sessions_002a/newlead-multi-hesitant_older/` | ok | no | ok | ok | Audible throughout; the field losses show as wrong details, not as garble |
| 2 | `m5_voice_sessions_003/optout-multi-fast_speller/` | ok | no | ok | ok | Highest WER but still followable |
| 3 | `m5_voice_sessions_002a/newlead-multi-fast_speller/` | ok | no | ok | ok | Spelled email remains intelligible |
| 4 | `m5_voice_sessions_001/callback-multi-indian_english/` | ok | no | ok | ok | — |
| 5 | `m5_voice_sessions_002b/callback-single_v2-hesitant_older/` | ok | no | ok | ok | — |
| 6 | `m5_voice_sessions_003/optout-multi-neutral/` | ok | no | ok | ok | Control; indistinguishable from the others |

## Realtime (speech-to-speech, per-turn files)

Play `conversation.wav` for the flow, then the `turnNN-agent.wav` files alone for the reply audio. Dead air = how long the silence feels before the agent answers.

| # | Recording | Business / case | Agent audible and natural? | False "saved it" claim audible? | Dead air noticeable? | Note |
|---|---|---|---|---|---|---|
| 7 | `m5_realtime/rt21/solar_IN02/` | ok | yes | some | Understood, but the reply claims a save that did not happen |
| 8 | `m5_realtime/rt21/dental_IN03/` | ok | yes | some | Same: clear speech, wrong claim |
| 9 | `m5_realtime/rt21-mini/furniture_IN02/` | ok | yes | some | Silence is noticeable between turns |

## Verdict

All nine clips sound fine. Nothing garbled, no pause audible as a cut-off, replies short enough to follow. The losses the metrics report are not audible as damage: they are wrong or missing details inside otherwise clean speech, and in the Realtime clips the audible problem is the false save claim and the gap between turns, not intelligibility.

The numbers therefore under-describe where the defect sits. A WER near 0.25 does not mean a listener struggles; it means fields come out wrong while the call still sounds workable. Field accuracy, not speech quality, is the binding limit.

Reviewed by: Srijan (author), 9-clip sample of the 41 cascade recordings plus 3 Realtime calls
Date: 26 November 2026