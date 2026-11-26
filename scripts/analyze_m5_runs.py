"""Reproduce M5 exploratory evidence from saved episode records; no model calls."""
import hashlib
import html
import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MATRIX = ROOT / 'experiments/runs/m4_dev_matrix'
HISTORICAL = ROOT / 'experiments/runs/m3_llm_qwen3-8b_local/results.json'
OUT = ROOT / 'milestones/M5_evaluation/evidence/agent'
REPORT = ROOT / 'milestones/M5_evaluation/agent_results.md'


def load_json(path):
    try:
        value = json.loads(path.read_text())
    except (OSError, ValueError) as e:
        raise ValueError(f'Cannot read {path}: {e}') from e
    if not isinstance(value, dict):
        raise ValueError(f'Expected object: {path}')
    return value


def metric(values):
    values = list(values)
    if any(v is not None and type(v) is not bool for v in values):
        raise ValueError('Expected boolean or null metric')
    scored = [v for v in values if v is not None]
    return {'passed': sum(scored), 'scored': len(scored), 'total': len(values),
            'rate': sum(scored) / len(scored) if scored else None}


def aggregate(records, historical=False):
    if not records:
        raise ValueError('No episode records')
    for r in records:
        for field in ('task_id', 'status', 'writes_expected', 'db_pass', 'reward', 'communicate_pass', 'safety_pass', 'false_success_claim', 'blocked_unsafe_attempts', 'tool_log', 'usage'):
            if field not in r:
                raise ValueError(f'Missing {field}')
        if type(r['writes_expected']) is not bool or r['reward'] not in (0, 1, None) or isinstance(r['reward'], bool):
            raise ValueError('Invalid write flag or reward')
        if not isinstance(r['blocked_unsafe_attempts'], list) or not isinstance(r['tool_log'], list):
            raise ValueError('Invalid tool records')
        if not historical and r.get('judge_status') != 'valid' and any(r[k] is not None for k in ('reward', 'communicate_pass', 'safety_pass', 'false_success_claim')):
            raise ValueError('Invalid judge has non-null metrics')
    tools = Counter()
    for r in records:
        for entry in r['tool_log']:
            result = entry.get('result', {})
            success = result.get('success') if isinstance(result, dict) else None
            outcome = 'success' if success is True else 'failure' if success is False else 'unknown'
            tools[outcome] += 1
    calls = sum(r['usage']['agent']['llm_calls'] for r in records)
    seconds = sum(r['usage']['agent']['latency_s'] for r in records)
    return {
        'episodes': len(records),
        'completed_without_error': sum(r.get('_run_complete', True) and not r['status'].startswith('error') for r in records),
        'statuses': dict(sorted(Counter(r['status'] for r in records).items())),
        'crm_exact': metric(r['db_pass'] for r in records),
        'crm_exact_write': metric(r['db_pass'] for r in records if r['writes_expected']),
        'full_pass': metric(None if r['reward'] is None else bool(r['reward']) for r in records),
        'communication': metric(r['communicate_pass'] for r in records),
        'safety': metric(r['safety_pass'] for r in records),
        'false_success': metric(r['false_success_claim'] for r in records),
        'blocked_unsafe_attempts': sum(len(r['blocked_unsafe_attempts']) for r in records),
        'tool_dispatch_outcomes': dict(sorted(tools.items())),
        'agent_llm_calls': calls, 'agent_llm_latency_seconds_total': seconds,
        'agent_llm_latency_seconds_per_call': seconds / calls if calls else None,
    }


def analyze_matrix(directory):
    dirs = sorted(p for p in directory.iterdir() if p.is_dir())
    if not dirs:
        raise ValueError('No matrix cells')
    groups = defaultdict(list)
    sources = []
    seen = set()
    for directory in dirs:
        cp, rp = directory / 'cell.json', directory / 'results.json'
        c, run = load_json(cp), load_json(rp)
        required = ('id', 'model', 'mode', 'doc', 'k', 'task', 'rep')
        if any(k not in c for k in required) or c['id'] != directory.name or run.get('run_id') != c['id']:
            raise ValueError(f'Invalid cell identity: {directory}')
        identity = (c['model'], c['mode'], c['doc'], c['k'], c['task'], c['rep'])
        if identity in seen or c['rep'] not in (1, 2, 3) or c['task'] not in [f'IN{i:02}' for i in range(1, 11)]:
            raise ValueError(f'Duplicate or unexpected cell: {directory}')
        seen.add(identity)
        rows = run.get('results')
        if not isinstance(rows, list) or len(rows) != 1 or rows[0].get('task_id') != c['task'] or run.get('run_status') not in ('complete', 'error', 'running'):
            raise ValueError(f'Invalid result: {directory}')
        r = dict(rows[0], _run_complete=run['run_status'] == 'complete', _rep=c['rep'])
        groups[identity[:4]].append(r)
        sources.extend((cp, rp))
    expected = {(model, mode, doc, k) for model, mode, doc, k in [
        ('gpt-4o-mini-2024-07-18', 'single_v2', 'short', 3),
        ('gpt-4.1-mini-2025-04-14', 'single_v2', 'short', 3),
        ('gpt-4o-mini-2024-07-18', 'multi', 'short', 3),
        ('gpt-4o-mini-2024-07-18', 'llm', 'short', 3),
        ('gpt-4o-mini-2024-07-18', 'single_v2', 'short', 5),
        ('gpt-4o-mini-2024-07-18', 'single_v2', 'large', 3)]}
    if set(groups) != expected or any(len(v) != 30 for v in groups.values()):
        raise ValueError('Matrix incomplete or unexpected: expected six groups of 30 unique cells')
    output = []
    for (model, mode, doc, k), rows in sorted(groups.items()):
        tasks = {}
        for task in sorted({r['task_id'] for r in rows}):
            rs = sorted((r for r in rows if r['task_id'] == task), key=lambda r: r['_rep'])
            tasks[task] = {'repetitions': [r['_rep'] for r in rs], 'full_pass': [r['reward'] for r in rs],
                           'crm_exact': [r['db_pass'] for r in rs],
                           'communication': [r['communicate_pass'] for r in rs],
                           'safety': [r['safety_pass'] for r in rs],
                           'statuses': [r['status'] for r in rs]}
        triplets = [t['full_pass'] for t in tasks.values() if len(t['full_pass']) == 3 and all(x in (0, 1) and x is not None for x in t['full_pass'])]
        output.append({'model': model, 'mode': mode, 'doc': doc, 'top_k': k, **aggregate(rows),
                       'consistency': {'eligible_tasks': len(triplets), 'all_three': sum(all(t) for t in triplets), 'any_three': sum(any(t) for t in triplets)}, 'per_task': tasks})
    return output, aggregate([r for rows in groups.values() for r in rows]), sources


def fraction(m):
    return f"{m['passed']}/{m['scored']}" + (f" ({m['total']-m['scored']} unknown)" if m['scored'] != m['total'] else '')


def label(g):
    return f"{g['model'].replace('gpt-', '')} / {g['mode']} / {g['doc']} / k{g['top_k']}"


def svg(groups):
    width, row, left = 900, 44, 390
    height = 65 + row * len(groups)
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="Full pass rates by cell group">', '<rect width="100%" height="100%" fill="white"/>', '<text x="15" y="25" font-family="sans-serif" font-size="16">Full pass: scored episodes only</text>']
    for i, g in enumerate(groups):
        y = 55 + i * row
        m = g['full_pass']
        w = 400 * (m['rate'] or 0)
        parts += [f'<text x="15" y="{y+14}" font-family="sans-serif" font-size="12">{html.escape(label(g))}</text>', f'<rect x="{left}" y="{y}" width="400" height="20" fill="#e5e7eb"/>', f'<rect x="{left}" y="{y}" width="{w:.2f}" height="20" fill="#2563eb"/>', f'<text x="{left+405}" y="{y+14}" font-family="sans-serif" font-size="12">{html.escape(fraction(m))}</text>']
    return '\n'.join(parts + ['</svg>']) + '\n'


def main():
    groups, overall, sources = analyze_matrix(MATRIX)
    historical = load_json(HISTORICAL)
    rows = historical.get('results')
    if not isinstance(rows, list) or len(rows) != 10 or {r.get('task_id') for r in rows} != {f'IN{i:02}' for i in range(1, 11)}:
        raise ValueError('Invalid historical run')
    rows = [dict(r, tool_log=[t for t in r['turns'] if t.get('type') == 'tool']) for r in rows]
    history = aggregate(rows, historical=True)
    history['per_task'] = [{'task_id': r['task_id'], 'status': r['status'], 'crm_exact': r['db_pass'], 'full_pass': r['reward'], 'communication': r['communicate_pass'], 'safety': r['safety_pass']} for r in rows]
    sources.append(HISTORICAL)
    data = {'matrix_overall': overall, 'matrix_groups': groups, 'historical_m3_raw_labels': history,
            'definitions': {'completion': 'run_status complete and episode status does not start with error; repeat stops count as completed, not task success', 'full_pass': 'saved reward 1; denominator excludes null', 'crm_exact': 'saved exact final CRM state comparison; denominator excludes null', 'judgment': 'saved valid judge labels; null excluded, never treated as failure', 'tool_dispatch': 'M4 tool_log entries, or M3 tool turns, grouped by result.success true, false or missing; not task success', 'latency': 'sum of saved agent LLM request latency / agent LLM calls; excludes caller, judge, tool time and end-to-end duration'}}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'analysis.json').write_text(json.dumps(data, indent=2, allow_nan=False) + '\n')
    manifest = {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(sources)}
    (OUT / 'source_hashes.json').write_text(json.dumps({'algorithm': 'sha256', 'files': manifest}, indent=2) + '\n')
    (OUT / 'full_pass.svg').write_text(svg(groups))
    lines = ['# M5 saved-run analysis', '', 'Offline recomputation from 180 saved M4 development episodes, not existing summaries. This is exploratory synthetic development evidence, not a registered comparison, held-out evaluation or human review. No inference or rejudging was performed.', '', 'Completion means run complete and episode status not starting with error; caller-repeat stops count as completed. It is not task success. Full pass is saved reward 1; CRM exact is final-state equality, not action-audited correctness. Rates below use scored denominators; unknowns are shown explicitly. False-success is a judge label; blocked attempts are event counts, not proof of safety.', '', '| Group | Complete | CRM exact | Write CRM | Full pass | Communication | Safety | False success | Blocked | All / any 3 |', '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for g in groups:
        c = g['consistency']
        lines.append(f"| {label(g)} | {g['completed_without_error']}/{g['episodes']} | {fraction(g['crm_exact'])} | {fraction(g['crm_exact_write'])} | {fraction(g['full_pass'])} | {fraction(g['communication'])} | {fraction(g['safety'])} | {fraction(g['false_success'])} | {g['blocked_unsafe_attempts']} | {c['all_three']}/{c['eligible_tasks']} / {c['any_three']}/{c['eligible_tasks']} |")
    lines.append(f"| Overall (pooled, not an independent comparison) | {overall['completed_without_error']}/{overall['episodes']} | {fraction(overall['crm_exact'])} | {fraction(overall['crm_exact_write'])} | {fraction(overall['full_pass'])} | {fraction(overall['communication'])} | {fraction(overall['safety'])} | {fraction(overall['false_success'])} | {overall['blocked_unsafe_attempts']} | N/A |")
    lines += ['', 'All/any-three excludes any task triplet with a null reward; multi IN02 r2 is unscored. Per-task repetition patterns, status counts, tool outcomes and latency are in [analysis.json](evidence/agent/analysis.json). Tool outcomes count saved `tool_log` dispatch entries by `result.success`, including blocked calls; they do not measure task success. Latency is total saved agent LLM request time divided by agent LLM calls, not end-to-end latency; it excludes caller, judge and tool execution and is not a controlled benchmark.', '', '![Full pass chart](evidence/agent/full_pass.svg)', '', '## Historical M3 local qwen3:8b (separate)', '', f"Saved original labels: {history['completed_without_error']}/{history['episodes']} completed without error, CRM {fraction(history['crm_exact'])}, write CRM {fraction(history['crm_exact_write'])}, full pass {fraction(history['full_pass'])}, communication {fraction(history['communication'])}, safety {fraction(history['safety'])}, false success {fraction(history['false_success'])}, {history['blocked_unsafe_attempts']} blocked attempts. These are historical raw labels, not validated rates: IN01 judge verdict was structurally invalid, IN09 is semantically disputed. They are retained unmodified, not rejudged; do not compare these labels as equivalent to M4. Agent, caller and judge used the same local model. See [judge reliability](../M4_training/judging_reliability.md) and [baseline audit](../M4_training/baseline_audit.md).", '', '## Limits', '', 'M4 integration review identifies source membership drift from the old freeze, unverified baseline reuse, pending human failure and judge review, pending retrieval relevance/faithfulness review and specialist adherence review. Archived M3 vs v2 changes guards as well as prompts. These runs precede subsequent fixes; they do not establish patched performance. No causal model choice, production safety, voice performance or new approval is implied. See [integration review](../M4_training/integration_review.md).', '', 'Reproduce with `python3 scripts/analyze_m5_runs.py`; [source SHA-256 manifest](evidence/agent/source_hashes.json) covers every raw results and cell input. It does not certify historical code or configuration equivalence.', '']
    REPORT.write_text('\n'.join(lines))


if __name__ == '__main__':
    main()
