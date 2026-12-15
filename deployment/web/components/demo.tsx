'use client';

import dynamic from 'next/dynamic';
import { useEffect, useRef, useState } from 'react';
import { ArrowRight, CheckCircle2, ChevronDown, ClipboardCheck, ClipboardList, Database, ExternalLink, Lightbulb, ListTree, LoaderCircle, LockKeyhole, Mic, PowerOff, Smile, Sofa, Sun, UserCheck, UserPen, UserPlus } from 'lucide-react';
import { EVALUATED_NAMES, parseSavedRecords, SAVED_KINDS, type DemoBusiness, type SavedRecord } from '../lib/evaluated-mode';
import { customPersona, DEMO_BUSINESSES, demoSessionRequest, demoStatus, NEW_CALLER, persona, personas, plainDetail, PROFILE_LABELS, TEST_SCRIPT, type Persona } from '../lib/demo';
import { addBrowserFlow, BROWSER_FLOWS_KEY, browserDocument, mergeFlowEvent, parseBrowserFlows, type FlowEvent } from '../lib/call-flow';
import { cell, COLLECTION_LABELS, crmDiff, crmError, customContacts, parseCrmState, type CrmState, type ProfileRule } from '../lib/crm';
import CallFlow from './call-flow';
import SiteNav from './site-nav';

// The live call reuses the builder's VoiceCall component (LiveKit room, transcript, end call, cleanup).
const VoiceCall = dynamic(() => import('./voice-call'), { ssr: false, loading: () => <div className="loading-call"><LoaderCircle className="spin" /> Getting the call ready…</div> });
type Connection = { token: string; serverUrl: string; roomName: string };
type Readiness = { enabled?: unknown; configured?: unknown; evaluated?: unknown; saving?: unknown };
type CallInfo = { id: string; business: DemoBusiness; caller: string | null; startedAt: string };
const ICONS = { solar: Sun, dental: Smile, furniture: Sofa } as const;

export default function Demo() {
  const [business, setBusiness] = useState<DemoBusiness | null>(null);
  const [caller, setCaller] = useState<string | null>(null);
  const [consent, setConsent] = useState(false);
  const [readiness, setReadiness] = useState<Readiness | null>(null);
  const [unreachable, setUnreachable] = useState(false);
  const [connecting, setConnecting] = useState(false);
  const [connection, setConnection] = useState<Connection | null>(null);
  const [saved, setSaved] = useState<SavedRecord[] | null>(null);
  const [ended, setEnded] = useState(false);
  const [message, setMessage] = useState('');
  const [flow, setFlow] = useState<FlowEvent[] | null>(null);
  const [callInfo, setCallInfo] = useState<CallInfo | null>(null);
  const [crmBefore, setCrmBefore] = useState<CrmState | null>(null);
  const [crmAfter, setCrmAfter] = useState<CrmState | null>(null);
  const [crmProblem, setCrmProblem] = useState('');
  const abort = useRef<AbortController | null>(null);
  const mounted = useRef(true);
  const status = demoStatus(readiness, unreachable);
  const saving = readiness?.saving === true;
  const locked = connecting || connection !== null;
  const missing = !business ? 'Pick a business first.' : !caller ? 'Choose who you are first.' : !consent ? 'Tick the box above to start.' : '';
  const custom: Persona[] = business ? customContacts(crmBefore).map(contact => customPersona(business, contact)) : [];
  const chosen = business && caller ? persona(business, caller) ?? custom.find(item => item.id === caller) : undefined;
  const ideas = chosen ? chosen.suggestions : null;

  useEffect(() => {
    mounted.current = true;
    const controller = new AbortController();
    fetch('/api/session', { signal: controller.signal, cache: 'no-store' })
      .then(async response => { if (!response.ok) throw new Error(); return response.json(); })
      .then(setReadiness)
      .catch(error => { if (error.name !== 'AbortError') setUnreachable(true); });
    return () => { mounted.current = false; controller.abort(); abort.current?.abort(); };
  }, []);

  // The business's demo CRM right now (before a call, and again after it ends, for the before/after view).
  async function readCrm(id: DemoBusiness): Promise<CrmState | null> {
    try {
      const response = await fetch(`/api/crm?business=${id}`, { cache: 'no-store' });
      const state = parseCrmState(await response.json());
      if (!response.ok || !state) throw new Error();
      if (mounted.current) setCrmProblem('');
      return state;
    } catch {
      if (mounted.current) setCrmProblem('Could not read the CRM. The web server runs deployment/relay_crm.py with Python; check RELAY_PYTHON.');
      return null;
    }
  }
  useEffect(() => {
    setCrmBefore(null); setCrmAfter(null);
    if (!business) return;
    let current = true;
    void readCrm(business).then(state => { if (current && mounted.current) setCrmBefore(state); });
    return () => { current = false; };
  }, [business]);

  async function startCall() {
    if (!business || !caller || !consent) return;
    setMessage(''); setEnded(false); setConnecting(true); setCrmAfter(null);
    const before = await readCrm(business);
    if (before && mounted.current) setCrmBefore(before);
    const controller = new AbortController(); abort.current = controller;
    try {
      const response = await fetch('/api/session', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, signal: controller.signal,
        body: JSON.stringify(demoSessionRequest(business, caller, consent, custom)),
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error();
      if (!mounted.current) {
        await fetch('/api/session', { method: 'DELETE', headers: { Authorization: `Bearer ${result.token}` }, keepalive: true });
        return;
      }
      setSaved([]);
      setFlow([]);
      setCallInfo({ id: result.roomName, business, caller: chosen?.caller ?? null, startedAt: new Date().toISOString() });
      setConnection(result);
    } catch (error) {
      if (mounted.current && !(error instanceof DOMException && error.name === 'AbortError'))
        setMessage('Sorry, the call could not start. Please try again in a moment.');
    } finally { if (mounted.current) setConnecting(false); }
  }

  return <div className="demo-shell">
    <a className="skip-link" href="#demo-main">Skip to the demo</a>
    <SiteNav current="/" />
    <main id="demo-main" className="demo-main">
      <div className="demo-hero">
        <p className="demo-kicker">Try the demo</p>
        <h1>Talk to a business’s AI assistant</h1>
        <p>Pick a pretend business, call it from your browser and see what the assistant writes down for the business. The CRM keeps what it saves, so you can check it before and after each call.</p>
      </div>

      <fieldset className="demo-step" disabled={locked}>
        <legend><span className="step-number" aria-hidden="true">1</span>Pick a business</legend>
        <div className="demo-cards three">{DEMO_BUSINESSES.map(item => {
          const Icon = ICONS[item.id];
          return <label key={item.id} className={`demo-card ${business === item.id ? 'chosen' : ''}`}>
            <input type="radio" name="business" value={item.id} checked={business === item.id} onChange={() => { if (business !== item.id) setCaller(null); setBusiness(item.id); setSaved(null); setEnded(false); setMessage(''); }} />
            <span className="demo-card-icon"><Icon size={22} /></span>
            <strong>{item.name}</strong>
            <span>{item.description}</span>
          </label>;
        })}</div>
      </fieldset>

      <fieldset className="demo-step" disabled={locked}>
        <legend><span className="step-number" aria-hidden="true">2</span>Pick who you are</legend>
        {business ? <>
          <div className="demo-cards people">{[...personas(business), ...custom].map(item => {
            const mine = custom.includes(item);
            const Icon = item.id === NEW_CALLER ? UserPlus : mine ? UserPen : UserCheck;
            return <label key={item.id} className={`demo-card ${caller === item.id ? 'chosen' : ''}`}>
              <input type="radio" name="caller" value={item.id} checked={caller === item.id} onChange={() => { setCaller(item.id); setSaved(null); setEnded(false); setMessage(''); }} />
              <span className="demo-card-icon"><Icon size={22} /></span>
              <strong>{item.title}<small className="demo-card-tag">{item.id === NEW_CALLER ? 'Not recognised' : mine ? `New customer · ${item.id}` : 'Returning customer'}</small></strong>
              <span>{item.story}</span>
            </label>;
          })}</div>
          <NewCallerForm business={business} fields={crmBefore?.profileFields ?? {}} onCreated={async id => {
            const state = await readCrm(business);
            if (state && mounted.current) { setCrmBefore(state); setCaller(id); setSaved(null); setEnded(false); }
          }} />
        </> : <p className="demo-muted">Pick a business first. You can then play one of its returning customers, each with their own story, a new caller, or a caller you create.</p>}
      </fieldset>

      <section className="demo-step" aria-labelledby="call-step">
        <h2 id="call-step" className="demo-step-title"><span className="step-number" aria-hidden="true">3</span>Make the call</h2>
        <div className="demo-call-grid">
          <div className="demo-panel">
            <h3><Lightbulb size={17} />Things to try</h3>
            {ideas ? <>
              <ul className="demo-ideas">{ideas.map(idea => <li key={idea}>{idea}</li>)}</ul>
              <p className="demo-muted">The assistant asks you to say “yes” before it saves anything.</p>
            </> : <p className="demo-muted">Pick a business and who you are, and we’ll suggest a few things to say.</p>}
          </div>

          <div className="demo-panel demo-call-panel">
            {connection && business ? <>
              <h3><Mic size={17} />On a call with {EVALUATED_NAMES[business]}</h3>
              <VoiceCall wording="plain" connection={connection} onFlowEvent={event => setFlow(list => mergeFlowEvent(list ?? [], event))} onAgentAttributes={attributes => {
                const records = parseSavedRecords(attributes['relay.saved']);
                if (records) setSaved(records);
              }} onFinished={record => {
                setConnection(null); setEnded(true); setConsent(false);
                keepInBrowser(callInfo, flow);
                void readCrm(business).then(state => { if (mounted.current) setCrmAfter(state); });
                if (record.result.includes('Connection failed') || record.result.includes('Microphone unavailable'))
                  setMessage('The call could not connect. Check that your browser may use the microphone, then try again.');
              }} />
            </> : status === 'off' ? <div className="demo-off" role="status">
              <PowerOff size={22} />
              <h3>The demo isn’t switched on here</h3>
              <p>Calls are turned off on this website, so there is nothing to start. You can still look around and read the ideas.</p>
            </div> : status === 'unreachable' ? <div className="demo-off" role="alert">
              <PowerOff size={22} />
              <h3>We couldn’t reach the demo</h3>
              <p>Please reload the page to try again.</p>
            </div> : <>
              {ended && <p className="demo-ended" role="status"><CheckCircle2 size={16} />Call ended. You can start another one.</p>}
              <p className="demo-note">Uses your microphone. A call lasts up to 3 minutes and costs up to about 40 cents.</p>
              <label className="demo-consent"><input type="checkbox" checked={consent} disabled={connecting || status !== 'ready'} onChange={e => setConsent(e.target.checked)} /><span>I’m happy for what I say to be sent to an AI service to run this call.</span></label>
              <button className="button primary demo-start" disabled={status !== 'ready' || !!missing || connecting} onClick={startCall} aria-describedby="start-hint">
                {connecting ? <LoaderCircle size={20} className="spin" /> : <Mic size={20} />}{connecting ? 'Starting…' : 'Start call'}{!connecting && <ArrowRight size={18} />}
              </button>
              <p id="start-hint" className="demo-muted demo-hint">{status === 'checking' ? 'Checking the demo is ready…' : missing}</p>
            </>}
            {message && <p className="call-error" role="alert">{message}</p>}
          </div>
        </div>
        {saved && <SavedPanel records={saved} live={connection !== null} />}
        {business && <CrmChanges business={business} before={crmBefore} after={crmAfter} live={connection !== null} problem={crmProblem} />}
        {flow && callInfo && <section className="demo-panel demo-flow" aria-labelledby="flow-title">
          <div className="demo-flow-head">
            <h3 id="flow-title"><ListTree size={17} />Call flow: what happened behind the scenes</h3>
            {connection === null && <a href={`/sessions/${callInfo.id}`}>Open on its own page <ExternalLink size={13} /></a>}
          </div>
          <p className="demo-muted demo-small">Everything you said, what the assistant said, every tool it used (with what it sent and got back) and the facts its knowledge search found.</p>
          <CallFlow events={flow} live={connection !== null} />
        </section>}
      </section>

      <TestScript />

      <details className="demo-about">
        <summary><ChevronDown size={16} />About this demo</summary>
        <ul>
          <li>One AI voice assistant listens and talks in real time (a single realtime voice agent, with no separate speech-to-text step).</li>
          <li>It follows the same instructions we measured in our project evaluation (prompt version v3.3) and the same safety checks.</li>
          <li>The businesses and customer records are made up. What the assistant saves stays in the demo CRM until someone presses Reset on the CRM page.</li>
          <li>The assistant is told the real current time in India when the call starts, so “tomorrow” and “next Monday” mean what you expect.</li>
          <li>For a recognised caller, the assistant is also told their profile and a short record of their last three calls, so it can answer “What did I talk about last time?”. It never hears another caller’s history.</li>
          <li>{saving ? 'This server saves each call’s written words and steps (no audio) so they can be reviewed under Call logs.' : 'This page keeps the steps of your recent calls in this browser tab only, under Call logs.'}</li>
          <li>Picking a returning customer stands in for a phone system that recognises your number; a new caller is not recognised. The customers and their stories are made up.</li>
        </ul>
      </details>
    </main>
    <footer className="demo-footer"><span><LockKeyhole size={13} />No account needed. {saving ? 'Calls are saved on this server for review (words only, no audio).' : 'Nothing you say is kept on the server.'}</span><a href="/builder">Advanced: build your own assistant</a></footer>
  </div>;
}

/** Keep a finished call's flow in this browser tab (sessionStorage) so Call logs can show it even when the server doesn't save. */
function keepInBrowser(info: CallInfo | null, events: FlowEvent[] | null) {
  if (!info || !events?.length) return;
  try {
    const flows = addBrowserFlow(parseBrowserFlows(sessionStorage.getItem(BROWSER_FLOWS_KEY)), browserDocument(info.id, info, events));
    sessionStorage.setItem(BROWSER_FLOWS_KEY, JSON.stringify(flows));
  } catch { /* storage full or blocked: the flow is still shown on this page */ }
}

function SavedPanel({ records, live }: { records: SavedRecord[]; live: boolean }) {
  return <section className="demo-panel demo-saved" aria-labelledby="saved-title">
    <h3 id="saved-title"><ClipboardList size={17} />What the agent saved</h3>
    <div aria-live="polite">{records.length ? <ul className="demo-saved-list">{records.map(record => <li key={`${record.kind}-${record.id}`}>
      <span className="saved-kind"><CheckCircle2 size={15} />{SAVED_KINDS[record.kind]}</span>
      {record.detail && <span>{plainDetail(record)}</span>}
    </li>)}</ul>
      : <p className="demo-muted">{live ? 'Nothing yet. Anything the assistant saves for the business shows up here.' : 'Nothing was saved in this call.'}</p>}</div>
    <p className="demo-muted demo-small">These are made-up records, kept in the demo CRM. See every record on the <a href="/crm">CRM page</a>.</p>
  </section>;
}

/** Register a new identity: a customer profile in this business's demo CRM, which the phone system then recognises. */
function NewCallerForm({ business, fields, onCreated }: { business: DemoBusiness; fields: Record<string, ProfileRule>; onCreated: (id: string) => Promise<void> }) {
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [profile, setProfile] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => { setProfile({}); setError(''); }, [business]);
  async function create(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true); setError('');
    const details = Object.fromEntries(Object.entries(profile).filter(([, value]) => value !== '')
      .map(([key, value]) => [key, Array.isArray(fields[key]) && typeof (fields[key] as unknown[])[0] === 'number' ? Number(value) : value]));
    try {
      const response = await fetch('/api/crm', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'create_contact', business, name, email, profile: details }) });
      const data = await response.json().catch(() => ({}));
      if (!response.ok || typeof data.contact?.id !== 'string') throw new Error(data.message || crmError(data.error));
      setName(''); setEmail(''); setProfile({});
      await onCreated(data.contact.id);
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not register the caller.'); } finally { setBusy(false); }
  }
  return <details className="demo-panel demo-new-caller" open>
    <summary><UserPen size={16} />Register a new identity</summary>
    <form onSubmit={create}>
      <p className="demo-muted demo-small">Adds you as a new customer in {EVALUATED_NAMES[business]}’s CRM. It is then picked for you above, and on the call the phone system recognises you and the assistant knows your details. Use made-up details and an email ending in @example.invalid.</p>
      <div className="register-grid">
        <label>Name<input value={name} onChange={e => setName(e.target.value)} maxLength={80} required placeholder="Priya Test" /></label>
        <label>Email<input type="email" value={email} onChange={e => setEmail(e.target.value)} maxLength={120} required placeholder="priya@example.invalid" pattern="[^@\s]+@example\.invalid" /></label>
        {Object.entries(fields).map(([key, rule]) => <label key={key}>{PROFILE_LABELS[key] ?? key.replace(/_/g, ' ')} <span className="demo-muted">(optional)</span>
          {Array.isArray(rule) && typeof rule[0] === 'string'
            ? <select value={profile[key] ?? ''} onChange={e => setProfile(p => ({ ...p, [key]: e.target.value }))}>
                <option value="">Not given</option>{(rule as string[]).map(option => <option key={option} value={option}>{option.replace(/_/g, ' ')}</option>)}</select>
            : Array.isArray(rule)
              ? <input type="number" min={rule[0]} max={rule[1]} step={1} value={profile[key] ?? ''} onChange={e => setProfile(p => ({ ...p, [key]: e.target.value }))} />
              : <input value={profile[key] ?? ''} maxLength={rule === 'pincode' ? 6 : 60} pattern={rule === 'pincode' ? '[1-9][0-9]{5}' : undefined}
                  placeholder={rule === 'pincode' ? '411001' : ''} onChange={e => setProfile(p => ({ ...p, [key]: e.target.value }))} />}
        </label>)}
      </div>
      <button className="button primary" disabled={busy}>{busy ? <LoaderCircle size={16} className="spin" /> : <UserPlus size={16} />}Register</button>
      {error && <p className="call-error" role="alert">{error}</p>}
    </form>
  </details>;
}

/** The business's CRM before this call and what the call added or changed in it. */
function CrmChanges({ business, before, after, live, problem }: { business: DemoBusiness; before: CrmState | null; after: CrmState | null; live: boolean; problem: string }) {
  const changes = crmDiff(before, after);
  const counts = before ? (['contacts', 'appointments', 'callbacks', 'handoffs'] as const).map(name => `${before[name].length} ${COLLECTION_LABELS[name].toLowerCase()}`) : [];
  return <section className="demo-panel demo-crm" aria-labelledby="crm-title">
    <div className="demo-flow-head">
      <h3 id="crm-title"><Database size={17} />CRM changes: before and after the call</h3>
      <a href={`/crm?business=${business}`}>Open the full CRM <ExternalLink size={13} /></a>
    </div>
    {problem ? <p className="call-error" role="alert">{problem}</p> : !before ? <p className="demo-muted"><LoaderCircle size={14} className="spin" /> Reading the CRM…</p> : <>
      <p className="demo-muted demo-small">Before: {counts.join(', ')}.</p>
      {live ? <p className="demo-muted">The call is on. The changes appear here when it ends.</p>
        : !after ? <p className="demo-muted">Make a call. Afterwards this shows every record it added or changed.</p>
        : changes.length === 0 ? <p className="demo-muted">After: nothing in the CRM changed.</p>
        : <ul className="crm-changes">{changes.map(change => <li key={`${change.collection}-${change.id}`}>
            <span className={`crm-badge ${change.change}`}>{change.change === 'added' ? 'Added' : 'Changed'}</span>
            <strong>{COLLECTION_LABELS[change.collection]} · {change.id}</strong>
            <span className="demo-muted">{change.change === 'added'
              ? Object.entries(change.record).filter(([k]) => ['contact_id', 'name', 'email', 'at', 'visit_mode', 'reason_code', 'status'].includes(k)).map(([k, v]) => `${k.replace(/_/g, ' ')}: ${cell(v)}`).join(' · ')
              : change.fields.filter(k => k !== 'history').map(k => `${k.replace(/_/g, ' ')}: ${cell(before[change.collection].find(r => r.id === change.id)?.[k])} → ${cell(change.record[k])}`).join(' · ') || 'history updated'}</span>
          </li>)}</ul>}
    </>}
  </section>;
}

/** Concrete things to say, for reviewers: writes, the two-call handoff and what the assistant must refuse. */
function TestScript() {
  return <section className="demo-step" aria-labelledby="script-step">
    <h2 id="script-step" className="demo-step-title"><ClipboardCheck size={22} />Test script</h2>
    <p className="demo-muted">Concrete things to say, and what should happen. Check the result in the call flow, the CRM changes panel, the <a href="/crm">CRM page</a> and the <a href="/staff">Staff page</a>.</p>
    <div className="test-script">{TEST_SCRIPT.map(group => <div key={group.heading} className="demo-panel">
      <h3>{group.heading}</h3>
      <ol className="test-cases">{group.cases.map(item => <li key={item.title}>
        <strong>{item.title}</strong> <span className="demo-muted">· {item.where}</span>
        <p><em>Say:</em> {item.say}</p>
        <p><em>Expect:</em> {item.expect}</p>
      </li>)}</ol>
    </div>)}</div>
  </section>;
}
