'use client';

import { useCallback, useEffect, useState } from 'react';
import { CalendarClock, CheckCircle2, Hourglass, Inbox, LoaderCircle, RefreshCw, RotateCcw, UserCog } from 'lucide-react';
import { plainTime } from '../lib/demo';
import { FACT_LABELS, factValue, parseCaseView, staffError, type CaseView } from '../lib/resumable-mode';
import CaseCard from './case-card';
import { ResumableNav } from './resumable-demo';
import BookingInbox from './booking-inbox';

type HandoffRow = { id: string; case_id: string; contact_id: string; contact_name: string | null; status: string; title: string; created_at: string | null; resolved_at: string | null; staff_id: string | null; created_by?: string };
type CallbackRow = { id: string; contact_id: string; contact_name: string | null; at: string; status: string; replaced_by: string | null };
type Overview = { handoffs: HandoffRow[]; callbacks: CallbackRow[]; store: string };
type HistoryEvent = { id: number; at: string; actor: string; kind: string; session_id: string | null; payload: unknown };
type Detail = {
  handoff: { id: string; status: string; staff_question: string | null; case_version: number; staff_id: string | null; decision_text: string | null; resolved_at: string | null; created_at: string | null };
  title: string; contact_name: string | null; crm_context: Record<string, unknown>; case: CaseView | null;
  history: { sessions: { id: string; started_at: string; ended_at: string | null; end_reason: string | null }[]; events: HistoryEvent[] };
};

const EVENT_WORDS: Record<string, string> = {
  case_created: 'Case opened', fact_confirmed: 'Detail confirmed', fact_corrected: 'Detail corrected', handoff_created: 'Sent to staff',
  handoff_resolved: 'Staff decision recorded', callback_scheduled: 'Callback booked', callback_rescheduled: 'Callback moved',
  callback_cancelled: 'Callback cancelled', session_started: 'Call started', session_ended: 'Call ended',
};

export default function StaffView() {
  const [overview, setOverview] = useState<Overview | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setError('');
    try {
      const response = await fetch('/api/cases?view=overview', { cache: 'no-store' });
      if (!response.ok) throw new Error();
      setOverview(await response.json());
    } catch { setError('Could not read the case store. The web server runs deployment/relay_cases.py with Python; check RELAY_PYTHON.'); }
  }, []);
  const open = useCallback(async (id: string) => {
    setSelected(id); setDetail(null);
    try {
      const response = await fetch(`/api/cases?handoff=${encodeURIComponent(id)}`, { cache: 'no-store' });
      const data = await response.json();
      if (!response.ok) throw new Error(staffError(data.error));
      setDetail({ ...data, case: parseCaseView(data.case) });
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not open the handoff.'); }
  }, []);
  useEffect(() => { void load(); }, [load]);

  async function reset() {
    if (!window.confirm('Delete every demo case, handoff and callback and start again from the seed?')) return;
    setBusy(true);
    try {
      const response = await fetch('/api/cases', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'reset' }) });
      if (!response.ok) throw new Error();
      setSelected(null); setDetail(null); await load();
    } catch { setError('Could not reset the demo cases.'); } finally { setBusy(false); }
  }

  const pending = overview?.handoffs.filter(h => h.status === 'pending') ?? [];
  const resolved = overview?.handoffs.filter(h => h.status !== 'pending') ?? [];
  const activeCallbacks = overview?.callbacks.filter(c => c.status === 'active') ?? [];

  return <div className="demo-shell">
    <ResumableNav current="/staff" />
    <main className="demo-main">
      <div className="demo-hero">
        <p className="demo-kicker">Staff view</p>
        <h1>Staff inbox</h1>
        <p>Confirm the bookings the assistant took, and decide the questions it couldn’t answer. Whatever you decide here is what the assistant tells the customer on their next call.</p>
      </div>
      <BookingInbox />
      <h2 className="staff-section-title">Handoffs waiting for a decision</h2>
      <div className="case-actions staff-toolbar">
        <button className="text-button" onClick={() => void load()}><RefreshCw size={14} />Refresh</button>
        <button className="text-button" onClick={() => void reset()} disabled={busy}><RotateCcw size={14} />Reset demo cases</button>
      </div>
      {error && <p className="call-error" role="alert">{error}</p>}
      <div className="staff-grid">
        <section className="demo-panel">
          <h3><Inbox size={17} />Queue</h3>
          {!overview ? <p className="demo-muted"><LoaderCircle size={14} className="spin" /> Loading…</p> : <>
            <p className="demo-small demo-muted">Pending</p>
            {pending.length ? <ul className="staff-list">{pending.map(h => <HandoffItem key={h.id} row={h} selected={selected === h.id} onOpen={open} />)}</ul> : <p className="demo-muted">Nothing waiting.</p>}
            {resolved.length > 0 && <><p className="demo-small demo-muted">Resolved</p>
              <ul className="staff-list">{resolved.map(h => <HandoffItem key={h.id} row={h} selected={selected === h.id} onOpen={open} />)}</ul></>}
          </>}
          <h3 className="staff-subhead"><CalendarClock size={17} />Callback calendar</h3>
          {activeCallbacks.length ? <ul className="staff-list">{activeCallbacks.map(c => <li key={c.id}><span>{plainTime(c.at)}</span><span className="demo-muted">{c.contact_name ?? c.contact_id} · {c.id}</span></li>)}</ul>
            : <p className="demo-muted">No callbacks booked.</p>}
          {overview && <p className="demo-muted demo-small">Every handoff, decision and callback here is a row in the SQLite case store the assistant reads on the next call: {overview.store}</p>}
        </section>
        <section className="demo-panel">
          {!selected ? <p className="demo-muted">Open a handoff from the queue.</p>
            : !detail ? <p className="demo-muted"><LoaderCircle size={14} className="spin" /> Opening {selected}…</p>
            : <HandoffDetail detail={detail} onResolved={async () => { await load(); await open(detail.handoff.id); }} />}
        </section>
      </div>
    </main>
  </div>;
}

function HandoffItem({ row, selected, onOpen }: { row: HandoffRow; selected: boolean; onOpen: (id: string) => void }) {
  return <li><button className={`staff-item ${selected ? 'chosen' : ''}`} onClick={() => onOpen(row.id)}>
    {row.status === 'pending' ? <Hourglass size={14} /> : <CheckCircle2 size={14} />}
    <span><strong>{row.id} · {row.contact_name ?? row.contact_id}</strong><br /><span className="demo-muted">{row.title}</span>
      <br /><small className="demo-muted">{row.created_by && row.created_by !== 'seed'
        ? `Written by call ${row.created_by.slice(0, 22)}…${row.created_at ? ` at ${plainTime(row.created_at)}` : ''}`
        : 'Example from the seed data'}</small></span>
  </button></li>;
}

function HandoffDetail({ detail, onResolved }: { detail: Detail; onResolved: () => Promise<void> }) {
  const { handoff } = detail;
  const [staff, setStaff] = useState('ST01');
  const [text, setText] = useState('');
  const [documents, setDocuments] = useState('');
  const [callback, setCallback] = useState(true);
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setError(''); setSaving(true);
    try {
      const response = await fetch('/api/cases', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({
        action: 'resolve', handoff: handoff.id, staff_id: staff, text, callback_recommended: callback, expected_version: handoff.case_version,
        documents: documents.split('\n').map(line => line.trim()).filter(Boolean) }) });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.message || staffError(data.error));
      await onResolved();
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not save the decision.'); } finally { setSaving(false); }
  }

  const context = Object.entries(detail.crm_context ?? {});
  return <div className="staff-detail">
    <h3><UserCog size={17} />{handoff.id} · {detail.contact_name}</h3>
    <p><strong>Question for staff:</strong> {handoff.staff_question || '—'}</p>
    {detail.case && <CaseCard view={detail.case} />}
    {context.length > 0 && <p className="demo-muted demo-small">From the CRM, not re-confirmed on a call: {context.map(([k, v]) => `${FACT_LABELS[k] ?? k.replace(/_/g, ' ')} ${factValue(v)}`).join(' · ')}</p>}
    {handoff.status === 'pending' ? <form className="staff-form" onSubmit={submit}>
      <h4>Record the decision</h4>
      <label>Staff ID<input value={staff} onChange={e => setStaff(e.target.value)} maxLength={40} required /></label>
      <label>Decision, as the assistant should tell the caller<textarea value={text} onChange={e => setText(e.target.value)} rows={3} maxLength={1000} required
        placeholder="Please bring your spouse’s latest electricity bill and a signed consent letter from them." /></label>
      <label>Documents to bring, one per line<textarea value={documents} onChange={e => setDocuments(e.target.value)} rows={3}
        placeholder={'Latest electricity bill\nSigned consent letter from the bill holder\nProof of joint ownership'} /></label>
      <label className="demo-consent"><input type="checkbox" checked={callback} onChange={e => setCallback(e.target.checked)} /><span>Recommend a callback</span></label>
      <button className="button primary" disabled={saving}>{saving ? <LoaderCircle size={16} className="spin" /> : <CheckCircle2 size={16} />}Save decision</button>
      {error && <p className="call-error" role="alert">{error}</p>}
    </form> : <p className="demo-ended"><CheckCircle2 size={16} />Resolved by {handoff.staff_id}. The caller hears this on their next call.</p>}
    <details className="staff-history">
      <summary>History ({detail.history.events.length} events)</summary>
      <ol>{detail.history.events.map(e => <li key={e.id}><span className="demo-muted">{e.at.replace('T', ' ').slice(0, 16)}</span> {EVENT_WORDS[e.kind] ?? e.kind}<span className="demo-muted"> · {e.actor}{e.session_id ? ` · ${e.session_id.slice(0, 22)}` : ''}</span></li>)}</ol>
    </details>
  </div>;
}
