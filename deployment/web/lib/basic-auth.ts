// HTTP Basic auth for a hosted Relay (for example on Railway). Off when neither variable is set, so local use is
// unchanged; on when RELAY_BASIC_AUTH_USER and RELAY_BASIC_AUTH_PASSWORD are both set. RELAY_REQUIRE_AUTH=true makes
// a missing pair fail closed (every request refused) instead of silently serving the site without a password.

export type AuthDecision = 'allow' | 'challenge' | 'misconfigured';

function sameText(a: string, b: string): boolean {
  // Compare every character whatever the first difference, so the time taken says nothing about the password.
  let diff = a.length ^ b.length;
  for (let i = 0; i < Math.max(a.length, b.length); i++) diff |= (a.charCodeAt(i) || 0) ^ (b.charCodeAt(i) || 0);
  return diff === 0;
}

export function basicAuth(header: string | null, env: Record<string, string | undefined>): AuthDecision {
  const user = env.RELAY_BASIC_AUTH_USER ?? '';
  const password = env.RELAY_BASIC_AUTH_PASSWORD ?? '';
  if (!user || !password) return env.RELAY_REQUIRE_AUTH === 'true' ? 'misconfigured' : 'allow';
  const match = header?.match(/^Basic ([A-Za-z0-9+/=]+)$/);
  if (!match) return 'challenge';
  let decoded: string;
  try { decoded = new TextDecoder('utf-8', { fatal: true }).decode(Uint8Array.from(atob(match[1]), c => c.charCodeAt(0))); }
  catch { return 'challenge'; }
  const split = decoded.indexOf(':');
  if (split < 0) return 'challenge';
  const okUser = sameText(decoded.slice(0, split), user);
  const okPassword = sameText(decoded.slice(split + 1), password);
  return okUser && okPassword ? 'allow' : 'challenge';
}

export const AUTH_COOKIE = 'relay_auth';
export const AUTH_COOKIE_MAX_AGE = 7 * 24 * 3600;

/** The login cookie's value: a SHA-256 of the configured user and password, so changing the password logs everyone out. */
export async function authCookieValue(env: Record<string, string | undefined>): Promise<string> {
  const data = new TextEncoder().encode(`relay-auth-v1:${env.RELAY_BASIC_AUTH_USER ?? ''}:${env.RELAY_BASIC_AUTH_PASSWORD ?? ''}`);
  const digest = new Uint8Array(await crypto.subtle.digest('SHA-256', data));
  return Array.from(digest, byte => byte.toString(16).padStart(2, '0')).join('');
}

export async function hasAuthCookie(cookie: string | undefined, env: Record<string, string | undefined>): Promise<boolean> {
  return !!cookie && sameText(cookie, await authCookieValue(env));
}
