import { test } from 'node:test';
import assert from 'node:assert/strict';
import { BUSINESS_PRESETS } from '../lib/business-presets.ts';
import { CALLER_TYPES, callerId, callerOption, DEMO_BUSINESSES, demoSessionRequest, demoStatus, plainDetail, plainTime, returningCustomer, suggestions } from '../lib/demo.ts';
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

test('returning customer is the seed contact C01 with its own first name; new caller is unknown', () => {
  assert.deepEqual(returningCustomer('solar'), { id: 'C01', firstName: 'Anika' });
  assert.deepEqual(returningCustomer('dental'), { id: 'C01', firstName: 'Anvi' });
  assert.deepEqual(returningCustomer('furniture'), { id: 'C01', firstName: 'Asha' });
  for (const business of EVALUATED_BUSINESSES) {
    assert.equal(callerId(business, 'returning'), EVALUATED_CALLERS[business][0].id);
    assert.equal(callerId(business, 'new'), null);
  }
  assert.equal(callerOption('dental', 'returning').title, 'Returning customer (Anvi)');
  assert.equal(callerOption('solar', 'new').title, 'New caller');
});

test('the session request is always the evaluated v3.3 mode and passes the server parser', () => {
  for (const business of EVALUATED_BUSINESSES) for (const caller of CALLER_TYPES) {
    const body = demoSessionRequest(business, caller, true);
    assert.deepEqual(Object.keys(body).sort(), ['business', 'caller', 'consent', 'mode']);
    assert.equal(body.mode, 'evaluated_v3_3');
    assert.deepEqual(parseSessionRequest(JSON.parse(JSON.stringify(body)), { evaluated: true }), evaluatedMetadata(business, callerId(business, caller)));
    assert.throws(() => parseSessionRequest(body, { evaluated: false }));
  }
  assert.throws(() => parseSessionRequest(demoSessionRequest('solar', 'new', false), { evaluated: true }));
});

test('demo status: ready only when voice, configuration and the evaluated mode are all on', () => {
  assert.equal(demoStatus(null), 'checking');
  assert.equal(demoStatus(null, true), 'unreachable');
  assert.equal(demoStatus({ enabled: true, configured: true, evaluated: true }), 'ready');
  for (const off of [{ enabled: true, configured: true, evaluated: false }, { enabled: true, configured: true },
    { enabled: false, configured: true, evaluated: true }, { enabled: true, configured: false, evaluated: true }, {}])
    assert.equal(demoStatus(off), 'off');
});

test('things to try: a few short, plain phrases per business and caller type', () => {
  const technical = /\b(tool|crm|api|lead|handoff|livekit|openai|realtime|worker|v3|cascade|whisper|C\d\d)\b|_/i;
  for (const business of EVALUATED_BUSINESSES) for (const caller of CALLER_TYPES) {
    const list = suggestions(business, caller);
    assert.ok(list.length >= 3 && list.length <= 5, `${business}/${caller}`);
    for (const phrase of list) {
      assert.match(phrase, /^[A-Z]/);
      assert.ok(phrase.length <= 90, phrase);
      assert.doesNotMatch(phrase, technical, phrase);
    }
  }
  // Writes to an existing record need a known caller; a new caller only gets questions and a new enquiry.
  for (const business of EVALUATED_BUSINESSES) {
    assert.ok(suggestions(business, 'returning').some(phrase => /stop contacting/.test(phrase)));
    assert.ok(!suggestions(business, 'new').some(phrase => /stop contacting|callback/.test(phrase)));
    assert.ok(suggestions(business, 'new').some(phrase => /new enquiry|leave your name/i.test(phrase)));
  }
  // Only the solar demo has free callback slots.
  const callbacks = (business: DemoBusiness) => suggestions(business, 'returning').some(phrase => /callback/.test(phrase));
  assert.deepEqual(EVALUATED_BUSINESSES.filter(callbacks), ['solar']);
  assert.ok(suggestions('solar', 'returning').includes('Ask for a callback tomorrow at 11 am'));
  assert.ok(suggestions('dental', 'returning').includes('Ask what treatment you should get'));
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
