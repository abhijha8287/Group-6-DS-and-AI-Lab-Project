'use client';

import { useCallback, useEffect, useReducer, useRef, useState } from 'react';
import { BarVisualizer, LiveKitRoom, RoomAudioRenderer, StartAudio, TrackToggle, useConnectionState, useRoomContext, useTranscriptions, useVoiceAssistant } from '@livekit/components-react';
import { ConnectionState, Track } from 'livekit-client';
import { LoaderCircle, Mic, PhoneOff } from 'lucide-react';
import '@livekit/components-styles';
import { callPhase, shouldConnect } from '../lib/call-lifecycle';
import { FLOW_TOPIC, parseFlowEvent, type FlowEvent } from '../lib/call-flow';

type Connection = { token: string; serverUrl: string; roomName: string };
type Finished = { id: string; startedAt: string; seconds: number; result: string };

type Attributes = Record<string, string>;
type Wording = 'builder' | 'plain';

// `plain` is for the public demo page: everyday words, no product or infrastructure names.
const COPY = {
  builder: {
    connectFailed: 'Could not connect audio. Check microphone permission, LiveKit, and the agent worker.',
    micFailed: 'Microphone access failed. Allow microphone access in your browser before trying again.',
    ending: 'Ending session…', connecting: 'Connecting to LiveKit…', waiting: 'Waiting for your agent…',
    speaking: 'Your agent is speaking', thinking: 'Preparing a response', muted: 'Microphone muted', listening: 'Listening to you',
    empty: 'Your conversation transcript will appear here.', emptyHint: 'Speech recognition may be imperfect.',
    privacy: 'Transcript stays in memory. No audio recording is created by this app.', startAudio: 'Enable speaker audio',
  },
  plain: {
    connectFailed: 'The call could not connect. Check that your browser may use the microphone, then try again.',
    micFailed: 'We could not use your microphone. Allow it in your browser, then try again.',
    ending: 'Ending the call…', connecting: 'Connecting…', waiting: 'Waiting for the assistant to answer…',
    speaking: 'The assistant is speaking', thinking: 'The assistant is thinking', muted: 'Your microphone is muted', listening: 'Listening to you',
    empty: 'What you and the assistant say will appear here.', emptyHint: 'The written words may not be perfect.',
    privacy: 'The words are only shown on this page. Nothing is recorded.', startAudio: 'Turn on sound',
  },
} as const;

export default function VoiceCall({ connection, onFinished, onAgentAttributes, onFlowEvent, wording = 'builder' }: { connection: Connection; onFinished: (record: Finished) => void; onAgentAttributes?: (attributes: Attributes) => void; onFlowEvent?: (event: FlowEvent) => void; wording?: Wording }) {
  const copy = COPY[wording];
  const startedAt = useRef(Date.now());
  const finished = useRef(false);
  const callback = useRef(onFinished);
  const [failure, setFailure] = useState('');
  const [phase, dispatch] = useReducer(callPhase, 'connecting');
  const ending = !shouldConnect(phase);
  const [muted, setMuted] = useState(false);
  callback.current = onFinished;

  const finish = useCallback(async (reason: string) => {
    if (finished.current) return;
    finished.current = true; dispatch('end');
    let cleaned = false;
    try {
      const response = await fetch('/api/session', { method: 'DELETE', headers: { Authorization: `Bearer ${connection.token}` }, keepalive: true, signal: AbortSignal.timeout(8000) });
      cleaned = response.ok;
    } catch { /* The worker also has a bounded lifetime if cleanup cannot reach the server. */ }
    dispatch('finished');
    callback.current({ id: connection.roomName, startedAt: new Date(startedAt.current).toISOString(), seconds: Math.min(180, Math.floor((Date.now() - startedAt.current) / 1000)), result: cleaned ? reason : `${reason} · cleanup unconfirmed` });
  }, [connection.token, connection.roomName]);

  useEffect(() => {
    const pagehide = () => { void fetch('/api/session', { method: 'DELETE', headers: { Authorization: `Bearer ${connection.token}` }, keepalive: true }).catch(() => {}); };
    window.addEventListener('pagehide', pagehide);
    return () => window.removeEventListener('pagehide', pagehide);
  }, [connection.token]);

  const onConnected = useCallback(() => dispatch('connected'), []);
  const onDisconnected = useCallback(() => { void finish('Disconnected'); }, [finish]);
  const onError = useCallback(() => {
    dispatch('error');
    setFailure(copy.connectFailed);
    void finish('Connection failed');
  }, [finish, copy]);
  const onMediaDeviceFailure = useCallback(() => {
    dispatch('error');
    setFailure(copy.micFailed);
    void finish('Microphone unavailable');
  }, [finish, copy]);

  return <div className="connected-call">
    <LiveKitRoom token={connection.token} serverUrl={connection.serverUrl} connect={shouldConnect(phase)} audio={shouldConnect(phase)} video={false}
      onConnected={onConnected} onDisconnected={onDisconnected} onError={onError}
      onMediaDeviceFailure={onMediaDeviceFailure}>
      <CallContents wording={wording} ending={ending} muted={muted} setMuted={setMuted} finish={finish} onAgentAttributes={onAgentAttributes} onFlowEvent={onFlowEvent} />
      <RoomAudioRenderer />
      <StartAudio label={copy.startAudio} />
    </LiveKitRoom>
    {failure && <p role="alert" className="call-error">{failure}</p>}
  </div>;
}

function CallContents({ wording, ending, muted, setMuted, finish, onAgentAttributes, onFlowEvent }: { wording: Wording; ending: boolean; muted: boolean; setMuted: (muted: boolean) => void; finish: (reason: string) => Promise<void>; onAgentAttributes?: (attributes: Attributes) => void; onFlowEvent?: (event: FlowEvent) => void }) {
  const copy = COPY[wording];
  const room = useRoomContext();
  const connectionState = useConnectionState();
  const { state, audioTrack, agent, agentAttributes } = useVoiceAssistant();
  const attributesRef = useRef(onAgentAttributes);
  attributesRef.current = onAgentAttributes;
  // The evaluated worker publishes the records it wrote as agent participant attributes (nothing persists).
  useEffect(() => { if (agentAttributes) attributesRef.current?.(agentAttributes); }, [agentAttributes]);
  // The evaluated worker streams each step of the call (speech, tool calls, knowledge hits) on the relay.flow topic.
  const flowRef = useRef(onFlowEvent);
  flowRef.current = onFlowEvent;
  useEffect(() => {
    room.registerTextStreamHandler(FLOW_TOPIC, async reader => {
      try { const event = parseFlowEvent(await reader.readAll()); if (event) flowRef.current?.(event); } catch { /* a broken stream drops one step */ }
    });
    return () => room.unregisterTextStreamHandler(FLOW_TOPIC);
  }, [room]);
  const transcriptions = useTranscriptions();
  const [seconds, setSeconds] = useState(0);
  const [workerMissing, setWorkerMissing] = useState(false);
  const transcript = useRef<HTMLDivElement>(null);
  const finishRef = useRef(finish);
  const agentRef = useRef(agent);
  finishRef.current = finish;
  agentRef.current = agent;

  useEffect(() => {
    const start = Date.now();
    const timer = setInterval(() => setSeconds(Math.min(180, Math.floor((Date.now() - start) / 1000))), 1000);
    const deadline = setTimeout(() => { void room.disconnect(); void finishRef.current('Time limit reached'); }, 180000);
    const worker = setTimeout(() => { if (!agentRef.current) setWorkerMissing(true); }, 20000);
    return () => { clearInterval(timer); clearTimeout(deadline); clearTimeout(worker); };
  }, [room]);
  useEffect(() => { if (transcript.current) transcript.current.scrollTop = transcript.current.scrollHeight; }, [transcriptions]);

  const label = ending ? copy.ending : connectionState !== ConnectionState.Connected ? copy.connecting : !agent ? copy.waiting : state === 'speaking' ? copy.speaking : state === 'thinking' ? copy.thinking : muted ? copy.muted : copy.listening;

  return <>
    <div className="live-call-state"><span className="live-dot" /><span aria-live="polite">{label}</span><span className="call-timer">{String(Math.floor(seconds / 60)).padStart(2, '0')}:{String(seconds % 60).padStart(2, '0')}</span></div>
    <div className="live-visualizer"><BarVisualizer state={state} trackRef={audioTrack} barCount={7} options={{ minHeight: 10 }} /></div>
    {workerMissing && !agent && <p className="call-error" role="alert">{wording === 'plain' ? 'The assistant hasn’t answered. Please end the call and try again later.' : <>The agent has not joined. Check that the <code>relay-voice</code> worker is running. You can end this session without retrying.</>}</p>}
    <div ref={transcript} className="live-transcript" role="log" aria-label="Live conversation transcript" aria-live="polite">{transcriptions.length ? transcriptions.map(item => <div className={`transcript-line ${item.participantInfo.identity === room.localParticipant.identity ? 'caller' : 'assistant'}`} key={item.streamInfo.id}><strong>{item.participantInfo.identity === room.localParticipant.identity ? 'You' : 'Assistant'}</strong><p>{item.text}</p></div>) : <div className="transcript-empty"><Mic size={21} /><p>{copy.empty}</p><small>{copy.emptyHint}</small></div>}</div>
    <div className="call-controls"><TrackToggle source={Track.Source.Microphone} showIcon onChange={enabled => setMuted(!enabled)} disabled={ending}>{muted ? 'Unmute' : 'Mute'}</TrackToggle><button className="button end-call" disabled={ending} onClick={() => { void finish('Ended by you'); void room.disconnect(); }}>{ending ? <LoaderCircle size={16} className="spin" /> : <PhoneOff size={16} />}End call</button></div>
    <p className="privacy-caption">{copy.privacy}</p>
  </>;
}
