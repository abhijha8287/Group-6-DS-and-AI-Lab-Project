import { allowedOrigin, BodyTooLarge, readBody } from '../../../lib/session-server.ts';
import { runCrm } from '../../../lib/cases-server.ts';
import { parseCreateContact } from '../../../lib/crm.ts';
import { isDemoBusiness } from '../../../lib/evaluated-mode.ts';

// The evaluated mode's persistent demo CRM (synthetic data): the CRM page, the demo page's before/after view and
// the custom-caller form. GET ?business=dental; POST {action: "create_contact", business, name, email} or
// {action: "reset", business}.
export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';

function json(body: unknown, status = 200) {
  return Response.json(body, { status, headers: { 'Cache-Control': 'no-store' } });
}

async function reply(args: string[], body?: unknown) {
  const result = await runCrm(args, body);
  return result.ok ? json(result.data) : json({ error: result.error }, result.status);
}

export async function GET(request: Request) {
  const business = new URL(request.url).searchParams.get('business');
  return isDemoBusiness(business) ? reply(['state', business]) : json({ error: 'unknown_business' }, 404);
}

export async function POST(request: Request) {
  if (!allowedOrigin(request, process.env)) return json({ error: 'origin_not_allowed' }, 403);
  let body: unknown;
  try { body = await readBody(request); }
  catch (error) { return json({ error: error instanceof BodyTooLarge ? 'too_large' : 'expected_json' }, error instanceof BodyTooLarge ? 413 : 400); }
  const fields = body && typeof body === 'object' && !Array.isArray(body) ? body as Record<string, unknown> : {};
  if (fields.action === 'reset') return isDemoBusiness(fields.business) ? reply(['reset', fields.business]) : json({ error: 'unknown_business' }, 404);
  if (fields.action !== 'create_contact') return json({ error: 'unknown_action' }, 400);
  const { action: _, ...rest } = fields;
  let contact;
  try { contact = parseCreateContact(rest); }
  catch (error) { return json({ error: 'invalid_contact', message: error instanceof Error ? error.message : '' }, 400); }
  return reply(['create_contact'], contact);
}
