import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { RESUMABLE_MODE, resumableCallerLabel } from '../lib/resumable-mode.ts';
import { addBrowserFlow, browserDocument, flowSummary, formatOffset, MAX_BROWSER_FLOWS, mergeFlowEvent, parseBrowserFlows, parseFlowDocument, parseFlowEvent, tokenUsage, toolStatus, type FlowEvent } from '../lib/call-flow.ts';
import { listSessions, readSession, savingEnabled, sessionsDir } from '../lib/session-store.ts';

const ROOM = 'relay-room-00000000-0000-4000-8000-000000000000';
const OTHER = 'relay-room-11111111-1111-4111-8111-111111111111';
// The shapes the worker sends (deployment/relay_evaluated.py CallFlow).
const EVENTS = [
  { seq: 1, t: 0, kind: 'agent', text: 'Hello, SunGrid here.', interrupted: false },
  { seq: 2, t: 4100, kind: 'caller', text: 'Do panels work in a power cut?', confirmed: false },
  { seq: 3, t: 5200, kind: 'tool', name: 'search_docs', arguments: { query: 'power cut' }, result: { success: true, results: [{ id: 'F3', text: 'Grid-tied…' }] },
    ms: 2, write: false, retrieval: { query: 'power cut', method: 'BM25', hits: [{ id: 'F3', score: 4.2, text: 'Grid-tied…' }] } },
  { seq: 4, t: 9000, kind: 'tool', name: 'find_lead', arguments: { email: 'x@example.invalid' }, result: { success: false, error: 'argument_not_from_conversation' },
    ms: 0, write: false, blocked: 'argument_not_from_conversation' },
  { seq: 5, t: 9500, kind: 'tool', name: 'schedule_callback', arguments: { at: '2026-11-03T11:00:00+05:30' }, result: { success: false, error: 'caller_confirmation_missing' }, ms: 1, write: true },
  { seq: 6, t: 12000, kind: 'caller', text: 'Yes please.', confirmed: true },
  { seq: 7, t: 12500, kind: 'tool', name: 'schedule_callback', arguments: { at: '2026-11-03T11:00:00+05:30' }, result: { success: true, id: 'CB01' }, ms: 1, write: true },
  { seq: 8, t: 20000, kind: 'end', reason: 'caller left', saved: [{ kind: 'callback' }] },
];

test('worker events parse, and junk is rejected', () => {
  const parsed = EVENTS.map(event => parseFlowEvent(JSON.stringify(event)));
  assert.ok(parsed.every(Boolean));
  const search = parsed[2] as Extract<FlowEvent, { kind: 'tool' }>;
  assert.deepEqual(search.retrieval?.hits, [{ id: 'F3', score: 4.2, text: 'Grid-tied…' }]);
  for (const bad of [null, 'not json', '{}', { seq: 1, t: 0, kind: 'nope' }, { seq: -1, t: 0, kind: 'agent', text: '' }, { seq: 1, t: 0, kind: 'tool', name: '' }])
    assert.equal(parseFlowEvent(bad), null);
});

test('events merge without duplicates, in time order', () => {
  let list: FlowEvent[] = [];
  for (const event of [...EVENTS].reverse()) list = mergeFlowEvent(list, parseFlowEvent(event)!);
  list = mergeFlowEvent(list, parseFlowEvent(EVENTS[0])!);
  assert.deepEqual(list.map(event => event.seq), [1, 2, 3, 4, 5, 6, 7, 8]);
});

test('tool status, summary and formatting', () => {
  const list = EVENTS.map(event => parseFlowEvent(event)!);
  const tools = list.filter((event): event is Extract<FlowEvent, { kind: 'tool' }> => event.kind === 'tool');
  assert.deepEqual(tools.map(event => toolStatus(event).status), ['ok', 'blocked', 'failed', 'ok']);
  assert.equal(toolStatus(tools[2]).error, 'caller_confirmation_missing');
  assert.deepEqual(flowSummary(list), { callerTurns: 2, agentTurns: 1, toolCalls: 4, searches: 1, writes: 1, problems: 2 });
  assert.equal(formatOffset(0), '0:00.0');
  assert.equal(formatOffset(65_340), '1:05.3');
  assert.equal(tokenUsage({ usage: [{ input_tokens: 100, output_tokens: 20 }, { input_tokens: 5 }] })?.input, 105);
  assert.equal(tokenUsage(undefined), null);
});

test('saved documents are validated, including the room id', () => {
  const doc = parseFlowDocument({ version: 1, id: ROOM, business: 'solar', caller: 'C01', startedAt: '2026-12-13T10:00:00.000Z', endedAt: null, durationMs: 20000, events: EVENTS, livekit: { usage: [] } });
  assert.equal(doc?.events.length, 8);
  assert.equal(doc?.caller, 'C01');
  assert.equal(parseFlowDocument({ version: 1, id: '../etc/passwd', events: [] }), null);
  assert.equal(parseFlowDocument({ version: 2, id: ROOM, events: [] }), null);
});

test('browser-kept flows: newest first, de-duplicated, capped', () => {
  const doc = (id: string) => browserDocument(id, { business: 'solar', caller: null, startedAt: '2026-12-13T10:00:00.000Z' }, EVENTS.map(event => parseFlowEvent(event)!));
  let flows = addBrowserFlow([], doc(ROOM));
  flows = addBrowserFlow(flows, doc(OTHER));
  flows = addBrowserFlow(flows, doc(ROOM));
  assert.deepEqual(flows.map(item => item.id), [ROOM, OTHER]);
  assert.equal(doc(ROOM).durationMs, 20000);
  assert.deepEqual(parseBrowserFlows(JSON.stringify(flows)).map(item => item.id), [ROOM, OTHER]);
  assert.deepEqual(parseBrowserFlows('garbage'), []);
  const many = Array.from({ length: 15 }, (_, i) => doc(`relay-room-${String(i).padStart(8, '0')}-0000-4000-8000-000000000000`));
  assert.equal(many.reduce(addBrowserFlow, [] as ReturnType<typeof doc>[]).length, MAX_BROWSER_FLOWS);
});

test('browser-kept flows keep the agent mode of the call (resumable calls are not labelled evaluated)', () => {
  const info = { business: 'solar', caller: 'C13', startedAt: '2026-12-13T10:00:00.000Z' };
  assert.equal(browserDocument(ROOM, info, []).mode, 'evaluated_v3_3');
  const resumable = browserDocument(ROOM, { ...info, mode: RESUMABLE_MODE }, []);
  assert.equal(resumable.mode, RESUMABLE_MODE);
  assert.equal(parseBrowserFlows(JSON.stringify([resumable]))[0].mode, RESUMABLE_MODE);
  assert.equal(resumableCallerLabel('C13'), 'Confirmed: Meera Demo (C13)');
});

test('session store lists and reads saved files, newest first, ignoring anything else', async () => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'relay-sessions-'));
  try {
    const file = (id: string, startedAt: string) => writeFile(path.join(dir, `${id}.json`), JSON.stringify({ version: 1, id, business: 'dental', caller: null, startedAt, endedAt: null, durationMs: 1, events: EVENTS }));
    await file(ROOM, '2026-12-13T09:00:00.000Z');
    await file(OTHER, '2026-12-13T11:00:00.000Z');
    await writeFile(path.join(dir, 'notes.json'), '{}');
    await writeFile(path.join(dir, 'relay-room-22222222-2222-4222-8222-222222222222.json'), 'broken');
    const rows = await listSessions(dir);
    assert.deepEqual(rows.map(row => row.id), [OTHER, ROOM]);
    assert.equal(rows[0].toolCalls, 4);
    assert.equal((await readSession(dir, ROOM))?.business, 'dental');
    assert.equal(await readSession(dir, '../secret'), null);
    assert.deepEqual(await listSessions(path.join(dir, 'missing')), []);
  } finally { await rm(dir, { recursive: true, force: true }); }
  assert.equal(sessionsDir({}, '/repo/deployment/web'), '/repo/recordings/relay-sessions');
  assert.equal(sessionsDir({ RELAY_SESSIONS_DIR: '/data/s' }, '/x'), '/data/s');
  assert.equal(savingEnabled({ RELAY_SAVE_SESSIONS: 'true' }), true);
  assert.equal(savingEnabled({}), false);
});
