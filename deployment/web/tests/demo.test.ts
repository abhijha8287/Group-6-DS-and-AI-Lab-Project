import { test } from 'node:test';
import assert from 'node:assert/strict';
import { BUSINESS_PRESETS } from '../lib/business-presets.ts';
import { DEMO_BUSINESSES, demoSessionRequest, demoStatus, NEW_CALLER, persona, personas, plainDetail, plainTime } from '../lib/demo.ts';
import { EVALUATED_BUSINESSES, EVALUATED_CALLERS, evaluatedMetadata, type DemoBusiness } from '../lib/evaluated-mode.ts';
import { parseSessionRequest } from '../lib/session-server.ts';

test('demo businesses are the three evaluated presets, with their real names', () => {
  assert.deepEqual(DEMO_BUSINESSES.map(item => item.id), [...EVALUATED_BUSINESSES]);
  for (const item of DEMO_BUSINESSES) {
    assert.equal(item.name, BUSINESS_PRESETS.find(preset => preset.id === item.id)?.businessName);
    assert.ok(item.description.length > 10 && item.description.length < 90);
  }
  assert.equal(DEMO_BUSINESSES[0].name, 'SunGrid Rooftop Solar');
});

test('each business offers four returning customers from its seed contacts, then a new caller', () => {
  for (const business of EVALUATED_BUSINESSES) {
    const list = personas(business);
    assert.equal(list.length, 5);
    assert.equal(new Set(list.map(item => item.id)).size, list.length);
    const last = list.at(-1)!;
    assert.deepEqual([last.id, last.caller, last.title], [NEW_CALLER, null, 'New caller']);
    for (const item of list.slice(0, -1)) {
      const contact = EVALUATED_CALLERS[business].find(c => c.id === item.caller);
      assert.ok(contact, `${business}/${item.id}`);
      assert.equal(item.id, item.caller);
      assert.equal(`${item.title} Demo`, contact.name);
      assert.ok(item.story.length > 20 && item.story.length <= 100, item.story);
    }
    // Same-name seed contacts (the two Kirans / Ravis) must not both appear, or the cards would look identical.
    assert.equal(new Set(list.map(item => item.title)).size, list.length);
  }
  assert.deepEqual(personas('solar').map(item => item.title), ['Anika', 'Kiran', 'Pranav', 'Samar', 'New caller']);
  assert.equal(persona('dental', 'C08')?.title, 'Pia');
  assert.equal(persona('dental', 'C99'), undefined);
});

test('the session request is always the evaluated v3.3 mode and passes the server parser', () => {
  for (const business of EVALUATED_BUSINESSES) for (const item of personas(business)) {
    const body = demoSessionRequest(business, item.id, true);
    assert.deepEqual(Object.keys(body).sort(), ['business', 'caller', 'consent', 'mode']);
    assert.equal(body.mode, 'evaluated_v3_3');
    assert.equal(body.caller, item.caller);
    assert.deepEqual(parseSessionRequest(JSON.parse(JSON.stringify(body)), { evaluated: true }), evaluatedMetadata(business, item.caller));
    assert.throws(() => parseSessionRequest(body, { evaluated: false }));
  }
  assert.throws(() => parseSessionRequest(demoSessionRequest('solar', NEW_CALLER, false), { evaluated: true }));
  assert.throws(() => demoSessionRequest('solar', 'C99', true));
});

test('demo status: ready only when voice, configuration and the evaluated mode are all on', () => {
  assert.equal(demoStatus(null), 'checking');
  assert.equal(demoStatus(null, true), 'unreachable');
  assert.equal(demoStatus({ enabled: true, configured: true, evaluated: true }), 'ready');
  for (const off of [{ enabled: true, configured: true, evaluated: false }, { enabled: true, configured: true },
    { enabled: false, configured: true, evaluated: true }, { enabled: true, configured: false, evaluated: true }, {}])
    assert.equal(demoStatus(off), 'off');
});

test('things to try: a few short, plain phrases per persona', () => {
  const technical = /\b(tool|crm|api|lead|handoff|livekit|openai|realtime|worker|v3|cascade|whisper|C\d\d)\b|_/i;
  for (const business of EVALUATED_BUSINESSES) for (const item of personas(business)) {
    assert.ok(item.suggestions.length >= 3 && item.suggestions.length <= 5, `${business}/${item.id}`);
    for (const phrase of [...item.suggestions, item.story]) {
      assert.match(phrase, /^[A-Z]/);
      assert.ok(phrase.length <= 90 || phrase === item.story, phrase);
      assert.doesNotMatch(phrase, technical, phrase);
    }
  }
  const all = (business: DemoBusiness, returning: boolean) =>
    personas(business).filter(item => (item.id !== NEW_CALLER) === returning).flatMap(item => item.suggestions);
  // Writes to an existing record need a known caller; a new caller only gets questions and a new enquiry.
  for (const business of EVALUATED_BUSINESSES) {
    assert.ok(all(business, true).some(phrase => /stop contacting/.test(phrase)));
    assert.ok(!all(business, false).some(phrase => /stop contacting|callback|staff member|dentist/.test(phrase)));
    assert.ok(all(business, false).some(phrase => /new enquiry|leave your name/i.test(phrase)));
  }
  // Relay harness relay_h2: the demo calendar has free slots, so returning customers can book (solar and
  // furniture callbacks, dental appointments).
  const books = (business: DemoBusiness) => all(business, true).some(phrase => /callback|Book an? /.test(phrase));
  assert.deepEqual(EVALUATED_BUSINESSES.filter(books), [...EVALUATED_BUSINESSES]);
  assert.ok(persona('dental', 'C01')?.suggestions.includes('Book an in-clinic consultation next Monday at 4 pm'));
  assert.ok(persona('solar', 'C01')?.suggestions.includes('Ask for a callback tomorrow at 11 am'));
  assert.ok(persona('dental', 'C08')?.suggestions.includes('Ask what treatment you should get'));
  assert.ok(persona('furniture', 'C07')?.suggestions.includes('Ask to return a custom-made kitchen worktop'));
});

test('saved records are described in everyday words', () => {
  assert.equal(plainTime('2026-11-03T11:00:00+05:30'), '3 Nov 2026, 11:00 am');
  assert.equal(plainTime('2026-11-03T17:30:00+05:30'), '3 Nov 2026, 5:30 pm');
  assert.equal(plainTime('2026-11-03T12:00:00+05:30'), '3 Nov 2026, 12:00 pm');
  assert.equal(plainTime('soon'), 'soon');
  const record = (kind: 'callback' | 'appointment' | 'handoff' | 'update' | 'lead', detail: string) => ({ kind, id: 'X1', contactId: 'C01', detail });
  assert.equal(plainDetail(record('callback', '2026-11-03T11:00:00+05:30')), '3 Nov 2026, 11:00 am');
  assert.equal(plainDetail(record('appointment', '2026-11-04T10:00:00+05:30 · video')), '4 Nov 2026, 10:00 am, by video');
  assert.equal(plainDetail(record('handoff', 'clinical_question_out_of_scope')), 'A dentist will answer your treatment question');
  assert.equal(plainDetail(record('handoff', 'something_new')), 'A staff member will follow up');
  assert.equal(plainDetail(record('update', 'shading: unknown → morning_neighbour_shadow')), 'Shading: unknown → morning neighbour shadow');
  assert.equal(plainDetail(record('lead', 'Neel · neel@example.invalid')), 'Neel · neel@example.invalid');
});
