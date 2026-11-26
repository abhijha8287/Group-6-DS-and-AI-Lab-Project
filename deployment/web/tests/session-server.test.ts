import { test } from 'node:test';
import assert from 'node:assert/strict';
import { AccessToken, TokenVerifier } from 'livekit-server-sdk';
import { DEFAULT_AGENT } from '../lib/agent-config.ts';
import { allowedOrigin, authorizedRoom, BodyTooLarge, parseSession, readBody, readiness } from '../lib/session-server.ts';

const agent = { ...DEFAULT_AGENT, businessName: 'Shop', knowledge: 'Open weekdays' };
const env = { RELAY_VOICE_ENABLED: 'true', LIVEKIT_URL: 'wss://example.test', LIVEKIT_API_KEY: 'key', LIVEKIT_API_SECRET: 'secret' };

test('readiness is safe and checks enablement and configuration separately', () => {
  assert.deepEqual(readiness({}), { enabled: false, configured: false, message: 'Voice sessions are disabled on this server.' });
  assert.equal(readiness(env).configured, true);
  assert.match(readiness(env).message, /worker readiness is not guaranteed/i);
  assert.equal(readiness({ ...env, LIVEKIT_URL: 'not a url' }).configured, false);
  assert.equal(readiness({ ...env, RELAY_VOICE_ENABLED: 'TRUE' }).enabled, false);
  assert.doesNotMatch(JSON.stringify(readiness(env)), /secret|example\.test/);
});

test('only an exact loopback origin and matching host can mutate', () => {
  const request = (origin: string | null, host = '127.0.0.1:3000') => new Request('http://127.0.0.1:3000', { headers: { host, ...(origin ? { origin } : {}) } });
  assert.equal(allowedOrigin(request('http://127.0.0.1:3000'), {}), true);
  assert.equal(allowedOrigin(request(null), {}), false);
  assert.equal(allowedOrigin(request('http://evil.test'), {}), false);
  assert.equal(allowedOrigin(request('http://127.0.0.1:3000', 'evil.test'), {}), false);
  assert.equal(allowedOrigin(request('http://127.0.0.1:3000'), { RELAY_APP_ORIGIN: 'http://evil.test' }), false);
  assert.equal(allowedOrigin(request('http://127.0.0.1:3000'), { RELAY_APP_ORIGIN: 'http://127.0.0.1:3000/' }), false);
});

test('body is bounded by streamed bytes rather than content length', async () => {
  const request = (body: string, length: string) => new Request('http://localhost', { method: 'POST', headers: { 'content-length': length }, body });
  assert.deepEqual(await readBody(request('{"a":1}', '0')), { a: 1 });
  await assert.rejects(readBody(request(' '.repeat(32769), '1')), BodyTooLarge);
  const stream = new ReadableStream({ start(controller) { controller.enqueue(new Uint8Array(20000)); controller.enqueue(new Uint8Array(12769)); controller.close(); } });
  const streamed = new Request('http://localhost', { method: 'POST', body: stream, duplex: 'half' } as RequestInit);
  await assert.rejects(readBody(streamed), BodyTooLarge);
  await assert.rejects(readBody(request('{', '1')), /valid JSON/);
});

test('session validation requires exact fields, consent, and valid config', () => {
  const metadata = parseSession({ mode: 'cascade', agent, consent: true });
  assert.equal(metadata.mode, 'cascade');
  assert.equal('id' in metadata.agent, false);
  assert.throws(() => parseSession({ mode: 'cascade', agent, consent: false }));
  assert.throws(() => parseSession({ mode: 'cascade', agent, consent: true, extra: 1 }));
  assert.throws(() => parseSession({ mode: 'invalid', agent, consent: true }));
  assert.throws(() => parseSession({ mode: 'cascade', agent: { ...agent, knowledge: '' }, consent: true }));
  assert.throws(() => parseSession({ mode: 'cascade', agent: { ...agent, voice: 'sage' }, consent: true }));
});

test('only a signed caller room join token authorizes its scoped room', async () => {
  const token = new AccessToken('key', 'secret', { identity: 'caller-123', ttl: 240 });
  token.addGrant({ roomJoin: true, room: 'relay-room-123' });
  const jwt = await token.toJwt();
  const claims = await new TokenVerifier('key', 'secret').verify(jwt, 0);
  assert.equal(authorizedRoom(claims), 'relay-room-123');
  assert.equal(authorizedRoom({ ...claims, sub: 'agent-123' }), null);
  assert.equal(authorizedRoom({ ...claims, video: { roomJoin: false, room: 'relay-room-123' } }), null);
  assert.equal(authorizedRoom({ ...claims, video: { roomJoin: true, room: 'another-room' } }), null);
  await assert.rejects(new TokenVerifier('key', 'wrong').verify(jwt, 0));
});
