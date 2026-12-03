#!/usr/bin/env bash
set -Eeuo pipefail
cd /opt/magi2
root="${MAGI2_WORKSPACE:-/workspace/magi2}"
python=/opt/magi2/venv/bin/python
pack=/opt/magi2/ComfyUI/custom_nodes/comfyui-magi2-native
export MAGI2_CKPT_ROOT="$root/models/magi2"
mkdir -p "$root"/{input,output,temp,user,models}
workflow_dir="$root/user/default/workflows"
mkdir -p "$workflow_dir"
if [[ ! -e "$workflow_dir/Magi-2 V.1 1080p.json" ]]; then
    cp "$pack/workflows/magi2_model_1080p.json" "$workflow_dir/Magi-2 V.1 1080p.json"
fi
if [[ ! -e "$root/mcp-code" ]]; then
    (umask 077; "$python" -c 'import secrets; print(secrets.token_hex(24))' > "$root/mcp-code")
fi
# Keep the installed node pack in ComfyUI's own custom_nodes directory while
# using the persistent model and media directories.
"$python" /opt/magi2/magi2_download.py > "$root/download.log" 2>&1 &
download_pid=$!
"$python" /opt/magi2/magi2_page.py &
page_pid=$!
/opt/node/bin/node /opt/kendo-mcp/magi2.mjs &
mcp_pid=$!
"$python" /opt/magi2/ComfyUI/main.py --listen 0.0.0.0 --port 8188 \
    --models-directory "$root/models" --user-directory "$root/user" \
    --input-directory "$root/input" --output-directory "$root/output" \
    --temp-directory "$root/temp" &
comfy_pid=$!
trap 'kill "$comfy_pid" "$page_pid" "$download_pid" "$mcp_pid" 2>/dev/null || true; wait || true' EXIT
trap 'exit 143' TERM
trap 'exit 130' INT
wait -n "$comfy_pid" "$page_pid" "$mcp_pid"
