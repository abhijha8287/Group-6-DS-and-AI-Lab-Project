# Local verification

## Automated

- `npm test`: 11 tests passed (configuration, API boundary helpers, irreversible call-stop state).
- `npm run typecheck`: passed.
- `npm run build`: passed with Next.js 16.4.6.
- Repository Python suite: 225 tests passed, including five provider-free Relay runtime tests.
- Worker/runtime `py_compile`: passed.
- `git diff --check`: passed.

These tests do not establish provider conversation quality or actual RTC cleanup. The lifecycle regression tests exercise state transitions; stable callback use was also checked against the installed LiveKit component's connection effect.

## Browser smoke test

Local Next.js development server: `http://127.0.0.1:3001`, with `RELAY_VOICE_ENABLED=false` and a matching app origin. A separate browser context used synthetic example business details; the app does not ship seeded calls or analytics.

- Edited an agent and business name, added business knowledge, saved and reloaded: values persisted.
- Selected GPT Realtime and Coral, saved and reloaded: engine and supported voice persisted together.
- Mobile navigation opened and exposed its controls. Hidden mobile navigation was removed from the visible/focusable tree using CSS visibility.
- Setup guide opened as a native modal dialog; Escape closed it.
- Call button remained disabled. GET readiness reported disabled; a same-origin POST with a valid draft returned **503**. No session token was requested from a provider.
- At widths 390 and 1440, document width did not exceed viewport width.
- No browser page errors were reported at the end of the smoke test.
- Reviewed saved [desktop](desktop.png) and [mobile](mobile.png) screenshots. Both files were verified present by the browser tool.

## Review corrections

Independent review found a LiveKit reconnect hazard from changing inline callbacks while `connect` stayed true. Callbacks are now stable, and connection **and microphone publication** are disabled as soon as stopping/failure begins. Stop states cannot return to connected; session cleanup is guarded against duplicate execution. Parent state retains actionable connection, microphone and unconfirmed-cleanup errors after the call component unmounts.

Setup instructions and security limitations are now in the main README, including local header spoofing, four-minute token replay, missing authentication and the absence of a hard dollar budget.

## Not verified

No paid calls or worker-provider connections were started. Human microphone/speaker quality, interruptions, browser/device coverage, Realtime/cascade task success, RTC room teardown and usage reconciliation need a separately approved bounded live test. No full accessibility certification or load/production security audit was performed. Do not expose this local prototype publicly.
