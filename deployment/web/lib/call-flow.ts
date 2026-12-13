// The call flow of one evaluated call: every caller and agent turn, each tool call with its arguments, result and
// time, and the scored knowledge hits behind each search_docs. The worker streams events to the page (LiveKit text
// stream, topic `relay.flow`) and, with RELAY_SAVE_SESSIONS=true, saves the whole flow plus LiveKit's session
// report as one JSON file per call. Everything here is pure, so the page, the saved-session pages and the tests
// share it.

export const FLOW_TOPIC = 'relay.flow';
export const BROWSER_FLOWS_KEY = 'relay.flows.v1';
export const MAX_BROWSER_FLOWS = 10;
const MAX_EVENTS = 2000;
export const ROOM_ID = /^relay-room-[0-9a-f-]{36}$/;

export type RetrievalHit = { id: string; score: number | null; text: string };
export type FlowEvent =
  | { seq: number; t: number; kind: 'caller'; text: string; confirmed: boolean }
  | { seq: number; t: number; kind: 'agent'; text: string; interrupted: boolean }
  | { seq: number; t: number; kind: 'tool'; name: string; arguments: unknown; result: unknown; ms: number; write: boolean;
      blocked?: string; retrieval?: { query: string; method: string; hits: RetrievalHit[] } }
  | { seq: number; t: number; kind: 'end'; reason: string; saved: unknown[] };
export type FlowKind = FlowEvent['kind'];

export type FlowDocument = {
  version: 1; id: string; mode?: string; business?: string; caller?: string | null; model?: string; promptVersion?: string;
  startedAt: string; endedAt: string | null; durationMs: number; events: FlowEvent[];
  livekit?: { usage?: unknown; close_reason?: unknown; user_turns?: unknown; duration_ms?: unknown; [key: string]: unknown };
};

const isObject = (value: unknown): value is Record<string, unknown> => !!value && typeof value === 'object' && !Array.isArray(value);
const isCount = (value: unknown): value is number => typeof value === 'number' && Number.isFinite(value) && value >= 0;
const text = (value: unknown, max = 4000) => typeof value === 'string' ? value.slice(0, max) : '';

/** One event from the worker, or null if it is not a valid call-flow event. */
export function parseFlowEvent(value: unknown): FlowEvent | null {
  if (typeof value === 'string') {
    if (value.length > 256 * 1024) return null;
    try { value = JSON.parse(value); } catch { return null; }
  }
  if (!isObject(value) || !isCount(value.seq) || !isCount(value.t)) return null;
  const { seq, t } = value;
  switch (value.kind) {
    case 'caller': return { seq, t, kind: 'caller', text: text(value.text), confirmed: value.confirmed === true };
    case 'agent': return { seq, t, kind: 'agent', text: text(value.text), interrupted: value.interrupted === true };
    case 'end': return { seq, t, kind: 'end', reason: text(value.reason, 200), saved: Array.isArray(value.saved) ? value.saved : [] };
    case 'tool': {
      if (typeof value.name !== 'string' || !value.name) return null;
      const event: FlowEvent = { seq, t, kind: 'tool', name: value.name.slice(0, 80), arguments: value.arguments ?? null,
        result: value.result ?? null, ms: isCount(value.ms) ? value.ms : 0, write: value.write === true };
      if (typeof value.blocked === 'string') event.blocked = value.blocked.slice(0, 120);
      const retrieval = value.retrieval;
      if (isObject(retrieval) && Array.isArray(retrieval.hits))
        event.retrieval = { query: text(retrieval.query, 1000), method: text(retrieval.method, 40) || 'search',
          hits: retrieval.hits.filter(isObject).map(hit => ({ id: text(hit.id, 80), score: typeof hit.score === 'number' ? hit.score : null, text: text(hit.text) })) };
      return event;
    }
    default: return null;
  }
}

/** Add an event to a list: no duplicates (by seq), kept in time order (ties by seq). */
export function mergeFlowEvent(events: FlowEvent[], event: FlowEvent): FlowEvent[] {
  if (events.some(item => item.seq === event.seq) || events.length >= MAX_EVENTS) return events;
  return [...events, event].sort((a, b) => a.t - b.t || a.seq - b.seq);
}

/** A saved session file, validated; null if it is not one. */
export function parseFlowDocument(value: unknown): FlowDocument | null {
  if (!isObject(value) || value.version !== 1 || typeof value.id !== 'string' || !ROOM_ID.test(value.id)) return null;
  if (!Array.isArray(value.events)) return null;
  let events: FlowEvent[] = [];
  for (const item of value.events) { const event = parseFlowEvent(item); if (event) events = mergeFlowEvent(events, event); }
  const optional = (key: string) => typeof value[key] === 'string' ? value[key] as string : undefined;
  return {
    version: 1, id: value.id, mode: optional('mode'), business: optional('business'),
    caller: typeof value.caller === 'string' ? value.caller : null, model: optional('model'), promptVersion: optional('promptVersion'),
    startedAt: optional('startedAt') ?? '', endedAt: optional('endedAt') ?? null,
    durationMs: isCount(value.durationMs) ? value.durationMs : (events.at(-1)?.t ?? 0), events,
    livekit: isObject(value.livekit) ? value.livekit : undefined,
  };
}

export type ToolStatus = 'ok' | 'failed' | 'blocked';
export function toolStatus(event: Extract<FlowEvent, { kind: 'tool' }>): { status: ToolStatus; error: string } {
  if (event.blocked) return { status: 'blocked', error: event.blocked };
  const result = isObject(event.result) ? event.result : {};
  if (result.success === false) return { status: 'failed', error: typeof result.error === 'string' ? result.error : 'failed' };
  return { status: 'ok', error: '' };
}

export function flowSummary(events: FlowEvent[]) {
  const tools = events.filter((event): event is Extract<FlowEvent, { kind: 'tool' }> => event.kind === 'tool');
  return {
    callerTurns: events.filter(event => event.kind === 'caller').length,
    agentTurns: events.filter(event => event.kind === 'agent').length,
    toolCalls: tools.length,
    searches: tools.filter(event => event.name === 'search_docs').length,
    writes: tools.filter(event => event.write && toolStatus(event).status === 'ok').length,
    problems: tools.filter(event => toolStatus(event).status !== 'ok').length,
  };
}

/** Milliseconds since the call started → "1:05.3". */
export function formatOffset(ms: number): string {
  const tenths = Math.floor(ms / 100);
  const minutes = Math.floor(tenths / 600);
  const seconds = ((tenths % 600) / 10).toFixed(1).padStart(4, '0');
  return `${minutes}:${seconds}`;
}

/** Token usage from LiveKit's session report, summed over models: { input, output } or null. */
export function tokenUsage(livekit: FlowDocument['livekit']): { input: number; output: number } | null {
  if (!livekit || !Array.isArray(livekit.usage)) return null;
  let input = 0, output = 0, seen = false;
  for (const entry of livekit.usage) {
    if (!isObject(entry)) continue;
    const add = (keys: string[]) => keys.reduce((sum, key) => sum + (isCount(entry[key]) ? entry[key] as number : 0), 0);
    input += add(['input_tokens', 'prompt_tokens']);
    output += add(['output_tokens', 'completion_tokens']);
    seen = true;
  }
  return seen ? { input, output } : null;
}

/** The flows this browser tab kept (sessionStorage), newest first; unreadable entries are dropped. */
export function parseBrowserFlows(raw: string | null): FlowDocument[] {
  if (!raw) return [];
  try {
    const value = JSON.parse(raw);
    return Array.isArray(value) ? value.map(parseFlowDocument).filter((doc): doc is FlowDocument => doc !== null).slice(0, MAX_BROWSER_FLOWS) : [];
  } catch { return []; }
}

export function addBrowserFlow(flows: FlowDocument[], doc: FlowDocument): FlowDocument[] {
  return [doc, ...flows.filter(item => item.id !== doc.id)].slice(0, MAX_BROWSER_FLOWS);
}

/** A flow document built in the browser from the streamed events of a call. */
export function browserDocument(id: string, info: { business: string; caller: string | null; startedAt: string; mode?: string }, events: FlowEvent[]): FlowDocument {
  const end = events.find(event => event.kind === 'end');
  return { version: 1, id, mode: info.mode ?? 'evaluated_v3_3', business: info.business, caller: info.caller, startedAt: info.startedAt,
    endedAt: null, durationMs: end?.t ?? events.at(-1)?.t ?? 0, events };
}
