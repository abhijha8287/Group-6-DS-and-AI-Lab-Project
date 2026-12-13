'use client';

import { useState } from 'react';
import { Bot, CircleSlash, Flag, Search, ShieldAlert, User, Wrench } from 'lucide-react';
import { flowSummary, formatOffset, toolStatus, type FlowEvent } from '../lib/call-flow';

type ToolEvent = Extract<FlowEvent, { kind: 'tool' }>;
const FILTERS = [['speech', 'Speech'], ['tools', 'Tool calls'], ['knowledge', 'Knowledge searches']] as const;
type Filter = typeof FILTERS[number][0];

/** The whole flow of one call as a timeline: speech, tool calls (arguments, results, timing) and knowledge hits. */
export default function CallFlow({ events, live = false }: { events: FlowEvent[]; live?: boolean }) {
  const [shown, setShown] = useState<Record<Filter, boolean>>({ speech: true, tools: true, knowledge: true });
  const summary = flowSummary(events);
  const visible = events.filter(event => event.kind === 'end'
    || (event.kind === 'tool' ? (event.name === 'search_docs' ? shown.knowledge : shown.tools) : shown.speech));

  return <div className="flow">
    <dl className="flow-summary">
      <div><dt>Caller turns</dt><dd>{summary.callerTurns}</dd></div>
      <div><dt>Agent turns</dt><dd>{summary.agentTurns}</dd></div>
      <div><dt>Tool calls</dt><dd>{summary.toolCalls}</dd></div>
      <div><dt>Knowledge searches</dt><dd>{summary.searches}</dd></div>
      <div><dt>Saved writes</dt><dd>{summary.writes}</dd></div>
      <div className={summary.problems ? 'warn' : ''}><dt>Failed or blocked</dt><dd>{summary.problems}</dd></div>
    </dl>
    <div className="flow-filters" role="group" aria-label="Show in the timeline">
      {FILTERS.map(([key, label]) => <button key={key} type="button" aria-pressed={shown[key]} className={shown[key] ? 'on' : ''}
        onClick={() => setShown(value => ({ ...value, [key]: !value[key] }))}>{label}</button>)}
    </div>
    {visible.length ? <ol className="flow-list" aria-live={live ? 'polite' : undefined}>{visible.map(event => <FlowItem key={event.seq} event={event} />)}</ol>
      : <p className="flow-empty">{events.length ? 'Nothing matches the filters.' : live ? 'Waiting for the first step of the call…' : 'No steps were recorded for this call.'}</p>}
  </div>;
}

function FlowItem({ event }: { event: FlowEvent }) {
  const time = <time className="flow-time">{formatOffset(event.t)}</time>;
  switch (event.kind) {
    case 'caller': return <li className="flow-item caller">{time}<span className="flow-marker"><User size={14} /></span><div className="flow-body">
      <div className="flow-head"><strong>Caller</strong>{event.confirmed && <span className="flow-chip ok" title="The confirmation gate counted this as a yes to the agent's last question">Counted as a yes</span>}</div>
      <p>{event.text}</p></div></li>;
    case 'agent': return <li className="flow-item agent">{time}<span className="flow-marker"><Bot size={14} /></span><div className="flow-body">
      <div className="flow-head"><strong>Agent</strong>{event.interrupted && <span className="flow-chip">Interrupted</span>}</div>
      <p>{event.text}</p></div></li>;
    case 'end': return <li className="flow-item end">{time}<span className="flow-marker"><Flag size={14} /></span><div className="flow-body">
      <div className="flow-head"><strong>Call ended</strong><span className="flow-muted">{event.reason}</span></div>
      <p className="flow-muted">{event.saved.length ? `${event.saved.length} record${event.saved.length === 1 ? '' : 's'} saved to the demo CRM.` : 'Nothing was saved to the demo CRM.'}</p></div></li>;
    case 'tool': return <ToolItem event={event} time={time} />;
  }
}

function ToolItem({ event, time }: { event: ToolEvent; time: React.ReactNode }) {
  const { status, error } = toolStatus(event);
  const search = event.retrieval;
  const Icon = search ? Search : status === 'blocked' ? ShieldAlert : status === 'failed' ? CircleSlash : Wrench;
  return <li className={`flow-item tool ${status}`}>{time}<span className="flow-marker"><Icon size={14} /></span><div className="flow-body">
    <div className="flow-head">
      <code className="flow-tool">{event.name}</code>
      {status === 'ok' ? <span className="flow-chip ok">OK</span>
        : status === 'blocked' ? <span className="flow-chip bad" title="Refused by the provenance guard before reaching the CRM">Blocked: {error}</span>
        : <span className="flow-chip bad">Failed: {error}</span>}
      {event.write && <span className="flow-chip">CRM write</span>}
      <span className="flow-muted">{event.ms} ms</span>
    </div>
    <Arguments value={event.arguments} />
    {search && <div className="flow-rag">
      <p className="flow-rag-title">{search.method} search for “{search.query}” · top {search.hits.length}</p>
      {search.hits.length ? <ol>{search.hits.map((hit, i) => <li key={`${hit.id}-${i}`}>
        <div><code>{hit.id}</code>{hit.score !== null && <span className="flow-score">score {hit.score.toFixed(2)}</span>}</div>
        <p>{hit.text}</p>
      </li>)}</ol> : <p className="flow-muted">No matching facts.</p>}
    </div>}
    <details className="flow-raw"><summary>Result sent to the agent</summary><pre>{JSON.stringify(event.result, null, 2)}</pre></details>
  </div></li>;
}

function Arguments({ value }: { value: unknown }) {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return value == null ? null : <pre className="flow-args">{JSON.stringify(value)}</pre>;
  const entries = Object.entries(value as Record<string, unknown>);
  if (!entries.length) return <p className="flow-muted flow-small">No arguments</p>;
  return <dl className="flow-args">{entries.map(([key, item]) => <div key={key}><dt>{key}</dt><dd>{typeof item === 'string' ? item : JSON.stringify(item)}</dd></div>)}</dl>;
}
