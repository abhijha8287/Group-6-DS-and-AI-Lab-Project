"""Seeded random voice-review sample and two-listener agreement (M5 feedback follow-up).

The M5 listening review used nine clips picked by the author. This script replaces that with
a reproducible, stratified random sample drawn from every recorded voice conversation:

* 20 of the 41 cascade sessions, spread evenly over persona x agent design (8 strata);
* 10 of the 45 Realtime calls, spread over model x business (6 strata).

It writes the selection (JSON) and a blank listening sheet with separate columns for two
listeners who rate independently. After both listeners fill the sheet, ``--score`` reports
per-question agreement (percent agreement and Cohen's kappa). No audio is processed and no
provider is called; listeners need the local `recordings/` folder, which is not in git.

    python3 scripts/voice_review_sample.py            # write sample + blank sheet (refuses to overwrite)
    python3 scripts/voice_review_sample.py --score    # agreement from the filled sheet
"""

import argparse
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VOICE = ROOT / "milestones" / "M5_evaluation" / "evidence" / "voice"
REALTIME = {"rt21": ROOT / "experiments" / "runs" / "m5_realtime_rt21",
            "rt21-mini": ROOT / "experiments" / "runs" / "m5_realtime_rt21-mini"}
SAMPLE = VOICE / "review_sample.json"
SHEET = VOICE / "listening_review_round2.md"
SEED = 20261206
N_CASCADE, N_REALTIME = 20, 10
PREVIOUS = {"m5_voice_sessions_002a/newlead-multi-hesitant_older", "m5_voice_sessions_003/optout-multi-fast_speller",
            "m5_voice_sessions_002a/newlead-multi-fast_speller", "m5_voice_sessions_001/callback-multi-indian_english",
            "m5_voice_sessions_002b/callback-single_v2-hesitant_older", "m5_voice_sessions_003/optout-multi-neutral",
            "m5_realtime/rt21/solar_IN02", "m5_realtime/rt21/dental_IN03", "m5_realtime/rt21-mini/furniture_IN02"}

QUESTIONS = {
    "cascade": ["caller_intelligible", "cut_off_by_pause", "received_matches_caller", "agent_reply_ok"],
    "realtime": ["agent_audible_natural", "false_saved_claim_audible", "dead_air_noticeable", "agent_reply_ok"],
}
ANSWERS = ("good", "ok", "bad", "yes", "no", "some", "n/a")


def population():
    cascade = []
    for path in sorted(VOICE.glob("cascade_*/analysis.json")):
        run = "m5_voice_sessions_" + path.parent.name.removeprefix("cascade_")
        for s in json.loads(path.read_text())["sessions"]:
            _, mode, persona = s["session"].split("-", 2)
            cascade.append({"kind": "cascade", "recording": f"{run}/{s['session']}", "stratum": f"{persona}|{mode}",
                            "status": s["status"], "scenario": s["scenario"]})
    realtime = []
    for model, run_dir in REALTIME.items():
        for case in sorted(p.name for p in run_dir.iterdir() if p.is_dir()):
            realtime.append({"kind": "realtime", "recording": f"m5_realtime/{model}/{case}",
                             "stratum": f"{model}|{case.split('_')[0]}"})
    return cascade, realtime


def stratified(items, n, rng):
    """Equal allocation over strata; leftover slots go to randomly ordered strata."""
    groups = defaultdict(list)
    for item in items:
        groups[item["stratum"]].append(item)
    keys = sorted(groups)
    base, extra = divmod(n, len(keys))
    order = keys[:]
    rng.shuffle(order)
    quota = {k: base + (1 if k in order[:extra] else 0) for k in keys}
    chosen = []
    for k in keys:
        chosen += rng.sample(groups[k], min(quota[k], len(groups[k])))
    rng.shuffle(chosen)  # listening order is random too, so listeners do not hear strata in blocks
    return chosen


def write_sample():
    if SAMPLE.exists() or SHEET.exists():
        sys.exit("Sample already drawn; refusing to redraw or overwrite (that would defeat the random selection).")
    cascade, realtime = population()
    rng = random.Random(SEED)
    picked = stratified(cascade, N_CASCADE, rng) + stratified(realtime, N_REALTIME, rng)
    for i, item in enumerate(picked, 1):
        item["id"] = f"V{i:02d}"
        item["in_previous_author_sample"] = item["recording"] in PREVIOUS
    SAMPLE.write_text(json.dumps({
        "seed": SEED, "method": "stratified random, equal allocation; cascade strata persona x design, "
                                "Realtime strata model x business; random listening order",
        "population": {"cascade_sessions": len(cascade), "realtime_calls": len(realtime)},
        "sample_size": {"cascade": N_CASCADE, "realtime": N_REALTIME},
        "strata_counts": dict(Counter(i["stratum"] for i in picked)),
        "overlap_with_previous_author_sample": sum(i["in_previous_author_sample"] for i in picked),
        "items": picked}, indent=2) + "\n")
    lines = [
        "# Listening review, round 2: random sample, two independent listeners",
        "",
        f"Sample drawn by `scripts/voice_review_sample.py` (seed {SEED}): {N_CASCADE} of {len(cascade)} cascade "
        f"sessions and {N_REALTIME} of {len(realtime)} Realtime calls, stratified and in random order. "
        "It replaces the 9-clip author-selected sample. Selection details: `review_sample.json`.",
        "",
        "**Rules.** Each listener fills **only their own column**, without seeing the other's answers, then commits "
        "their own edit. Listen to the audio only (content correctness is the judge's job). Allowed answers: "
        "`good` / `ok` / `bad` for quality, `yes` / `no` / `some` for presence, `n/a` if the clip does not apply. "
        "Recordings are in the local `recordings/` folder (not in git); ask Srijan for a copy.",
        "",
        "Cascade questions: Q1 caller intelligible? Q2 a pause cut the caller off? Q3 what the agent received "
        "matches the caller? Q4 agent reply natural and short enough?",
        "Realtime questions: Q1 agent audible and natural? Q2 a false \"saved it\" claim is audible? "
        "Q3 dead air noticeable? Q4 agent reply natural and short enough?",
        "",
        "| ID | Kind | Recording | A: Q1 | A: Q2 | A: Q3 | A: Q4 | B: Q1 | B: Q2 | B: Q3 | B: Q4 | Notes |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for item in picked:
        lines.append(f"| {item['id']} | {item['kind']} | `{item['recording']}` | | | | | | | | | |")
    lines += ["", "Listener A: ______ (name, date)  ·  Listener B: ______ (name, date)", ""]
    SHEET.write_text("\n".join(lines))
    print(f"Wrote {SAMPLE.relative_to(ROOT)} and {SHEET.relative_to(ROOT)}")


def kappa(pairs):
    n = len(pairs)
    if n == 0:
        return None
    agree = sum(a == b for a, b in pairs) / n
    ca, cb = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    expected = sum(ca[k] * cb[k] for k in set(ca) | set(cb)) / (n * n)
    return agree, (None if expected == 1 else (agree - expected) / (1 - expected))


def score():
    rows = [r for r in SHEET.read_text().splitlines() if r.startswith("| V")]
    per_q = defaultdict(list)
    missing = 0
    for row in rows:
        cells = [c.strip().lower() for c in row.strip("|").split("|")]
        kind, a, b = cells[1], cells[3:7], cells[7:11]
        for q, (x, y) in enumerate(zip(a, b)):
            if x not in ANSWERS or y not in ANSWERS:
                missing += 1
                continue
            per_q[(kind, QUESTIONS[kind][q])].append((x, y))
    print(f"{len(rows)} clips; {missing} answer pairs missing or invalid")
    for (kind, q), pairs in sorted(per_q.items()):
        agree, k = kappa(pairs)
        dist = Counter(v for pair in pairs for v in pair)
        print(f"{kind:9} {q:28} n={len(pairs):2}  agreement={agree:.0%}  kappa={'n/a' if k is None else f'{k:.2f}'}"
              f"  answers={dict(dist)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--score", action="store_true")
    score() if parser.parse_args().score else write_sample()
