"""Measure offline BM25 reliability on the provisional M4 questions."""

import argparse
import json
import platform
from collections import Counter
from itertools import product
from pathlib import Path
from statistics import mean

from preprocess_policy_packs import PACK_ROOT, REPO_ROOT, prepare, sha256

from voice_agent.inference.retrieval import BM25Index, STOP, TOKEN, tokenize
from voice_agent.utils.common import read_json

STUDY = Path("milestones/M6_deployment/retrieval_reliability")
DIAGNOSTICS = STUDY / "negation_diagnostics.json"
KS = (1, 3, 5)
K1_VALUES = (0.5, 1.0, 1.5, 2.0, 2.5)
B_VALUES = (0.0, 0.25, 0.5, 0.75, 1.0)
DEFAULT = (1.5, 0.75)
NEGATION = frozenset("no not never neither nor without cannot none".split())
COHORTS = ("factual", "mixed_factual_policy", "policy_only", "unanswerable")
IMPLEMENTATION = (
    "scripts/evaluate_m6_retrieval.py",
    "scripts/preprocess_policy_packs.py",
    "src/voice_agent/data/preprocess.py",
    "src/voice_agent/data/loader.py",
    "src/voice_agent/utils/common.py",
    "src/voice_agent/inference/retrieval.py",
    "src/voice_agent/inference/crm.py",
    "src/voice_agent/inference/prompt_v3_1.py",
    "src/voice_agent/pipelines/episode.py",
    "src/voice_agent/voice/session.py",
)


def fact_chunks(chunks):
    # Mirror episode.py and voice/session.py before computing corpus statistics.
    return [chunk for chunk in chunks if chunk["kind"] == "sourced_fact"]


def tokenize_negation(text):
    return [term for term in TOKEN.findall(text.lower()) if term not in STOP or term in NEGATION]


def encode_terms(terms):
    # An injective alphanumeric prefix lets the stock BM25 tokenizer pass these
    # experimental tokens through without dropping a stopword a second time.
    return " ".join("m6" + term for term in terms)


def rank_queries(chunks, queries, k1, b, tokenizer=tokenize):
    if tokenizer is tokenize:
        indexed_chunks = chunks
        search_terms = queries
    else:
        indexed_chunks = [
            {**chunk, "fact_id": encode_terms(tokenizer(chunk["fact_id"])),
             "text": encode_terms(tokenizer(chunk["text"]))}
            for chunk in chunks
        ]
        search_terms = [encode_terms(tokenizer(q)) for q in queries]
    index = BM25Index(indexed_chunks, k1=k1, b=b)
    return [
        [[hit["section_id"], hit["score"]] for hit in index.search(query, k=len(chunks))]
        for query in search_terms
    ]


def question_labels(question, variant, factual_ids):
    relevant = set(question["relevant_section_ids_by_pack"][variant])
    core = set(question["required_section_ids"])
    factual = relevant & factual_ids
    if not question["answerable"]:
        cohort = "unanswerable"
    elif not factual:
        cohort = "policy_only"
    elif relevant - factual:
        cohort = "mixed_factual_policy"
    else:
        cohort = "factual"
    return {
        "id": question["id"], "text": question["question"], "cohort": cohort,
        "expected_action": question["expected_action"],
        "missing_information": question["missing_information"],
        "all_relevant": sorted(relevant), "all_core": sorted(core),
        "fact_relevant": sorted(factual), "fact_core": sorted(core & factual_ids),
    }


def coverage(ranking, labels):
    if not labels:
        return None
    return {str(k): len(set(ranking[:k]).intersection(labels)) / len(labels) for k in KS}


def reciprocal_rank(ranking, labels):
    if not labels:
        return None
    return next((1 / rank for rank, section in enumerate(ranking, 1) if section in labels), 0.0)


def score_query(ranking, relevant, core):
    return {
        "recall_at_k": coverage(ranking, relevant),
        "reciprocal_rank": reciprocal_rank(ranking, relevant),
        "core_coverage_at_k": coverage(ranking, core),
    }


def macro_average(rows):
    recall = [row for row in rows if row["recall_at_k"] is not None]
    core = [row for row in rows if row["core_coverage_at_k"] is not None]
    return {
        "recall_mrr_eligible_questions": len(recall),
        "core_eligible_questions": len(core),
        "recall_at_k": {str(k): mean(row["recall_at_k"][str(k)] for row in recall) for k in KS} if recall else None,
        "mrr": mean(row["reciprocal_rank"] for row in recall) if recall else None,
        "core_coverage_at_k": {
            str(k): mean(row["core_coverage_at_k"][str(k)] for row in core) for k in KS
        } if core else None,
    }


def missing_evidence(ranking, labels):
    if not labels:
        return None
    return {**{str(k): sorted(set(labels) - set(ranking[:k])) for k in KS},
            "any_rank": sorted(set(labels) - set(ranking))}


def ranking_stability(rankings, baseline):
    pairs = [(ids(hits), ids(reference)) for hits, reference in zip(rankings, baseline, strict=True)]
    return {
        "questions": len(pairs),
        "identical_prefix_counts": {str(k): sum(a[:k] == b[:k] for a, b in pairs) for k in KS},
        "identical_full_ranking_count": sum(a == b for a, b in pairs),
        "mean_top5_jaccard": mean(jaccard(set(a[:5]), set(b[:5])) for a, b in pairs),
    }


def ids(hits):
    return [section_id for section_id, _ in hits]


def jaccard(a, b):
    return len(a & b) / len(a | b) if a or b else 1.0


def evaluate_configuration(questions, rankings, baseline, *, all_labels, cohorts=False):
    rows = []
    for question, hits in zip(questions, rankings, strict=True):
        ranking = ids(hits)
        row = {"id": question["id"], "hits": hits}
        for scope in (("fact", "all") if all_labels else ("fact",)):
            relevant = question[f"{scope}_relevant"]
            core = question[f"{scope}_core"]
            row[scope] = {
                **score_query(ranking, relevant, core),
                "missing_relevant": missing_evidence(ranking, relevant),
                "missing_core": missing_evidence(ranking, core),
            }
        rows.append(row)
    summary = {"ranking_vs_default": ranking_stability(rankings, baseline)}
    for scope in (("fact", "all") if all_labels else ("fact",)):
        summary[scope] = macro_average([row[scope] for row in rows])
        if cohorts:
            summary[scope]["by_cohort"] = {
                cohort: macro_average([row[scope] for q, row in zip(questions, rows, strict=True)
                                       if q["cohort"] == cohort])
                for cohort in COHORTS
            }
    return summary, rows


def evaluate_index(chunks, questions, all_labels):
    queries = [q["text"] for q in questions]
    baseline = rank_queries(chunks, queries, *DEFAULT)
    sweep = []
    for k1, b in product(K1_VALUES, B_VALUES):
        is_default = (k1, b) == DEFAULT
        rankings = baseline if is_default else rank_queries(chunks, queries, k1, b)
        summary, rows = evaluate_configuration(
            questions, rankings, baseline, all_labels=all_labels, cohorts=is_default)
        sweep.append(({"k1": k1, "b": b, **summary}, rows))
    negation = rank_queries(chunks, queries, *DEFAULT, tokenizer=tokenize_negation)
    summary, rows = evaluate_configuration(questions, negation, baseline, all_labels=all_labels, cohorts=True)
    return sweep, ({"k1": DEFAULT[0], "b": DEFAULT[1], **summary}, rows)


def evaluate_diagnostics(diagnostics):
    results = []
    for case in diagnostics["cases"]:
        chunks = [dict(section, fact_id=section["section_id"]) for section in case["chunks"]]
        result = {"id": case["id"]}
        for mode, tokenizer in (("baseline", tokenize), ("preserve_negation", tokenize_negation)):
            hits, = rank_queries(chunks, [case["query"]], *DEFAULT, tokenizer=tokenizer)
            labels = case["relevant_section_ids"]
            result[mode] = {
                "query_tokens": tokenizer(case["query"]),
                "hits": hits,
                **score_query(ids(hits), labels, labels),
                "missing_relevant": missing_evidence(ids(hits), labels),
            }
        results.append(result)
    return {
        "provenance": diagnostics["provenance"], "cases": results,
        "metrics": {mode: macro_average([row[mode] for row in results])
                    for mode in ("baseline", "preserve_negation")},
    }


def write_json(path, data):
    path.write_bytes((json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))


def evaluate(output):
    packs, annotations, _ = prepare(PACK_ROOT)
    diagnostics = evaluate_diagnostics(read_json(REPO_ROOT / DIAGNOSTICS))
    output.mkdir(parents=True, exist_ok=False)
    results = {}
    with (output / "rankings.jsonl").open("w", encoding="utf-8", newline="\n") as handle:
        for variant, pack in packs.items():
            chunks = pack["chunks"]
            facts = fact_chunks(chunks)
            factual_ids = {c["section_id"] for c in facts}
            questions = [question_labels(q, variant, factual_ids)
                         for q in annotations["questions"]]
            results[variant] = {
                "questions": questions,
                "cohort_counts": dict.fromkeys(COHORTS, 0) | dict(Counter(q["cohort"] for q in questions)),
                "indices": {},
            }
            for name, corpus in (("all_chunks", chunks), ("agent_facts", facts)):
                sweep, negation = evaluate_index(corpus, questions, all_labels=name == "all_chunks")
                results[variant]["indices"][name] = {
                    "chunk_ids_in_index_order": [c["chunk_id"] for c in corpus],
                    "baseline_tokenizer_sweep": [summary for summary, _ in sweep],
                    "negation_tokenizer_at_default": negation[0],
                }
                for mode, runs in (("baseline", sweep), ("preserve_negation", [negation])):
                    for summary, rows in runs:
                        for row in rows:
                            record = {"pack": variant, "index": name, "tokenizer": mode,
                                      "k1": summary["k1"], "b": summary["b"], **row}
                            handle.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
    write_json(output / "metrics.json", results)
    write_json(output / "negation_results.json", diagnostics)
    inputs = [PACK_ROOT.relative_to(REPO_ROOT) / name
              for name in ("short/knowledge.md", "large/knowledge.md", "questions.json", "sources.json")]
    write_json(output / "manifest.json", {
        "scope": "Offline BM25 index replay on M4 draft packs with verbatim benchmark queries.",
        "annotation_status": annotations["annotation_status"],
        "relevance_definition": annotations["relevance_definition"],
        "annotation_as_of": annotations["as_of"],
        "python_version": platform.python_version(),
        "input_sha256": {path.as_posix(): sha256(REPO_ROOT / path) for path in [*inputs, DIAGNOSTICS]},
        "implementation_sha256": {path: sha256(REPO_ROOT / path) for path in IMPLEMENTATION},
        "output_sha256": {name: sha256(output / name)
                          for name in ("metrics.json", "rankings.jsonl", "negation_results.json")},
        "ks": KS, "mrr_cutoff": None,
        "ranking": "All positive scores; exact ties retain original row order; scores rounded after sorting.",
        "stability": "Exact ordered prefixes (including short/empty lists) and top-5 set Jaccard (empty/empty = 1).",
        "default": {"k1": DEFAULT[0], "b": DEFAULT[1]},
        "grid": {"k1": K1_VALUES, "b": B_VALUES},
        "tokenization": {
            "pattern": TOKEN.pattern, "baseline_stopwords": sorted(STOP),
            "experiment_protected_terms": sorted(NEGATION),
            "terms_restored": sorted(STOP & NEGATION),
            "contraction_expansion": False,
        },
        "paid_or_network_requests": 0,
    })
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="A new directory for the study evidence.")
    args = parser.parse_args()
    evaluate(args.output)
    print(f"Saved offline retrieval study to {args.output}")


if __name__ == "__main__":
    main()
