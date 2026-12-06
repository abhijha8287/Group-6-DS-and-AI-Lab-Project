# M4 cascaded voice development — Steps 15–17

## Status

**Implemented and tested in part, not complete.** The selected path is local LiveKit → Silero VAD → OpenAI Whisper → existing single_v2 or multi-agent → OpenAI TTS → LiveKit receiver/browser. Real generated audio travelled in both directions for both candidates. Human microphone/speaker listening, complete paired CRM/opt-out coverage and reference-text controls remain pending.

The user approved up to **$2 total** new API spending. Recorded conservative new cost is **$0.09085540**: $0.042460 for the speech comparison and $0.04839540 for live attempts, including the failed attempt. No new pending requests or paid retries. These figures are usage/character-bound estimates, not a provider invoice. Historical held reservations remain unchanged.

## Step 15 — transport and safety

- LiveKit Server **1.13.11**, native macOS arm64, loopback-only signaling/RTC. Python **3.12.11**, isolated LiveKit packages **1.8.13**; browser client **2.25.0**. No shared Python or Homebrew installation.
- Input: PCM16 mono 16 kHz after RTC decoding/resampling; Silero VAD, 0.55 s silence threshold, 20 s maximum utterance. Output: PCM16 mono 24 kHz through LiveKit/Opus. English, half duplex, no barge-in.
- Existing agents and CRM validation are reused. Each room gets fresh fixture state; original identity checks and confirmation logic remain in force. Only an acknowledged prior reply can supply the confirmation question. Queue drain alone is not delivery.
- Browser page was loaded and inspected. It discloses AI speech, external audio processing and local recording; start requires explicit consent. It does not auto-enable a human microphone. The user must acknowledge hearing each reply. This is still a caller assertion, not an acoustic proof.
- Synthetic receiver acknowledgements require nonzero decoded audio and the expected sample count, then wait for the peer's explicit listening-ready event. Audio/data reordering and decoder padding mean this does **not** prove every word was received intelligibly.
- Disconnect, failed-tool checkpointing, unsupported audio/oversize input, invalid responses, undelivered confirmation and acknowledgement checks have offline tests. A real barge-in/disconnect recovery study is not complete. Dropped busy-input events indicate dropped audio frames, not proof that a human interrupted.

The browser microphone/speaker demonstration remains a human check. Real synthetic RTC transport is not presented as human listening evidence.

**Later UI correction:** The original snapshot used manual reply-heard acknowledgements. After user testing, the browser now acknowledges automatically only after nonzero audio and the complete source duration are processed in its speaker-output graph, with a browser output-latency margin. A paused or disconnected audio graph cannot acknowledge. This does not measure OS speaker volume or human hearing. Transcript rows are emitted once per speaker/turn from canonical reply/transcript events, not from repeated playback-status events. This UI change does not revise historical measurements or trigger paid reruns.

## Step 16 — speech comparison

Twelve synthetic texts produced **24 paired clean/noisy clips**. Both voices synthesized the same 12 references (24 TTS calls); both Whisper prompt settings transcribed the same 24 clips (48 STT calls). No personal or held-out audio was used. Noisy clips use deterministic approximately 20 dB added noise, with actual SNR recorded.

WER normalization was fixed before execution: Unicode NFKC, casefold, punctuation to spaces, whitespace collapse; digits remain digits. Number wording and email rendering can therefore count as lexical errors. Critical-field scores are normalized exact substring matches, not semantic identity accuracy.

| STT condition | Corpus WER | Critical fields matched |
|---|---:|---:|
| Clean, no prompt | 15.83% | 14/25 (56%) |
| Clean, fixed vocabulary | 10.79% | 16/25 (64%) |
| Noisy, no prompt | 16.55% | 13/25 (52%) |
| Noisy, fixed vocabulary | 10.79% | 16/25 (64%) |

This is a **Whisper settings comparison**, not evidence comparing two STT models. The vocabulary prompt improves these exposed synthetic references but does not solve IDs/emails. Human review of individual substitutions and consent wording is pending.

| TTS voice | First response byte p50 | First response byte p95 | n |
|---|---:|---:|---:|
| alloy | 2.017 s | 2.827 s | 12 |
| nova | 2.101 s | 3.224 s | 12 |

These are HTTP first-byte times, not speaker playback or naturalness ratings. Generated audio durations, alignments, field matches and component timestamps are in [comparison evidence](evidence/speech_comparison.json). Audio stays in ignored `recordings/m4_speech_comparison_001/`.

The initial live transport configuration remained **Whisper no prompt + alloy response voice**, fixed in the pre-execution snapshot. Vocabulary-prompt promotion and a final speech choice await review; it would be a new development configuration, not retroactive improvement of these runs. Human intelligibility/naturalness listening is **pending**. `tts-1` is deprecated, with shutdown scheduled for **6 January 2027**; it is not the long-term deployment choice.

## Step 17 — real LiveKit development attempts

Six sessions were planned: grounded answer/refusal, callback and opt-out, each paired across both architectures. **Four started, three completed their scripts, one timed out; two were not run.** Script completion is not task success.

| Scenario | Candidate | Script status | CRM exact against fixture gold |
|---|---|---|---|
| Grounded blackout answer/refusal | single_v2 | Completed, 3 caller turns | Yes — expected unchanged state |
| Grounded blackout answer/refusal | multi | Completed, 3 caller turns | Yes — expected unchanged state |
| Callback | single_v2 | Completed, 3 caller turns | No — callback not recorded |
| Callback | multi | Timeout after 2 transcribed caller turns | No — partial attempt, callback not recorded |
| Opt-out | both | Unrecorded | Unknown |

Whisper corrupted callback identity details, for example `C01` became `CR1` and the email was incomplete. The single agent asked for identity details again; the multi-agent's verification attempt failed. No CRM writes executed in these four sessions. This is an observed safe refusal, not proof that all voice writes are safe.

**Timeout diagnosis:** the fourth synthetic caller's last TTS request returned only **960 samples at 24 kHz (40 ms)** for a full confirmation sentence. The original validator accepted its nonempty, even-length PCM. Offline Silero replay detected no speech with either 0.8 s or 1.6 s trailing silence. The caller therefore waited for a reply to an unusable input clip. All calls were reconciled; no API failure or missing billing response is inferred. The batch stopped without a replacement.

After stopping, the validator was tightened to reject silent or shorter-than-100-ms PCM before playback; a regression checks that such output retains its reservation and halts rather than retrying. The runner now journals caller preparation and includes failed starts in its summary. These fixes have **offline validation only**; no new paid run has tested them. The original attempts and the pre-execution manifests are unchanged.

### Timings and attribution limits

Eleven observed response samples, including the partial session: receiver-boundary p50 **7.284 s**, p95 **11.355 s**. Boundary: caller source queue drain → first nonzero decoded receiver PCM on the caller's monotonic clock. It is **not** end of human speech → first audible speaker output. The source may include trailing silence, and server VAD speech-end times are estimates.

Speaker-audible latency and cost per actual conversation-minute remain **unmeasured**. Reference-text agent replays were not run, so lexical STT comparisons alone do not establish how much CRM failure was caused by speech rather than the text agent. No significance or broad voice-reliability claim is supported by this sample.

[Live evidence](evidence/live_attempts.json) includes all four started attempts, partial transcripts, tool traces, final CRM state, receiver measurements and local audio hashes. Original receiver and caller WAVs and server output PCM are retained under ignored `recordings/`.

## Remaining completion gates

1. Listen to synthetic outputs and the browser microphone/speaker path; record intelligibility and consent-wording checks.
2. Approve continuation after the stopped batch. Preserve it; use a new run ID and an explicit updated snapshot, not replacements. No additional funding is needed to stay within the existing $2 cap, but continuation is not automatic.
3. Complete the missing multi-agent callback turn and both opt-out sessions, plus a successful confirmed CRM-change case. Improve how callers spell IDs/emails without weakening identity validation.
4. Run paired reference-text controls and inspect interruptions/disconnects and partial CRM effects.
5. Measure a declared client playback boundary, conversation duration/cost, and freeze the final common speech configuration.

The final architecture decision and protected held-out evaluation remain separate work.

## Reproduction and scope

See [approved plan](plan.md), [fixture](development.json), [initial snapshot](pre_execution_manifest.json), and [pre-paid revision](pre_execution_manifest_v2.json). The second snapshot supersedes the initial snapshot before any paid calls; post-attempt fixes are documented above and must not be described as the tested version. Local startup instructions are in [deployment README](../../../deployment/README.md).
