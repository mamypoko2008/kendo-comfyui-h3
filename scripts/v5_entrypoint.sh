#!/usr/bin/env bash
set -Eeuo pipefail
cd /opt/kendo-v5
root="${KENDO_V5_ROOT:-/workspace/kendo-v5}"
python=/opt/magi2/venv/bin/python
export KENDO_V5_ROOT="$root" MAGI2_WORKSPACE="$root"
mkdir -p "$root"/{models,input,output,user,temp}
export KENDO_RUNTIME_FILE="$root/v5-runtime.json"
sage_args=()
rm -f -- "$KENDO_RUNTIME_FILE"
if KENDO_COMFY_ARGS_FILE="$root/temp/v5-comfy-args.txt" KENDO_SAGE_VERIFY_KERNEL=1 \
    "$python" /opt/kendo-v5/detect_runpod_runtime.py; then
    sage_args+=(--use-sage-attention)
fi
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
  --whitelist-custom-nodes kendo-v5-t8 "${KENDO_V5_UPSCALE_NODE:-kendo-v5-latent-upscaler}" \
  --models-directory "$root/models" --user-directory "$root/user" --input-directory "$root/input" \
  --output-directory "$root/output" --temp-directory "$root/temp" "${sage_args[@]}" &
comfy=$!
trap 'kill "$download" "$page" "$mcp" "$comfy" 2>/dev/null || true; wait || true' EXIT
trap 'exit 143' TERM
trap 'exit 130' INT
wait -n "$page" "$mcp" "$comfy"
