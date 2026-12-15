import { dispatchMetadata, parseAgent, type Engine } from './agent-config.ts';
import { EVALUATED_MODE, evaluatedMetadata } from './evaluated-mode.ts';
import { RESUMABLE_MODE, resumableMetadata } from './resumable-mode.ts';

const MAX_BODY = 32 * 1024;
export class BodyTooLarge extends Error {}

export function readiness(env: Record<string, string | undefined>) {
  const enabled = env.RELAY_VOICE_ENABLED === 'true';
  let validUrl = false;
  try {
    const url = new URL(env.LIVEKIT_URL ?? '');
    validUrl = ['ws:', 'wss:', 'http:', 'https:'].includes(url.protocol) && !url.username && !url.password;
  } catch { /* invalid URL */ }
  const configured = validUrl && !!env.LIVEKIT_API_KEY?.trim() && !!env.LIVEKIT_API_SECRET?.trim();
  return {
    enabled, configured,
    message: !enabled ? 'Voice sessions are disabled on this server.' : !configured
      ? 'Configure LIVEKIT_URL, LIVEKIT_API_KEY, and LIVEKIT_API_SECRET on the server.'
      : 'Server is configured. Voice worker readiness is not guaranteed.',
  };
}

// Same-origin check for state-changing requests. Locally the origin must be a loopback address. A hosted Relay sets
// RELAY_PUBLIC_ORIGIN=true with an https RELAY_APP_ORIGIN (its public domain); behind the host's proxy the public host
// may arrive as X-Forwarded-Host. Not authentication: the hosted site also needs Basic auth (proxy.ts).
export function allowedOrigin(request: Request, env: Record<string, string | undefined>): boolean {
  const origin = env.RELAY_APP_ORIGIN ?? 'http://127.0.0.1:3000';
  try {
    const url = new URL(origin);
    if (url.origin !== origin || request.headers.get('origin') !== origin) return false;
    if (env.RELAY_PUBLIC_ORIGIN === 'true' && url.protocol === 'https:')
      return [request.headers.get('host'), request.headers.get('x-forwarded-host')].includes(url.host);
    return ['http:', 'https:'].includes(url.protocol)
      && ['localhost', '127.0.0.1', '[::1]'].includes(url.hostname)
      && request.headers.get('host') === url.host;
  } catch { return false; }
}

export async function readBody(request: Request): Promise<unknown> {
  if (!request.body) throw new Error('Expected a JSON body.');
  const reader = request.body.getReader();
  const chunks: Uint8Array[] = [];
  let length = 0;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      length += value.byteLength;
      if (length > MAX_BODY) {
        void reader.cancel().catch(() => {});
        throw new BodyTooLarge();
      }
      chunks.push(value);
    }
  } finally { reader.releaseLock(); }
  const bytes = new Uint8Array(length);
  let offset = 0;
  for (const chunk of chunks) { bytes.set(chunk, offset); offset += chunk.length; }
  try { return JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(bytes)); }
  catch { throw new Error('Expected a valid JSON body.'); }
}

export function parseSession(value: unknown) {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('Expected a session request.');
  const body = value as Record<string, unknown>;
  if (Object.keys(body).length !== 3 || !('mode' in body) || !('agent' in body) || body.consent !== true)
    throw new Error('Provide mode, agent, and consent: true.');
  if (body.mode !== 'cascade' && body.mode !== 'realtime') throw new Error('Choose a supported voice engine.');
  return dispatchMetadata(parseAgent(body.agent), body.mode as Engine);
}

// Version-2 request for the evaluated agent, version-3 for the resumable agent; anything else goes to the unchanged
// version-1 parseSession.
export function parseSessionRequest(value: unknown, options: { evaluated: boolean; customCallers?: readonly string[] }) {
  const body = value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : null;
  if (body?.mode === RESUMABLE_MODE) {
    if (Object.keys(body).sort().join(',') !== 'caller,consent,mode' || body.consent !== true)
      throw new Error('Provide mode, caller, and consent: true.');
    if (!options.evaluated) throw new Error('The resumable agent is off on this server. Set RELAY_EVALUATED_ENABLED=true to allow it.');
    return resumableMetadata(body.caller);
  }
  if (body?.mode !== EVALUATED_MODE) return parseSession(value);
  if (Object.keys(body).sort().join(',') !== 'business,caller,consent,mode' || body.consent !== true)
    throw new Error('Provide mode, business, caller, and consent: true.');
  if (!options.evaluated) throw new Error('The evaluated agent is off on this server. Set RELAY_EVALUATED_ENABLED=true to allow it.');
  return evaluatedMetadata(body.business, body.caller, options.customCallers);
}

export function authorizedRoom(claims: { sub?: string; video?: { roomJoin?: boolean; room?: string } }): string | null {
  if (!claims.sub?.startsWith('caller-') || !claims.video?.roomJoin || !claims.video.room?.startsWith('relay-room-')) return null;
  return claims.video.room;
}
