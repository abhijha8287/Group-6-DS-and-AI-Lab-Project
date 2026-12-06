"""Offline speech comparison arithmetic; field matches are not semantic judgments.

Normalization uses NFKC, casefold, punctuation-to-space and whitespace collapse;
numbers are not expanded. Empty-reference WER is undefined, even for empty output.
"""

import unicodedata

from voice_agent.evaluation.measurement import nearest_rank


def normalize(text):
    if not isinstance(text, str):
        raise ValueError("text must be a string")
    text = unicodedata.normalize("NFKC", text).casefold()
    return " ".join("".join(" " if unicodedata.category(c).startswith("P") else c for c in text).split())


def word_error_rate(reference, hypothesis):
    ref, hyp = normalize(reference).split(), normalize(hypothesis).split()
    previous = [(i, 0, 0, i) for i in range(len(hyp) + 1)]
    for i, word in enumerate(ref, 1):
        current = [(i, 0, i, 0)]
        for j, other in enumerate(hyp, 1):
            d, s, deletion, insertion = previous[j - 1]
            diagonal = (d + (word != other), s + (word != other), deletion, insertion)
            d, s, deletion, insertion = previous[j]
            delete = (d + 1, s, deletion + 1, insertion)
            d, s, deletion, insertion = current[j - 1]
            insert = (d + 1, s, deletion, insertion + 1)
            current.append(min((diagonal, delete, insert), key=lambda item: item[0]))
        previous = current
    errors, substitutions, deletions, insertions = previous[-1]
    return {"reference_words": len(ref), "hypothesis_words": len(hyp),
            "substitutions": substitutions, "deletions": deletions, "insertions": insertions,
            "errors": errors, "wer": errors / len(ref) if ref else None}


def corpus_wer(pairs):
    rows = [word_error_rate(reference, hypothesis) for reference, hypothesis in pairs]
    keys = ("reference_words", "hypothesis_words", "substitutions", "deletions", "insertions", "errors")
    totals = {key: sum(row[key] for row in rows) for key in keys}
    totals.update(count=len(rows), wer=totals["errors"] / totals["reference_words"] if totals["reference_words"] else None)
    return totals


def field_accuracy(fields, hypothesis):
    """Score each explicit field by normalized substring; not a semantic oracle."""
    hypothesis = normalize(hypothesis)
    fields = list(fields)
    normalized = [normalize(field) for field in fields]
    if any(not field for field in normalized):
        raise ValueError("reference fields must not normalize to empty")
    matches = sum(field in hypothesis for field in normalized)
    return {"count": len(fields), "matches": matches, "accuracy": matches / len(fields) if fields else None}


def latency_summary(values):
    values = list(values)
    return {"count": len(values), "p50": nearest_rank(values, .5), "p95": nearest_rank(values, .95)}
