'use client';

import { useCallback, useEffect, useReducer, useRef, useState } from 'react';
import { BarVisualizer, LiveKitRoom, RoomAudioRenderer, StartAudio, TrackToggle, useConnectionState, useRoomContext, useTranscriptions, useVoiceAssistant } from '@livekit/components-react';
import { ConnectionState, Track } from 'livekit-client';
import { LoaderCircle, Mic, PhoneOff } from 'lucide-react';
import '@livekit/components-styles';
import { callPhase, shouldConnect } from '../lib/call-lifecycle';

type Connection = { token: string; serverUrl: string; roomName: string };
type Finished = { id: string; startedAt: string; seconds: number; result: string };

type Attributes = Record<string, string>;

export default function VoiceCall({ connection, onFinished, onAgentAttributes }: { connection: Connection; onFinished: (record: Finished) => void; onAgentAttributes?: (attributes: Attributes) => void }) {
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
    setFailure('Could not connect audio. Check microphone permission, LiveKit, and the agent worker.');
    void finish('Connection failed');
  }, [finish]);
  const onMediaDeviceFailure = useCallback(() => {
    dispatch('error');
    setFailure('Microphone access failed. Allow microphone access in your browser before trying again.');
    void finish('Microphone unavailable');
  }, [finish]);

  return <div className="connected-call">
    <LiveKitRoom token={connection.token} serverUrl={connection.serverUrl} connect={shouldConnect(phase)} audio={shouldConnect(phase)} video={false}
      onConnected={onConnected} onDisconnected={onDisconnected} onError={onError}
      onMediaDeviceFailure={onMediaDeviceFailure}>
      <CallContents ending={ending} muted={muted} setMuted={setMuted} finish={finish} onAgentAttributes={onAgentAttributes} />
      <RoomAudioRenderer />
      <StartAudio label="Enable speaker audio" />
    </LiveKitRoom>
    {failure && <p role="alert" className="call-error">{failure}</p>}
  </div>;
}

function CallContents({ ending, muted, setMuted, finish, onAgentAttributes }: { ending: boolean; muted: boolean; setMuted: (muted: boolean) => void; finish: (reason: string) => Promise<void>; onAgentAttributes?: (attributes: Attributes) => void }) {
  const room = useRoomContext();
  const connectionState = useConnectionState();
  const { state, audioTrack, agent, agentAttributes } = useVoiceAssistant();
  const attributesRef = useRef(onAgentAttributes);
  attributesRef.current = onAgentAttributes;
  // The evaluated worker publishes the records it wrote as agent participant attributes (nothing persists).
  useEffect(() => { if (agentAttributes) attributesRef.current?.(agentAttributes); }, [agentAttributes]);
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

  const label = ending ? 'Ending session…' : connectionState !== ConnectionState.Connected ? 'Connecting to LiveKit…' : !agent ? 'Waiting for your agent…' : state === 'speaking' ? 'Your agent is speaking' : state === 'thinking' ? 'Preparing a response' : muted ? 'Microphone muted' : 'Listening to you';

  return <>
    <div className="live-call-state"><span className="live-dot" /><span aria-live="polite">{label}</span><span className="call-timer">{String(Math.floor(seconds / 60)).padStart(2, '0')}:{String(seconds % 60).padStart(2, '0')}</span></div>
    <div className="live-visualizer"><BarVisualizer state={state} trackRef={audioTrack} barCount={7} options={{ minHeight: 10 }} /></div>
    {workerMissing && !agent && <p className="call-error" role="alert">The agent has not joined. Check that the <code>relay-voice</code> worker is running. You can end this session without retrying.</p>}
    <div ref={transcript} className="live-transcript" role="log" aria-label="Live conversation transcript" aria-live="polite">{transcriptions.length ? transcriptions.map(item => <div className={`transcript-line ${item.participantInfo.identity === room.localParticipant.identity ? 'caller' : 'assistant'}`} key={item.streamInfo.id}><strong>{item.participantInfo.identity === room.localParticipant.identity ? 'You' : 'Assistant'}</strong><p>{item.text}</p></div>) : <div className="transcript-empty"><Mic size={21} /><p>Your conversation transcript will appear here.</p><small>Speech recognition may be imperfect.</small></div>}</div>
    <div className="call-controls"><TrackToggle source={Track.Source.Microphone} showIcon onChange={enabled => setMuted(!enabled)} disabled={ending}>{muted ? 'Unmute' : 'Mute'}</TrackToggle><button className="button end-call" disabled={ending} onClick={() => { void finish('Ended by you'); void room.disconnect(); }}>{ending ? <LoaderCircle size={16} className="spin" /> : <PhoneOff size={16} />}End call</button></div>
    <p className="privacy-caption">Transcript stays in memory. No audio recording is created by this app.</p>
  </>;
}
