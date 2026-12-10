import { test } from 'node:test';
import assert from 'node:assert/strict';
import { RoomServiceClient, TokenVerifier } from 'livekit-server-sdk';
import { POST } from '../app/api/session/route.ts';
import { DEFAULT_AGENT, dispatchMetadata } from '../lib/agent-config.ts';

test('session dispatches the named agent when creating the room, not when joining an existing room', async t => {
  const env = { RELAY_VOICE_ENABLED: 'true', RELAY_APP_ORIGIN: 'http://127.0.0.1:3000',
    LIVEKIT_URL: 'ws://127.0.0.1:7880', LIVEKIT_API_KEY: 'test-key', LIVEKIT_API_SECRET: 'test-secret' };
  for (const [key, value] of Object.entries(env)) {
    const previous = process.env[key];
    process.env[key] = value;
    t.after(() => { if (previous === undefined) delete process.env[key]; else process.env[key] = previous; });
  }
  const agent = { ...DEFAULT_AGENT, businessName: 'Test shop', knowledge: 'Open weekdays.' };
  const create = t.mock.method(RoomServiceClient.prototype, 'createRoom', async () => ({}));
  const response = await POST(new Request('http://127.0.0.1:3000/api/session', {
    method: 'POST', headers: { origin: env.RELAY_APP_ORIGIN, host: '127.0.0.1:3000', 'content-type': 'application/json' },
    body: JSON.stringify({ mode: 'cascade', agent, consent: true }),
  }));
  assert.equal(response.status, 200);
  const result = await response.json();
  assert.equal(create.mock.callCount(), 1);
  const room = create.mock.calls[0].arguments[0];
  assert.ok(room);
  assert.ok(room.agents);
  assert.equal(room.name, result.roomName);
  assert.equal(room.agents.length, 1);
  assert.equal(room.agents[0].agentName, 'relay-voice');
  assert.deepEqual(JSON.parse(room.agents[0].metadata), dispatchMetadata(agent, 'cascade'));
  const claims = await new TokenVerifier(env.LIVEKIT_API_KEY, env.LIVEKIT_API_SECRET).verify(result.token);
  assert.equal(claims.video?.room, result.roomName);
  assert.equal(claims.roomConfig, undefined);
});
