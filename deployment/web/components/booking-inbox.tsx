'use client';

import { useCallback, useEffect, useState } from 'react';
import { CalendarCheck, CheckCircle2, LoaderCircle, RefreshCw, XCircle } from 'lucide-react';
import { EVALUATED_BUSINESSES, EVALUATED_NAMES, type DemoBusiness } from '../lib/evaluated-mode';
import { crmError, parseCrmState, pendingBookings, type CrmRecord, type CrmState } from '../lib/crm';
import { plainTime } from '../lib/demo';

type Decided = { business: DemoBusiness; kind: string; record: CrmRecord };

// Staff confirm or decline the appointment and callback requests the assistant saved. The customer hears the
// decision (and the note) on their next call.
export default function BookingInbox() {
  const [states, setStates] = useState<Partial<Record<DemoBusiness, CrmState>>>({});
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setError(''); setLoading(true);
    try {
      const entries = await Promise.all(EVALUATED_BUSINESSES.map(async business => {
        const response = await fetch(`/api/crm?business=${business}`, { cache: 'no-store' });
        const state = parseCrmState(await response.json());
        if (!response.ok || !state) throw new Error();
        return [business, state] as const;
      }));
      setStates(Object.fromEntries(entries));
    } catch { setError('Could not read the CRM. The web server runs deployment/relay_crm.py with Python; check RELAY_PYTHON.'); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { void load(); }, [load]);

  const pending = EVALUATED_BUSINESSES.flatMap(business => pendingBookings(states[business] ?? null).map(item => ({ business, ...item })));
  const decided: Decided[] = EVALUATED_BUSINESSES.flatMap(business => (['appointments', 'callbacks'] as const).flatMap(collection =>
    (states[business]?.[collection] ?? []).filter(record => record.staff_decision).map(record => ({ business, kind: collection, record }))))
    .sort((a, b) => String((b.record.staff_decision as { decided_at?: string })?.decided_at).localeCompare(String((a.record.staff_decision as { decided_at?: string })?.decided_at)))
    .slice(0, 8);

  return <section className="demo-panel booking-inbox" aria-labelledby="bookings-title">
    <div className="demo-flow-head">
      <h3 id="bookings-title"><CalendarCheck size={17} />Bookings to confirm</h3>
      <button className="text-button" onClick={() => void load()}><RefreshCw size={14} />Refresh</button>
    </div>
    <p className="demo-muted demo-small">Appointment and callback requests the assistant saved. Confirm or decline each one; the customer hears your decision and note on their next call.</p>
    {error && <p className="call-error" role="alert">{error}</p>}
    {loading && !pending.length ? <p className="demo-muted"><LoaderCircle size={14} className="spin" /> Loading…</p>
      : pending.length === 0 ? <p className="demo-muted">Nothing waiting.</p>
      : <ul className="booking-list">{pending.map(item => <BookingItem key={`${item.business}-${item.record.id}`} business={item.business}
          collection={item.collection} record={item.record} name={customer(states[item.business], item.record)} onDone={load} />)}</ul>}
    {decided.length > 0 && <>
      <p className="demo-small demo-muted staff-subhead">Recently decided</p>
      <ul className="staff-list">{decided.map(({ business, kind, record }) => {
        const d = record.staff_decision as { decision?: string; note?: string | null; staff_id?: string };
        return <li key={`${business}-${record.id}`}><span>{d.decision === 'confirmed' ? <CheckCircle2 size={14} /> : <XCircle size={14} />} {describe(kind, record)} · {customer(states[business], record)}</span>
          <span className="demo-muted">{EVALUATED_NAMES[business]} · {d.decision} by {d.staff_id}{d.note ? ` · “${d.note}”` : ''}</span></li>;
      })}</ul>
    </>}
  </section>;
}

function customer(state: CrmState | undefined, record: CrmRecord) {
  const contact = state?.contacts.find(c => c.id === record.contact_id);
  return typeof contact?.name === 'string' ? contact.name.replace(/ Demo$/, '') : String(record.contact_id ?? '');
}

function describe(collection: string, record: CrmRecord) {
  const when = typeof record.at === 'string' ? plainTime(record.at) : '';
  return collection === 'appointments'
    ? `Appointment${record.visit_mode ? ` (${String(record.visit_mode).replace('_', '-')})` : ''}, ${when}` : `Callback, ${when}`;
}

function BookingItem({ business, collection, record, name, onDone }: { business: DemoBusiness; collection: 'appointments' | 'callbacks'; record: CrmRecord; name: string; onDone: () => Promise<void> }) {
  const [note, setNote] = useState('');
  const [staff, setStaff] = useState('ST01');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function decide(decision: 'confirmed' | 'declined') {
    setBusy(true); setError('');
    try {
      const response = await fetch('/api/crm', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'decide', business, collection, id: record.id, decision, note, staff_id: staff }) });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.message || crmError(data.error));
      await onDone();
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not save the decision.'); } finally { setBusy(false); }
  }
  return <li className="booking-item">
    <div><strong>{describe(collection, record)}</strong> <span className="demo-muted">· {name} · {EVALUATED_NAMES[business]} · {record.id}</span></div>
    <div className="booking-actions">
      <input aria-label="Note for the customer (optional)" placeholder="Note for the customer (optional)" value={note} maxLength={300} onChange={e => setNote(e.target.value)} />
      <input aria-label="Staff ID" className="booking-staff" value={staff} maxLength={40} onChange={e => setStaff(e.target.value)} />
      <button className="button primary" disabled={busy} onClick={() => void decide('confirmed')}><CheckCircle2 size={15} />Confirm</button>
      <button className="button" disabled={busy} onClick={() => void decide('declined')}><XCircle size={15} />Decline</button>
    </div>
    {error && <p className="call-error" role="alert">{error}</p>}
  </li>;
}
