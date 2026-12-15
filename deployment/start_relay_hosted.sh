#!/usr/bin/env bash
# Hosted Relay in one container: LiveKit, the Python worker, the Next.js app and Caddy on $PORT.
# Call audio uses ICE over TCP through the host's TCP proxy (RAILWAY_TCP_PROXY_DOMAIN/PORT -> container port 7881):
# LiveKit listens on the proxy's public port number and socat forwards 7881 to it, so the address LiveKit
# advertises to browsers is exactly the proxy's public address.
set -uo pipefail
cd /app
export PORT="${PORT:-3000}"
mkdir -p "$(dirname "${RELAY_CASES_DB:-/data/cases.sqlite}")" "${RELAY_SESSIONS_DIR:-/data/relay-sessions}" "${RELAY_CRM_DIR:-/data/crm}"
: "${LIVEKIT_API_KEY:?}" "${LIVEKIT_API_SECRET:?}" "${RAILWAY_TCP_PROXY_DOMAIN:?add a TCP proxy to port 7881}" "${RAILWAY_TCP_PROXY_PORT:?}"

MEDIA_PORT="$RAILWAY_TCP_PROXY_PORT"
NODE_IP="$(python -c 'import socket,sys; print(socket.gethostbyname(sys.argv[1]))' "$RAILWAY_TCP_PROXY_DOMAIN")"
cat > /tmp/livekit.yaml <<YAML
port: 7880
bind_addresses: ["0.0.0.0"]
rtc:
  tcp_port: ${MEDIA_PORT}
  udp_port: 7882
  use_external_ip: false
  node_ip: ${NODE_IP}
keys:
  ${LIVEKIT_API_KEY}: ${LIVEKIT_API_SECRET}
logging:
  level: info
YAML
echo "LiveKit media over TCP at ${RAILWAY_TCP_PROXY_DOMAIN}:${MEDIA_PORT} (${NODE_IP})"

pids=()
/usr/local/bin/livekit-server --config /tmp/livekit.yaml & pids+=($!)
# Forward through the container's own address, not 127.0.0.1: LiveKit's ICE ignores peers that come from loopback.
CONTAINER_IP="$(python -c 'import socket; s=socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.connect(("8.8.8.8", 80)); print(s.getsockname()[0])')"
echo "media forwarder: :7881 -> ${CONTAINER_IP}:${MEDIA_PORT}"
socat TCP-LISTEN:7881,fork,reuseaddr TCP:"${CONTAINER_IP}":"${MEDIA_PORT}" & pids+=($!)
for i in $(seq 1 50); do python -c 'import urllib.request; urllib.request.urlopen("http://127.0.0.1:7880/", timeout=1)' 2>/dev/null && break; sleep 0.2; done
LIVEKIT_URL=ws://127.0.0.1:7880 python deployment/relay_agent.py start & pids+=($!)
# Only the worker needs the OpenAI key; the web app never sees it.
(cd deployment/web && exec env -u OPENAI_API_KEY LIVEKIT_URL=http://127.0.0.1:7880 \
  node node_modules/next/dist/bin/next start --hostname 127.0.0.1 --port 3001) & pids+=($!)
caddy run --config deployment/Caddyfile.relay --adapter caddyfile & pids+=($!)

trap 'kill "${pids[@]}" 2>/dev/null' TERM INT
wait -n "${pids[@]}"
status=$?
echo "a Relay process exited ($status); stopping the container"
kill "${pids[@]}" 2>/dev/null
wait
exit "$status"
