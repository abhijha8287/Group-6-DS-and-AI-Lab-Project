'use client';

import dynamic from 'next/dynamic';
import { useEffect, useRef, useState } from 'react';
import { Activity, ArrowRight, AudioLines, BadgeCheck, BookOpen, Check, CheckCircle2, ChevronRight, CircleHelp, Clock3, Database, ExternalLink, FileText, Headphones, Layers3, LoaderCircle, LockKeyhole, Menu, Mic, PencilLine, Plus, Radio, Save, Settings2, ShieldCheck, SlidersHorizontal, Sparkles, X } from 'lucide-react';
import { DEFAULT_AGENT, ENGINES, parseDrafts, type AgentConfig, type Engine } from '../lib/agent-config';
import { BUSINESS_PRESETS } from '../lib/business-presets';
import { addBrowserFlow, BROWSER_FLOWS_KEY, browserDocument, mergeFlowEvent, parseBrowserFlows, type FlowEvent } from '../lib/call-flow';
import CallFlow from './call-flow';
import { callerLabel, EVALUATED_CALLERS, EVALUATED_ENGINE, EVALUATED_MODE, EVALUATED_NAMES, isDemoBusiness, parseSavedRecords, SAVED_KINDS, type DemoBusiness, type EvaluatedMode, type SavedRecord } from '../lib/evaluated-mode';

const VoiceCall = dynamic(() => import('./voice-call'), { ssr: false, loading: () => <div className="loading-call"><LoaderCircle className="spin" /> Preparing your audio controls…</div> });
const STORAGE_KEY = 'relay.agents.v1';
type Tab = 'configuration' | 'knowledge' | 'activity';
type SessionMode = Engine | EvaluatedMode;
type CallRecord = { id: string; agent: string; engine: SessionMode; startedAt: string; seconds: number; result: string };
type Readiness = { enabled: boolean; configured: boolean; message: string; evaluated?: boolean };
const modeShort = (mode: SessionMode) => mode === EVALUATED_MODE ? EVALUATED_ENGINE.short : ENGINES[mode].short;
type Connection = { token: string; serverUrl: string; roomName: string };

export default function Workspace() {
  const [agents, setAgents] = useState<AgentConfig[]>(BUSINESS_PRESETS);
  const [selected, setSelected] = useState(BUSINESS_PRESETS[0].id);
  const [tab, setTab] = useState<Tab>('configuration');
  const [engine, setEngine] = useState<Engine>('cascade');
  const [loaded, setLoaded] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [saved, setSaved] = useState(false);
  const [storageError, setStorageError] = useState('');
  const [unreadable, setUnreadable] = useState(false);
  const [message, setMessage] = useState('');
  const [mobileNav, setMobileNav] = useState(false);
  const [guide, setGuide] = useState(false);
  const [consent, setConsent] = useState(false);
  const [readiness, setReadiness] = useState<Readiness | null>(null);
  const [variant, setVariant] = useState<'draft' | 'evaluated'>('draft');
  const [callers, setCallers] = useState<Record<DemoBusiness, string | null>>({ solar: 'C01', dental: 'C01', furniture: 'C01' });
  const [savedRecords, setSavedRecords] = useState<SavedRecord[] | null>(null);
  const [callModel, setCallModel] = useState('');
  const [flow, setFlow] = useState<{ id: string; business: string; caller: string | null; startedAt: string; events: FlowEvent[] } | null>(null);
  const [checking, setChecking] = useState(true);
  const [connecting, setConnecting] = useState(false);
  const [connection, setConnection] = useState<Connection | null>(null);
  const [calls, setCalls] = useState<CallRecord[]>([]);
  const abort = useRef<AbortController | null>(null);
  const mounted = useRef(true);
  const agent = agents.find(item => item.id === selected) ?? agents[0];
  const locked = connecting || connection !== null;
  const configured = [!!agent.businessName.trim(), !!agent.instructions.trim(), !!agent.knowledge.trim()];
  const demo = isDemoBusiness(agent.id) ? agent.id : null;
  const evaluated = variant === 'evaluated' && demo !== null;
  const mode: SessionMode = evaluated ? EVALUATED_MODE : engine;
  const checklist: [string, boolean][] = evaluated
    ? [['Evaluated agent allowed on this server', !!readiness?.evaluated], ['Caller chosen', true]]
    : [['Business name', configured[0]], ['Agent instructions', configured[1]], ['Business knowledge', configured[2]]];

  useEffect(() => {
    mounted.current = true;
    try {
      const value = localStorage.getItem(STORAGE_KEY);
      if (value) { const parsed = parseDrafts(JSON.parse(value)); setAgents(parsed); setSelected(parsed[0].id); if (parsed[0].voice !== 'alloy') setEngine('realtime'); }
      const preferred = localStorage.getItem('relay.engine.v1');
      if (preferred === 'realtime') setEngine('realtime');
    } catch {
      setStorageError('Your saved workspace could not be read. The original data has not been changed.');
      setUnreadable(true);
    }
    setLoaded(true);
    return () => { mounted.current = false; abort.current?.abort(); };
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    fetch('/api/session', { signal: controller.signal, cache: 'no-store' })
      .then(async response => { if (!response.ok) throw new Error(); return response.json(); })
      .then(setReadiness).catch(error => {
        if (error.name !== 'AbortError') setReadiness({ enabled: false, configured: false, message: 'Could not reach the session service. Reload to check again.' });
      }).finally(() => { if (!controller.signal.aborted) setChecking(false); });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty]);

  function update(patch: Partial<AgentConfig>) {
    setAgents(items => items.map(item => item.id === agent.id ? { ...item, ...patch } : item));
    setDirty(true); setSaved(false); setMessage('');
  }

  function save() {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(parseDrafts(agents)));
      localStorage.setItem('relay.engine.v1', engine);
      setDirty(false); setSaved(true); setStorageError('');
    } catch { setStorageError('Could not save to this browser. Storage may be full or unavailable. Your changes are still on this page.'); }
  }

  function addAgent() {
    if (agents.length >= 20) { setMessage('This local workspace supports up to 20 agents.'); return; }
    const next = { ...DEFAULT_AGENT, id: crypto.randomUUID(), name: 'Untitled assistant' };
    setAgents(items => [...items, next]); setSelected(next.id); setTab('configuration');
    setDirty(true); setSaved(false); setMobileNav(false);
  }

  async function startCall() {
    setMessage(''); setConnecting(true);
    const controller = new AbortController(); abort.current = controller;
    let created: Connection | null = null;
    try {
      const response = await fetch('/api/session', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, signal: controller.signal,
        body: JSON.stringify(evaluated && demo ? { mode, business: demo, caller: callers[demo], consent } : { mode: engine, agent, consent }),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error ?? 'Could not start the session.');
      created = result;
      setSavedRecords(evaluated ? [] : null); setCallModel('');
      setFlow(evaluated && demo ? { id: result.roomName, business: demo, caller: callers[demo], startedAt: new Date().toISOString(), events: [] } : null);
      if (!mounted.current) {
        await fetch('/api/session', { method: 'DELETE', headers: { Authorization: `Bearer ${result.token}` }, keepalive: true });
        return;
      }
      setConnection(result);
    } catch (error) {
      if (mounted.current && !(error instanceof DOMException && error.name === 'AbortError')) setMessage(error instanceof Error ? error.message : 'The connection could not be prepared.');
    } finally { if (mounted.current) setConnecting(false); }
    return created;
  }

  const readyToCall = loaded && checklist.every(([, done]) => done) && consent && !locked && readiness?.enabled && readiness.configured;

  return <div className="workspace-shell">
    <a className="skip-link" href="#workspace-main">Skip to workspace</a>
    <aside className={`sidebar ${mobileNav ? 'nav-open' : ''}`} aria-label="Workspace navigation">
      <a className="wordmark" href="/" aria-label="Relay home"><span className="brand-symbol"><AudioLines size={23} strokeWidth={2.5} /></span>relay<span className="brand-period">.</span></a>
      <div className="workspace-switch"><span className="workspace-avatar">W</span><span><strong>Your workspace</strong><small>Local workspace</small></span><LockKeyhole size={13} /></div>
      <div className="nav-group"><p className="nav-label">Workspace</p>
        <button className={`nav-item ${tab === 'configuration' ? 'active' : ''}`} onClick={() => { setTab('configuration'); setMobileNav(false); }}><AudioLines size={18} />Voice agents<span className="nav-count">{agents.length}</span></button>
        <button className={`nav-item ${tab === 'knowledge' ? 'active' : ''}`} onClick={() => { setTab('knowledge'); setMobileNav(false); }}><BookOpen size={18} />Knowledge</button>
        <button className={`nav-item ${tab === 'activity' ? 'active' : ''}`} onClick={() => { setTab('activity'); setMobileNav(false); }}><Activity size={18} />Test sessions{calls.length > 0 && <span className="nav-count">{calls.length}</span>}</button>
      </div>
      <div className="agent-navigation"><div className="nav-section-title"><p className="nav-label">Your agents</p><button className="icon-button" title="Create an agent" aria-label="Create an agent" disabled={locked || !loaded} onClick={addAgent}><Plus size={16} /></button></div>
        {agents.map(item => <button key={item.id} disabled={locked} className={`agent-nav-item ${agent.id === item.id ? 'current' : ''}`} onClick={() => { setSelected(item.id); setSavedRecords(null); if (item.voice !== 'alloy') setEngine('realtime'); setTab('configuration'); setMobileNav(false); setMessage(''); }}><span className="agent-dot" /><span>{item.name}</span></button>)}
        <button className="new-agent" disabled={locked || !loaded} onClick={addAgent}><Plus size={15} />New voice agent</button>
      </div>
      <div className="sidebar-bottom"><div className="setup-note"><Headphones size={19} /><strong>A great first impression.</strong><p>Give every caller a helpful place to start.</p><button onClick={() => setGuide(true)}>Setup guide <ArrowRight size={14} /></button></div>
        <button className="nav-item help-button" onClick={() => setGuide(true)}><CircleHelp size={17} />Help & connection setup<ChevronRight size={15} /></button>
        <div className="local-footer"><span className="small-dot" />Stored on this browser<LockKeyhole size={12} /></div>
      </div>
    </aside>
    {mobileNav && <button className="nav-backdrop" aria-label="Close navigation" onClick={() => setMobileNav(false)} />}
    <div className="main-shell">
      <header className="topbar"><div className="breadcrumbs"><button className="icon-button mobile-menu" aria-label="Open navigation" aria-expanded={mobileNav} onClick={() => setMobileNav(!mobileNav)}><Menu size={20} /></button><span>Workspace</span><ChevronRight size={13} /><span>Voice agents</span></div><div className="topbar-right"><span className="local-badge"><span className="small-dot" />Local preview</span><button className="icon-button" aria-label="Connection setup" onClick={() => setGuide(true)}><Settings2 size={18} /></button><span className="profile-avatar" aria-label="Local workspace profile">W</span></div></header>
      <main id="workspace-main" className="main-content">
        <div className="page-heading"><div><div className="heading-context"><AudioLines size={17} />Voice agents</div><h1>Your business. Your voice.</h1><p>Build an assistant that sounds like you and knows your business.</p></div><button className="button primary save-button" disabled={!loaded || unreadable || locked} onClick={save}>{saved && !dirty ? <Check size={16} /> : <Save size={16} />}{saved && !dirty ? 'Saved to browser' : 'Save changes'}</button></div>
        <div className="agent-title-row"><div className="agent-identity"><span className="agent-avatar"><AudioLines size={25} /></span><div><h2>{agent.name || 'Untitled assistant'}</h2><p><span className="draft-dot" />Draft <span className="text-divider">·</span> {dirty ? 'Unsaved changes' : 'Not deployed'}</p></div></div><button className="text-button" onClick={() => setGuide(true)}><CircleHelp size={15} />How it works</button></div>
        <div className="section-tabs" aria-label="Agent sections">{([['configuration', 'Configuration', SlidersHorizontal], ['knowledge', 'Knowledge', BookOpen], ['activity', 'Test sessions', Activity]] as const).map(([key, label, Icon]) => <button key={key} className={tab === key ? 'selected' : ''} aria-current={tab === key ? 'page' : undefined} onClick={() => setTab(key)}><Icon size={16} />{label}{key === 'knowledge' && agent.knowledge.trim() && <span className="tab-dot" />}</button>)}</div>
        {storageError && <div className="alert error" role="alert"><div>{storageError}</div>{unreadable && <button className="text-button" onClick={() => { if (window.confirm('Reset saved Relay drafts in this browser? This cannot be undone.')) { localStorage.removeItem(STORAGE_KEY); setUnreadable(false); setStorageError(''); setDirty(true); } }}>Reset local drafts</button>}</div>}
        <div className="editor-layout"><div className="editor-main">
          {tab === 'configuration' && <>
            <section className="form-section"><div className="section-intro"><span className="section-icon"><AudioLines size={18} /></span><div><h3>Meet your agent</h3><p>A familiar name. A clear purpose. A good first hello.</p></div></div>
              <fieldset disabled={locked} className="fields"><div className="field-grid"><label>Agent name<input maxLength={120} value={agent.name} onChange={e => update({ name: e.target.value })} placeholder="e.g. Front desk assistant" /></label><label>Business name<span className="required-label">Required</span><input maxLength={160} value={agent.businessName} onChange={e => update({ businessName: e.target.value })} placeholder="Your business name" /></label></div>
                <label>First message<textarea className="greeting-input" rows={2} maxLength={1000} value={agent.greeting} onChange={e => update({ greeting: e.target.value })} /><span className="field-hint">Played when a caller connects. Let them know they’re speaking with AI.</span></label>
                <label>Instructions<textarea rows={5} maxLength={8000} value={agent.instructions} onChange={e => update({ instructions: e.target.value })} /><span className="field-hint">Describe the tone, questions to ask, and when to involve your team.</span></label>
              </fieldset>
            </section>
            <section className="form-section engine-section"><div className="section-intro"><span className="section-icon"><Layers3 size={18} /></span><div><h3>Choose a voice engine</h3><p>Two ways to have a conversation. The same business knowledge.</p></div><span className="livekit-label"><Radio size={13} />LiveKit</span></div>
              {demo && <fieldset disabled={locked} className="engine-options variant-options"><legend className="field-label">Agent version</legend>{(['draft', 'evaluated'] as const).map(item => <label key={item} className={`engine-option ${variant === item ? 'chosen' : ''}`}><input type="radio" name="agent-version" value={item} checked={variant === item} onChange={() => { setVariant(item); setMessage(''); }} /><span className="engine-heading">{item === 'draft' ? <PencilLine size={18} /> : <BadgeCheck size={18} />}<strong>{item === 'draft' ? 'Your draft' : EVALUATED_ENGINE.label}</strong><span className="radio-visual" /></span><span className="engine-description">{item === 'draft' ? 'Uses the name, instructions and knowledge on this page. Answers questions only; no CRM tools.' : EVALUATED_ENGINE.description}</span><span className="engine-chip">{item === 'draft' ? 'Editable' : 'Frozen · GPT Realtime only'}</span></label>)}</fieldset>}
              {evaluated && demo ? <>
                <div className="evaluated-engine" role="group" aria-label="Voice engine"><Sparkles size={18} /><div><strong>{ENGINES.realtime.label}</strong><p>The evaluated agent runs on GPT Realtime only, so the cascade engine is not offered. The worker picks the model with <code>RELAY_EVALUATED_MODEL</code>: <code>gpt-realtime-2.1</code> by default, or <code>gpt-realtime-2.1-mini</code>.</p></div></div>
                <div className="pipeline" aria-label="Selected voice pipeline">{EVALUATED_ENGINE.path.map((part, index) => <span key={part}>{index > 0 && <ArrowRight size={13} />}<span>{part}</span></span>)}</div>
                <fieldset disabled={locked} className="voice-fields"><label>Caller<select value={callers[demo] ?? ''} onChange={e => setCallers(items => ({ ...items, [demo]: e.target.value || null }))} aria-describedby="caller-hint">{EVALUATED_CALLERS[demo].map(contact => <option key={contact.id} value={contact.id}>{callerLabel(demo, contact.id)}</option>)}<option value="">Unconfirmed caller</option></select><span id="caller-hint" className="field-hint">Simulates the phone system’s check before the call. A confirmed caller’s requests apply to their own demo record; an unconfirmed caller can only start a new enquiry.</span></label><div><span className="field-label">Voice</span><div className="static-field">Marin <span>Fixed</span></div></div></fieldset>
                <div className="inline-note"><Database size={18} /><p>This mode ignores the draft text above. It uses the frozen v3.3 prompt, {EVALUATED_NAMES[demo]}’s evaluated knowledge and a fresh in-memory copy of its demo CRM for each call. Nothing is kept after the call.</p></div>
              </> : <>
              <fieldset disabled={locked} className="engine-options"><legend className="sr-only">Voice engine</legend>{(['cascade', 'realtime'] as const).map(mode => <label key={mode} className={`engine-option ${engine === mode ? 'chosen' : ''}`}><input type="radio" name="engine" value={mode} checked={engine === mode} onChange={() => { setEngine(mode); setDirty(true); setSaved(false); if (mode === 'cascade' && agent.voice !== 'alloy') update({ voice: 'alloy' }); setMessage(''); }} /><span className="engine-heading">{mode === 'cascade' ? <Layers3 size={18} /> : <Sparkles size={18} />}<strong>{ENGINES[mode].label}</strong><span className="radio-visual" /></span><span className="engine-description">{ENGINES[mode].description}</span><span className="engine-chip">{mode === 'cascade' ? 'Modular pipeline' : 'Native speech-to-speech'}</span></label>)}</fieldset>
              <div className="pipeline" aria-label="Selected voice pipeline">{ENGINES[engine].path.map((part, index) => <span key={part}>{index > 0 && <ArrowRight size={13} />}<span>{part}</span></span>)}</div>
              <fieldset disabled={locked} className="voice-fields"><label>Voice<select value={agent.voice} onChange={e => update({ voice: e.target.value as AgentConfig['voice'] })}><option value="alloy">Alloy · Balanced</option>{engine === 'realtime' && <><option value="coral">Coral · Warm</option><option value="sage">Sage · Composed</option></>}</select></label><div><span className="field-label">Language</span><div className="static-field">English <span>EN</span></div></div></fieldset>
              </>}
            </section>
            <button className="knowledge-shortcut" onClick={() => setTab('knowledge')}><span className="shortcut-icon"><BookOpen size={21} /></span><span><strong>{agent.knowledge.trim() ? 'Business knowledge is ready' : 'Give your agent the answers'}</strong><small>{agent.knowledge.trim() ? 'Review the information your agent will use.' : 'Add your hours, services, policies, and frequently asked questions.'}</small></span><ArrowRight size={19} /></button>
          </>}
          {tab === 'knowledge' && <section className="form-section"><div className="section-intro"><span className="section-icon"><BookOpen size={18} /></span><div><h3>What should your agent know?</h3><p>Your source of truth, in your own words.</p></div></div><div className="knowledge-hints"><span><Clock3 size={15} />Opening hours</span><span><FileText size={15} />Services & pricing</span><span><ShieldCheck size={15} />Policies</span></div><label className="knowledge-label">Business information<textarea disabled={locked} rows={15} maxLength={20000} value={agent.knowledge} onChange={e => update({ knowledge: e.target.value })} placeholder={'Add information you want your agent to use. For example:\n\nHours: Monday to Friday, 9 am–5 pm. Closed on public holidays.\nServices: Describe what your business offers.\nAppointments: Callers should contact our team to confirm availability.\nReturns: Explain your policy and any conditions.'} /><span className="field-hint">Use one fact or policy per line. Don’t include passwords, payment details, or private customer data.</span></label><div className="knowledge-footer"><span>{agent.knowledge.length.toLocaleString()} / 20,000 characters</span><span><LockKeyhole size={13} />Local draft until you start a test</span></div><div className="inline-note"><ShieldCheck size={18} /><p>If the answer isn’t here, the agent is instructed to say it doesn’t know. Test this before sharing your agent with customers.</p></div></section>}
          {tab === 'activity' && <section className="form-section activity-section"><div className="section-intro"><span className="section-icon"><Activity size={18} /></span><div><h3>Test sessions</h3><p>Actual connections from this page. No sample calls or simulated metrics.</p></div></div>{calls.length ? <div className="session-table-wrapper"><table><thead><tr><th>Agent / engine</th><th>Started</th><th>Duration</th><th>Result</th></tr></thead><tbody>{calls.map(call => <tr key={call.id}><td><strong>{call.agent}</strong><small>{modeShort(call.engine)}</small></td><td>{new Date(call.startedAt).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}</td><td>{call.seconds}s</td><td>{call.result}</td></tr>)}</tbody></table></div> : <div className="empty-state"><span><Headphones size={28} /></span><h4>Your first conversation starts here.</h4><p>Test your agent in the panel on the right. Completed connections will appear here for this page session.</p><button className="button secondary" onClick={() => setTab('configuration')}>Finish agent setup <ArrowRight size={15} /></button></div>}<p className="privacy-caption"><LockKeyhole size={13} />Session history is held in memory and cleared on refresh. Audio is not recorded by this app.</p></section>}
          <p className="editor-caption"><LockKeyhole size={13} />Drafts stay in this browser. No account or cloud backup is connected.</p>
        </div>
        <aside className="test-panel" aria-label="Test your agent"><div className="test-panel-title"><h3>Test your agent</h3><span className="preview-badge">Playground</span></div><p className="test-subtitle">Hear how your assistant handles a conversation.</p>
          {connection ? <VoiceCall connection={connection} onFlowEvent={evaluated ? event => setFlow(value => value && { ...value, events: mergeFlowEvent(value.events, event) }) : undefined} onAgentAttributes={evaluated ? attributes => {
            const records = parseSavedRecords(attributes['relay.saved']);
            if (records) setSavedRecords(records);
            if (attributes['relay.model']) setCallModel(attributes['relay.model'].slice(0, 60));
          } : undefined} onFinished={record => {
            setCalls(items => [{ ...record, agent: agent.name, engine: mode }, ...items]);
            if (flow?.events.length) try {
              sessionStorage.setItem(BROWSER_FLOWS_KEY, JSON.stringify(addBrowserFlow(parseBrowserFlows(sessionStorage.getItem(BROWSER_FLOWS_KEY)), browserDocument(flow.id, flow, flow.events))));
            } catch { /* storage blocked: the flow stays on this page */ }
            setConnection(null);
            if (record.result.includes('Connection failed')) setMessage('The connection failed. Check LiveKit and the agent worker before starting another test.');
            else if (record.result.includes('Microphone unavailable')) setMessage('Microphone access failed. Allow it in your browser before starting another test.');
            else if (record.result.includes('cleanup unconfirmed')) setMessage('The call ended, but server cleanup is unconfirmed. Check the worker; its duration limit remains in force.');
          }} /> : <>
            <div className="voice-stage"><div className="voice-disc"><AudioLines size={35} strokeWidth={1.6} /></div><strong>{agent.name || 'Your assistant'}</strong><span>{evaluated && demo ? <>{EVALUATED_ENGINE.short} <span className="text-divider">·</span> {callerLabel(demo, callers[demo])}</> : <>{ENGINES[engine].short} <span className="text-divider">·</span> {agent.voice.charAt(0).toUpperCase() + agent.voice.slice(1)}</>}</span><div className="wave-idle" aria-hidden="true">{[5, 9, 13, 7, 18, 25, 13, 33, 19, 27, 15, 35, 22, 13, 26, 17, 9, 16, 11, 6, 9].map((height, i) => <i key={i} style={{ height }} />)}</div><p>Ready for your first hello.</p></div>
            <div className="readiness-checklist"><div><span>Before you connect</span><span>{checklist.filter(([, done]) => done).length}/{checklist.length} ready</span></div>{checklist.map(([label, complete]) => <span key={label}>{complete ? <CheckCircle2 size={15} className="check-icon" /> : <span className="empty-circle" />}{label}{!complete && (evaluated ? <button onClick={() => setGuide(true)}>How <ArrowRight size={12} /></button> : <button onClick={() => setTab(label === 'Business knowledge' ? 'knowledge' : 'configuration')}>Add <ArrowRight size={12} /></button>)}</span>)}</div>
            <label className="audio-consent"><input type="checkbox" checked={consent} disabled={connecting} onChange={e => setConsent(e.target.checked)} /><span>I agree to send test audio and business context to LiveKit and OpenAI. This call uses an AI voice and {evaluated ? 'costs money for every minute (GPT Realtime with tools).' : 'may incur API costs.'}</span></label>
            <button className="button primary test-button" disabled={!readyToCall} onClick={startCall}>{connecting ? <LoaderCircle size={17} className="spin" /> : <Mic size={17} />}{connecting ? 'Preparing connection…' : 'Start test call'}{!connecting && <ArrowRight size={16} />}</button>
            <p className="test-caption">Microphone off until you connect <span>·</span> 3-minute limit</p>
            <div className="connection-status"><span className={`status-indicator ${readiness?.enabled && readiness.configured ? 'available' : ''}`} /><span>{checking ? 'Checking voice connection…' : readiness?.enabled && readiness.configured ? 'Session service configured · worker required' : 'Live voice needs setup'}<button className="text-button" onClick={() => setGuide(true)}>{readiness?.enabled && readiness.configured ? 'Connection details' : 'View connection setup'}<ChevronRight size={12} /></button></span></div>
          </>}
          {message && <p className="call-error" role="alert">{message}</p>}
          {savedRecords && <SavedPanel records={savedRecords} model={callModel} live={connection !== null} />}
          {flow && <details className="saved-panel builder-flow" open><summary><strong>Call flow</strong> <span>{flow.events.length} steps</span></summary>
            <CallFlow events={flow.events} live={connection !== null} />
            {!connection && <a className="text-button" href={`/sessions/${flow.id}`}>Open in call logs <ExternalLink size={12} /></a>}
          </details>}
          <div className="playground-footnote"><ShieldCheck size={16} /><span>{evaluated ? 'Test conversations only. Writes go to a demo CRM held in memory for this call; no phone number or real booking system is connected.' : 'Test conversations only. No phone number, CRM, or booking system is connected.'}</span></div>
        </aside></div>
        <footer className="page-footer"><span><AudioLines size={15} />Built around your business.</span><a href="https://docs.livekit.io/agents/" target="_blank" rel="noreferrer">Powered by LiveKit <ExternalLink size={12} /></a></footer>
      </main>
    </div>
    {guide && <SetupGuide readiness={readiness} onClose={() => setGuide(false)} />}
  </div>;
}

function SavedPanel({ records, model, live }: { records: SavedRecord[]; model: string; live: boolean }) {
  return <section className="saved-panel" aria-labelledby="saved-title">
    <div className="saved-heading"><h4 id="saved-title"><Database size={14} />Saved this call</h4><span>{records.length} {records.length === 1 ? 'record' : 'records'}</span></div>
    {model && <p className="saved-model">Model: <code>{model}</code></p>}
    <div aria-live="polite">{records.length ? <ul className="saved-list">{records.map(record => <li key={`${record.kind}-${record.id}`}><span className="saved-kind"><CheckCircle2 size={13} />{SAVED_KINDS[record.kind]}</span><span className="saved-id">{record.id}{record.contactId && record.contactId !== record.id ? ` · ${record.contactId}` : ''}</span>{record.detail && <small>{record.detail}</small>}</li>)}</ul>
      : <p className="saved-empty">{live ? 'Nothing saved yet. A record appears here only after a write passes the CRM checks, including your spoken yes.' : 'Nothing was saved in this call.'}</p>}</div>
    <p className="privacy-caption"><LockKeyhole size={12} />Shown from the agent’s live session. The demo CRM is discarded when the call ends.</p>
  </section>;
}

function SetupGuide({ readiness, onClose }: { readiness: { message: string } | null; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => { dialog.current?.showModal(); const current = dialog.current; return () => current?.close(); }, []);
  return <dialog ref={dialog} className="setup-dialog" aria-labelledby="guide-title" onCancel={onClose} onClick={e => { if (e.target === e.currentTarget) onClose(); }}><div className="dialog-heading"><span className="section-icon"><Radio size={21} /></span><button className="icon-button" aria-label="Close setup guide" onClick={onClose}><X size={20} /></button></div><h2 id="guide-title">Make the connection.</h2><p>This is a local voice workspace. Your drafts work now; live calls need a LiveKit server and a running agent worker.</p><div className="guide-status"><span className="status-indicator" />{readiness?.message ?? 'Checking the session service…'}</div><ol><li><strong>Configure your business</strong><span>Add the name, instructions, and knowledge your agent should use.</span></li><li><strong>Connect LiveKit</strong><span>Set <code>LIVEKIT_URL</code>, <code>LIVEKIT_API_KEY</code>, and <code>LIVEKIT_API_SECRET</code> in the Next.js environment. Never expose API secrets to the browser.</span></li><li><strong>Start the voice worker</strong><span>Use the setup instructions in <code>deployment/web/README.md</code>. Both processes require <code>RELAY_VOICE_ENABLED=true</code>. The Python worker also needs your OpenAI key.</span></li><li><strong>Optional: the evaluated agent</strong><span>For the solar, dental and furniture demos, set <code>RELAY_EVALUATED_ENABLED=true</code> in both the Next.js and the worker environment to allow the evaluated v3.3 agent. It is off by default and every call costs money.</span></li><li><strong>Test with care</strong><span>Calls stop after three minutes. Use test information, review provider spending limits, and approve paid testing before enabling voice.</span></li></ol><div className="inline-note"><LockKeyhole size={18} /><p>Local-only preview: no tenant authentication, production CRM, telephony, or shared database. Do not expose this app publicly.</p></div><button className="button primary" onClick={onClose}>Back to your agent<ArrowRight size={16} /></button></dialog>;
}
