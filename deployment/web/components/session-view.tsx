'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { ArrowLeft, AudioLines, FolderOpen, History, UserCog } from 'lucide-react';
import { BROWSER_FLOWS_KEY, flowSummary, formatOffset, parseBrowserFlows, tokenUsage, type FlowDocument } from '../lib/call-flow';
import { callerLabel, EVALUATED_NAMES, isDemoBusiness } from '../lib/evaluated-mode';
import { RESUMABLE_MODE, resumableCallerLabel } from '../lib/resumable-mode';
import CallFlow from './call-flow';

export function SessionsShell({ children }: { children: React.ReactNode }) {
  return <div className="demo-shell">
    <header className="demo-topbar">
      <a className="wordmark" href="/" aria-label="Relay home"><span className="brand-symbol"><AudioLines size={23} strokeWidth={2.5} /></span>relay<span className="brand-period">.</span></a>
      <nav className="demo-nav">
        <a className="demo-advanced" href="/resumable"><FolderOpen size={15} />Resumable enquiries</a>
        <a className="demo-advanced" href="/staff"><UserCog size={15} />Staff</a>
        <a className="demo-advanced" href="/sessions"><History size={15} />Call logs</a>
        <a className="demo-advanced" href="/">Try the demo</a>
      </nav>
    </header>
    <main className="demo-main sessions-main">{children}</main>
  </div>;
}

export function businessName(business: string | undefined) {
  return business && isDemoBusiness(business) ? EVALUATED_NAMES[business] : business || 'Unknown business';
}

export function callerName(business: string | undefined, caller: string | null | undefined, mode?: string) {
  // Resumable calls use their own seed contacts (C13 Meera, C14 Arjun are not in the evaluated CRM).
  if (mode === RESUMABLE_MODE) return resumableCallerLabel(caller ?? null);
  return business && isDemoBusiness(business) ? callerLabel(business, caller ?? null) : caller ?? 'Unconfirmed caller';
}

const AGENTS: Record<string, string> = { evaluated_v3_3: 'Evaluated v3.3', [RESUMABLE_MODE]: 'Resumable enquiries' };
export function agentName(mode: string | undefined) {
  return mode ? AGENTS[mode] ?? mode : '—';
}

/** A time in the viewer's locale and time zone. Formatted after hydration, so the server's (UTC) text never mismatches. */
export function When({ iso }: { iso: string }) {
  const [text, setText] = useState(() => iso ? iso.replace('T', ' ').slice(0, 19) + ' UTC' : 'Unknown time');
  useEffect(() => {
    const date = new Date(iso);
    if (!Number.isNaN(date.getTime())) setText(date.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'medium' }));
  }, [iso]);
  return <time dateTime={iso}>{text}</time>;
}

/** One call's header (business, caller, model, timing, tokens) and its full flow. */
export function SessionView({ doc, source }: { doc: FlowDocument; source: 'server' | 'browser' }) {
  const usage = tokenUsage(doc.livekit);
  const summary = flowSummary(doc.events);
  return <>
    <Link className="sessions-back" href="/sessions"><ArrowLeft size={15} />All calls</Link>
    <div className="demo-hero sessions-hero">
      <p className="demo-kicker">Call flow</p>
      <h1>{businessName(doc.business)}</h1>
      <p>{callerName(doc.business, doc.caller, doc.mode)} · <When iso={doc.startedAt} /></p>
    </div>
    <dl className="session-facts">
      <div><dt>Length</dt><dd>{formatOffset(doc.durationMs)}</dd></div>
      <div><dt>Agent</dt><dd>{agentName(doc.mode)}{doc.promptVersion ? ` (prompt ${doc.promptVersion})` : ''}</dd></div>
      <div><dt>Model</dt><dd>{doc.model ? <code>{doc.model}</code> : '—'}</dd></div>
      <div><dt>Tokens (LiveKit report)</dt><dd>{usage ? `${usage.input.toLocaleString()} in · ${usage.output.toLocaleString()} out` : '—'}</dd></div>
      <div><dt>Kept</dt><dd>{source === 'server' ? 'Saved on the server' : 'This browser tab only'}</dd></div>
      <div><dt>Room</dt><dd><code className="session-id">{doc.id}</code></dd></div>
    </dl>
    <section className="demo-panel">
      <CallFlow events={doc.events} />
      {summary.toolCalls === 0 && doc.events.length > 0 && <p className="demo-muted demo-small">The agent used no tools in this call.</p>}
    </section>
    {doc.livekit && <details className="demo-panel flow-raw session-raw"><summary>LiveKit session report (raw)</summary><pre>{JSON.stringify(doc.livekit, null, 2)}</pre></details>}
  </>;
}

/** A call kept only in this browser tab (sessionStorage). */
export function BrowserSession({ id }: { id: string }) {
  const [doc, setDoc] = useState<FlowDocument | null | undefined>(undefined);
  useEffect(() => {
    let flows: FlowDocument[] = [];
    try { flows = parseBrowserFlows(sessionStorage.getItem(BROWSER_FLOWS_KEY)); } catch { /* storage blocked */ }
    setDoc(flows.find(item => item.id === id) ?? null);
  }, [id]);
  if (doc === undefined) return <p className="demo-muted">Loading…</p>;
  if (doc === null) return <>
    <Link className="sessions-back" href="/sessions"><ArrowLeft size={15} />All calls</Link>
    <div className="demo-off" role="status"><h3>This call isn’t available</h3><p>It wasn’t saved on the server, and this browser tab doesn’t have it. Calls are saved on the server only when <code>RELAY_SAVE_SESSIONS=true</code> is set for the worker.</p></div>
  </>;
  return <SessionView doc={doc} source="browser" />;
}

/** Calls this browser tab kept that the server list doesn't already show. */
export function BrowserSessions({ exclude }: { exclude: string[] }) {
  const [flows, setFlows] = useState<FlowDocument[]>([]);
  useEffect(() => {
    try { setFlows(parseBrowserFlows(sessionStorage.getItem(BROWSER_FLOWS_KEY)).filter(doc => !exclude.includes(doc.id))); } catch { /* storage blocked */ }
  }, [exclude]);
  if (!flows.length) return null;
  return <section className="sessions-section">
    <h2>This browser tab</h2>
    <p className="demo-muted demo-small">Calls you made in this tab. They disappear when you close it.</p>
    <SessionTable rows={flows.map(doc => ({ id: doc.id, mode: doc.mode, business: doc.business ?? '', caller: doc.caller ?? null, startedAt: doc.startedAt, durationMs: doc.durationMs, ...flowSummary(doc.events) }))} />
  </section>;
}

export type Row = { id: string; mode?: string; business: string; caller: string | null; startedAt: string; durationMs: number } & ReturnType<typeof flowSummary>;

export function SessionTable({ rows }: { rows: Row[] }) {
  return <div className="sessions-table-wrap"><table className="sessions-table">
    <thead><tr><th scope="col">Started</th><th scope="col">Business</th><th scope="col">Caller</th><th scope="col">Length</th><th scope="col">Turns</th><th scope="col">Tool calls</th><th scope="col">Searches</th><th scope="col">Saved</th><th scope="col">Failed or blocked</th></tr></thead>
    <tbody>{rows.map(row => <tr key={row.id}>
      <td><Link href={`/sessions/${row.id}`}><When iso={row.startedAt} /></Link></td>
      <td>{businessName(row.business)}</td>
      <td>{callerName(row.business, row.caller, row.mode)}</td>
      <td>{formatOffset(row.durationMs)}</td>
      <td>{row.callerTurns + row.agentTurns}</td>
      <td>{row.toolCalls}</td>
      <td>{row.searches}</td>
      <td>{row.writes}</td>
      <td className={row.problems ? 'warn' : ''}>{row.problems}</td>
    </tr>)}</tbody>
  </table></div>;
}
