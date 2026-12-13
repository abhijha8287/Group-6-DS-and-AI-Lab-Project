import { allowedOrigin, BodyTooLarge, readBody } from '../../../lib/session-server.ts';
import { runCases } from '../../../lib/cases-server.ts';
import { CONTACT_ID, HANDOFF_ID, parseResolveRequest } from '../../../lib/resumable-mode.ts';

// The resumable demo's case store, for the Staff page and the caller page (synthetic data, loopback only).
// GET ?view=overview | ?handoff=H01 | ?contact=C13; POST {action: "resolve", ...} or {action: "reset"}.
export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';

function json(body: unknown, status = 200) {
  return Response.json(body, { status, headers: { 'Cache-Control': 'no-store' } });
}

async function reply(args: string[], body?: unknown) {
  const result = await runCases(args, body);
  return result.ok ? json(result.data) : json({ error: result.error }, result.status);
}

export async function GET(request: Request) {
  const params = new URL(request.url).searchParams;
  const handoff = params.get('handoff');
  const contact = params.get('contact');
  if (handoff !== null) return HANDOFF_ID.test(handoff) ? reply(['handoff', handoff]) : json({ error: 'unknown_handoff' }, 404);
  if (contact !== null) return CONTACT_ID.test(contact) ? reply(['case', contact]) : json({ error: 'unknown_contact' }, 404);
  return reply(['overview']);
}

export async function POST(request: Request) {
  if (!allowedOrigin(request, process.env)) return json({ error: 'origin_not_allowed' }, 403);
  let body: unknown;
  try { body = await readBody(request); }
  catch (error) { return json({ error: error instanceof BodyTooLarge ? 'too_large' : 'expected_json' }, error instanceof BodyTooLarge ? 413 : 400); }
  const action = body && typeof body === 'object' && !Array.isArray(body) ? (body as Record<string, unknown>).action : undefined;
  if (action === 'reset') return reply(['reset']);
  if (action !== 'resolve') return json({ error: 'unknown_action' }, 400);
  const { action: _, ...rest } = body as Record<string, unknown>;
  let decision;
  try { decision = parseResolveRequest(rest); }
  catch (error) { return json({ error: 'invalid_decision', message: error instanceof Error ? error.message : '' }, 400); }
  return reply(['resolve'], decision);
}
