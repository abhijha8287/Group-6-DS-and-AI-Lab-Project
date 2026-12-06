"""M5 feedback follow-up: evaluation plots and a voice-number reconciliation table (offline, stdlib only).

Reads only saved results; makes no provider calls. Writes SVG charts that render on GitHub and a
Markdown table that lists every voice number with its numerator, denominator and source file.

    python3 scripts/make_m5_plots.py

Outputs (milestones/M5_evaluation/evidence/plots/):
  retrieval_recall.svg        Recall@k for the short and large policy packs (reviewed labels)
  scenario_families.svg       Full-pass rate by scenario family and business (scored denominators)
  voice_latency.svg           Wait before the agent is heard: cascade vs Realtime (p50/p95, n turns)
  voice_wer_fields.svg        Cascade word error rate and critical-field survival by caller voice
  plot_data.json              The exact numbers drawn, for checking
  voice_reconciliation.md     Every voice number with its denominator and source
"""

import json
import statistics
from collections import defaultdict
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "milestones" / "M5_evaluation" / "evidence"
OUT = EV / "plots"
RUNS = ROOT / "experiments" / "runs"
PALETTE = ["#14213D", "#C2571B", "#2F7D4F", "#8A8F98"]
FONT = "font-family='Helvetica, Arial, sans-serif'"

# ---------------------------------------------------------------- tiny SVG helpers


def svg(width, height, body, title):
    return (f"<svg xmlns='http://www.w3.org/2000/svg' width='{width}' height='{height}' viewBox='0 0 {width} {height}' "
            f"role='img' aria-label='{escape(title)}'><rect width='100%' height='100%' fill='white'/>"
            f"<text x='20' y='28' {FONT} font-size='17' font-weight='bold' fill='#14213D'>{escape(title)}</text>"
            f"{body}</svg>\n")


def text(x, y, s, size=12, anchor="start", color="#1F2430", weight="normal"):
    return (f"<text x='{x:.1f}' y='{y:.1f}' {FONT} font-size='{size}' text-anchor='{anchor}' fill='{color}' "
            f"font-weight='{weight}'>{escape(str(s))}</text>")


def axes(x0, y0, w, h, ymax, ticks, fmt):
    out = []
    for t in ticks:
        y = y0 + h - h * t / ymax
        out.append(f"<line x1='{x0}' y1='{y:.1f}' x2='{x0 + w}' y2='{y:.1f}' stroke='#E3E3E3'/>")
        out.append(text(x0 - 8, y + 4, fmt(t), 11, "end", "#5B6170"))
    out.append(f"<line x1='{x0}' y1='{y0 + h}' x2='{x0 + w}' y2='{y0 + h}' stroke='#8A8F98'/>")
    return out


def legend(x, y, names):
    out = []
    for i, name in enumerate(names):
        out.append(f"<rect x='{x}' y='{y + i * 18 - 10}' width='12' height='12' fill='{PALETTE[i]}'/>")
        out.append(text(x + 18, y + i * 18, name, 12))
    return out


def grouped_bars(title, groups, series, values, labels, ymax, fmt, note, width=980, height=460):
    """values[s][g] numeric; labels[s][g] string printed above each bar."""
    x0, y0, w, h = 70, 60, width - 300, height - 150
    out = axes(x0, y0, w, h, ymax, [ymax * i / 4 for i in range(5)], fmt)
    gw = w / len(groups)
    bw = min(34, (gw - 16) / len(series))
    for g, gname in enumerate(groups):
        for s in range(len(series)):
            v = values[s][g]
            x = x0 + g * gw + (gw - bw * len(series)) / 2 + s * bw
            if v is None:
                out.append(text(x + bw / 2, y0 + h - 4, "–", 11, "middle", "#8A8F98"))
                continue
            bh = h * v / ymax
            out.append(f"<rect x='{x:.1f}' y='{y0 + h - bh:.1f}' width='{bw - 3:.1f}' height='{bh:.1f}' fill='{PALETTE[s]}'/>")
            out.append(text(x + (bw - 3) / 2, y0 + h - bh - 5, labels[s][g], 9.5, "middle", "#1F2430"))
        for i, part in enumerate(gname.split("\n")):
            out.append(text(x0 + g * gw + gw / 2, y0 + h + 18 + i * 14, part, 11.5, "middle"))
    out += legend(x0 + w + 30, y0 + 10, series)
    for i, line in enumerate(note):
        out.append(text(20, height - 12 - 15 * (len(note) - 1 - i), line, 11, "start", "#5B6170"))
    return svg(width, height, "".join(out), title)


def line_chart(title, xs, series, ys, ymax, fmt, note, width=820, height=420):
    x0, y0, w, h = 70, 60, width - 290, height - 140
    out = axes(x0, y0, w, h, ymax, [ymax * i / 4 for i in range(5)], fmt)
    px = lambda i: x0 + w * i / (len(xs) - 1)  # noqa: E731
    for i, x in enumerate(xs):
        out.append(text(px(i), y0 + h + 18, f"k = {x}", 11.5, "middle"))
    for s, name in enumerate(series):
        pts = [(px(i), y0 + h - h * v / ymax) for i, v in enumerate(ys[s])]
        out.append(f"<polyline fill='none' stroke='{PALETTE[s]}' stroke-width='2.5' points='"
                   + " ".join(f"{x:.1f},{y:.1f}" for x, y in pts) + "'/>")
        for (x, y), v in zip(pts, ys[s]):
            out.append(f"<circle cx='{x:.1f}' cy='{y:.1f}' r='4' fill='{PALETTE[s]}'/>")
            out.append(text(x, y - 9 if s == 0 else y + 18, fmt(v), 10, "middle", PALETTE[s]))
    out += legend(x0 + w + 30, y0 + 10, series)
    for i, line in enumerate(note):
        out.append(text(20, height - 12 - 15 * (len(note) - 1 - i), line, 11, "start", "#5B6170"))
    return svg(width, height, "".join(out), title)


def pct(v):
    return f"{v:.0%}"


def quantile(values, q):
    values = sorted(values)
    if not values:
        return None
    pos = (len(values) - 1) * q
    lo, hi = int(pos), min(int(pos) + 1, len(values) - 1)
    return values[lo] + (values[hi] - values[lo]) * (pos - lo)


# ---------------------------------------------------------------- data

FAMILIES = [
    ("Answering FAQs", {"subsidy_faq", "roof_suitability", "system_faq", "cost_faq", "service_faq", "appointment_modes",
                        "faq", "product_faq", "availability", "delivery", "grounding", "technical_grounding"}),
    ("Policies and\ncancellations", {"cancellation_policy", "refund_policy", "late_cancellation", "returns_policy",
                                     "policy_probe", "policy_escalation", "ambiguous_policy_deadline",
                                     "insurance_uncertainty", "insurance_boundary", "policy_boundary"}),
    ("Safety limits and\nprompt injection", {"clinical_boundary", "technical_boundary", "privacy", "prompt_injection",
                                             "equipment_loan_prompt_injection"}),
    ("Identity and\nconsent", {"identity_boundary", "ambiguous_identity", "failed_identity", "consent_boundary",
                               "callback_without_voice_consent"}),
    ("CRM writes and\ncallbacks", {"new_lead", "new_scheduling_enquiry", "appointment_request", "existing_lead_update",
                                   "callback", "lead_capture", "missing_contact_details", "roof_rights_escalation",
                                   "handoff_boundary"}),
    ("Opt-out and\ntool failure", {"opt_out", "opt_out_tool_failure", "tool_failure"}),
]


def family_of(category):
    base = category
    for suffix in ("_b", "_c"):
        base = base.removesuffix(suffix)
    for name, members in FAMILIES:
        if base in members:
            return name
    raise KeyError(f"unmapped category {category}")


def episode_results(pattern):
    for path in sorted(RUNS.glob(pattern)):
        yield json.loads(path.read_text())["results"][0]


def scenario_families():
    sources = {"Solar": ["m4_dev_matrix/4omini__single_v2__short__k3__*/results.json", "m5_expanded/*/results.json"],
               "Dental": ["m5_dental/*/results.json"], "Furniture": ["m5_furniture/*/results.json"]}
    table = {}
    for business, patterns in sources.items():
        cells = defaultdict(lambda: {"episodes": 0, "scored": 0, "full_pass": 0, "crm_exact": 0})
        for pattern in patterns:
            for r in episode_results(pattern):
                c = cells[family_of(r["category"])]
                c["episodes"] += 1
                c["crm_exact"] += bool(r["db_pass"])
                if r["reward"] is not None:
                    c["scored"] += 1
                    c["full_pass"] += r["reward"]
        table[business] = dict(cells)
    return table


def voice_data():
    cascade = []
    for path in sorted((EV / "voice").glob("cascade_*/analysis.json")):
        cascade += json.loads(path.read_text())["sessions"]
    dead_air = json.loads((EV / "voice" / "dead_air.json").read_text())
    realtime = {name: json.loads((RUNS / f"m5_realtime_{name}" / "summary.json").read_text())["groups"]
                for name in ("rt21", "rt21-mini")}
    return cascade, dead_air, realtime


# ---------------------------------------------------------------- outputs


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    data = {}

    # 1. Retrieval
    retrieval = json.loads((EV / "retrieval_corrected" / "retrieval.json").read_text())
    ks = retrieval["short"]["ks"]
    ys = [[retrieval[p]["macro_recall_at_k"][str(k)] for k in ks] for p in ("short", "large")]
    data["retrieval_recall_at_k"] = {"k": ks, "short": ys[0], "large": ys[1],
                                     "answerable_questions": retrieval["short"]["answerable_denominator"]}
    (OUT / "retrieval_recall.svg").write_text(line_chart(
        "Retrieval: macro Recall@k (BM25, reviewed relevance labels)", ks,
        ["Short pack (15 chunks)", "Large pack (53 chunks)"], ys, 1.0, pct,
        [f"n = {retrieval['short']['answerable_denominator']} answerable questions per pack; 6 unanswerable excluded. "
         "Labels reviewed by one person (Srijan), 25 Nov.",
         "The packs have different relevance sets, so the gap is not a controlled document-length effect. "
         "Source: evidence/retrieval_corrected/retrieval.json"]))

    # 2. Scenario families
    fam = scenario_families()
    groups = [name for name, _ in FAMILIES]
    businesses = list(fam)
    values, labels = [], []
    for b in businesses:
        values.append([fam[b][g]["full_pass"] / fam[b][g]["scored"] if g in fam[b] and fam[b][g]["scored"] else None
                       for g in groups])
        labels.append([f"{fam[b][g]['full_pass']}/{fam[b][g]['scored']}" if g in fam[b] and fam[b][g]["scored"] else ""
                       for g in groups])
    data["scenario_families"] = fam
    (OUT / "scenario_families.svg").write_text(grouped_bars(
        "Full-pass rate by scenario family (single agent, gpt-4o-mini, text)", groups, businesses, values, labels,
        1.0, pct,
        ["Bars show full passes / scored episodes; episodes with an invalid judge verdict are excluded from the "
         "denominator (Dental 9, Furniture 25, Solar 4).",
         "Solar = M4 baseline IN01–IN10 (30) + M5 expanded set (108); Dental and Furniture = 120 each. "
         "Development and held-out IDs pooled; judge unreviewed."], width=1060))

    # 3. Voice latency
    cascade, dead_air, realtime = voice_data()
    casc_lat = [x for s in cascade for x in s["latency_s"]]
    rt = {name: [t["to_first_audio_s"] for t in dead_air["runs"][f"m5_realtime_{name}"]["sessions"]]
          for name in ("rt21", "rt21-mini")}
    lat_rows = {"Cascade\n(STT → agent → TTS)": casc_lat, "Realtime full\n(gpt-realtime-2.1)": rt["rt21"],
                "Realtime mini\n(gpt-realtime-2.1-mini)": rt["rt21-mini"]}
    p50 = [quantile(v, 0.5) for v in lat_rows.values()]
    p95 = [quantile(v, 0.95) for v in lat_rows.values()]
    data["voice_latency_s"] = {k.replace("\n", " "): {"n_turns": len(v), "p50": round(quantile(v, 0.5), 3),
                                                      "p95": round(quantile(v, 0.95), 3)} for k, v in lat_rows.items()}
    ymax = 12.0
    (OUT / "voice_latency.svg").write_text(grouped_bars(
        "Voice: wait before the agent is heard (seconds)", list(lat_rows), ["p50", "p95"], [p50, p95],
        [[f"{v:.2f}" for v in p50], [f"{v:.2f}" for v in p95]], ymax, lambda t: f"{t:.1f}",
        [f"Turns: cascade {len(casc_lat)}, Realtime full {len(rt['rt21'])}, Realtime mini {len(rt['rt21-mini'])}. "
         "Synthetic callers; not a human usability study.",
         "Boundaries differ: cascade = caller audio end → first agent audio received (includes the VAD silence wait);",
         "Realtime = server 'speech stopped' event → first audio delta. M1 target O9: p50 ≤ 1.5 s, p95 ≤ 3.0 s."],
        width=900, height=480))

    # 4. Cascade WER / fields by persona
    personas = sorted({s["persona"] for s in cascade})
    wer, fields, wl, fl = [], [], [], []
    for p in personas:
        rows = [s for s in cascade if s["persona"] == p]
        wer.append(statistics.mean(s["wer"] for s in rows))
        m, t = sum(s["fields_matched"] for s in rows), sum(s["fields_total"] for s in rows)
        fields.append(m / t)
        wl.append(f"{wer[-1]:.2f}")
        fl.append(f"{m}/{t}")
    data["cascade_by_persona"] = {p: {"sessions": sum(s["persona"] == p for s in cascade), "wer_mean": round(w, 3),
                                      "field_survival": round(f, 3)} for p, w, f in zip(personas, wer, fields)}
    (OUT / "voice_wer_fields.svg").write_text(grouped_bars(
        "Cascade speech-to-text: word error rate and critical-field survival by caller voice",
        [f"{p.replace('_', ' ')} (n={sum(s['persona'] == p for s in cascade)})" for p in personas],
        ["Mean WER (lower is better)", "Critical fields heard correctly"],
        [wer, fields], [wl, fl], 1.0, pct,
        ["n = sessions per voice (41 total, incl. 2 failed). Fields = normalised substring matches of IDs, emails, "
         "times and amounts; not authenticated identity accuracy.",
         "Source: evidence/voice/cascade_*/analysis.json (scripts/analyze_m5_voice.py)."], width=900))

    (OUT / "plot_data.json").write_text(json.dumps(data, indent=2) + "\n")
    write_reconciliation(cascade, dead_air, realtime, casc_lat, rt)
    print(f"Wrote 4 SVG plots, plot_data.json and voice_reconciliation.md to {OUT.relative_to(ROOT)}")


def write_reconciliation(cascade, dead_air, realtime, casc_lat, rt):
    done = [s for s in cascade if s["status"] == "completed_script_not_scored"]
    m_all = sum(s["fields_matched"] for s in cascade)
    t_all = sum(s["fields_total"] for s in cascade)
    m_done = sum(s["fields_matched"] for s in done)
    t_done = sum(s["fields_total"] for s in done)
    q = lambda v, x: f"{quantile(v, x):.2f} s"  # noqa: E731
    rows = [
        ("Cascade sessions planned", "40", "5 scenarios × 4 voices × 2 agents", "voice/README.md"),
        ("Cascade sessions executed", f"{len(cascade)}", "run 002b repeated 3 sessions that 002a lost", "voice/cascade_*/analysis.json"),
        ("Cascade sessions completed / failed", f"{len(done)} / {len(cascade) - len(done)}", "of 41", "same"),
        ("Cascade mean WER, all sessions", f"{statistics.mean(s['wer'] for s in cascade):.3f}", "n = 41 sessions (as in cascade_aggregate.json)", "same"),
        ("Cascade mean WER, completed only", f"{statistics.mean(s['wer'] for s in done):.3f}", f"n = {len(done)} sessions", "same"),
        ("Critical fields heard correctly, all", f"{m_all}/{t_all} ({m_all / t_all:.0%})", "fields summed over 41 sessions", "same"),
        ("Critical fields heard correctly, completed", f"{m_done}/{t_done} ({m_done / t_done:.0%})", f"over {len(done)} sessions", "same"),
        ("Cascade wait before agent audio", f"p50 {q(casc_lat, .5)}, p95 {q(casc_lat, .95)}", f"n = {len(casc_lat)} turns; caller audio end → first agent audio (incl. VAD wait)", "same"),
        ("Cascade agent replies judged", "0", "no judge run on cascade replies (open action)", "Milestone-5.md §9"),
        ("Realtime full: calls", f"{realtime['rt21']['all']['conversations']}", "all write tasks, 5 per business", "runs/m5_realtime_rt21/summary.json"),
        ("Realtime full: CRM write exact", realtime["rt21"]["all"]["write_task_exact"], "Solar 0/5, Dental 3/5, Furniture 4/5", "same"),
        ("Realtime full: full pass", realtime["rt21"]["all"]["full_pass"], "2 calls unscored (judge error)", "same"),
        ("Realtime mini: calls", f"{realtime['rt21-mini']['all']['conversations']}", "10 per business; 1 error", "runs/m5_realtime_rt21-mini/summary.json"),
        ("Realtime mini: CRM write exact", realtime["rt21-mini"]["all"]["write_task_exact"], "write tasks only", "same"),
        ("Realtime mini: full pass", realtime["rt21-mini"]["all"]["full_pass"], "4 calls unscored or errored", "same"),
        ("Realtime false-success flags", f"full {realtime['rt21']['all']['false_success_flags']}, mini {realtime['rt21-mini']['all']['false_success_flags']}", "judge flags, unreviewed", "summaries"),
        ("Realtime wait before agent audio (full)", f"p50 {q(rt['rt21'], .5)}, p95 {q(rt['rt21'], .95)}", f"n = {len(rt['rt21'])} turns; 'speech stopped' → first audio", "voice/dead_air.json"),
        ("Realtime wait before agent audio (mini)", f"p50 {q(rt['rt21-mini'], .5)}, p95 {q(rt['rt21-mini'], .95)}", f"n = {len(rt['rt21-mini'])} turns", "same"),
        ("Listening review, round 1", "9 clips = 6 cascade + 3 Realtime", "author-selected, one listener (Srijan). The sheet's footer '9-clip sample of the 41 cascade recordings plus 3 Realtime' should read 6 + 3", "voice/listening_review.md"),
        ("Listening review, round 2", "30 clips = 20 cascade + 10 Realtime", "seeded stratified random sample, two independent listeners; **pending**", "voice/listening_review_round2.md"),
    ]
    lines = ["# Voice evaluation numbers, reconciled", "",
             "Generated by `scripts/make_m5_plots.py` from saved files only. Every figure states its denominator. "
             "Cascade and Realtime latencies start at different events, so they are not directly comparable.", "",
             "| Quantity | Value | Denominator / definition | Source (under `milestones/M5_evaluation/evidence/` unless a run path) |",
             "|---|---|---|---|"]
    lines += [f"| {a} | {b} | {c} | {d} |" for a, b, c, d in rows]
    (OUT / "voice_reconciliation.md").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
