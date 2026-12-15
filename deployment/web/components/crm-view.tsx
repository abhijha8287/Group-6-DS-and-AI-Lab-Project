'use client';

import { useCallback, useEffect, useState } from 'react';
import { Database, ExternalLink, History, LoaderCircle, RefreshCw, RotateCcw } from 'lucide-react';
import { EVALUATED_BUSINESSES, EVALUATED_NAMES, isDemoBusiness, type DemoBusiness } from '../lib/evaluated-mode';
import { cell, COLLECTION_LABELS, COLUMNS, CRM_COLLECTIONS, crmError, parseCrmState, type CrmState } from '../lib/crm';
import { plainTime } from '../lib/demo';
import SiteNav from './site-nav';

// Every record in each demo business's CRM: what an evaluator checks before and after a call.
export default function CrmView() {
  const [business, setBusiness] = useState<DemoBusiness>('solar');
  const [state, setState] = useState<CrmState | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const asked = new URLSearchParams(window.location.search).get('business');
    if (isDemoBusiness(asked)) setBusiness(asked);
  }, []);

  const load = useCallback(async (id: DemoBusiness) => {
    setError(''); setState(null);
    try {
      const response = await fetch(`/api/crm?business=${id}`, { cache: 'no-store' });
      const parsed = parseCrmState(await response.json());
      if (!response.ok || !parsed) throw new Error();
      setState(parsed);
    } catch { setError('Could not read the CRM. The web server runs deployment/relay_crm.py with Python; check RELAY_PYTHON.'); }
  }, []);
  useEffect(() => { void load(business); }, [business, load]);

  function choose(id: DemoBusiness) {
    setBusiness(id);
    window.history.replaceState(null, '', `/crm?business=${id}`);
  }

  async function reset() {
    if (!window.confirm(`Put ${EVALUATED_NAMES[business]}’s CRM back to the seed? Everything calls and registrations added, and the call history, is deleted.`)) return;
    setBusy(true);
    try {
      const response = await fetch('/api/crm', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'reset', business }) });
      if (!response.ok) throw new Error(crmError((await response.json().catch(() => ({}))).error));
      await load(business);
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not reset the CRM.'); } finally { setBusy(false); }
  }

  const seed = new Set(state?.seedContactIds ?? []);
  return <div className="demo-shell">
    <SiteNav current="/crm" />
    <main className="demo-main">
      <div className="demo-hero">
        <p className="demo-kicker">Demo CRM</p>
        <h1>What each business has on record</h1>
        <p>Customer profiles, appointments, callback requests, handoffs and call history, as the assistant reads and writes them. Calls on Try the demo start from this data and save into it. Open it before and after a call to see what changed.</p>
      </div>
      <div className="crm-toolbar">
        <div className="crm-tabs" role="tablist">{EVALUATED_BUSINESSES.map(id =>
          <button key={id} role="tab" aria-selected={business === id} className={`crm-tab ${business === id ? 'chosen' : ''}`} onClick={() => choose(id)}>{EVALUATED_NAMES[id]}</button>)}</div>
        <div className="case-actions">
          <button className="text-button" onClick={() => void load(business)}><RefreshCw size={14} />Refresh</button>
          <button className="text-button" onClick={() => void reset()} disabled={busy}><RotateCcw size={14} />Reset to seed</button>
        </div>
      </div>
      {error && <p className="call-error" role="alert">{error}</p>}
      {!state ? !error && <p className="demo-muted"><LoaderCircle size={14} className="spin" /> Loading…</p> : <>
        <p className="demo-muted demo-small">{state.persisted && state.updatedAt ? `Last changed ${plainTime(state.updatedAt)}.` : 'Unchanged since the seed.'} New and changed rows are highlighted.</p>
        {CRM_COLLECTIONS.map(name => <section key={name} className="demo-panel crm-section" aria-labelledby={`crm-${name}`}>
          <h3 id={`crm-${name}`}><Database size={17} />{COLLECTION_LABELS[name]} <span className="demo-muted">({state[name].length})</span></h3>
          {state[name].length === 0 ? <p className="demo-muted">None yet.</p> : <div className="sessions-table-wrap"><table className="sessions-table crm-table">
            <thead><tr>{COLUMNS[name].map(col => <th key={col}>{col.replace(/_/g, ' ')}</th>)}<th>details</th></tr></thead>
            <tbody>{state[name].map(record => {
              const fresh = name === 'contacts' ? !seed.has(record.id) : !/^(CB|AP|H)0+$/.test(record.id);
              const rest = Object.entries(record).filter(([key]) => !COLUMNS[name].includes(key));
              return <tr key={record.id} className={fresh ? 'crm-new' : undefined}>
                {COLUMNS[name].map(col => <td key={col}>{col === 'at' && typeof record[col] === 'string' ? plainTime(record[col] as string) : cell(record[col])}</td>)}
                <td><details><summary>more</summary><dl className="crm-details">{rest.map(([key, value]) => <div key={key}><dt>{key.replace(/_/g, ' ')}</dt><dd>{cell(value)}</dd></div>)}</dl></details></td>
              </tr>;
            })}</tbody>
          </table></div>}
        </section>)}
        <section className="demo-panel crm-section" aria-labelledby="crm-calls">
          <h3 id="crm-calls"><History size={17} />Call history (what the assistant remembers) <span className="demo-muted">({state.calls.length})</span></h3>
          <p className="demo-muted demo-small">Kept for recognised callers only. When the same customer calls again, the assistant is told about their last three calls.</p>
          {state.calls.length === 0 ? <p className="demo-muted">No calls yet.</p> : <ul className="crm-calls">{state.calls.map(call => {
            const who = state.contacts.find(c => c.id === call.contactId);
            return <li key={call.id}>
              <strong>{call.startedAt ? plainTime(call.startedAt) : 'Unknown time'} · {typeof who?.name === 'string' ? who.name : call.contactId} ({call.contactId})</strong>
              {call.durationMs !== null && <span className="demo-muted"> · {Math.round(call.durationMs / 1000)} s</span>}
              {call.id.startsWith('relay-room-') && <> · <a href={`/sessions/${call.id}`}>call log</a></>}
              <p><span className="demo-muted">Caller said:</span> {call.callerSaid.length ? call.callerSaid.map(t => `“${t}”`).join(' ') : '—'}</p>
              {call.agentSaid.length > 0 && <p><span className="demo-muted">Assistant ended with:</span> “{call.agentSaid[call.agentSaid.length - 1]}”</p>}
              <p><span className="demo-muted">Saved:</span> {call.saved.length ? call.saved.map(r => `${r.kind.replace(/_/g, ' ')}${r.detail ? ` (${r.detail})` : ''}`).join('; ') : 'nothing'}</p>
            </li>;
          })}</ul>}
        </section>
      </>}
      <p className="demo-muted demo-small">The resumable-enquiry demo (SunGrid, Meera’s two calls) keeps its cases in a separate case store: see the <a href="/staff">Staff page <ExternalLink size={12} /></a>.</p>
    </main>
  </div>;
}
