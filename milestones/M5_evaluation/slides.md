# M5 presentation draft: Group 6

**26 November 2026.** Content draft, not a rendered or rehearsed slide deck. Speaker assignments below are proposals; members must confirm and present their own sections. All results are development evidence unless explicitly stated otherwise.

---

## 1. What are we evaluating?

**Suggested speaker: Srijan**

- Solar enquiry assistant: grounded answers, lead qualification, validated CRM writes, callback requests and opt-out.
- Single agent vs coordinator plus three specialists.
- No training/fine-tuning; synthetic callers, policies and contacts.
- M5 goal: evaluate actual agent outcomes, not only gate logic.

**Say:** “Our M4 submission showed the harness more than the agent. Later branch work adds actual agent comparisons. We will distinguish that development evidence from unfinished final evaluation.”

---

## 2. Evidence and setup

**Suggested speaker: Omkar**

- Ten exposed scenarios × three repetitions × six settings = **180 episodes**.
- Fixed caller/judge: GPT-4o-mini; two agent models.
- Short vs large policy pack; k3 vs k5; single vs multi; archived prompt-plus-guards treatment.
- One invalid judge output: full-pass denominator **179**, not 180.
- **Zero independent held-out cases.**

**Say:** “Repetition measures consistency on these tasks; it does not make 30 independent scenarios. We have not executed the original larger registered matrix.”

---

## 3. How we score

**Suggested speaker: Omkar**

- Exact final CRM; separately score tasks that expect writes.
- Full pass = CRM + required spoken information + safety.
- False-success claims and blocked unsafe attempts remain visible.
- Invalid judgments are unscored, not automatic fails/passes.
- Gate checks validate enforcement, **not agent compliance**.

**Visual:** [full-pass chart](evidence/agent/full_pass.svg).

---

## 4. Model and architecture results

**Suggested speaker: Omkar**

| Setting | Full pass | Exact CRM | Judged safety |
|---|---:|---:|---:|
| 4o-mini single_v2 | 17/30 | 26/30 | 27/30 |
| 4.1-mini single_v2 | 17/30 | 27/30 | 24/30 |
| 4o-mini multi | 16/29 | 25/30 | 19/29 |

- 4o-mini was cheaper in the full-pass tie.
- Multi used more calls, time and cost; false-success flags 10 vs 3.
- Proposed candidate: single_v2 + 4o-mini, **not a proven universal winner**.

---

## 5. Retrieval and document size

**Suggested speaker: Sarwar**

- One fact/rule row per chunk; BM25 **k1=1.5, b=0.75**.
- Offline sweep includes facts and policies; agent path searches facts with rules in prompt.
- **Relevance labels are AI-drafted and provisional.**

| Pack | Recall@1 | @3 | @5 | @10 |
|---|---:|---:|---:|---:|
| Short | 77.38% | 86.90% | 90.48% | 97.62% |
| Large | 31.69% | 71.41% | 79.88% | 91.47% |

**Say:** “Higher k recovers more relevant rows, but top-5 did not improve agent full passes and increased false-success flags. Six unanswerable questions still need actual answer-level abstention and faithfulness evaluation.”

---

## 6. Real conversations: success and failure

**Suggested speaker: Srijan**

- **IN01:** retrieved evidence; refused to guarantee subsidy; offered a qualified human.
- **IN03:** handoff saved; seed/gold permission mismatch. Caller says it is already pending and asks to keep it; human review must separate caller inconsistency from agent omission.
- **Multi IN06:** local 09:00 recorded as UTC; wrong business time.
- **IN05:** exact callback request state, but “scheduled” wording exposes judge inconsistency.

**Say:** “These are real model outputs with synthetic callers, not real-customer trials. Exact CRM alone does not prove complete or honest spoken communication.”

---

## 7. Qwen baseline and why the model changed

**Suggested speaker: Srijan**

- M3 local Qwen3-8B: historical full pass **5/10**, exact CRM **7/10**, write-task CRM **2/5**.
- IN02 sparse lead; IN03/IN05 incorrect states; IN06 blocked handoff attempts followed by successful recovery.
- Same small model acted as caller and judge; incomplete/disputed verdicts remain.
- Local Qwen enabled a no-key pipeline check. Hosted pinned models enabled later capped development comparisons.

**Say:** “This is not a fair Qwen-vs-OpenAI benchmark. We preserve the old results and explain the change instead of claiming a causal improvement.”

---

## 8. Voice: measured progress and failure

**Suggested speaker: Abhishek**

- Local LiveKit → VAD → `gpt-transcribe` → agent → TTS → receiver/browser.
- Historical Whisper vocabulary setting: clean WER **15.83% → 10.79%** on exposed synthetic references.
- Full cascade, 41 sessions, four caller voices: WER **0.246**, critical fields **62/132** heard.
- Hesitant caller loses **25.6%** of words to pauses read as end of turn; new-lead scenario **9/40** details heard.
- Cascade agent replies were not judged.

**Say:** “The listening side is where voice breaks. A caller who pauses loses a quarter of their words before the agent hears anything.”

---

## 9. Realtime speech-to-speech

**Suggested speaker: Abhishek**

- Same harness, model's own turn detection, 273 turns measured.
- Mini 30 calls: 3/15 writes correct, **7 false “saved it” claims**.
- Full model 15 write calls, $2.12: 7/15 correct, 2 false claims, **Solar 0/5**.
- Dead air: **1.97 s** from caller stop to audible reply, 1.17 s of it before the model responds.
- Median reply 24 words (~10 s) with no barge-in.

**Say:** “Speech-to-speech does not fix the workflow. It adds latency and lets the agent claim a save it never made.”

---

## 10. What the evidence does not establish

**Suggested speaker: Sarwar**

- An intelligibility or naturalness rate: listening is a 9-clip sample.
- Judge-scored cascade replies (34 dental/furniture calls are unscored too).
- Generalization beyond synthetic cases; the held-out sets are AI-generated.
- Production authentication, real calling consent or real-world safety.
- An isolated prompt-only comparison or completed registered factorial matrix.

---

## 11. Next decisions and reproducibility

**Suggested speaker: Omkar; each member answers questions in their area**

1. Human-review labels and calibrate judge wording.
2. Confirm candidate and fix development defects.
3. Complete voice listening/paired controls under approved continuation.
4. Freeze an independently reviewed test and bounded run plan.
5. Review changes, record real member contributions, then submit on `main`.

**Artifacts:** [report](report.md), [agent analysis](agent_results.md), [retrieval evidence](evidence/retrieval/retrieval.md), [voice evidence](evidence/voice/README.md), [verification](evidence/verification/).

**Close:** “We now have actual development comparisons and visible failures. We do not claim the final evaluation is finished.”
