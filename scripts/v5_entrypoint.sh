#!/usr/bin/env bash
set -Eeuo pipefail
cd /opt/kendo-v5
root="${KENDO_V5_ROOT:-/workspace/kendo-v5}"
python=/opt/magi2/venv/bin/python
export KENDO_V5_ROOT="$root" MAGI2_WORKSPACE="$root"
mkdir -p "$root"/{models,input,output,user,temp}
if [[ ! -s "$root/mcp-code" ]]; then
    (umask 077; "$python" -c 'import secrets; print(secrets.token_hex(24))' > "$root/mcp-code")
fi
export KENDO_V5_MCP_CODE="$(tr -d '[:space:]' < "$root/mcp-code")"
"$python" /opt/kendo-v5/download.py > "$root/download.log" 2>&1 &
download=$!
"$python" /opt/kendo-v5/v5_page.py &
page=$!
/opt/node/bin/node /opt/kendo-mcp/v5.mjs &
mcp=$!
cd /opt/magi2/ComfyUI
"$python" main.py --listen 0.0.0.0 --port 8188 --disable-auto-launch --disable-all-custom-nodes \
  --whitelist-custom-nodes kendo-v5-t8 kendo-v5-kandinsky \
  --models-directory "$root/models" --user-directory "$root/user" --input-directory "$root/input" \
  --output-directory "$root/output" --temp-directory "$root/temp" &
comfy=$!
trap 'kill "$download" "$page" "$mcp" "$comfy" 2>/dev/null || true; wait || true' EXIT
trap 'exit 143' TERM
trap 'exit 130' INT
wait -n "$page" "$mcp" "$comfy"
