import React, {useEffect, useRef, useState} from 'react';
import {useVoiceSession} from './useVoiceSession.js';
import './styles.css';

const scenarios = [
  ['IN07', 'Blackout safety', 'Explain what happens when the grid goes down.'],
  ['IN01', 'Subsidy eligibility', 'Handle a mixed-use rooftop solar enquiry.'],
  ['IN05', 'Request a callback', 'Confirm synthetic details before a CRM update.'],
  ['IN10', 'Respect an opt-out', 'Handle a caller who does not want contact.'],
  ['IN02', 'A new solar enquiry', 'Help a new caller explore rooftop solar.']
];
const phases = {
  ready: ['Ready when you are', 'Your microphone is off.'],
  connecting: ['Connecting', 'Preparing the audio connection and microphone.'],
  listening: ['Listening', 'Your turn. Speak naturally, then pause.'],
  recognizing: ['Recognizing speech', 'Turning your audio into text.'],
  thinking: ['Preparing a reply', 'The agent is checking your request.'],
  speaking: ['Agent speaking', 'Listen to the complete reply before speaking.'],
  finishing: ['Finishing playback', 'Listening will resume automatically.'],
  closing: ['Ending session', 'Finishing in-flight work and saving the local trace.'],
  stopped: ['Session ended', 'Your local recording and trace are retained.'],
  disconnected: ['Disconnected', 'Release this session before starting again.'],
  error: ['Needs attention', 'See the message below for the next step.']
};

function Icon({name, size = 20, ...props}) {
  const paths = {
    mic: <><rect x="9" y="2" width="6" height="13" rx="3"/><path d="M5 10v2a7 7 0 0 0 14 0v-2M12 19v3M8 22h8"/></>,
    sun: <><circle cx="12" cy="12" r="4"/><path d="M12 1v2m0 18v2M1 12h2m18 0h2M4.2 4.2l1.4 1.4m12.8 12.8 1.4 1.4M4.2 19.8l1.4-1.4M18.4 5.6l1.4-1.4"/></>,
    stop: <rect x="5" y="5" width="14" height="14" rx="2"/>,
    arrow: <path d="M5 12h14m-6-6 6 6-6 6"/>,
    shield: <><path d="m12 2 8 3v6c0 5-8 11-8 11S4 16 4 11V5l8-3Z"/><path d="m8 12 3 3 5-6"/></>,
    headphones: <><path d="M4 15v-3a8 8 0 0 1 16 0v3"/><rect x="3" y="12" width="4" height="8" rx="2"/><rect x="17" y="12" width="4" height="8" rx="2"/></>,
    alert: <><circle cx="12" cy="12" r="9"/><path d="M12 7v6m0 3v1"/></>
  };
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" {...props}>{paths[name]}</svg>;
}

function Timer({startedAt}) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    if (!startedAt) return;
    setNow(Date.now());
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [startedAt]);
  const seconds = startedAt ? Math.max(0, Math.floor((now - startedAt) / 1000)) : 0;
  return <span className="timer" aria-label={`Session duration ${seconds} seconds`}>{String(Math.floor(seconds / 60)).padStart(2, '0')}:{String(seconds % 60).padStart(2, '0')}</span>;
}

export default function App() {
  const [mode, setMode] = useState('single_v2');
  const [task, setTask] = useState('IN07');
  const [consent, setConsent] = useState(false);
  const voice = useVoiceSession();
  const log = useRef(null);
  const scenario = scenarios.find(item => item[0] === task);
  const locked = voice.busy || !!voice.active;
  const recovery = !!voice.active && !voice.connected && !voice.busy;
  const [label, hint] = phases[voice.phase];

  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight;
  }, [voice.messages]);

  return <div className="app-shell">
    <header className="topbar">
      <a href="/" className="brand" aria-label="SunGrid voice lab home"><span className="brand-icon"><Icon name="sun" size={25}/></span><span>SunGrid<span className="brand-divider">/</span><span className="brand-sub">Voice lab</span></span></a>
      <div className="topbar-meta"><span className="local-badge"><span className="dot"/>Local sandbox</span><span className="milestone">Group 6 · M4</span></div>
    </header>

    <main>
      <div className="page-heading"><div><p className="eyebrow">THE VOICE WORKSPACE</p><h1>A conversation, not a form.</h1><p>Try the solar enquiry agent. Hear the response. Follow the conversation in the transcript.</p></div><span className="cascade-label">Speech → Agent → Speech</span></div>
      <div className="workspace">
        <aside className="setup" aria-labelledby="setup-heading">
          <div className="section-heading"><span className="step-number">01</span><h2 id="setup-heading">Set up your session</h2></div>
          <fieldset disabled={locked}>
            <legend>Agent architecture</legend>
            <div className="architecture-options">
              {[['single_v2', 'Single agent', 'One agent, end to end'], ['multi', 'Multi-agent', 'Coordinator + specialists']].map(([value, title, description]) =>
                <label className={`architecture ${mode === value ? 'selected' : ''}`} key={value}>
                  <input type="radio" name="architecture" value={value} checked={mode === value} onChange={() => setMode(value)}/>
                  <span><strong>{title}</strong><small>{description}</small></span><span className="radio-mark"/>
                </label>)}
            </div>
          </fieldset>
          <label className="field-label" htmlFor="scenario">Test scenario</label>
          <select id="scenario" value={task} disabled={locked} onChange={event => setTask(event.target.value)}>{scenarios.map(([id, name]) => <option value={id} key={id}>{name} · {id}</option>)}</select>
          <p className="field-hint">{scenario[2]}</p>

          <div className="session-facts"><span>Alloy voice · 3 minutes · 12 turns</span><span>Shared API cap <strong>$2.00 total</strong></span></div>

          <label className="consent"><input type="checkbox" checked={consent} disabled={locked} onChange={event => setConsent(event.target.checked)}/><span>I agree to send test audio to OpenAI and save recordings locally. I’ll use synthetic details and <code>example.invalid</code> emails only.</span></label>
          {!voice.active ? <button className="button primary start-button" disabled={!consent || voice.busy || voice.checking} onClick={() => voice.start(mode, task, consent)}><Icon name="mic"/>{voice.busy ? 'Connecting…' : voice.checking ? 'Checking server…' : 'Start conversation'}<Icon name="arrow" size={18}/></button>
            : <button className="button stop-button" disabled={voice.busy} onClick={voice.stop}><Icon name="stop"/>{voice.busy ? 'Please wait…' : recovery ? 'End previous session' : 'End conversation'}</button>}
          <p className="consent-caption">{!consent && !voice.active ? 'Accept audio processing to enable your microphone.' : 'Microphone access is requested only when you start.'}</p>
          <div className="sandbox-note"><Icon name="shield"/><p><strong>A safe place to test.</strong> CRM changes stay in the sandbox. This is not a live solar service.</p></div>
        </aside>

        <section className="conversation" aria-labelledby="conversation-heading">
          <div className="conversation-header"><div className="section-heading"><span className="step-number">02</span><h2 id="conversation-heading">Conversation</h2></div><div className="session-clock"><Timer startedAt={voice.startedAt}/><span>/ 03:00 max</span></div></div>
          <div className={`status-strip phase-${voice.phase}`} role="status"><span className={`status-dot ${voice.busy ? 'working' : ''}`}/><strong>{recovery ? 'Previous session found' : label}</strong><span>{recovery ? 'End the open session to start fresh.' : hint}</span></div>

          {recovery && <div className="recovery-note"><Icon name="alert"/><div><strong>Your earlier session is still open.</strong><p>A refresh can interrupt the connection without stopping the server. Use “End previous session” on the left—no server restart needed.</p></div></div>}
          {voice.error && <div className="error-note" role="alert"><Icon name="alert"/><div><strong>Let’s get you connected.</strong><p>{voice.error}</p><button className="text-button" disabled={voice.busy || voice.checking} onClick={voice.refresh}>Check server again <span aria-hidden="true">↗</span></button></div></div>}

          {voice.messages.length === 0 ? <div className="empty-conversation">
            <div className="empty-mic"><Icon name="mic" size={34}/></div>
            <p className="eyebrow">SAY HELLO TO SUNGRID</p><h3>Your voice. A useful conversation.</h3><p>Ask a solar question or walk through a test scenario.<br className="desktop-break"/> Your words and the agent’s replies will appear here.</p>
            <div className="sample-question"><span>TRY SAYING</span><p>“Does a grid-connected solar system<br className="desktop-break"/> work during a blackout?”</p></div>
          </div> : <div className="transcript" ref={log} role="log" aria-label="Conversation transcript" aria-live="polite" aria-relevant="additions">
            {voice.messages.map((message, index) => <article className={`message ${message.speaker === 'Agent' ? 'agent-message' : 'caller-message'}`} key={index}><div className="speaker-avatar">{message.speaker === 'Agent' ? <Icon name="sun" size={18}/> : 'Y'}</div><div className="message-content"><div className="message-heading"><strong>{message.speaker === 'Agent' ? 'SunGrid' : 'You'}</strong><span>{message.speaker === 'Agent' ? 'AI agent' : 'Recognized speech'}</span><time dateTime={new Date(message.time).toISOString()}>{new Date(message.time).toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'})}</time></div><p>{message.text}</p></div></article>)}
          </div>}

          <div className="conversation-footer"><Icon name="headphones"/><p><strong>Take turns, keep it natural.</strong> Wait for the full reply. Listening resumes automatically—no extra clicks.</p></div>
        </section>
      </div>
      <footer className="page-footer"><span><span className="dot"/>Local LiveKit · Cascaded voice</span><p>AI-generated voice. Recognition can change names, IDs and consent wording—check the transcript.</p><span>Recordings stay local</span></footer>
    </main>
  </div>;
}
