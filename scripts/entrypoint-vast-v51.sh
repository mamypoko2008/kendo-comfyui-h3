#!/usr/bin/env bash
set -Eeuo pipefail
cd /opt/kendo-v5
unset RUNPOD_POD_ID RUNPOD_API_KEY KENDO_RUNPOD_PODS_KEY
umask 077
state=$(mktemp -d)
children=()
cleanup() {
    for pid in "${children[@]}"; do kill "$pid" 2>/dev/null || true; done
    wait || true
    rm -f -- "$state/page" "$state/comfy"
    rmdir "$state"
}
trap cleanup EXIT
trap 'exit 143' TERM
trap 'exit 130' INT
for endpoint in page comfy; do
    port=13000
    if [[ $endpoint == comfy ]]; then port=18188; fi
    cloudflared tunnel --no-autoupdate --protocol http2 --url "http://127.0.0.1:$port" >"$state/$endpoint" 2>&1 &
    children+=("$!")
done
for attempt in {1..90}; do
    VAST_PAGE_URL=$(grep -Eom1 'https://[a-z0-9-]+\.trycloudflare\.com' "$state/page" || true)
    VAST_COMFY_URL=$(grep -Eom1 'https://[a-z0-9-]+\.trycloudflare\.com' "$state/comfy" || true)
    if [[ -n "$VAST_PAGE_URL" && -n "$VAST_COMFY_URL" ]]; then break; fi
    sleep 1
done
if [[ -z "$VAST_PAGE_URL" || -z "$VAST_COMFY_URL" || "$VAST_PAGE_URL" == "$VAST_COMFY_URL" ]]; then
    echo '[Kendo] Cannot establish HTTPS tunnels. Check outbound Cloudflare access and restart.' >&2
    exit 1
fi
export VAST_PAGE_URL VAST_COMFY_URL
KENDO_PAGE_KEY=$(openssl rand -hex 24)
KENDO_DOWNLOAD_KEY=$(openssl rand -hex 24)
KENDO_COMFY_KEY=$(openssl rand -hex 24)
export KENDO_PAGE_KEY KENDO_DOWNLOAD_KEY KENDO_COMFY_KEY
caddy run --config vast-v51.Caddyfile --adapter caddyfile &
children+=("$!")
unset KENDO_COMFY_KEY VAST_COMFY_URL
( unset KENDO_PAGE_KEY; exec bash /opt/kendo-v5/v5_entrypoint.sh ) &
children+=("$!")
for attempt in {1..180}; do
    if curl -fsS --max-time 2 http://127.0.0.1:3000/ >/dev/null 2>&1 && \
        curl -fsS --max-time 2 http://127.0.0.1:3001/healthz >/dev/null 2>&1; then
        echo "[Kendo] Private Page (do not share): $VAST_PAGE_URL/open/$KENDO_PAGE_KEY"
        break
    fi
    if [[ $attempt == 180 ]]; then echo '[Kendo] Page or MCP failed to start.' >&2; exit 1; fi
    sleep 1
done
unset KENDO_PAGE_KEY
wait -n "${children[@]}"
