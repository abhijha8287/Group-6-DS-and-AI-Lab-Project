import { test } from 'node:test';
import assert from 'node:assert/strict';
import { DEFAULT_AGENT, dispatchMetadata, parseAgent, parseDrafts } from '../lib/agent-config.ts';

const ready = { ...DEFAULT_AGENT, businessName: 'Northside Studio', knowledge: 'Open Tuesday–Saturday, 10 am–6 pm.' };

test('drafts may be incomplete, but a live call needs business information', () => {
  assert.deepEqual(parseAgent(DEFAULT_AGENT), DEFAULT_AGENT);
  assert.throws(() => dispatchMetadata(DEFAULT_AGENT, 'cascade'), /business name/);
  assert.throws(() => dispatchMetadata({ ...ready, knowledge: ' ' }, 'cascade'), /business information/);
});

test('dispatch uses only worker fields and a bounded session', () => {
  const metadata = dispatchMetadata(ready, 'cascade');
  assert.equal(metadata.maxDurationSeconds, 180);
  assert.equal(metadata.version, 1);
  assert.equal(metadata.mode, 'cascade');
  assert.ok(!('id' in metadata.agent));
  assert.equal(metadata.agent.businessName, ready.businessName);
  assert.equal(metadata.agent.voice, 'alloy');
  assert.throws(() => dispatchMetadata({ ...ready, voice: 'coral' }, 'cascade'), /Alloy/);
  assert.equal(dispatchMetadata({ ...ready, voice: 'coral' }, 'realtime').agent.voice, 'coral');
});

test('malformed, oversized, unsupported and extra fields fail closed', () => {
  for (const input of [null, [], { ...ready, apiKey: 'do not accept secrets' }, { ...ready, language: 'xx' }, { ...ready, name: 1 }, { ...ready, voice: 'fake' }, { ...ready, instructions: 'x'.repeat(8001) }]) {
    assert.throws(() => parseAgent(input));
  }
  assert.throws(() => dispatchMetadata({ ...ready, knowledge: '字'.repeat(11000) }, 'cascade'), /too large/);
  assert.equal(parseAgent({ ...ready, name: '😀'.repeat(120) }).name.length, 240);
});

test('local saved agent list rejects corrupted or ambiguous data', () => {
  assert.equal(parseDrafts([ready]).length, 1);
  assert.throws(() => parseDrafts([]));
  assert.throws(() => parseDrafts([ready, ready]), /duplicate/);
  assert.throws(() => parseDrafts(Array.from({ length: 21 }, (_, i) => ({ ...ready, id: String(i) }))));
});
