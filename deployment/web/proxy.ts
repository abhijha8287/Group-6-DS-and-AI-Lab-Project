import { NextResponse, type NextRequest } from 'next/server';
import { AUTH_COOKIE, AUTH_COOKIE_MAX_AGE, authCookieValue, basicAuth, hasAuthCookie } from './lib/basic-auth';

// Password-protect a hosted Relay (see lib/basic-auth.ts); off locally. The browser asks for the password once:
// a correct Basic login sets an HttpOnly cookie that lets every later request through, including API calls that
// carry their own Authorization header (ending a call sends the room token as a Bearer token).
export async function proxy(request: NextRequest) {
  const env = process.env;
  const required = !!(env.RELAY_BASIC_AUTH_USER && env.RELAY_BASIC_AUTH_PASSWORD);
  if (required && await hasAuthCookie(request.cookies.get(AUTH_COOKIE)?.value, env)) return NextResponse.next();
  const decision = basicAuth(request.headers.get('authorization'), env);
  if (decision === 'allow') {
    const response = NextResponse.next();
    if (required) response.cookies.set(AUTH_COOKIE, await authCookieValue(env),
      { httpOnly: true, secure: true, sameSite: 'lax', path: '/', maxAge: AUTH_COOKIE_MAX_AGE });
    return response;
  }
  if (decision === 'misconfigured')
    return new NextResponse('Relay requires a password but none is configured.', { status: 503, headers: { 'Cache-Control': 'no-store' } });
  // Only pages ask the browser for the password; an API request without the cookie just fails (no pop-up mid-call).
  const api = request.nextUrl.pathname.startsWith('/api/');
  return new NextResponse('Authentication required.', { status: 401, headers: {
    'Cache-Control': 'no-store', ...(api ? {} : { 'WWW-Authenticate': 'Basic realm="Relay", charset="UTF-8"' }) } });
}
