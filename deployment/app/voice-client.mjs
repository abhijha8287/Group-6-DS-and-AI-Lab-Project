export class Transcript {
  constructor(append) { this.append = append; this.seen = new Set(); }
  receive(event) {
    const who = event.phase === 'transcript' ? 'Caller' : event.phase === 'reply' ? 'Agent' : null;
    if (!who || !Number.isInteger(event.turn_id) || typeof event.text !== 'string' || !event.text.trim()) return;
    const key = `${who}:${event.turn_id}`;
    if (this.seen.has(key)) return;
    this.seen.add(key);
    this.append(who, event.text);
  }
}

export class PlaybackGate {
  constructor(sampleRate, latencySeconds, canPlay, acknowledge) {
    this.sampleRate = sampleRate;
    this.latencySeconds = latencySeconds;
    this.canPlay = canPlay;
    this.acknowledge = acknowledge;
    this.turnId = null;
  }
  begin(turnId) {
    this.turnId = turnId;
    this.frames = 0;
    this.required = null;
    this.sent = false;
  }
  progress({turnId, frames}) {
    if (turnId !== this.turnId || !Number.isFinite(frames) || frames <= 0) return;
    this.frames = Math.max(this.frames, frames);
    this.check();
  }
  drained(turnId, samples) {
    if (turnId !== this.turnId || !Number.isInteger(samples) || samples <= 0) return;
    // Source duration from first nonzero signal is conservative about leading silence.
    this.required = Math.ceil(samples / 24000 * this.sampleRate + this.latencySeconds * this.sampleRate);
    this.check();
  }
  check() {
    if (this.sent || this.required === null || this.frames < this.required || !this.canPlay()) return;
    this.sent = true;
    this.acknowledge(this.turnId);
  }
  close() { this.turnId = null; this.required = null; this.sent = true; }
}

export function closeSession(audio, room, stopRemote) {
  return Promise.allSettled([
    Promise.resolve().then(() => audio?.close()),
    Promise.resolve().then(() => room?.disconnect()),
    Promise.resolve().then(stopRemote)
  ]);
}

export async function createPlayback(acknowledge, onError) {
  const context = new AudioContext();
  try {
    // Resume immediately within the Start button's user gesture, before network awaits.
    await context.resume();
    await context.audioWorklet.addModule('/playback-worklet.js');
    const node = new AudioWorkletNode(context, 'reply-playback', {outputChannelCount: [1]});
    let source = null;
    let element = null;
    let closed = false;
    const gate = new PlaybackGate(context.sampleRate,
      (context.baseLatency || 0) + (context.outputLatency || 0) + 0.1,
      () => !closed && source !== null && context.state === 'running',
      turnId => { Promise.resolve().then(() => acknowledge(turnId)).catch(onError); });
    node.port.onmessage = ({data}) => gate.progress(data);
    context.onstatechange = () => {
      if (!closed && context.state !== 'running') {
        gate.close();
        onError(new Error('Audio playback paused. Stop and restart the session.'));
      }
    };
    return {
      attach(track) {
        if (source && element) source.detach(element);
        // Use LiveKit's media-element bridge to start WebRTC decoding in browsers.
        // The element stays muted; the worklet is the only speaker-output path.
        element = document.createElement('audio');
        element.muted = true;
        element.playsInline = true;
        track.setAudioContext(context);
        track.setWebAudioPlugins([node]);
        source = track;
        track.attach(element);
        element.play().catch(() => onError(new Error('Audio playback was blocked. End this session and check browser audio permissions.')));
      },
      begin(turnId) { gate.begin(turnId); node.port.postMessage({turnId}); },
      drained(turnId, samples) { gate.drained(turnId, samples); },
      async close() {
        closed = true;
        gate.close();
        node.port.onmessage = null;
        if (source && element) source.detach(element);
        if (element) { element.pause(); element.srcObject = null; }
        node.disconnect();
        await context.close();
      }
    };
  } catch (error) {
    await context.close();
    throw error;
  }
}
