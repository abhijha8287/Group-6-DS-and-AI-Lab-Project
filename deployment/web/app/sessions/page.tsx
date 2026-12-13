import type { Metadata } from 'next';
import { connection } from 'next/server';
import { listSessions, savingEnabled, sessionsDir } from '../../lib/session-store';
import { BrowserSessions, SessionsShell, SessionTable } from '../../components/session-view';

export const metadata: Metadata = { title: 'Relay: Call logs' };

export default async function Sessions() {
  await connection(); // read the folder on every request
  const saved = await listSessions(sessionsDir(process.env, process.cwd()));
  const saving = savingEnabled(process.env);
  return <SessionsShell>
    <div className="demo-hero sessions-hero">
      <p className="demo-kicker">Call logs</p>
      <h1>Every step of each call</h1>
      <p>Open a call to see what the caller and the agent said, each tool call with its arguments and result, and the facts each knowledge search found.</p>
    </div>
    <BrowserSessions exclude={saved.map(row => row.id)} />
    <section className="sessions-section">
      <h2>Saved on the server</h2>
      {saved.length ? <SessionTable rows={saved} />
        : <p className="demo-muted">{saving
          ? 'No saved calls yet. Make a call on the demo page; it appears here when the call ends.'
          : 'Server saving is off. Set RELAY_SAVE_SESSIONS=true for the worker (and for this web app, to update the page wording), then restart them.'}</p>}
    </section>
  </SessionsShell>;
}
