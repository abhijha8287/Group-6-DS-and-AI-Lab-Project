import { test } from 'node:test';
import assert from 'node:assert/strict';
import { basicAuth } from '../lib/basic-auth.ts';
import { allowedOrigin } from '../lib/session-server.ts';

const env = { RELAY_BASIC_AUTH_USER: 'relay', RELAY_BASIC_AUTH_PASSWORD: 'pä55:word' };
const header = (text: string) => 'Basic ' + Buffer.from(text, 'utf8').toString('base64');

test('basic auth is off locally, on with both variables, and fails closed when required', () => {
  assert.equal(basicAuth(null, {}), 'allow');
  assert.equal(basicAuth(null, { RELAY_REQUIRE_AUTH: 'true' }), 'misconfigured');
  assert.equal(basicAuth(null, { RELAY_REQUIRE_AUTH: 'true', RELAY_BASIC_AUTH_USER: 'relay' }), 'misconfigured');
  assert.equal(basicAuth(null, env), 'challenge');
  assert.equal(basicAuth(header('relay:pä55:word'), env), 'allow'); // a colon inside the password is fine
  for (const bad of ['relay:pä55:wor', 'relay:pä55:wordX', 'Relay:pä55:word', 'relay', ':pä55:word'])
    assert.equal(basicAuth(header(bad), env), 'challenge', bad);
  assert.equal(basicAuth('Bearer abc', env), 'challenge');
  assert.equal(basicAuth('Basic %%%', env), 'challenge');
});

test('a hosted origin is allowed only when opted in, over https, for its own host', () => {
  const hosted = { RELAY_APP_ORIGIN: 'https://relay.up.railway.app', RELAY_PUBLIC_ORIGIN: 'true' };
  const request = (origin: string, host: string, forwarded?: string) => new Request('https://x/api/session', { method: 'POST',
    headers: { origin, host, ...(forwarded ? { 'x-forwarded-host': forwarded } : {}) } });
  assert.equal(allowedOrigin(request('https://relay.up.railway.app', 'relay.up.railway.app'), hosted), true);
  assert.equal(allowedOrigin(request('https://relay.up.railway.app', '10.0.0.2:8080', 'relay.up.railway.app'), hosted), true);
  assert.equal(allowedOrigin(request('https://evil.example', 'relay.up.railway.app'), hosted), false);
  assert.equal(allowedOrigin(request('https://relay.up.railway.app', 'other.host'), hosted), false);
  assert.equal(allowedOrigin(request('https://relay.up.railway.app', 'relay.up.railway.app'), { RELAY_APP_ORIGIN: hosted.RELAY_APP_ORIGIN }), false);
  assert.equal(allowedOrigin(request('http://relay.example', 'relay.example'), { RELAY_APP_ORIGIN: 'http://relay.example', RELAY_PUBLIC_ORIGIN: 'true' }), false);
});
