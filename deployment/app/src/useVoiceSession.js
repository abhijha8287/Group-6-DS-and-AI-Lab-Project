import {useCallback, useEffect, useRef, useState} from 'react';
import {Transcript, createPlayback, closeSession} from '../voice-client.mjs';

async function request(path, data) {
  const response = await fetch(path, data === undefined ? {} : {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data)
  });
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}

export function useVoiceSession() {
  const [phase, setPhase] = useState('ready');
  const [messages, setMessages] = useState([]);
  const [error, setError] = useState('');
  const [active, setActive] = useState(null);
  const [checking, setChecking] = useState(true);
  const [busy, setBusy] = useState(false);
  const [startedAt, setStartedAt] = useState(null);
  const connection = useRef(null);
  const operation = useRef(false);
  const statusRequest = useRef(0);

  const refresh = useCallback(async () => {
    if (operation.current) return;
    const version = ++statusRequest.current;
    setChecking(true);
    try {
      const state = await request('/session');
      if (version === statusRequest.current) { setActive(state.active_session); setError(''); }
    } catch {
      if (version === statusRequest.current) setError('Cannot reach the updated voice server. Restart scripts/serve_voice.py, then check again.');
    } finally { if (version === statusRequest.current) setChecking(false); }
  }, []);

  useEffect(() => {
    refresh();
    const leave = () => {
      const current = connection.current;
      if (!current?.id) return;
      // Best effort only: GET /session provides recovery if a refresh drops this request.
      navigator.sendBeacon('/stop', new Blob([JSON.stringify({session_id: current.id})], {type: 'application/json'}));
    };
    window.addEventListener('pagehide', leave);
    return () => {
      window.removeEventListener('pagehide', leave);
      const current = connection.current;
      connection.current = null;
      if (current) closeSession(current.playback, current.room, () => null);
    };
  }, [refresh]);

  async function stop() {
    if (operation.current) return;
    operation.current = true;
    ++statusRequest.current; setChecking(false);
    setBusy(true); setError(''); setPhase('closing');
    const current = connection.current;
    if (current) current.acceptEvents = false;
    const id = current?.id || active?.session_id;
    const results = await closeSession(current?.playback, current?.room,
      () => id ? request('/stop', {session_id: id}) : null);
    if (current) {
      if (results[0].status === 'fulfilled') current.playback = null;
      if (results[1].status === 'fulfilled') current.room = null;
    }
    const failure = results.find(result => result.status === 'rejected');
    if (failure) {
      setError('Could not finish cleanup. Check the server and end the previous session before retrying.');
      // Keep the handle so a failed server stop can be retried.
      setActive({session_id: id || null});
      setPhase('error');
    } else { connection.current = null; setActive(null); setPhase('stopped'); }
    setStartedAt(null); setBusy(false); operation.current = false;
  }

  async function start(mode, taskId, consent) {
    if (operation.current || active || !consent) return;
    operation.current = true;
    ++statusRequest.current; setChecking(false);
    setBusy(true); setError(''); setPhase('connecting');
    const current = {id: null, room: null, playback: null, acceptEvents: true};
    connection.current = current;
    const isCurrent = () => connection.current === current && current.acceptEvents;
    const transcript = new Transcript((speaker, text) => {
      if (isCurrent()) setMessages(rows => [...rows, {speaker, text, time: Date.now()}]);
    });
    try {
      current.playback = await createPlayback(async turnId => {
        if (!isCurrent() || !current.room) return;
        await current.room.localParticipant.publishData(new TextEncoder().encode(JSON.stringify({
          status: 'playback_ack', turn_id: turnId, timestamp: performance.now(), boundary: 'browser_audio_output_frames'
        })), {reliable: true});
      }, failure => {
        if (isCurrent()) { setError(failure.message); setPhase('error'); }
      });
      const {Room, RoomEvent} = await import('livekit-client');
      const info = await request('/session', {mode, task_id: taskId, consent});
      current.id = info.session_id;
      setActive({session_id: info.session_id, mode, task_id: taskId});
      setMessages([]); setStartedAt(Date.now());
      const room = new Room({adaptiveStream: false, dynacast: false});
      current.room = room;
      room.on(RoomEvent.TrackSubscribed, (track, publication, participant) => {
        if (!isCurrent() || track.kind !== 'audio' || participant.identity !== 'agent') return;
        try { current.playback.attach(track); }
        catch { setError('Audio output could not start. End the session and check your browser audio settings.'); setPhase('error'); }
      });
      room.on(RoomEvent.DataReceived, (bytes, participant) => {
        if (!isCurrent() || participant?.identity !== 'agent') return;
        try {
          const event = JSON.parse(new TextDecoder().decode(bytes));
          transcript.receive(event);
          if (event.phase === 'playout') { current.playback.begin(event.turn_id); setPhase('speaking'); }
          else if (event.phase === 'server_queue_drained') { current.playback.drained(event.turn_id, event.audio_samples); setPhase('finishing'); }
          else if (event.phase === 'listening') setPhase('listening');
          else if (event.phase === 'stt') setPhase('recognizing');
          else if (event.phase === 'transcript' || event.phase === 'reply') setPhase('thinking');
        } catch { setError('An unreadable session event arrived. End this session before retrying.'); setPhase('error'); }
      });
      room.on(RoomEvent.Disconnected, () => {
        if (isCurrent()) {
          setPhase('disconnected'); setStartedAt(null);
          setError('The connection ended. End this session to release it, then start a new conversation.');
        }
      });
      await room.connect(info.url, info.token);
      await room.localParticipant.setMicrophoneEnabled(true, {echoCancellation: true, noiseSuppression: true});
      // Server events own the phase: do not overwrite a greeting already in progress.
    } catch (failure) {
      current.acceptEvents = false;
      const results = await closeSession(current.playback, current.room,
        () => current.id ? request('/stop', {session_id: current.id}) : null);
      if (results[0].status === 'fulfilled') current.playback = null;
      if (results[1].status === 'fulfilled') current.room = null;
      const localFailure = !!current.playback || !!current.room;
      if (!localFailure) connection.current = null;
      let remaining = current.id && results[2].status === 'rejected' ? {session_id: current.id} : null;
      try { remaining = (await request('/session')).active_session; }
      catch { /* Keep the known handle if the status request also failed. */ }
      setActive(remaining || (localFailure ? {session_id: current.id} : null));
      const denied = failure.name === 'NotAllowedError';
      setError(denied ? 'Microphone access was blocked. Allow it in your browser site settings, then try again.' : `Could not start: ${failure.message}`);
      setPhase('error'); setStartedAt(null);
    } finally { operation.current = false; setBusy(false); }
  }

  return {phase, messages, error, active, checking, busy, startedAt, start, stop, refresh,
    connected: !!connection.current?.acceptEvents && connection.current?.id === active?.session_id && !!connection.current?.room};
}
