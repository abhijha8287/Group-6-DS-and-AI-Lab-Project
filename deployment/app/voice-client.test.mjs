import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
import {Transcript, PlaybackGate, closeSession, createPlayback} from './voice-client.mjs';

test('cleanup attempts microphone disconnect and server stop even if audio close fails', async () => {
  const calls = [];
  const results = await closeSession(
    {close() { calls.push('audio'); throw new Error('already closed'); }},
    {disconnect() { calls.push('room'); }},
    () => { calls.push('server'); }
  );
  assert.deepEqual(calls, ['audio', 'room', 'server']);
  assert.deepEqual(results.map(result => result.status), ['rejected', 'fulfilled', 'fulfilled']);
});

test('worklet renders one output path and counts even very quiet speech, not initial silence', () => {
  let Processor;
  const messages = [];
  const scope = {
    AudioWorkletProcessor: class { constructor() { this.port = {postMessage: message => messages.push(message)}; } },
    currentFrame: 0, sampleRate: 48000,
    registerProcessor(name, implementation) { Processor = implementation; }
  };
  vm.runInNewContext(readFileSync(new URL('./public/playback-worklet.js', import.meta.url), 'utf8'), scope);
  const processor = new Processor();
  processor.port.onmessage({data: {turnId: 7}});
  const output = new Float32Array(128);
  for (; scope.currentFrame < 3000; scope.currentFrame += 128) processor.process([[new Float32Array(128)]], [[output]]);
  assert.equal(messages.length, 0);
  const quiet = new Float32Array(128).fill(0.00001);
  for (let frame = 0; frame < 3000; frame += 128, scope.currentFrame += 128) processor.process([[quiet]], [[output]]);
  assert.deepEqual(output, quiet);
  assert.ok(messages.length > 0);
  assert.equal(messages[0].turnId, 7);
  assert.ok(messages[0].frames > 0);
});

test('remote audio uses the LiveKit playback bridge with a muted element and one output graph', async () => {
  const original = {AudioContext: globalThis.AudioContext, AudioWorkletNode: globalThis.AudioWorkletNode, document: globalThis.document};
  const calls = [];
  let node;
  const element = {play: async () => calls.push('play'), pause: () => calls.push('pause')};
  class Context {
    state = 'running'; sampleRate = 48000; baseLatency = 0; outputLatency = 0;
    audioWorklet = {addModule: async path => assert.equal(path, '/playback-worklet.js')};
    async resume() {}
    async close() { this.state = 'closed'; calls.push('close'); }
    createMediaStreamSource() { throw new Error('Do not bypass LiveKit remote-track playback'); }
  }
  globalThis.AudioContext = Context;
  globalThis.AudioWorkletNode = class {
    port = {};
    constructor() { node = this; }
    connect() { throw new Error('The SDK owns the only speaker connection'); }
    disconnect() { calls.push('disconnect'); }
  };
  globalThis.document = {createElement: name => { assert.equal(name, 'audio'); return element; }};
  try {
    const playback = await createPlayback(() => {}, error => { throw error; });
    const track = {
      setAudioContext(context) { assert.ok(context instanceof Context); calls.push('context'); },
      setWebAudioPlugins(nodes) { assert.deepEqual(nodes, [node]); calls.push('plugin'); },
      attach(attached) { assert.equal(attached, element); assert.equal(attached.muted, true); calls.push('attach'); },
      detach(attached) { assert.equal(attached, element); calls.push('detach'); }
    };
    playback.attach(track);
    await Promise.resolve();
    assert.deepEqual(calls, ['context', 'plugin', 'attach', 'play']);
    await playback.close();
    assert.deepEqual(calls.slice(-4), ['detach', 'pause', 'disconnect', 'close']);
    assert.equal(element.srcObject, null);
  } finally {
    for (const [name, value] of Object.entries(original)) {
      if (value === undefined) delete globalThis[name]; else globalThis[name] = value;
    }
  }
});

test('one transcript entry per speaker/turn, not one per status', () => {
  const rows = [];
  const transcript = new Transcript((...row) => rows.push(row));
  for (const phase of ['reply', 'playout', 'server_queue_drained', 'playback_ack', 'listening', 'reply']) {
    transcript.receive({turn_id: 0, type: 'agent', phase, text: 'Hello.'});
  }
  transcript.receive({turn_id: 1, type: 'caller', phase: 'stt', text: 'Hello.'});
  transcript.receive({turn_id: 1, type: 'caller', phase: 'transcript', text: 'Hello.'});
  transcript.receive({turn_id: 1, type: 'caller', phase: 'transcript', text: 'Hello.'});
  transcript.receive({turn_id: 1, type: 'agent', phase: 'reply', text: 'Hello.'});
  assert.deepEqual(rows, [['Agent', 'Hello.'], ['Caller', 'Hello.'], ['Agent', 'Hello.']]);
});

test('queue drain alone never acknowledges; wait for rendered duration and output margin', () => {
  const acks = [];
  const gate = new PlaybackGate(48000, 0.1, () => true, turn => acks.push(turn));
  gate.begin(0);
  gate.drained(0, 24000);
  assert.deepEqual(acks, []);
  gate.progress({turnId: 0, frames: 48000});
  assert.deepEqual(acks, []);
  gate.progress({turnId: 0, frames: 52800});
  gate.progress({turnId: 0, frames: 60000});
  gate.drained(0, 24000);
  assert.deepEqual(acks, [0]);
});

test('progress before queue drain is retained; stale turns cannot acknowledge', () => {
  const acks = [];
  const gate = new PlaybackGate(48000, 0, () => true, turn => acks.push(turn));
  gate.begin(1);
  gate.progress({turnId: 1, frames: 48000});
  gate.drained(0, 24000);
  assert.deepEqual(acks, []);
  gate.drained(1, 24000);
  assert.deepEqual(acks, [1]);
  gate.begin(2);
  gate.drained(2, 24000);
  gate.progress({turnId: 1, frames: 100000});
  assert.deepEqual(acks, [1]);
});

test('paused, unconnected, closed and invalid playback never acknowledges', () => {
  let playable = false;
  const acks = [];
  const gate = new PlaybackGate(48000, 0, () => playable, turn => acks.push(turn));
  gate.begin(1);
  gate.drained(1, 24000);
  gate.progress({turnId: 1, frames: 48000});
  assert.deepEqual(acks, []);
  gate.close();
  playable = true;
  gate.progress({turnId: 1, frames: 100000});
  assert.deepEqual(acks, []);
  gate.begin(2);
  for (const samples of [null, -1, 0, 1.5]) gate.drained(2, samples);
  gate.progress({turnId: 2, frames: Infinity});
  assert.deepEqual(acks, []);
});
