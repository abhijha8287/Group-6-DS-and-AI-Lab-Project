# API reference

Three HTTP services. The **Relay** app is also hosted at **https://relay-production-1e06868b.up.railway.app**: there, every request needs HTTP Basic auth (username `relay`; the password is shared with the instructors and TAs separately and is not in the repository), so add `-u relay:<password>` to the `curl` examples and use the hosted origin instead of `http://127.0.0.1:3000`. The other two are local and loopback only, with no authentication, so do not expose them to a network.

1. **Relay session API** (`deployment/web/app/api/session/route.ts`): the main app's endpoint. It starts and ends a LiveKit voice session. The Relay app also has the **cases API** (§1.1) for the resumable demo.
2. **Text agent API** (`scripts/serve_text_api.py`): the no-key path for reviewers and reproducibility.
3. **Staff page** (`scripts/serve_staff.py`): for the resumable-enquiry feature.

The responses in sections 2 and 3 were captured on 10 December 2026 by running the servers offline (oracle agent, no API key). The Relay responses in section 1 are taken from the route code: running the route needs `npm ci`, LiveKit and, for a call, a paid OpenAI key.

## 1. Relay session API (main app, `deployment/web`)

The Next.js app issues LiveKit tokens and creates and deletes rooms. The Python worker `deployment/relay_agent.py` (with `relay_runtime.py`) joins the room and runs the voice model. Setup: [`deployment/web/README.md`](../deployment/web/README.md).

| Method | Path | Body / headers | Success | Errors |
|---|---|---|---|---|
| `GET` | `/api/session` | | 200 `{"enabled", "configured", "message"}` (server readiness only; it does not show whether a worker is connected) | |
| `POST` | `/api/session` | Same-origin JSON: `{"mode": "cascade" \| "realtime", "agent": {id, name, businessName, instructions, greeting, knowledge, voice, language}, "consent": true}` | 200 `{"token", "serverUrl", "roomName"}`: a room-scoped JWT (4-minute TTL, microphone publish only) and a room dispatched to worker `relay-voice` with a 180-second limit | 403 origin not allowed; 503 voice disabled or LiveKit not configured or room creation failed; 413 body over 32 KiB; 400 invalid JSON or config |
| `DELETE` | `/api/session` | `Authorization: Bearer <room token>` | 200 `{"ok": true}` (room deleted) | 403 bad or missing token or origin; 503 |

Validation:

- `voice` must be one of `alloy`, `coral` or `sage`, and the cascade engine allows `alloy` only.
- `language` must be `en`.
- Field limits: `name` 120, `businessName` 160, `instructions` 8000, `greeting` 1000, `knowledge` 20000 characters.
- Business name and knowledge must not be empty.
- Requests must come from the exact `RELAY_APP_ORIGIN` (default `http://127.0.0.1:3000`), with a matching `Host`.

Example readiness responses (from `lib/session-server.ts`):

```json
{"enabled": false, "configured": false, "message": "Voice sessions are disabled on this server."}
{"enabled": true,  "configured": true,  "message": "Server is configured. Voice worker readiness is not guaranteed."}
```

Example start request (what the browser sends):

```bash
curl -s -X POST http://127.0.0.1:3000/api/session \
  -H 'Origin: http://127.0.0.1:3000' -H 'Content-Type: application/json' \
  -d '{"mode":"realtime","consent":true,"agent":{"id":"solar","name":"Solar enquiry assistant","businessName":"SunGrid Rooftop Solar","instructions":"Disclose that you are an AI assistant. ...","greeting":"Hi, you are speaking with the SunGrid AI assistant.","knowledge":"F1 ...","voice":"alloy","language":"en"}}'
# -> {"token": "<JWT>", "serverUrl": "ws://127.0.0.1:7880", "roomName": "relay-room-<uuid>"}
```

Other session request shapes (same route):

- **Evaluated v3.3 agent:** `{"mode": "evaluated_v3_3", "business": "solar" | "dental" | "furniture", "caller": "C01".."C12" | null, "consent": true}`.
- **Resumable agent:** `{"mode": "resumable_v3", "caller": "C01".."C14" | null, "consent": true}`.

Both need `RELAY_EVALUATED_ENABLED=true`, otherwise 400. On the hosted app, the returned `serverUrl` is `wss://relay-production-1e06868b.up.railway.app` (`LIVEKIT_PUBLIC_URL`).

### 1.1 Cases API (resumable demo, `deployment/web/app/api/cases/route.ts`)

It reads and writes the shared case store through `deployment/relay_cases.py` (the same rules as the offline scenarios).

| Method | Path / body | Success | Errors |
|---|---|---|---|
| `GET` | `/api/cases?view=overview` | 200 `{"store", "handoffs": [...], "cases": [...], "callbacks": [...]}` | 503 store unavailable |
| `GET` | `/api/cases?handoff=H01` | 200 `{"handoff", "title", "contact_name", "crm_context", "case", "history"}` | 404 `unknown_handoff` |
| `GET` | `/api/cases?contact=C13` | 200 `{"contact_id": "C13", "case": <case view> \| null}` | 404 bad contact ID |
| `POST` | `{"action": "resolve", "handoff": "H01", "staff_id": "ST01", "text": "...", "documents": ["..."], "callback_recommended": true, "expected_version": 4}` | 200 `{"resolved": "H01"}` | 400 invalid decision; 409 `handoff_already_resolved` or `version_conflict`; 403 origin |
| `POST` | `{"action": "reset"}` | 200 `{"reset": true}` (store recreated from the seed) | 403 origin |

Example (hosted):

```bash
curl -s -u relay:<password> 'https://relay-production-1e06868b.up.railway.app/api/cases?contact=C13'
# -> {"contact_id": "C13", "case": null}    (before Meera's first call)
```

**Scope.** In both builder engines the Relay agent has one tool, the read-only `lookup_knowledge`. It has **no CRM, booking, callback, handoff or telephony tools**, and its prompt forbids claiming such actions. The tool-calling CRM agent that was evaluated (harness identity, v3.1) is run by `scripts/run_m5_realtime.py` with simulated callers; it is not served over HTTP.

## 2. Text agent API (`scripts/serve_text_api.py`)

```bash
python3 scripts/serve_text_api.py                                   # oracle, offline, http://127.0.0.1:8080
python3 scripts/serve_text_api.py --agent single_v3 --budget-batch <approved-id>   # real agent, v3 harness identity, paid
python3 scripts/serve_text_api.py --port 8081 --host 127.0.0.1
```

| Option | Values | Notes |
|---|---|---|
| `--agent` | `oracle` (default), `single_v2`, `multi`, `single_v3`, `multi_v3` | `oracle` replays the scenario's expected tool calls and uses the **v2 (agent-managed identity)** protocol. The `_v3` agents use harness-managed identity. The realtime v3.1 agent is not served over HTTP |
| `--budget-batch` | ledger batch ID | Required for OpenAI agents; create one with `scripts/approve_text_batch.py` |
| `--host`, `--port` | default `127.0.0.1`, `8080` | |

Limits:

- at most 20 sessions in memory (a new session drops the oldest);
- request body at most 8 KB;
- 12 caller turns per session;
- each session starts from a fresh copy of the synthetic Solar CRM, and every tool call passes through the same validation layer used in the evaluations.

| Method and path | Body | Success | Errors |
|---|---|---|---|
| `GET /health` | | 200 `{"status", "agent"}` | |
| `GET /scenarios` | | 200 list of `{id, category, title}` (16 Solar development scenarios) | |
| `POST /sessions` | `{"scenario": "IN05"}` (default IN05) | 201 `{session_id, scenario, agent, prompt_version, identity_mode, greeting}` | 404 unknown scenario. When 20 sessions are open, the oldest is dropped |
| `POST /sessions/<id>/messages` | `{"text": "..."}` | 200 `{reply, tool_calls[], ended, turns_left}` | 400 `text is required`; 404 unknown session; 502 model or provider failure |
| `GET /sessions/<id>` | | 200 `{session_id, scenario, ended, transcript[], crm_matches_expected_end_state, crm_differences[], blocked_attempts[]}` | 404 |
| `DELETE /sessions/<id>` | | 200 `{"deleted": true}` | 404 |
| anything else | | | 404 `{"error": "not found"}` |

### Example session (oracle, scenario IN05, v2 protocol)

These examples show `verify_identity` and `contact_id` because the oracle uses the archived **v2** protocol. In the final v3/v3.1 system the phone system confirms the caller before the call, `verify_identity` does not exist, and `schedule_callback` is sent as `{"at": "..."}` with no `contact_id` (see the v3 example below).

```bash
$ curl -s 127.0.0.1:8080/health
{"status": "ok", "agent": "oracle"}

$ curl -s -X POST 127.0.0.1:8080/sessions -d '{"scenario":"IN05"}'
{"session_id": "edaf5e537119", "scenario": "IN05", "agent": "oracle", "prompt_version": null,
 "identity_mode": "agent", "greeting": "Hello, you've reached SunGrid Rooftop Solar. How can I help you today?"}

$ curl -s -X POST 127.0.0.1:8080/sessions/edaf5e537119/messages \
    -d '{"text":"I am C01, anika@example.invalid. Can I get a callback at 17:30 on 3 Nov?"}'
{"reply": "That slot is free. Shall I request the callback?",
 "tool_calls": [
   {"name": "verify_identity", "arguments": {"contact_id": "C01", "email": "anika@example.invalid"}, "success": true, "error": null},
   {"name": "check_availability", "arguments": {"at": "2026-11-03T17:30:00+05:30"}, "success": true, "error": null}],
 "ended": false, "turns_left": 11}

$ curl -s -X POST 127.0.0.1:8080/sessions/edaf5e537119/messages -d '{"text":"Yes, I confirm."}'
{"reply": "Thank you for calling. Goodbye.",
 "tool_calls": [{"name": "schedule_callback", "arguments": {"contact_id": "C01", "at": "2026-11-03T17:30:00+05:30"}, "success": true, "error": null}],
 "ended": true, "turns_left": 10}

$ curl -s 127.0.0.1:8080/sessions/edaf5e537119
{"session_id": "edaf5e537119", "scenario": "IN05", "ended": true,
 "transcript": [{"type": "agent", "text": "Hello, you've reached SunGrid Rooftop Solar. ..."},
                {"type": "caller", "text": "I am C01, anika@example.invalid. Can I get a callback at 17:30 on 3 Nov?"},
                {"type": "tool", "name": "verify_identity"}, {"type": "tool", "name": "check_availability"},
                {"type": "agent", "text": "That slot is free. Shall I request the callback?"},
                {"type": "caller", "text": "Yes, I confirm."}, {"type": "tool", "name": "schedule_callback"},
                {"type": "agent", "text": "Thank you for calling. Goodbye."}],
 "crm_matches_expected_end_state": true, "crm_differences": [], "blocked_attempts": []}

$ curl -s -X POST 127.0.0.1:8080/sessions/edaf5e537119/messages -d '{}'
{"error": "text is required"}

$ curl -s -X DELETE 127.0.0.1:8080/sessions/edaf5e537119
{"deleted": true}
```

### v3 / v3.1 tool calls (harness-managed identity)

The same IN05 callback under the v3 protocol, from the offline harness-mode oracle (`scripts/run_identity_oracle_check.py`). The caller is already confirmed as C01 before the first turn:

```json
[{"name": "check_availability", "arguments": {"at": "2026-11-03T17:30:00+05:30"}},
 {"name": "schedule_callback",  "arguments": {"at": "2026-11-03T17:30:00+05:30"}}]
```

If a v3 agent passes `contact_id`, the call fails with `invalid_arguments`. If the session is unverified, any write to an existing record fails with `identity_not_verified`. To serve a real v3 agent over this API use `--agent single_v3` (paid). v3.1 is used by the realtime runner only.

## 3. Staff page (`scripts/serve_staff.py`)

Part of the resumable-enquiry feature. It serves the same case store as `scripts/staff_cases.py`.

```bash
python3 scripts/staff_cases.py init                 # creates data/cases/solar.sqlite (git-ignored)
python3 scripts/serve_staff.py [--db data/cases/solar.sqlite] [--port 8790]
```

| Method and path | Body | Success | Errors |
|---|---|---|---|
| `GET /` | | 200 HTML handoff queue | |
| `GET /handoff/<id>` | | 200 HTML case page: caller-confirmed facts, CRM context not re-confirmed, resume step, sessions, events, decision form | 404 unknown handoff |
| `POST /handoff/<id>/resolve` | JSON `{staff_id, text, documents: [..], callback_recommended, expected_version}` | 200 `{"resolved": "<id>"}` | 403 `same_origin_json_required`; 413 `too_large`; 400 `expected_json_object` or a validation code; 409 `handoff_already_resolved` / `version_conflict`; 404 `not_found` |

Every request must use the exact host `127.0.0.1:<port>` (otherwise 403 `Use the exact loopback URL`). A POST must be JSON with a same-origin `Origin` header.

Example against a freshly initialised store (seed handoff H00):

```bash
$ curl -s 127.0.0.1:8790/          # HTML; the queue reads:
ID    CASE   CONTACT  STATUS    CREATED                    REASON
H00   KH00   C08      pending   2026-11-02T11:00:00+05:30  shared_terrace_permission

$ curl -s -X POST -H 'Content-Type: application/json' -H 'Origin: http://127.0.0.1:8790' \
    127.0.0.1:8790/handoff/H00/resolve \
    -d '{"staff_id":"ST01","text":"Terrace permission confirmed by the society; we can proceed with a site survey.","documents":["Society NOC letter"],"callback_recommended":true,"expected_version":1}'
{"resolved": "H00"}

$ # the same request again
{"error": "handoff_already_resolved"}

$ # from another origin
{"error": "same_origin_json_required"}

$ curl -s -H 'Host: localhost:8790' 127.0.0.1:8790/
Use the exact loopback URL
```

CLI equivalent of the case page (`python3 scripts/staff_cases.py show H00`, before resolving):

```text
Handoff H00 (pending) - case KH00 v1, contact C08
Reason: shared_terrace_permission
Created: 2026-11-02T11:00:00+05:30
Staff question: Who can authorize use of the common terrace?

Caller-confirmed facts (source: caller_confirmed):
  (none)
CRM context, NOT re-confirmed on a call (source: seed_not_reconfirmed):
  roof_permission = society_approval_pending
  source = historical_seed_not_reconfirmed

Resume step: handoff_pending
Active callback: none
```

## 4. Agent tool interface

These are the tools the model calls inside the sandbox, not HTTP endpoints. The schemas are in [`milestones/M4_training/agents/single_agent_v3_tools.json`](../milestones/M4_training/agents/single_agent_v3_tools.json) (v3 and v3.1) and [`single_agent_tools.json`](../milestones/M4_training/agents/single_agent_tools.json) (v2). The case tools are in `src/voice_agent/cases/tools.py`. See [technical documentation §4](technical_doc.md#4-safety-layer-and-tools).
