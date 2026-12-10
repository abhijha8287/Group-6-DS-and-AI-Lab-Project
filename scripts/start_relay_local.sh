#!/usr/bin/env bash
# Local development only. Calls started in the browser can incur OpenAI charges.
set -euo pipefail
cd "$(dirname "$0")/.."

for file in .env .venv-voice/bin/python .tools/bin/livekit-server deployment/web/.env.local; do
  if [[ ! -f "$file" ]]; then
    printf 'Missing %s. See deployment/web/README.md for voice setup.\n' "$file" >&2
    exit 1
  fi
done
for port in 3000 7880; do
  if lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; then
    printf 'Port %s is already in use. Stop the existing Relay services first.\n' "$port" >&2
    exit 1
  fi
done

set -a
source .env
set +a
: "${OPENAI_API_KEY:?Set OPENAI_API_KEY in the ignored root .env file}"
export RELAY_VOICE_ENABLED=true LIVEKIT_URL=ws://127.0.0.1:7880
export LIVEKIT_API_KEY=devkey LIVEKIT_API_SECRET=secret
mkdir -p .tools/relay
pids=()
cleanup() {
  for pid in "${pids[@]}"; do kill "$pid" 2>/dev/null || true; done
}
trap cleanup EXIT
trap 'exit 130' INT TERM

.tools/bin/livekit-server --dev --bind 127.0.0.1 --node-ip 127.0.0.1 >.tools/relay/livekit.log 2>&1 &
pids+=("$!")
for attempt in {1..50}; do
  if curl --silent --fail http://127.0.0.1:7880/ >/dev/null; then break; fi
  if [[ "$attempt" == 50 ]]; then
    printf 'LiveKit did not start. Check .tools/relay/livekit.log.\n' >&2
    exit 1
  fi
  sleep 0.2
done
.venv-voice/bin/python deployment/relay_agent.py start >.tools/relay/worker.log 2>&1 &
pids+=("$!")
printf 'Open http://127.0.0.1:3000 — choose a business and start a test yourself.\nLogs: .tools/relay/{livekit,worker}.log. Ctrl+C stops the services.\n'
# Clear the provider key before launching Next.js; only the Python worker needs it.
unset OPENAI_API_KEY
npm --prefix deployment/web run dev
