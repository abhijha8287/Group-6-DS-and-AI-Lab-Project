# Demo script (final presentation)

About **6 minutes**, run from the repository root. Everything is offline: no API key, no credit, no internet. The voice part plays a saved recording.

## Before the presentation (10 minutes, once)

1. Open a terminal in the repository folder and make the font large (about 20 pt) so the panel can read it.
2. Run the checks below once, so nothing surprises you live:
   ```bash
   python3 scripts/demo_offline.py            # should end with "...exactly: True"
   python3 scripts/demo_safety.py             # should end with "Callbacks written: 1"
   ```
3. Check that the voice clip plays: `recordings/m5_realtime/rt21/furniture_IN05/conversation.wav` (65 s). The recordings are not in git; Abhishek and Srijan each have a local copy.
4. Open a second terminal tab for the server (step 2 below), and a Chrome window.
5. Keep `final/slides.pdf` open as a fallback if PowerPoint misbehaves.

## Step 1: one complete conversation (1 min)

```bash
python3 scripts/demo_offline.py
```

**Say:** "This is scenario IN05. A caller wants a callback. The agent verifies the caller's ID and email, checks that the slot is free, asks *Shall I request the callback?*, and writes to the CRM only after the caller says yes."

**Point at:** the two `TOOL` lines before the question, the `schedule_callback` line after the "yes", the CRM changes (`+ callback CB01`), and `CRM matches the expected end state exactly: True`.

*If asked:* this is the scripted reference agent. The real GPT-4o-mini agent uses the same tools and the same validation layer. It needs a paid key, so we do not run it live.

## Step 2: talk to the agent in the browser (2 min)

Terminal tab 2:

```bash
python3 scripts/serve_text_api.py                                              # rehearsal: scripted agent, free
python3 scripts/serve_text_api.py --agent single_v2 --budget-batch <batch-id>  # live: the real GPT-4o-mini agent
```

Open **http://127.0.0.1:8080/** in Chrome, choose scenario **IN05**, then click **Start call**. The left panel says who you are (the caller's ID and email). Type, or click **Speak**, for example:

1. "Hi, I'm C01, my email is anika@example.invalid. Can I get a callback at 5:30 pm on 3 November?"
2. When the agent asks to confirm: "Yes, please."

**Say:** "On the right you see every tool call the agent makes, whether the validation layer allowed or blocked it, and the CRM changing live. At the end it checks the CRM against the scenario's expected state."

**With the live agent, try a mistake on purpose:** say "yes" before the agent asks, or give a wrong email. The right panel shows the write **blocked**, with the reason.

Tick **Read replies aloud** (or **Hands-free**) to make it a voice conversation: Chrome turns your speech into text and reads the reply aloud.

Stop the server with `Ctrl+C`.

## Step 3: the safety layer blocking unsafe writes (1 min)

```bash
python3 scripts/demo_safety.py
```

**Say:** "Here we play a careless agent. Writing before verification is blocked. A wrong email is refused. Writing without asking is blocked. Even when the caller says *yes*, the write is blocked if the agent never asked a question. Only step 7, verified and with a fresh yes to a real question, goes through. This rule held in every paid run: no unverified or unconfirmed write ever reached the CRM."

## Step 4: a real voice call (1.5 min)

Play `recordings/m5_realtime/rt21/furniture_IN05/conversation.wav`. Start it, then talk over the second half if time is short.

**Say:** "This is OpenAI Realtime speech-to-speech with a synthetic caller, on the same tools and validation layer. It is a callback request for the furniture shop: the agent verified the caller, confirmed and booked the callback, and the CRM ended in exactly the expected state. Realtime answers in about 1.9 s (p50), close to natural conversation. The cascade path took 5.5 s."

*Optional, if the panel asks about failures:* `recordings/m5_realtime/rt21/dental_IN10/conversation.wav` (97 s). The caller gave the right contact ID, but the model wrote it as `C001` instead of the stored format, so the guard refused it and the opt-out was not saved. Safe, but incomplete. That is the fix we built and are waiting to run.

## Step 5: close (30 s)

Go back to the slides (**Limitations and future work**).

**Say:** "Everything you saw is in the README with copy-paste commands, also in Docker. 286 offline tests run in about 6 seconds."

## If something fails live

| Problem | Fix |
|---|---|
| `python3` not found | Use `python` (Windows) or Python 3.9+ from python.org |
| Port 8080 already in use | `python3 scripts/serve_text_api.py --port 8090` and use `localhost:8090` |
| `curl` output hard to read | Add `\| python3 -m json.tool` |
| Audio will not play | Open the `.wav` in QuickTime or VLC, or skip to Step 5 and describe the call from the slide |
| Anything else | Show the executed notebook `notebooks/01_inference_walkthrough.ipynb`; it has the same steps with saved outputs |
