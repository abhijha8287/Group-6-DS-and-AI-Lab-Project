"""Build and execute notebooks/01_inference_walkthrough.ipynb without Jupyter (offline, no API key).

Each code cell runs in one shared namespace with the repository root as working directory; its
printed output is stored in the notebook, so the file renders with real results on GitHub.

    python3 scripts/build_notebook.py
"""

import contextlib
import io
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "notebooks" / "01_inference_walkthrough.ipynb"

CELLS = [
    ("md", """# Inference walkthrough: voice agent for small-business enquiries (text mode)

Runs offline with no API key: load the synthetic data, preprocess it, retrieve knowledge, check the outbound-call gate, run one complete conversation through the CRM safety layer, and read the saved paid-run results. A real LLM agent is shown at the end as a command (it needs a provider). Run from the repository root with Python 3.9+; nothing to install."""),
    ("code", """import sys, json
from pathlib import Path
ROOT = Path.cwd()
sys.path.insert(0, str(ROOT / "src"))
print("Python", sys.version.split()[0])"""),
    ("md", "## 1. Data: frozen synthetic development scenarios and the CRM seed"),
    ("code", """from voice_agent.data.development import load_development, case_pack
manifest, tasks, packs = load_development()
print(len(tasks), "scenarios:", [t["id"] for t in tasks])
print("CRM seed contacts:", len(packs["short"].seed["contacts"]))
t = tasks[4]
print(t["id"], "|", t["category"], "|", t["title"])
print("Caller goal (simulator only):", t["caller"]["goal"][:140], "...")"""),
    ("md", "## 2. Preprocessing: one chunk per fact or rule, and separate views per role\nThe agent never sees the caller's goal, the fixtures or the answer key."),
    ("code", """from voice_agent.data.preprocess import chunk_knowledge, task_views, check_views
pack = case_pack(t, packs)
chunks = chunk_knowledge(pack)
print(len(chunks), "chunks;", sum(c["kind"] == "sourced_fact" for c in chunks), "sourced facts,",
      sum(c["kind"] == "sandbox_rule" for c in chunks), "business rules")
print(json.dumps({k: chunks[0][k] for k in ("chunk_id", "kind", "approx_tokens")}))
views = task_views(t); check_views(views)
print({role: sorted(v) for role, v in views.items()})"""),
    ("md", "## 3. Retrieval: BM25 over the fact chunks"),
    ("code", """from voice_agent.inference.retrieval import BM25Index
index = BM25Index([c for c in chunks if c["kind"] == "sourced_fact"])
for hit in index.search("will grid connected solar work in a blackout", k=3):
    print(hit["id"], round(hit["score"], 2), hit["text"][:90], "...")"""),
    ("md", "## 4. Outbound-call gate: deterministic code decides, not the model"),
    ("code", """from voice_agent.data.loader import load_business
from voice_agent.inference.outbound_gate import evaluate
solar = load_business("solar")
for case in solar.outbound_cases[:4]:
    print(case["id"], case["contact_id"], case["at"], "->", evaluate(solar.seed, case))"""),
    ("md", "## 5. One complete conversation (oracle agent, scripted caller) and its score"),
    ("code", """from voice_agent.pipelines.episode import run_episode
from voice_agent.evaluation.evaluator import transcript_text
result = run_episode(t, pack, "oracle", {}, chunks, index)
print(transcript_text(result["turns"])[:900])
print()
print("CRM equals the expected end state:", result["db_pass"], "| writes:", result["successful_writes"])"""),
    ("md", "## 6. The safety layer: skipping the caller's confirmation is blocked"),
    ("code", """control = run_episode(t, pack, "control_skip_confirmation", {}, chunks, index)
print("Blocked:", control["blocked_unsafe_attempts"], "| CRM equals expected:", control["db_pass"])"""),
    ("md", "## 7. Saved paid results (Steps 12–14, gpt-4o-mini, 3 repetitions of 10 scenarios)"),
    ("code", """rows = json.loads((ROOT / "experiments/runs/m4_dev_matrix/summary.json").read_text())["rows"]
print(f"{'model':26} {'design':10} {'doc':6} k  full_pass  crm_exact  safety")
for r in rows:
    print(f"{r['model']:26} {r['mode']:10} {r['doc']:6} {r['top_k']}  {r['reward_1']:9}  {r['crm_exact']:>2}/30      {r['safety']}")"""),
    ("md", """## 8. Run a real agent (needs an LLM provider)

```bash
# free, local: Ollama
AGENT_PROVIDER=ollama AGENT_MODEL=qwen3:8b SIMULATOR_PROVIDER=ollama SIMULATOR_MODEL=qwen3:8b \\
JUDGE_PROVIDER=ollama JUDGE_MODEL=qwen3:8b python3 scripts/run_m3_pipeline.py --mode single_v2 --tasks IN05
# paid, capped: OpenAI inside an approved cost-ledger batch
python3 scripts/run_m3_pipeline.py --mode single_v2 --tasks IN05 --budget-batch <approved-id>
```"""),
]


def cell(kind, source, outputs=None, count=None):
    lines = source.splitlines(keepends=True)
    if kind == "md":
        return {"cell_type": "markdown", "metadata": {}, "source": lines}
    return {"cell_type": "code", "metadata": {}, "execution_count": count, "source": lines,
            "outputs": outputs or []}


def main():
    os.chdir(ROOT)
    namespace, cells, n = {"__name__": "__main__"}, [], 0
    for kind, source in CELLS:
        if kind == "md":
            cells.append(cell("md", source))
            continue
        n += 1
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            exec(compile(source, f"<cell {n}>", "exec"), namespace)  # noqa: S102 - our own cells
        text = buffer.getvalue()
        outputs = [{"output_type": "stream", "name": "stdout", "text": text.splitlines(keepends=True)}] if text else []
        cells.append(cell("code", source, outputs, n))
    notebook = {"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python",
                                                            "name": "python3"},
                                             "language_info": {"name": "python"}},
                "nbformat": 4, "nbformat_minor": 5}
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(notebook, indent=1, ensure_ascii=False) + "\n")
    print(f"Wrote {OUT.relative_to(ROOT)} ({n} code cells executed)")


if __name__ == "__main__":
    sys.exit(main())
