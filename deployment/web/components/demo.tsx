'use client';

import dynamic from 'next/dynamic';
import { useEffect, useRef, useState } from 'react';
import { ArrowRight, AudioLines, CheckCircle2, ChevronDown, ClipboardList, ExternalLink, FolderOpen, History, Lightbulb, ListTree, LoaderCircle, LockKeyhole, Mic, PowerOff, Settings2, Smile, Sofa, Sun, UserCheck, UserPlus } from 'lucide-react';
import { EVALUATED_NAMES, parseSavedRecords, SAVED_KINDS, type DemoBusiness, type SavedRecord } from '../lib/evaluated-mode';
import { DEMO_BUSINESSES, demoSessionRequest, demoStatus, NEW_CALLER, persona, personas, plainDetail } from '../lib/demo';
import { addBrowserFlow, BROWSER_FLOWS_KEY, browserDocument, mergeFlowEvent, parseBrowserFlows, type FlowEvent } from '../lib/call-flow';
import CallFlow from './call-flow';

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
  const abort = useRef<AbortController | null>(null);
  const mounted = useRef(true);
  const status = demoStatus(readiness, unreachable);
  const saving = readiness?.saving === true;
  const locked = connecting || connection !== null;
  const missing = !business ? 'Pick a business first.' : !caller ? 'Choose who you are first.' : !consent ? 'Tick the box above to start.' : '';
  const chosen = business && caller ? persona(business, caller) : undefined;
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

  async function startCall() {
    if (!business || !caller || !consent) return;
    setMessage(''); setEnded(false); setConnecting(true);
    const controller = new AbortController(); abort.current = controller;
    try {
      const response = await fetch('/api/session', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, signal: controller.signal,
        body: JSON.stringify(demoSessionRequest(business, caller, consent)),
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error();
      if (!mounted.current) {
        await fetch('/api/session', { method: 'DELETE', headers: { Authorization: `Bearer ${result.token}` }, keepalive: true });
        return;
      }
      setSaved([]);
      setFlow([]);
      setCallInfo({ id: result.roomName, business, caller: persona(business, caller)?.caller ?? null, startedAt: new Date().toISOString() });
      setConnection(result);
    } catch (error) {
      if (mounted.current && !(error instanceof DOMException && error.name === 'AbortError'))
        setMessage('Sorry, the call could not start. Please try again in a moment.');
    } finally { if (mounted.current) setConnecting(false); }
  }

  return <div className="demo-shell">
    <a className="skip-link" href="#demo-main">Skip to the demo</a>
    <header className="demo-topbar">
      <a className="wordmark" href="/" aria-label="Relay home"><span className="brand-symbol"><AudioLines size={23} strokeWidth={2.5} /></span>relay<span className="brand-period">.</span></a>
      <nav className="demo-nav"><a className="demo-advanced" href="/resumable"><FolderOpen size={15} />Resumable enquiries</a><a className="demo-advanced" href="/sessions"><History size={15} />Call logs</a><a className="demo-advanced" href="/builder"><Settings2 size={15} />Advanced</a></nav>
    </header>
    <main id="demo-main" className="demo-main">
      <div className="demo-hero">
        <p className="demo-kicker">Try the demo</p>
        <h1>Talk to a business’s AI assistant</h1>
        <p>Pick a pretend business, call it from your browser and see what the assistant writes down for the business.</p>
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
        {business ? <div className="demo-cards people">{personas(business).map(item => {
          const Icon = item.id === NEW_CALLER ? UserPlus : UserCheck;
          return <label key={item.id} className={`demo-card ${caller === item.id ? 'chosen' : ''}`}>
            <input type="radio" name="caller" value={item.id} checked={caller === item.id} onChange={() => { setCaller(item.id); setSaved(null); setEnded(false); setMessage(''); }} />
            <span className="demo-card-icon"><Icon size={22} /></span>
            <strong>{item.title}<small className="demo-card-tag">{item.id === NEW_CALLER ? 'Not recognised' : 'Returning customer'}</small></strong>
            <span>{item.story}</span>
          </label>;
        })}</div> : <p className="demo-muted">Pick a business first. You can then play one of its returning customers, each with their own story, or a new caller.</p>}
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
        {flow && callInfo && <section className="demo-panel demo-flow" aria-labelledby="flow-title">
          <div className="demo-flow-head">
            <h3 id="flow-title"><ListTree size={17} />Call flow: what happened behind the scenes</h3>
            {connection === null && <a href={`/sessions/${callInfo.id}`}>Open on its own page <ExternalLink size={13} /></a>}
          </div>
          <p className="demo-muted demo-small">Everything you said, what the assistant said, every tool it used (with what it sent and got back) and the facts its knowledge search found.</p>
          <CallFlow events={flow} live={connection !== null} />
        </section>}
      </section>

      <details className="demo-about">
        <summary><ChevronDown size={16} />About this demo</summary>
        <ul>
          <li>One AI voice assistant listens and talks in real time (a single realtime voice agent, with no separate speech-to-text step).</li>
          <li>It follows the same instructions we measured in our project evaluation (prompt version v3.3) and the same safety checks.</li>
          <li>The businesses and customer records are made up. They are reset after every call.</li>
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
    <p className="demo-muted demo-small">These are made-up records. They are wiped after every call.</p>
  </section>;
}
