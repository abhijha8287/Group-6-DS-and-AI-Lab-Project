import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { runCases } from '../lib/cases-server.ts';
import { plainDetail } from '../lib/demo.ts';
import { parseSavedRecords } from '../lib/evaluated-mode.ts';
import { NEW_CALLER, parseCaseSnapshot, parseResolveRequest, RESUMABLE_CONTACTS, RESUMABLE_MODE, RESUMABLE_PERSONAS, resumableSessionRequest } from '../lib/resumable-mode.ts';
import { parseSessionRequest } from '../lib/session-server.ts';

const ROOT = path.resolve(import.meta.dirname, '../../..');

test('the resumable contacts are the resumable CRM seed contacts', () => {
  const seed = JSON.parse(readFileSync(path.join(ROOT, 'milestones/M6_deployment/resumable/crm_seed.json'), 'utf8'));
  assert.deepEqual(RESUMABLE_CONTACTS, seed.contacts.map((c: { id: string; name: string }) => ({ id: c.id, name: c.name })));
  for (const item of RESUMABLE_PERSONAS) if (item.caller) assert.ok(RESUMABLE_CONTACTS.some(c => c.id === item.caller));
  assert.equal(RESUMABLE_PERSONAS[0].caller, 'C13'); // the assignment's example caller comes first
});

test('session requests: the resumable mode needs the evaluated opt-in and a seed contact', () => {
  for (const item of RESUMABLE_PERSONAS) {
    const meta = parseSessionRequest(resumableSessionRequest(item.id, true), { evaluated: true });
    assert.deepEqual(meta, { version: 3, mode: RESUMABLE_MODE, callerContactId: item.id === NEW_CALLER ? null : item.id, maxDurationSeconds: 180 });
  }
  assert.throws(() => parseSessionRequest(resumableSessionRequest('C13', true), { evaluated: false }), /off on this server/);
  assert.throws(() => parseSessionRequest({ mode: RESUMABLE_MODE, caller: 'C99', consent: true }, { evaluated: true }), /Choose a caller/);
  assert.throws(() => parseSessionRequest({ mode: RESUMABLE_MODE, caller: 'C13', consent: false }, { evaluated: true }), /consent/);
  assert.throws(() => parseSessionRequest({ mode: RESUMABLE_MODE, caller: 'C13', consent: true, business: 'solar' }, { evaluated: true }), /Provide/);
});

test('case snapshot and saved records from the worker', () => {
  const snapshot = parseCaseSnapshot(JSON.stringify({ version: 1, verified: true, stepAtStart: 'decision_ready', case: {
    case_id: 'K01', title: 'Bill', reason_code: 'bill_in_other_name_documents', step: 'callback_active',
    facts: { property_owner: { value: 'joint', source: 'caller_confirmed' } }, missing_keys: [], staff_question: 'Which documents?',
    handoff: { id: 'H01', status: 'resolved' }, decision: { text: 'Bring the bill', documents: ['Bill', 3], callback_recommended: true },
    active_callback: { id: 'CB01', at: '2026-12-18T16:00:00+05:30' } } }));
  assert.equal(snapshot?.case?.step, 'callback_active');
  assert.deepEqual(snapshot?.case?.decision?.documents, ['Bill']);
  assert.equal(parseCaseSnapshot(JSON.stringify({ version: 1, verified: false, stepAtStart: null, case: null }))?.case, null);
  assert.equal(parseCaseSnapshot('{"version":2}'), null);
  assert.equal(parseCaseSnapshot(JSON.stringify({ version: 1, verified: true, case: { step: 'x' } })), null);

  const records = parseSavedRecords(JSON.stringify({ version: 1, records: [
    { kind: 'case', id: 'K01', contactId: 'C13', detail: 'bill_in_other_name_documents' },
    { kind: 'case_detail', id: 'K01-a', contactId: 'C13', detail: 'bill_holder_relationship: spouse' },
    { kind: 'callback_moved', id: 'CB02', contactId: 'C13', detail: '2026-12-18T15:00:00+05:30 · 2026-12-18T16:00:00+05:30' },
    { kind: 'callback_cancelled', id: 'CB02', contactId: 'C13', detail: '2026-12-18T16:00:00+05:30' },
  ] }));
  assert.ok(records);
  assert.deepEqual(records.map(plainDetail), ['Electricity bill in another person’s name', 'Bill holder relationship: spouse',
    '18 Dec 2026, 3:00 pm → 18 Dec 2026, 4:00 pm', '18 Dec 2026, 4:00 pm']);
});

test('staff decisions are checked before they reach the store', () => {
  const ok = parseResolveRequest({ handoff: 'H01', staff_id: ' ST01 ', text: ' Bring the bill ', documents: ['Bill', ' '], expected_version: 4 });
  assert.deepEqual(ok, { handoff: 'H01', staff_id: 'ST01', text: 'Bring the bill', documents: ['Bill'], callback_recommended: false, expected_version: 4 });
  assert.throws(() => parseResolveRequest({ handoff: '../x', staff_id: 'S', text: 't', documents: [] }), /Unknown handoff/);
  assert.throws(() => parseResolveRequest({ handoff: 'H01', staff_id: '', text: 't', documents: [] }), /staff ID/);
  assert.throws(() => parseResolveRequest({ handoff: 'H01', staff_id: 'S', text: '', documents: [] }), /decision/);
  assert.throws(() => parseResolveRequest({ handoff: 'H01', staff_id: 'S', text: 't', documents: 'Bill' }), /documents/);
});

test('the cases bridge runs the Python store (overview, unknown handoff, reset)', async () => {
  const dir = mkdtempSync(path.join(tmpdir(), 'relay-cases-'));
  const env = { ...process.env, RELAY_CASES_DB: path.join(dir, 'cases.sqlite') };
  const cwd = path.join(ROOT, 'deployment/web');
  try {
    const overview = await runCases(['overview'], undefined, env, cwd);
    assert.ok(overview.ok, JSON.stringify(overview));
    if (overview.ok) assert.deepEqual((overview.data.callbacks as { id: string }[]).map(c => c.id), ['CB00']);
    const missing = await runCases(['resolve'], { handoff: 'H77', staff_id: 'S', text: 'x', documents: [] }, env, cwd);
    assert.deepEqual(missing, { ok: false, error: 'unknown_handoff', status: 404 });
    const reset = await runCases(['reset'], undefined, env, cwd);
    assert.deepEqual(reset, { ok: true, data: { reset: true } });
  } finally { rmSync(dir, { recursive: true, force: true }); }
});
