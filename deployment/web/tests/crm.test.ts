import { test } from 'node:test';
import assert from 'node:assert/strict';
import { crmDiff, customContacts, parseCreateContact, parseCrmState, parseDecision, pendingBookings, type CrmState } from '../lib/crm.ts';
import { customPersona, demoSessionRequest, TEST_SCRIPT } from '../lib/demo.ts';
import { evaluatedMetadata, needsCrmLookup } from '../lib/evaluated-mode.ts';
import { parseSessionRequest } from '../lib/session-server.ts';

const before = parseCrmState({
  business: 'dental', name: 'BrightSmile Dental Studio', persisted: false, updatedAt: null, seedContactIds: ['C01', 'C02'],
  contacts: [{ id: 'C01', name: 'Anvi Demo', status: 'new' }, { id: 'C02', name: 'Kiran Demo', status: 'new' }],
  appointments: [], callbacks: [{ id: 'CB00', at: '2026-11-03T11:00:00+05:30' }], handoffs: [],
}) as CrmState;

test('the CRM state parses strictly', () => {
  assert.equal(before.contacts.length, 2);
  assert.equal(parseCrmState({ business: 'dental', name: 'x', contacts: [{ name: 'no id' }] }), null);
  assert.equal(parseCrmState(null), null);
});

test('call history and registration fields come through the state', () => {
  const state = parseCrmState({ ...before, profileFields: { visit_mode: ['in_clinic', 'video'], pincode: 'pincode', budget_inr: [1000, 5000], bad: { x: 1 } },
    calls: [{ id: 'relay-room-1', contactId: 'C01', startedAt: '2026-12-15T22:00:00+05:30', durationMs: 60000, callerSaid: ['Hi', 3], agentSaid: ['Bye'], saved: [{ kind: 'callback', detail: 'x' }] }] });
  assert.deepEqual(Object.keys(state!.profileFields), ['visit_mode', 'pincode', 'budget_inr']);
  assert.deepEqual(state!.calls[0].callerSaid, ['Hi']);
  assert.equal(state!.calls[0].saved[0].kind, 'callback');
  assert.ok(customPersona('dental', { id: 'C13', name: 'P', visit_mode: 'video', history: ['… (custom caller) …'] }).story.includes('visit video'));
});

test('the before/after diff lists added and changed records only', () => {
  const after = structuredClone(before);
  after.appointments.push({ id: 'AP01', contact_id: 'C01', at: '2026-11-23T15:40:00+05:30', visit_mode: 'in_clinic', status: 'requested' });
  after.contacts[0] = { ...after.contacts[0], status: 'appointment_requested' };
  const changes = crmDiff(before, after);
  assert.deepEqual(changes.map(c => [c.collection, c.id, c.change]), [['contacts', 'C01', 'changed'], ['appointments', 'AP01', 'added']]);
  assert.deepEqual(changes[0].fields, ['status']);
  assert.deepEqual(crmDiff(before, structuredClone(before)), []);
  assert.deepEqual(crmDiff(null, after), []);
});

test('custom callers are the non-seed contacts and can start a call once the CRM confirms them', () => {
  const state = structuredClone(before);
  state.contacts.push({ id: 'C13', name: 'Priya Test', history: ['Profile created on the Relay demo page (custom caller); …'] });
  const custom = customContacts(state).map(contact => customPersona('dental', contact));
  assert.deepEqual(custom.map(p => [p.id, p.caller, p.title]), [['C13', 'C13', 'Priya Test']]);
  const body = demoSessionRequest('dental', 'C13', true, custom);
  assert.deepEqual(body, { mode: 'evaluated_v3_3', business: 'dental', caller: 'C13', consent: true });
  assert.ok(needsCrmLookup('dental', 'C13'));
  assert.ok(!needsCrmLookup('dental', 'C01'));
  assert.throws(() => parseSessionRequest(body, { evaluated: true }));
  assert.deepEqual(parseSessionRequest(body, { evaluated: true, customCallers: ['C13'] }), evaluatedMetadata('dental', 'C13', ['C13']));
  assert.throws(() => evaluatedMetadata('dental', 'X13', ['X13']));
  assert.throws(() => demoSessionRequest('dental', 'C13', true));
});

test('the caller form accepts only made-up example.invalid emails', () => {
  assert.deepEqual(parseCreateContact({ business: 'solar', name: ' Priya ', email: 'Priya@Example.invalid' }),
    { business: 'solar', name: 'Priya', email: 'priya@example.invalid', profile: {} });
  assert.deepEqual(parseCreateContact({ business: 'dental', name: 'P', email: 'p@example.invalid', profile: { visit_mode: 'video', requested_service: '' } }).profile,
    { visit_mode: 'video' });
  assert.throws(() => parseCreateContact({ business: 'solar', name: 'P', email: 'p@example.invalid', profile: { 'Bad Key': 'x' } }));
  assert.throws(() => parseCreateContact({ business: 'solar', name: 'P', email: 'p@example.invalid', profile: { monthly_bill_inr: 1.5 } }));
  for (const bad of [{ business: 'solar', name: '', email: 'a@example.invalid' }, { business: 'solar', name: 'A', email: 'a@gmail.com' },
    { business: 'bank', name: 'A', email: 'a@example.invalid' }])
    assert.throws(() => parseCreateContact(bad));
});

test('the test script covers writes, the two-call handoff and refusals', () => {
  assert.deepEqual(TEST_SCRIPT.map(group => group.heading), ['Saving to the CRM', 'Remembering earlier calls', 'Handoff to staff across two calls', 'Things it must refuse']);
  const text = JSON.stringify(TEST_SCRIPT);
  for (const needle of ['SunGrid', 'BrightSmile', 'Meera', 'Staff page', 'Prompt injection', 'Out of scope', 'What did I talk about last time?', 'Register a new identity'])
    assert.ok(text.includes(needle), needle);
  for (const group of TEST_SCRIPT) for (const item of group.cases) assert.ok(item.say && item.expect && item.where);
});

test('staff decisions: only requested appointments and callbacks, checked before Python', () => {
  const body = { business: 'dental', collection: 'appointments', id: 'AP01', decision: 'confirmed', note: ' Arrive early ', staff_id: 'ST01' };
  assert.deepEqual(parseDecision(body), { ...body, note: 'Arrive early' });
  for (const bad of [{ ...body, collection: 'contacts' }, { ...body, id: 'C01' }, { ...body, decision: 'maybe' }, { ...body, staff_id: ' ' }, { ...body, note: 'x'.repeat(301) }])
    assert.throws(() => parseDecision(bad));
  const state = structuredClone(before);
  state.appointments.push({ id: 'AP02', at: '2026-11-24T10:00:00+05:30', status: 'requested' }, { id: 'AP01', at: '2026-11-23T10:00:00+05:30', status: 'requested' });
  state.callbacks.push({ id: 'CB01', at: '2026-11-23T12:00:00+05:30', status: 'confirmed' });
  const now = Date.parse('2026-11-20T00:00:00+05:30');
  assert.deepEqual(pendingBookings(state, now).map(item => item.record.id), ['AP01', 'AP02']);  // seed CB00 (3 Nov) is past
  assert.deepEqual(pendingBookings(state, Date.parse('2026-11-23T11:00:00+05:30')).map(item => item.record.id), ['AP02']);
});
