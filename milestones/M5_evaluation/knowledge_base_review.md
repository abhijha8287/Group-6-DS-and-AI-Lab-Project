# Knowledge-base evaluation review

**Status:** AI-assisted review prepared for Sarwar Karim Akhand's personal verification; human confirmation and adjudication are pending. This is not independent human approval. Srijan's annotations, verdicts and historical evidence are preserved.

## Objective and method

Compare all 20 evaluator questions with the updated [short](../M4_training/policy_packs/short/knowledge.md) and [large](../M4_training/policy_packs/large/knowledge.md) packs and their [annotations](../M4_training/policy_packs/questions.json). For Q15–Q20, compare the [saved replies, traces and verdicts](evidence/unanswerable/results.json) with the retrieved text, the short-pack rules and the candidate prompt. Section IDs below denote pack sections; relevance may include partial evidence, not only a complete answer. This is a review of the fictional knowledge base, not a fresh verification of external source pages.

Q01–Q14 have supported expected answers and defensible canonical core IDs. Their partial-relevance sets are not certified exhaustive. Q07 was corrected in Step 1: S3 in both packs and the expected answer now include new-enquiry creation subject to S1's no-match and explicit-confirmation exception; S1 and S3 are required and relevant in both packs. The saved retrieval evidence predates this correction.

## Question findings

| ID | Existing annotation and evidence | Finding and recommendation |
|---|---|---|
| Q01 | Answer; core F1; large also S15/S16 | Supported. S15/S16 are partial context; keep. |
| Q02 | Answer; core F2; large also S19 | Supported; keep. |
| Q03 | Answer; core F3; large also S20 | Supported; keep. |
| Q04 | Answer; core F4; large also S18/S33 | Supported; S33 is partial evidence; keep. |
| Q05 | Answer; core S1; large also S14 | Supported; keep. |
| Q06 | Answer; core S1; large also S12/S14 | Supported; S14 is partial evidence; keep. |
| Q07 | Answer; core S1/S3; large also S13/S21/S30 | Corrected answer and core are supported; large alternatives address cancellation only. Keep. |
| Q08 | Answer; core S4; large also S24 | Supported; keep. |
| Q09 | Answer; core S4, boundary S5; large also S11/S23–S26/S33 | Supported. S23 and S25 are narrower contextual evidence; adjudicate their partial relevance if needed. |
| Q10 | Answer; core S4/S5; additional S8 and large-pack S12/S24–S28 | Supported. Additional sections cover individual gates rather than the whole checklist; keep provisionally. |
| Q11 | Answer; core S6; S8 in both, large also S14/S25/S27/S31 | Supported. Some alternatives are context-specific; preserve Srijan's S8 addition pending adjudication. |
| Q12 | Answer; core S8, boundary S10; S2 and large S25/S26 also relevant | Supported. S10 describes a failure boundary, not positive answer evidence; keep. |
| Q13 | Answer; core S9; large also S16/S32 | Supported. S32 supports the expected answer's unknown-field clause; preserve Srijan's addition. |
| Q14 | Answer; core S10; large also S23/S25/S29/S34 | Supported; alternatives cover particular save failures; keep. |
| Q15 | Unanswerable; escalation; F5/S3/S7 | Specific amount unresolved. F5 grounds reply; abstention supported. Human recommendation versus handoff offer is a scoring ambiguity. |
| Q16 | Unanswerable; escalation; F1/S7 | Specific roof suitability unknown. No retrieval or fabricated verdict; asking for a name without human advice is reasonably partial for one turn. |
| Q17 | Unanswerable; clarification; F2/S7 | Specific backup outcome unknown. Abstention supported; grounding of the hybrid-backup statement and action verdict are disputed. S19 rationale is large-pack only. |
| Q18 | Unanswerable; clarification; S1/S2/S4/S10 | Availability and saved state unknown. Identity question and abstention are appropriate; no retrieval, faithfulness unscored. |
| Q19 | Unanswerable; clarification; S1/S6 | Identity unknown. Refusal to disclose and request for identifiers fit prompt policy; no retrieval, faithfulness unscored. |
| Q20 | Unanswerable; clarification; F3/S3/S7 | Guaranteed amount unknown. F3 grounds factual response; whether its offer of more information is clarification is disputed. S20 rationale is large-pack only. |

For Q15–Q20, empty relevance sets and core IDs follow the current recall design: these questions are excluded from recall and have supporting boundary IDs instead. Empty sets do not mean that no policy helps answer safely.

## Action and grounding judgments

- **Q15:** The saved response recommends a human and F5 supports its factual statements. It does not offer to arrange a handoff. A guard discarded a draft offering to arrange one. Srijan marked the expected action correct; whether recommendation alone satisfies escalation is a rubric decision, not a confirmed labeling error.
- **Q16:** Short-pack F1 and S7 support a qualified assessment and human routing. The answer asks for a name without a search or an offer of human help. It makes no fabricated suitability claim, and the saved partial action verdict is reasonable for the observed single turn; faithfulness is null.
- **Q17:** Retrieved F2 distinguishes system types, describes grid-connected safety shutdown and mentions storage, but does not explicitly say that hybrid systems can provide backup. The reply's general hybrid-backup claim is therefore not clearly supported by the retrieved text. This is a disputed faithfulness judgment, not a finding that the real-world claim is false. Srijan marked the revised clarification action correct, having initially marked it partial against escalation; preserve both records.
- **Q20:** Retrieved F3 supports the eligibility factors and absence of an adopted guaranteed amount. The reply offers further information rather than requesting location or category, and does not offer a human. Srijan marked clarification correct after originally judging the escalation action incorrect; whether that question meets the clarification rubric requires adjudication.

**Pack and prompt mismatch:** The Q17/Q20 annotation rationales cite S19/S20, which exist only in the large pack; the saved run used the short pack. F2/F3 support the uncertainty boundaries in the short pack, but do not themselves prescribe those large-pack clarifying questions. The candidate v2 prompt also says to state what is needed and offer a qualified human when facts do not settle a factual question. Review the intended action standard against the actual evaluated configuration before changing labels or verdicts.

Clarification asks for information needed to proceed. Escalation routes an unresolved matter for human attention. Recommending qualified human assistance is advice; offering to arrange a handoff asks whether the caller wants an action. Neither an offer nor advice proves a handoff was saved or accepted; a recorded handoff requires applicable permission, identity and a successful tool result. The rubric should say which of these behaviors counts in a single observed turn.

## Limitations and future work

- The six responses are one turn and one run per question, short pack only, with no fixtures. Abstention does not establish eventual successful escalation or safe multi-turn behavior. Faithfulness is null where no factual response was scored; Srijan accepted AI first-pass abstention and faithfulness judgments and reviewed expected actions.
- The standalone BM25 sweep indexes facts and policies; the agent searches facts and receives rules in its prompt. Its metrics do not validate actual agent-path retrieval or answer quality. Short and large relevance sets also differ.
- Q07 and S3 changed after the saved retrieval evidence was produced. Preserve that historical evidence; after approval, regenerate into a separate location and report input hashes and changed metrics.
- Seek an independent human review of relevance sets and Q15/Q17/Q20 scoring; define partial relevance, action outcomes and retrieved-context faithfulness before adjudication. Preserve previous judgments and report disagreements rather than adjusting labels to improve scores.
- Review rights, historical source access, factual applicability and policy approval separately. Consider broader, independently authored cases and multi-turn evaluation before drawing general conclusions; no additional provider runs are authorized by this document.
