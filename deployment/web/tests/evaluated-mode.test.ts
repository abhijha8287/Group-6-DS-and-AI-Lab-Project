import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { RoomServiceClient } from 'livekit-server-sdk';
import { GET, POST } from '../app/api/session/route.ts';
import { DEFAULT_AGENT } from '../lib/agent-config.ts';
import { BUSINESS_PRESETS } from '../lib/business-presets.ts';
import { callerLabel, EVALUATED_BUSINESSES, EVALUATED_CALLERS, EVALUATED_NAMES, type DemoBusiness, evaluatedEnabled, evaluatedMetadata, parseSavedRecords } from '../lib/evaluated-mode.ts';
import { parseSession, parseSessionRequest } from '../lib/session-server.ts';

const SEEDS = {
  solar: '../../../milestones/M4_training/development/crm_seed.json',
  dental: '../../../milestones/M2_dataset/dental_pilot/crm_seed.json',
  furniture: '../../../milestones/M2_dataset/furniture_pilot/crm_seed.json',
};

test('caller picker lists exactly the seed contacts the evaluation CRM uses', () => {
  assert.deepEqual([...EVALUATED_BUSINESSES], BUSINESS_PRESETS.map(agent => agent.id));
  for (const agent of BUSINESS_PRESETS) assert.equal(EVALUATED_NAMES[agent.id as DemoBusiness], agent.businessName);
  for (const business of EVALUATED_BUSINESSES) {
    const seed = JSON.parse(readFileSync(new URL(SEEDS[business], import.meta.url), 'utf8'));
    assert.deepEqual(EVALUATED_CALLERS[business], seed.contacts.map((c: { id: string; name: string }) => ({ id: c.id, name: c.name })));
  }
  assert.equal(callerLabel('solar', 'C01'), 'Confirmed: Anika Demo (C01)');
  assert.equal(callerLabel('dental', null), 'Unconfirmed caller');
});

test('evaluated metadata is a separate version with a validated caller', () => {
  assert.deepEqual(evaluatedMetadata('furniture', 'C12'), { version: 2, mode: 'evaluated_v3_3', business: 'furniture', callerContactId: 'C12', maxDurationSeconds: 180 });
  assert.equal(evaluatedMetadata('dental', null).callerContactId, null);
  for (const [business, caller] of [['bakery', 'C01'], ['solar', 'C13'], ['solar', 'c01'], ['solar', ''], ['solar', 1], ['solar', undefined], ['welcome-agent', null]])
    assert.throws(() => evaluatedMetadata(business, caller));
  assert.equal(evaluatedEnabled({}), false);
  assert.equal(evaluatedEnabled({ RELAY_EVALUATED_ENABLED: 'TRUE' }), false);
  assert.equal(evaluatedEnabled({ RELAY_EVALUATED_ENABLED: 'true' }), true);
});

test('session requests: evaluated mode is opt-in and exact; version 1 is unchanged', () => {
  const on = { evaluated: true };
  const request = { mode: 'evaluated_v3_3', business: 'solar', caller: 'C01', consent: true };
  assert.deepEqual(parseSessionRequest(request, on), evaluatedMetadata('solar', 'C01'));
  assert.throws(() => parseSessionRequest(request, { evaluated: false }), /off on this server/);
  for (const bad of [{ ...request, consent: false }, { ...request, extra: 1 }, { ...request, caller: 'C99' },
    { mode: 'evaluated_v3_3', business: 'solar', consent: true }, { ...request, agent: DEFAULT_AGENT }])
    assert.throws(() => parseSessionRequest(bad, on));
  const agent = { ...DEFAULT_AGENT, businessName: 'Shop', knowledge: 'Open weekdays' };
  for (const mode of ['cascade', 'realtime']) {
    const legacy = { mode, agent, consent: true };
    assert.deepEqual(parseSessionRequest(legacy, on), parseSession(legacy));
  }
  assert.throws(() => parseSessionRequest({ mode: 'evaluated_v3_3', agent, consent: true }, on));
});

test('saved records from the worker are parsed strictly', () => {
  const records = [{ kind: 'callback', id: 'CB01', contactId: 'C01', detail: '2026-11-03T11:00:00+05:30' },
    { kind: 'lead', id: 'C13', contactId: 'C13', detail: 'Neel · neel@example.invalid' }];
  assert.deepEqual(parseSavedRecords(JSON.stringify({ version: 1, records })), records);
  assert.deepEqual(parseSavedRecords('{"version":1,"records":[]}'), []);
  for (const raw of [undefined, '', 'not json', '[]', '{"version":2,"records":[]}',
    JSON.stringify({ version: 1, records: [{ ...records[0], kind: 'payment' }] }),
    JSON.stringify({ version: 1, records: [{ ...records[0], detail: 7 }] }),
    JSON.stringify({ version: 1, records: [{ ...records[0], detail: 'x'.repeat(201) }] }),
    JSON.stringify({ version: 1, records: Array.from({ length: 21 }, () => records[0]) })])
    assert.equal(parseSavedRecords(raw), null);
});

test('route dispatches evaluated metadata only when the server allows it', async t => {
  const env: Record<string, string> = { RELAY_VOICE_ENABLED: 'true', RELAY_APP_ORIGIN: 'http://127.0.0.1:3000',
    LIVEKIT_URL: 'ws://127.0.0.1:7880', LIVEKIT_API_KEY: 'test-key', LIVEKIT_API_SECRET: 'test-secret', RELAY_EVALUATED_ENABLED: 'false' };
  for (const [key, value] of Object.entries(env)) {
    const previous = process.env[key];
    process.env[key] = value;
    t.after(() => { if (previous === undefined) delete process.env[key]; else process.env[key] = previous; });
  }
  const create = t.mock.method(RoomServiceClient.prototype, 'createRoom', async () => ({}));
  const post = () => POST(new Request('http://127.0.0.1:3000/api/session', {
    method: 'POST', headers: { origin: env.RELAY_APP_ORIGIN, host: '127.0.0.1:3000', 'content-type': 'application/json' },
    body: JSON.stringify({ mode: 'evaluated_v3_3', business: 'dental', caller: null, consent: true }),
  }));
  assert.equal((await (await GET()).json()).evaluated, false);
  assert.equal((await post()).status, 400);
  assert.equal(create.mock.callCount(), 0);
  process.env.RELAY_EVALUATED_ENABLED = 'true';
  assert.equal((await (await GET()).json()).evaluated, true);
  assert.equal((await post()).status, 200);
  const room = create.mock.calls[0].arguments[0];
  assert.ok(room?.agents);
  assert.equal(room.agents[0].agentName, 'relay-voice');
  assert.deepEqual(JSON.parse(room.agents[0].metadata), evaluatedMetadata('dental', null));
});
