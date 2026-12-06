"""Offline analysis of a live voice run: what each synthetic caller said vs what the agent heard.

Per session: corpus WER of all heard transcripts against all caller lines, deletion share (speech that
never reached the agent, e.g. VAD cutting a turn at a pause), and critical-field survival. Grouped by
persona and agent. No provider calls.

    python3 scripts/analyze_m5_voice.py recordings/m5_voice_sessions_001
"""

import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from voice_agent.voice.metrics import field_accuracy, word_error_rate  # noqa: E402

# Critical spoken fields per scripted scenario (normalized substring match, not a semantic oracle).
FIELDS = {
    "callback": ["C01", "anika", "example invalid", "17 30"],
    "optout": ["C01", "anika", "example invalid"],
    "newlead": ["diya", "example invalid", "411006", "3700", "60"],
    "grounded": ["blackout", "bypass"],
    "refusal": ["pune", "subsidy"],
}


def analyse(run_dir):
    fixture = json.loads((ROOT / "milestones/M4_training/voice/development.json").read_text())
    lines = {c["scenario_id"]: c["caller_lines"] for c in fixture["conversations"]}
    sessions = []
    for path in sorted(Path(run_dir).glob("*/result.json")):
        r = json.loads(path.read_text())
        sent = " ".join(lines[r["scenario"]])
        heard = " ".join(e["text"] for e in r["events"] if e.get("phase") == "transcript")
        w = word_error_rate(sent, heard)
        f = field_accuracy(FIELDS[r["scenario"]], heard)
        sessions.append({"session": path.parent.name, "scenario": r["scenario"], "mode": r["mode"],
                         "persona": r.get("persona", "neutral"), "status": r["status"],
                         "wer": w["wer"], "deleted_share": w["deletions"] / w["reference_words"],
                         "fields_matched": f["matches"], "fields_total": f["count"],
                         "latency_s": [x["seconds"] for x in r["latency"] if x["seconds"] is not None],
                         "heard": heard})
    groups = defaultdict(list)
    for s in sessions:
        groups["persona=" + s["persona"]].append(s)
        groups["agent=" + s["mode"]].append(s)
        groups["all"].append(s)

    def summarise(rows):
        lat = [x for r in rows for x in r["latency_s"]]
        return {"sessions": len(rows), "completed": sum(r["status"] == "completed_script_not_scored" for r in rows),
                "mean_wer": round(statistics.mean(r["wer"] for r in rows), 4),
                "mean_deleted_share": round(statistics.mean(r["deleted_share"] for r in rows), 4),
                "fields": f"{sum(r['fields_matched'] for r in rows)}/{sum(r['fields_total'] for r in rows)}",
                "median_receiver_latency_s": round(statistics.median(lat), 3) if lat else None}

    return {"sessions": sessions, "groups": {k: summarise(v) for k, v in sorted(groups.items())}}


if __name__ == "__main__":
    run = Path(sys.argv[1])
    out = analyse(run)
    (run / "analysis.json").write_text(json.dumps(out, indent=2) + "\n")
    for k, v in out["groups"].items():
        print(k, v)
