'use client';

import dynamic from 'next/dynamic';
import { useCallback, useEffect, useRef, useState } from 'react';
import { ArrowRight, AudioLines, CheckCircle2, ClipboardList, ExternalLink, FolderOpen, History, Lightbulb, ListTree, LoaderCircle, Mic, PowerOff, RefreshCw, UserCheck, UserCog, UserPlus } from 'lucide-react';
import { parseSavedRecords, SAVED_KINDS, type SavedRecord } from '../lib/evaluated-mode';
import { demoStatus, plainDetail } from '../lib/demo';
import { addBrowserFlow, BROWSER_FLOWS_KEY, browserDocument, mergeFlowEvent, parseBrowserFlows, type FlowEvent } from '../lib/call-flow';
import { NEW_CALLER, parseCaseSnapshot, parseCaseView, RESUMABLE_BUSINESS, RESUMABLE_MODE, RESUMABLE_PERSONAS, resumablePersona, resumableSessionRequest, type CaseSnapshot, type CaseView } from '../lib/resumable-mode';
import CallFlow from './call-flow';
import CaseCard from './case-card';

const VoiceCall = dynamic(() => import('./voice-call'), { ssr: false, loading: () => <div className="loading-call"><LoaderCircle className="spin" /> Getting the call ready…</div> });
type Connection = { token: string; serverUrl: string; roomName: string };
type Readiness = { enabled?: unknown; configured?: unknown; evaluated?: unknown };
type CallInfo = { id: string; business: string; caller: string | null; startedAt: string; mode: string };

export function ResumableNav() {
  return <header className="demo-topbar">
    <a className="wordmark" href="/" aria-label="Relay home"><span className="brand-symbol"><AudioLines size={23} strokeWidth={2.5} /></span>relay<span className="brand-period">.</span></a>
    <nav className="demo-nav">
      <a className="demo-advanced" href="/resumable"><FolderOpen size={15} />Resumable enquiries</a>
      <a className="demo-advanced" href="/staff"><UserCog size={15} />Staff</a>
      <a className="demo-advanced" href="/sessions"><History size={15} />Call logs</a>
      <a className="demo-advanced" href="/">Try the demo</a>
    </nav>
  </header>;
}

export default function ResumableDemo() {
  const [caller, setCaller] = useState<string | null>(null);
  const [consent, setConsent] = useState(false);
  const [readiness, setReadiness] = useState<Readiness | null>(null);
  const [unreachable, setUnreachable] = useState(false);
  const [connecting, setConnecting] = useState(false);
  const [connection, setConnection] = useState<Connection | null>(null);
  const [saved, setSaved] = useState<SavedRecord[] | null>(null);
  const [live, setLive] = useState<CaseSnapshot | null>(null);
  const [stored, setStored] = useState<{ contact: string; view: CaseView | null } | null>(null);
  const [storeError, setStoreError] = useState('');
  const [ended, setEnded] = useState(false);
  const [message, setMessage] = useState('');
  const [flow, setFlow] = useState<FlowEvent[] | null>(null);
  const [callInfo, setCallInfo] = useState<CallInfo | null>(null);
  const mounted = useRef(true);
  const status = demoStatus(readiness, unreachable);
  const locked = connecting || connection !== null;
  const chosen = caller ? resumablePersona(caller) : undefined;
  const missing = !caller ? 'Choose who you are first.' : !consent ? 'Tick the box above to start.' : '';

  useEffect(() => {
    mounted.current = true;
    const controller = new AbortController();
    fetch('/api/session', { signal: controller.signal, cache: 'no-store' })
      .then(async response => { if (!response.ok) throw new Error(); return response.json(); })
      .then(setReadiness)
      .catch(error => { if (error.name !== 'AbortError') setUnreachable(true); });
    return () => { mounted.current = false; controller.abort(); };
  }, []);

  // The caller's case as the store holds it right now (before a call, and again after one ends).
  const loadCase = useCallback(async (contact: string | null) => {
    setStoreError('');
    if (!contact || contact === NEW_CALLER) { setStored(null); return; }
    try {
      const response = await fetch(`/api/cases?contact=${encodeURIComponent(contact)}`, { cache: 'no-store' });
      const data = await response.json();
      if (!response.ok) throw new Error();
      if (mounted.current) setStored({ contact, view: data.case === null ? null : parseCaseView(data.case) });
    } catch { if (mounted.current) { setStored(null); setStoreError('Could not read the case store. Is Python available to the web server?'); } }
  }, []);
  useEffect(() => { void loadCase(caller); }, [caller, loadCase]);

  async function startCall() {
    if (!caller || !consent || !chosen) return;
    setMessage(''); setEnded(false); setConnecting(true);
    try {
      const response = await fetch('/api/session', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(resumableSessionRequest(caller, consent)) });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(typeof result.error === 'string' ? result.error : '');
      if (!mounted.current) {
        await fetch('/api/session', { method: 'DELETE', headers: { Authorization: `Bearer ${result.token}` }, keepalive: true });
        return;
      }
      setSaved([]); setFlow([]); setLive(null);
      setCallInfo({ id: result.roomName, business: 'solar', caller: chosen.caller, startedAt: new Date().toISOString(), mode: RESUMABLE_MODE });
      setConnection(result);
    } catch (error) {
      if (mounted.current) setMessage(error instanceof Error && error.message ? error.message : 'Sorry, the call could not start. Please try again in a moment.');
    } finally { if (mounted.current) setConnecting(false); }
  }

  const caseNow = connection !== null ? live?.case ?? stored?.view ?? null : stored?.view ?? null;

  return <div className="demo-shell">
    <ResumableNav />
    <main className="demo-main">
      <div className="demo-hero">
        <p className="demo-kicker">Novelty feature · resumable enquiries</p>
        <h1>Hang up, let staff decide, call back</h1>
        <p>{RESUMABLE_BUSINESS}’s assistant keeps a case for each caller. If your question needs staff, it sends it to them. When you call again, it shares their answer and carries on without asking for the same details again.</p>
      </div>

      <fieldset className="demo-step" disabled={locked}>
        <legend><span className="step-number" aria-hidden="true">1</span>Pick who you are</legend>
        <div className="demo-cards people">{RESUMABLE_PERSONAS.map(item => {
          const Icon = item.id === NEW_CALLER ? UserPlus : UserCheck;
          return <label key={item.id} className={`demo-card ${caller === item.id ? 'chosen' : ''}`}>
            <input type="radio" name="caller" value={item.id} checked={caller === item.id} onChange={() => { setCaller(item.id); setSaved(null); setEnded(false); setMessage(''); setFlow(null); setLive(null); }} />
            <span className="demo-card-icon"><Icon size={22} /></span>
            <strong>{item.title}<small className="demo-card-tag">{item.id === NEW_CALLER ? 'Not recognised' : item.id}</small></strong>
            <span>{item.story}</span>
          </label>;
        })}</div>
      </fieldset>

      <section className="demo-step" aria-labelledby="case-step">
        <h2 id="case-step" className="demo-step-title"><span className="step-number" aria-hidden="true">2</span>{connection ? 'The case record (updates live)' : 'The case record before you call'}</h2>
        <div className="demo-panel">
          {!caller ? <p className="demo-muted">Pick who you are to see their case.</p>
            : caller === NEW_CALLER ? <p className="demo-muted">An unrecognised caller has no case the assistant may open or mention.</p>
            : storeError ? <p className="call-error" role="alert">{storeError}</p>
            : caseNow ? <CaseCard view={caseNow} highlightStep={connection ? live?.stepAtStart : null} />
            : <p className="demo-muted">No open case yet. The assistant opens one if your question needs a staff review, or when it books a callback.</p>}
          <div className="case-actions">
            {caller && caller !== NEW_CALLER && !connection && <button className="text-button" onClick={() => void loadCase(caller)}><RefreshCw size={14} />Refresh</button>}
            <a className="text-button" href="/staff" target="_blank" rel="noopener">Open the Staff page <ExternalLink size={13} /></a>
          </div>
        </div>
      </section>

      <section className="demo-step" aria-labelledby="call-step">
        <h2 id="call-step" className="demo-step-title"><span className="step-number" aria-hidden="true">3</span>Make the call</h2>
        <div className="demo-call-grid">
          <div className="demo-panel">
            <h3><Lightbulb size={17} />Things to try</h3>
            {chosen ? <>
              <ol className="demo-ideas">{chosen.suggestions.map(idea => <li key={idea}>{idea}</li>)}</ol>
              <p className="demo-muted">The assistant reads back details and times and waits for your “yes” before it saves anything.</p>
            </> : <p className="demo-muted">Pick who you are and we’ll suggest what to try.</p>}
          </div>
          <div className="demo-panel demo-call-panel">
            {connection ? <>
              <h3><Mic size={17} />On a call with {RESUMABLE_BUSINESS}</h3>
              <VoiceCall wording="plain" connection={connection}
                onFlowEvent={event => setFlow(list => mergeFlowEvent(list ?? [], event))}
                onAgentAttributes={attributes => {
                  const records = parseSavedRecords(attributes['relay.saved']);
                  if (records) setSaved(records);
                  const snapshot = parseCaseSnapshot(attributes['relay.case']);
                  if (snapshot) setLive(snapshot);
                }}
                onFinished={record => {
                  setConnection(null); setEnded(true); setConsent(false);
                  keepInBrowser(callInfo, flow);
                  void loadCase(caller);
                  if (record.result.includes('Connection failed') || record.result.includes('Microphone unavailable'))
                    setMessage('The call could not connect. Check that your browser may use the microphone, then try again.');
                }} />
            </> : status === 'off' ? <div className="demo-off" role="status">
              <PowerOff size={22} />
              <h3>Calls aren’t switched on here</h3>
              <p>Set RELAY_VOICE_ENABLED=true and RELAY_EVALUATED_ENABLED=true for this web app and the worker. You can still use the Staff page.</p>
            </div> : status === 'unreachable' ? <div className="demo-off" role="alert">
              <PowerOff size={22} /><h3>We couldn’t reach the demo</h3><p>Please reload the page to try again.</p>
            </div> : <>
              {ended && <p className="demo-ended" role="status"><CheckCircle2 size={16} />Call ended. The case above is what the store kept. Call again to resume.</p>}
              <p className="demo-note">Uses your microphone. A call lasts up to 3 minutes and costs up to about 40 cents.</p>
              <label className="demo-consent"><input type="checkbox" checked={consent} disabled={connecting || status !== 'ready'} onChange={e => setConsent(e.target.checked)} /><span>I’m happy for what I say to be sent to an AI service to run this call.</span></label>
              <button className="button primary demo-start" disabled={status !== 'ready' || !!missing || connecting} onClick={startCall}>
                {connecting ? <LoaderCircle size={20} className="spin" /> : <Mic size={20} />}{connecting ? 'Starting…' : 'Start call'}{!connecting && <ArrowRight size={18} />}
              </button>
              <p className="demo-muted demo-hint">{status === 'checking' ? 'Checking the demo is ready…' : missing}</p>
            </>}
            {message && <p className="call-error" role="alert">{message}</p>}
          </div>
        </div>
        {saved && <section className="demo-panel demo-saved" aria-labelledby="saved-title">
          <h3 id="saved-title"><ClipboardList size={17} />What this call saved</h3>
          <div aria-live="polite">{saved.length ? <ul className="demo-saved-list">{saved.map(record => <li key={`${record.kind}-${record.id}`}>
            <span className="saved-kind"><CheckCircle2 size={15} />{SAVED_KINDS[record.kind]}</span>
            {record.detail && <span>{plainDetail(record)}</span>}
          </li>)}</ul> : <p className="demo-muted">{connection ? 'Nothing yet.' : 'Nothing was saved in this call.'}</p>}</div>
          <p className="demo-muted demo-small">Made-up records, kept in the demo case store so the next call can resume. Reset them on the Staff page.</p>
        </section>}
        {flow && callInfo && <section className="demo-panel demo-flow" aria-labelledby="flow-title">
          <div className="demo-flow-head">
            <h3 id="flow-title"><ListTree size={17} />Call flow: what happened behind the scenes</h3>
            {connection === null && <a href={`/sessions/${callInfo.id}`}>Open on its own page <ExternalLink size={13} /></a>}
          </div>
          <CallFlow events={flow} live={connection !== null} />
        </section>}
      </section>
    </main>
  </div>;
}

function keepInBrowser(info: CallInfo | null, events: FlowEvent[] | null) {
  if (!info || !events?.length) return;
  try {
    const flows = addBrowserFlow(parseBrowserFlows(sessionStorage.getItem(BROWSER_FLOWS_KEY)), browserDocument(info.id, info, events));
    sessionStorage.setItem(BROWSER_FLOWS_KEY, JSON.stringify(flows));
  } catch { /* storage full or blocked */ }
}
