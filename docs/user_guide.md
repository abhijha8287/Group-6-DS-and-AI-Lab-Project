# User guide

Simple, step-by-step instructions.

**Quickest way to try it: the hosted app at https://relay-production-1e06868b.up.railway.app.** Your browser asks for a username and password: the username is `relay`, and the password is shared with the instructors and TAs separately. Allow microphone access when asked. The steps are the same as in section 2, at this address instead of `http://127.0.0.1:3000`:

1. **Try the demo** (`/`): pick a business and who you are, tick the consent box and press **Start call**. Say one of the **Things to try**.
2. **Resumable enquiries** (`/resumable`), the novelty feature:
   1. Pick **Meera**. On the first call, say your electricity bill is in your spouse's name and ask which documents you need. Confirm the details when they are read back, agree to a staff review, then hang up.
   2. Open **Staff** (`/staff`), click Meera's handoff, write the decision and the documents to bring, and press **Save decision**.
   3. Call again as Meera. The assistant tells you the staff answer without asking for the bill details again. Ask for a callback on Friday at 3 pm, then say "Actually, make it 4". It reads back Friday at 4 pm and saves only after you say yes.
   4. The **case record** panel shows what the store kept. **Reset demo cases** on the Staff page starts again.
3. **Call logs** (`/sessions`): open any call to see every step, including each tool call.

Each call is a paid call (up to about 40 cents, 3 minutes at most). Audio on the hosted app travels over TCP, so it can lag a little more than a local run.

- **Section 2** is the main app, the **Relay** voice workspace (Next.js). Talking to it needs an OpenAI key and costs money; editing agents does not.
- **Sections 3–6** run offline, cost nothing and need no API key. This is the path for reviewers and for checking reproducibility.
- **Section 7** is the paid realtime CRM agent that was evaluated.

Screenshots: *pending* (a short demo video and screenshots of the staff page will be added). <!-- TODO screenshots / demo video link -->

## 1. Get the code

1. Install Python 3.9 or newer (check with `python3 --version`).
2. Open a terminal and run:

   ```bash
   git clone https://github.com/abhijha8287/Group-6-DS-and-AI-Lab-Project.git
   cd Group-6-DS-and-AI-Lab-Project
   ```

Nothing else needs installing for sections 3–6.

## 2. The main app: Relay voice workspace

Relay is a local web app for setting up a voice assistant for a business and talking to it through your microphone. It has three ready-made fictional businesses (solar, dental, furniture).

Relay has two pages:

- **http://127.0.0.1:3000** is the simple **Try the demo** page: pick a business (solar, dental or furniture), pick who you are (one of four returning customers, each with a short story, or **New caller**), read that persona's **Things to try** ideas, tick the one consent box and press **Start call**. During the call you see the live transcript, an **End call** button and **What the agent saved**. It always uses the evaluated v3.3 agent (section 7 below), so it needs `RELAY_EVALUATED_ENABLED=true`; otherwise it says "The demo isn't switched on here" and offers no call button.
- **http://127.0.0.1:3000/builder** (the **Advanced** link) is the original agent builder described below; it works as before.
- **http://127.0.0.1:3000/sessions** (the **Call logs** link) shows every step of each evaluated call: what the caller said, what the agent said, each tool call with its arguments, result, time and status (OK, failed, or blocked by the safety guard), and for every knowledge search (`search_docs`, BM25) the facts it found with their scores. The same timeline appears under the call on the demo page while you talk, and in the builder's evaluated mode. Calls are kept in your browser tab only, unless you set `RELAY_SAVE_SESSIONS=true` in the root `.env` (worker) **and** `deployment/web/.env.local`: then the worker saves one file per call in `recordings/relay-sessions/` (ignored by Git; change it with `RELAY_SESSIONS_DIR` in both files), with the timeline plus LiveKit's own session report (chat history and token usage), and every call shows up under Call logs.

**Without a key (configure only):**

1. Install Node 24.
2. Run:

   ```bash
   cd deployment/web
   npm ci --ignore-scripts
   cp .env.example .env.local      # keep RELAY_VOICE_ENABLED=false
   npm run dev
   ```

3. Open **http://127.0.0.1:3000/builder**. You can create and edit agents, add business knowledge, choose an engine (cascade or GPT Realtime) and a voice, and save. The call button stays disabled, and the setup dialog explains why.

**With a key (real calls; OpenAI charges apply):**

1. Prepare these once (see [`deployment/web/README.md`](../deployment/web/README.md)):
   - the Python 3.12 voice environment (`.venv-voice`, `requirements-voice.txt`);
   - the LiveKit server binary at `.tools/bin/livekit-server`;
   - `OPENAI_API_KEY` in the root `.env`;
   - `deployment/web/.env.local` with `RELAY_VOICE_ENABLED=true` and the local LiveKit values.
2. From the repository root, run `bash scripts/start_relay_local.sh`. It starts LiveKit, the Python worker (`deployment/relay_agent.py`) and the web app, and writes logs to `.tools/relay/`.
3. Open **http://127.0.0.1:3000/builder**. Choose the solar, dental or furniture assistant and click **Save changes**.
4. Choose an engine, accept the audio-processing consent, click **Start test call** and allow microphone access.
5. Ask a short question. Use **End call** before switching business or engine. Each call stops after three minutes. That is a time limit, not a spending cap.
6. Press Ctrl+C in the launch terminal to stop everything.

`scripts/start_relay_local.sh` starts LiveKit, the Python worker and the Next.js app; the three business presets (Solar, Dental, Furniture) are in `deployment/web/lib/business-presets.ts`.

What Relay can and cannot do: by default it answers from the business knowledge, using the read-only `lookup_knowledge` tool. It **cannot** book callbacks, change CRM records or hand off to staff, and it says so. The CRM tool-calling agent we evaluated is in section 7.

**Optional: talk to the evaluated agent (mode `evaluated_v3_3`, off by default, costs money per call).** For the solar, dental and furniture assistants, Relay can run the same agent we evaluated: the single GPT Realtime agent with the frozen v3.3 prompt, the per-business CRM tools and the same safety checks (identity set by the phone system, a spoken yes before each write, no invented IDs or emails). It reuses the evaluation code in `scripts/run_m5_realtime.py`; nothing is copied.

1. Add `RELAY_EVALUATED_ENABLED=true` to the root `.env` (read by the worker) **and** to `deployment/web/.env.local`. Optionally set `RELAY_EVALUATED_MODEL=gpt-realtime-2.1-mini` in the root `.env`; the default is `gpt-realtime-2.1`.
2. Start Relay as above. The easiest way in is the **Try the demo** home page (http://127.0.0.1:3000); the steps below use the builder at `/builder` instead.
3. Under **Agent version**, choose **Evaluated agent · v3.3**. Only GPT Realtime is offered. Pick a **Caller**: a confirmed demo customer (for example "Confirmed: Anika Demo (C01)") or **Unconfirmed caller**. This stands in for the phone system's caller check.
4. Start the call. Ask something that needs a write, for example "please stop calling me" or "can I get a callback tomorrow at 11?". The agent must ask you to confirm; say "yes".
5. The **Saved this call** panel lists the records the agent actually wrote (new enquiries, updates, callbacks, appointments, handoffs, opt-outs). Each call starts from a fresh copy of the demo CRM, and nothing is kept afterwards.

Cost: roughly $0.10–0.40 per three-minute call on `gpt-realtime-2.1` and $0.03–0.12 on `gpt-realtime-2.1-mini` (estimated from the v3.3 evaluation calls in the cost ledger; Relay calls are not charged through the ledger and have no dollar cap). Differences from the evaluation: you speak live and can interrupt, audio is not 8 kHz phone audio, and no test fixtures are loaded. Relay instead uses the live India time, keeps what the agent saves in a per-business demo CRM (see `/crm`, with a reset button) and answers availability from a demo calendar (10:00–18:00, 30-minute slots, no double booking), so dental appointments and furniture callbacks can be booked.

Screenshots: *pending*. <!-- TODO Relay screenshots -->

## 3. Check that everything works (one command)

```bash
bash scripts/reproduce.sh
```

This runs the tests, data checks, safety checks, the novelty-feature checks and the demo, one after another. It takes about one minute and ends with a table in which every line says `PASS`. The detailed logs are in `build/reproduce/`.

## 4. Watch one phone conversation

```bash
python3 scripts/demo_offline.py              # a caller asks for a callback
python3 scripts/demo_offline.py --list       # all 16 conversations you can try
python3 scripts/demo_offline.py --task IN03  # a case that must go to a human
```

You will see:

- the conversation;
- every tool the agent called;
- what changed in the customer database (CRM);
- whether the result matches the expected one. The last line should say `CRM matches the expected end state exactly: True`.

The "agent" here is a scripted replay of the correct answer (the *oracle*). It shows how the system works without paying for a model.

## 5. Talk to the text agent through the local API

1. Start the server: `python3 scripts/serve_text_api.py`.
2. In a second terminal:

   ```bash
   curl -s -X POST 127.0.0.1:8080/sessions -d '{"scenario":"IN05"}'
   # copy the session_id from the answer, then:
   curl -s -X POST 127.0.0.1:8080/sessions/<session_id>/messages -d '{"text":"I am C01, anika@example.invalid. Can I get a callback at 17:30 on 3 Nov?"}'
   curl -s -X POST 127.0.0.1:8080/sessions/<session_id>/messages -d '{"text":"Yes, I confirm."}'
   curl -s 127.0.0.1:8080/sessions/<session_id>
   ```

3. Stop the server with Ctrl+C.

All endpoints, with real responses, are in the [API reference](api_doc.md). To use a real model instead of the oracle, see [README §6](../README.md#6-run-it).

## 6. Staff: handle a handoff (novelty feature)

When the agent cannot decide something itself (for example, the electricity bill is in the caller's spouse's name), it creates a **handoff** for staff. Staff record a decision, and the next time the caller rings, the agent tells them the decision and continues from where they left off.

**Command line:**

```bash
python3 scripts/staff_cases.py init            # creates data/cases/solar.sqlite from the synthetic seed
python3 scripts/staff_cases.py list            # the queue of handoffs
python3 scripts/staff_cases.py show H00        # what the caller confirmed, and what is only old CRM data
python3 scripts/staff_cases.py resolve H00 --staff ST01 \
    --text "The society confirmed terrace use; we can book a site survey." \
    --document "Society NOC letter" --callback-recommended --expected-version 1
```

`resolve` works only once per handoff. With `--expected-version` it refuses if the case changed since you looked at it.

**Browser page:** run `python3 scripts/serve_staff.py` and open **http://127.0.0.1:8790** (use exactly this address, not `localhost`). Click a handoff, fill in the form and press *Resolve*.

To start again, delete `data/cases/solar.sqlite` and run `init` again. The file is git-ignored.

**See the whole feature work offline:**

```bash
python3 scripts/run_resumable.py --mode offline --out build/resumable_demo
```

This runs all 12 multi-call scenarios, including R01 (spouse's bill → staff decision → caller resumes and books a callback), plus five "bad agent" checks that must be blocked.

## 7. The evaluated realtime CRM agent (paid; needs an OpenAI key)

1. Copy `.env.example` to `.env` and set `OPENAI_API_KEY`. Set a spending limit in the OpenAI console too.
2. Create the voice environment (Python 3.12):

   ```bash
   python3.12 -m venv .venv-voice
   .venv-voice/bin/python -m pip install -r requirements-voice.txt
   ```

3. Do a dry run first (no calls, no cost):

   ```bash
   .venv-voice/bin/python scripts/run_m5_realtime.py --model gpt-realtime-2.1-mini --scope writes --prompt-version v3_1 --dry-run
   ```

4. Do a real run only with an approved cap, for example `--approval "Name, date: reason" --group-cap 1.00`. Each simulated call takes one to five minutes and costs about $0.07 (mini) to $0.15 (full model) on average in the M5 runs.

This runner uses simulated callers, so the runs are repeatable. To talk to an agent yourself, use Relay (section 2).

## 8. If something goes wrong

See [README §11 Troubleshooting](../README.md#11-troubleshooting). The most common problems:

- **Port in use:** add `--port 8081`.
- **`audioop` missing:** use Python 3.12.
- **`BudgetError`:** paid calls need an approved batch.
