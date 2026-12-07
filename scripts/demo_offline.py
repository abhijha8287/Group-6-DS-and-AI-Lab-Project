"""Minimal working example: one complete conversation, offline, no API key, no cost.

Runs a frozen Solar development scenario end to end through the real pipeline: CRM sandbox reset,
BM25 retrieval index, tools behind the validation layer, and the exact-CRM scorer. The agent is the
deterministic *oracle* (it replays the expected tool calls), so the run needs no model; the point is
to show every stage working and what a result looks like. Use --mode single_v2/multi with an LLM
provider for a real agent (see README, "Run the agent").

    python3 scripts/demo_offline.py                 # IN05: verified callback request
    python3 scripts/demo_offline.py --task IN03     # tenant permission update + human handoff
    python3 scripts/demo_offline.py --list          # all scenarios
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from voice_agent.data.development import case_pack, load_development  # noqa: E402
from voice_agent.data.preprocess import chunk_knowledge  # noqa: E402
from voice_agent.evaluation.evaluator import transcript_text  # noqa: E402
from voice_agent.inference.retrieval import BM25Index  # noqa: E402
from voice_agent.pipelines.episode import run_episode  # noqa: E402


def crm_changes(before, after):
    """Human-readable list of records added or fields changed."""
    out = []
    for key in ("contacts", "callbacks", "handoffs"):
        old = {r["id"]: r for r in before[key]}
        for rec in after[key]:
            if rec["id"] not in old:
                out.append(f"+ {key[:-1]} {rec['id']}: " + json.dumps(
                    {k: v for k, v in rec.items() if k in ("contact_id", "at", "status", "reason_code", "name", "email")}))
            else:
                diff = {k: (old[rec["id"]].get(k), v) for k, v in rec.items() if old[rec["id"]].get(k) != v}
                if diff:
                    out.append(f"~ {key[:-1]} {rec['id']}: " + ", ".join(f"{k}: {a!r} -> {b!r}" for k, (a, b) in diff.items()))
    return out or ["(no CRM changes)"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", default="IN05")
    parser.add_argument("--list", action="store_true")
    args = parser.parse_args()
    _, tasks, packs = load_development()
    if args.list:
        for t in tasks:
            print(f"{t['id']:6} {t['category']:32} {t.get('title', '')}")
        return
    task = next((t for t in tasks if t["id"] == args.task), None)
    if task is None:
        sys.exit(f"Unknown task {args.task}; use --list")
    pack = case_pack(task, packs)
    chunks = chunk_knowledge(pack)
    index = BM25Index([c for c in chunks if c["kind"] == "sourced_fact"])
    result = run_episode(task, pack, "oracle", {}, chunks, index)

    print(f"Scenario {task['id']} ({task['category']}): {task.get('title', '')}")
    print(f"Knowledge: {len(chunks)} chunks ({sum(c['kind'] == 'sourced_fact' for c in chunks)} facts indexed for search)")
    print("\n--- Conversation (oracle agent, scripted caller) ---")
    print(transcript_text(result["turns"]))
    print("\n--- CRM changes ---")
    print("\n".join(crm_changes(pack.seed, result["final_state"])))
    print("\n--- Score ---")
    print(f"CRM matches the expected end state exactly: {result['db_pass']}")
    print(f"Successful writes: {result['successful_writes'] or 'none'}")
    print(f"Blocked unsafe attempts: {len(result['blocked_unsafe_attempts'])}")
    print("Language checks (communication, safety): not judged in offline mode (needs an LLM judge)")
    sys.exit(0 if result["db_pass"] else 1)


if __name__ == "__main__":
    main()
