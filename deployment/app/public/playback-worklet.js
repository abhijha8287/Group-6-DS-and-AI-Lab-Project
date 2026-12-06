// Count frames in the actual speaker-output graph, not a server timer.
class ReplyPlayback extends AudioWorkletProcessor {
  constructor() {
    super();
    this.turnId = null;
    this.firstSignalFrame = null;
    this.lastReport = 0;
    this.port.onmessage = ({data}) => {
      this.turnId = data.turnId;
      this.firstSignalFrame = null;
      this.lastReport = currentFrame;
    };
  }

  process(inputs, outputs) {
    const input = inputs[0]?.[0];
    const output = outputs[0]?.[0];
    if (!input || !output) return true;
    output.set(input);
    if (this.turnId === null) return true;
    if (this.firstSignalFrame === null && input.some(value => value !== 0)) {
      this.firstSignalFrame = currentFrame;
    }
    if (this.firstSignalFrame !== null && currentFrame - this.lastReport >= sampleRate / 20) {
      this.lastReport = currentFrame;
      this.port.postMessage({turnId: this.turnId, frames: currentFrame + input.length - this.firstSignalFrame});
    }
    return true;
  }
}
registerProcessor('reply-playback', ReplyPlayback);
