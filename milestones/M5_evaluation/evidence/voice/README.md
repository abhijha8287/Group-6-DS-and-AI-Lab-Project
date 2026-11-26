# Voice evidence: cascade transcripts and Realtime dead air

Copied out of `recordings/`, which is gitignored, so the numbers in the M5 report can be traced.

## Cascade runs (speech-to-text → text agent → speech)

Four sequential runs: `m5_voice_sessions_001`, `_002a`, `_002b`, `_003`. Each directory here holds that run's `analysis.json` unchanged. The recordings themselves stay local.

- Caller audio is synthetic, generated per voice (neutral, Indian English, fast speller, hesitant older); agent replies use the same cascade as M4 with `gpt-transcribe` transcription and `gpt-4o-mini-tts` caller voice.
- The runs were split into three budget groups because of a parallel-run clash; `002b` repeats three sessions that `002a` lost, which is why there are 41 sessions rather than a clean 5 scenarios × 4 voices × 2 agents = 40.
- 39 of 41 scripted sessions completed; 2 are recorded as `failed`.
- Regression: `python3 scripts/analyze_m5_voice.py recordings/m5_voice_sessions_00X` re-derives each `analysis.json` offline with no provider calls.
- `cascade_aggregate.json` is built by summing sessions, WER means, deletion shares and matched/total fields over the four files; it is a convenience copy, not a separate source. Critical fields are normalised substring matches, not authenticated identity accuracy.
- Agent replies in this cascade were **not scored** by the judge; only what the agent heard is measured here.

## Realtime runs (speech-to-speech)

Summaries are tracked with the runs: `experiments/runs/m5_realtime_rt21-mini/summary.json` (30 calls, mini) and `experiments/runs/m5_realtime_rt21/summary.json` (15 write calls, full model). Both were scored by the judge; the dental and furniture runs left 34 calls unscored by a judge error.

`dead_air.json` is derived from the `events.json` timestamps of those same runs: the wait from `input_audio_buffer.speech_stopped` to `response.created` (turn detector), and to the first `response.output_audio.delta` (total silence before audible speech). 273 turns, p50 1.168 s and 1.972 s.

## Not established here

Callers are synthetic, so this is not a human usability study; no cascade agent reply was judged. The author reviewed nine clips by ear (`listening_review.md`); the rest of the figures are text and timestamp comparisons.
