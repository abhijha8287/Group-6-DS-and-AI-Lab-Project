export type CallPhase = 'connecting' | 'connected' | 'ending' | 'ended' | 'failed';
export type CallEvent = 'connected' | 'end' | 'finished' | 'error';

export function callPhase(phase: CallPhase, event: CallEvent): CallPhase {
  // Once stopping, SDK callbacks must never reactivate the microphone or connection.
  if (phase === 'ended') return phase;
  if (event === 'finished') return 'ended';
  if (phase === 'ending' || phase === 'failed') return phase;
  if (event === 'error') return 'failed';
  if (event === 'end') return 'ending';
  return event === 'connected' ? 'connected' : phase;
}

export function shouldConnect(phase: CallPhase): boolean {
  return phase === 'connecting' || phase === 'connected';
}
