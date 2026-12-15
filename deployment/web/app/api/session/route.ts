import { randomUUID } from 'node:crypto';
import { AccessToken, RoomAgentDispatch, RoomServiceClient, TokenVerifier, TrackSource } from 'livekit-server-sdk';
import { allowedOrigin, authorizedRoom, BodyTooLarge, parseSessionRequest, readBody, readiness } from '../../../lib/session-server.ts';
import { EVALUATED_MODE, evaluatedEnabled, needsCrmLookup } from '../../../lib/evaluated-mode.ts';
import { runCrm } from '../../../lib/cases-server.ts';
import { savingEnabled } from '../../../lib/session-store.ts';

export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';

function json(body: unknown, status = 200) {
  return Response.json(body, { status, headers: { 'Cache-Control': 'no-store' } });
}

export function GET() {
  return json({ ...readiness(process.env), evaluated: evaluatedEnabled(process.env), saving: savingEnabled(process.env) });
}

export async function POST(request: Request) {
  if (!allowedOrigin(request, process.env)) return json({ error: 'Request origin is not allowed.' }, 403);
  const state = readiness(process.env);
  if (!state.enabled || !state.configured) return json({ error: state.message }, 503);
  let body: unknown;
  try { body = await readBody(request); }
  catch (error) {
    if (error instanceof BodyTooLarge) return json({ error: 'Request body exceeds 32 KiB.' }, 413);
    return json({ error: 'Expected a valid JSON body.' }, 400);
  }
  // A custom caller (a profile in the business's persistent demo CRM) is allowed once the CRM confirms it exists.
  const fields = body && typeof body === 'object' && !Array.isArray(body) ? body as Record<string, unknown> : {};
  const customCallers: string[] = [];
  if (fields.mode === EVALUATED_MODE && needsCrmLookup(fields.business, fields.caller)) {
    const found = await runCrm(['contact', fields.business as string, fields.caller]);
    if (found.ok && found.data.exists === true) customCallers.push(fields.caller);
  }
  let metadata;
  try { metadata = parseSessionRequest(body, { evaluated: evaluatedEnabled(process.env), customCallers }); }
  catch (error) { return json({ error: error instanceof Error ? error.message : 'Invalid session request.' }, 400); }
  const url = process.env.LIVEKIT_URL!;
  const key = process.env.LIVEKIT_API_KEY!;
  const secret = process.env.LIVEKIT_API_SECRET!;
  const roomName = `relay-room-${randomUUID()}`;
  const service = new RoomServiceClient(url, key, secret);
  try {
    await service.createRoom({ name: roomName, maxParticipants: 2, emptyTimeout: 60, departureTimeout: 10,
      agents: [new RoomAgentDispatch({ agentName: 'relay-voice', metadata: JSON.stringify(metadata) })] });
  } catch { return json({ error: 'Unable to create a voice session.' }, 503); }
  try {
    const token = new AccessToken(key, secret, { identity: `caller-${randomUUID()}`, ttl: 240 });
    token.addGrant({ roomJoin: true, room: roomName, canPublish: true, canPublishSources: [TrackSource.MICROPHONE], canSubscribe: true, canPublishData: false });
    // LIVEKIT_PUBLIC_URL: the address the browser uses when the server reaches LiveKit locally (hosted single service).
    return json({ token: await token.toJwt(), serverUrl: process.env.LIVEKIT_PUBLIC_URL?.trim() || url, roomName });
  } catch {
    try { await service.deleteRoom(roomName); } catch { /* room timeout provides cleanup */ }
    return json({ error: 'Unable to create a voice session.' }, 503);
  }
}

export async function DELETE(request: Request) {
  if (!allowedOrigin(request, process.env)) return json({ error: 'Request origin is not allowed.' }, 403);
  if (!readiness(process.env).configured) return json({ error: 'Voice server is not configured.' }, 503);
  const authorization = request.headers.get('authorization');
  const match = authorization?.match(/^Bearer ([^\s]+)$/i);
  if (!match) return json({ error: 'A valid room token is required.' }, 403);
  const key = process.env.LIVEKIT_API_KEY!;
  const secret = process.env.LIVEKIT_API_SECRET!;
  let room: string | null;
  try { room = authorizedRoom(await new TokenVerifier(key, secret).verify(match[1], 0)); }
  catch { return json({ error: 'A valid room token is required.' }, 403); }
  if (!room) return json({ error: 'A valid room token is required.' }, 403);
  try {
    await new RoomServiceClient(process.env.LIVEKIT_URL!, key, secret).deleteRoom(room);
    return json({ ok: true });
  } catch { return json({ error: 'Unable to end the voice session.' }, 503); }
}
