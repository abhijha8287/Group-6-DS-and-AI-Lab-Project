import { test } from 'node:test';
import assert from 'node:assert/strict';
import { callPhase, shouldConnect, type CallPhase } from '../lib/call-lifecycle.ts';

test('ending a connected call cannot reconnect while room cleanup is pending', () => {
  let phase: CallPhase = callPhase('connecting', 'connected');
  assert.equal(shouldConnect(phase), true);
  phase = callPhase(phase, 'end');
  assert.equal(phase, 'ending');
  assert.equal(shouldConnect(phase), false);
  phase = callPhase(phase, 'connected');
  assert.equal(phase, 'ending');
  assert.equal(shouldConnect(phase), false);
  phase = callPhase(phase, 'finished');
  assert.equal(callPhase(phase, 'connected'), 'ended');
});

test('connection or microphone errors disable connection without an automatic retry', () => {
  for (const initial of ['connecting', 'connected'] as const) {
    const failed = callPhase(initial, 'error');
    assert.equal(failed, 'failed');
    assert.equal(shouldConnect(failed), false);
    assert.equal(callPhase(failed, 'connected'), 'failed');
    assert.equal(callPhase(failed, 'end'), 'failed');
    assert.equal(callPhase(failed, 'finished'), 'ended');
  }
});
