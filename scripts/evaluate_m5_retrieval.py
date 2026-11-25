"""Run the standalone, all-chunk M5 BM25 sweep without provider calls."""

import argparse
import platform
from pathlib import Path

from preprocess_policy_packs import KS, PACK_ROOT, REPO_ROOT, prepare, retrieval_report, sha256, write_json


def evaluate(root, out):
    packs, annotations, _ = prepare(root)
    reports = {}
    questions = {q["id"]: q for q in annotations["questions"]}
    for variant, pack in packs.items():
        chunks = pack["chunks"]
        report = retrieval_report(chunks, annotations["questions"], variant)
        report["annotation_status"] = annotations["annotation_status"]
        by_id = {c["chunk_id"]: c for c in chunks}
        report["index_chunk_count"] = len(chunks)
        report["index_kind_counts"] = {
            kind: sum(c["kind"] == kind for c in chunks)
            for kind in ("sourced_fact", "sandbox_rule")
        }
        report["k_semantics"] = "Top k positive-score results, clipped to the number returned; ties retain document order."
        for row in report["questions"]:
            q = questions[row["question_id"]]
            row["missing_information"] = q["missing_information"]
            row["returned_count_at_k"] = {str(k): min(k, len(row["hits"])) for k in KS}
            for hit in row["hits"]:
                chunk = by_id[hit["chunk_id"]]
                hit["kind"] = chunk["kind"]
                hit["text"] = chunk["text"]
        reports[variant] = report

    inputs = ["short/knowledge.md", "large/knowledge.md", "questions.json", "sources.json"]
    implementation = ["scripts/evaluate_m5_retrieval.py", "scripts/preprocess_policy_packs.py",
                      "src/voice_agent/data/preprocess.py", "src/voice_agent/inference/retrieval.py",
                      "src/voice_agent/data/loader.py", "src/voice_agent/utils/common.py"]
    manifest = {
        "scope": "Offline standalone retrieval; not an agent run or fact-only agent-path measurement",
        "annotation_status": annotations["annotation_status"],
        "relevance_definition": annotations["relevance_definition"],
        "as_of": annotations["as_of"],
        "python_version": platform.python_version(),
        "input_sha256": {name: sha256(root / name) for name in inputs},
        "implementation_sha256": {name: sha256(REPO_ROOT / name) for name in implementation},
        "ks": list(KS), "bm25": {"k1": 1.5, "b": 0.75},
        "paid_or_network_requests": 0,
    }
    out.mkdir(parents=True, exist_ok=False)
    write_json(out / "retrieval.json", reports)
    manifest["output_sha256"] = {"retrieval.json": sha256(out / "retrieval.json")}
    write_json(out / "manifest.json", manifest)
    return reports


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New output directory; existing paths are refused")
    args = parser.parse_args()
    reports = evaluate(PACK_ROOT, args.output)
    for variant, report in reports.items():
        print(variant, "macro recall", report["macro_recall_at_k"], "answerable n=", report["answerable_denominator"])
    print(f"Saved to {args.output}; no provider requests")


if __name__ == "__main__":
    main()
