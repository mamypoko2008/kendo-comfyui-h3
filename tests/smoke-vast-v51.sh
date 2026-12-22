#!/usr/bin/env bash
# No GPU, external tunnel, model download or live instance required.
set -Eeuo pipefail
export VAST_PAGE_URL=https://page.example VAST_COMFY_URL=https://comfy.example
export KENDO_PAGE_KEY=pagekey KENDO_COMFY_KEY=comfykey KENDO_DOWNLOAD_KEY=downloadkey
export KENDO_V5_ROOT=$(mktemp -d)
export KENDO_V5_MCP_CODE=$(openssl rand -hex 24)
echo "$KENDO_V5_MCP_CODE" > "$KENDO_V5_ROOT/mcp-code"
mkdir -p "$KENDO_V5_ROOT/output/KendoV5"
touch "$KENDO_V5_ROOT/output/KendoV5/Draft_1122334455667788_00001_.mp4"
caddy run --config vast-v51.Caddyfile --adapter caddyfile &
gateway=$!
/opt/magi2/venv/bin/python v5_page.py &
page=$!
/opt/node/bin/node /opt/kendo-mcp/v5.mjs &
mcp=$!
trap 'kill "$gateway" "$page" "$mcp" || true; wait || true; rm -rf -- "$KENDO_V5_ROOT"' EXIT
/opt/magi2/venv/bin/python - <<'PY'
from http.client import HTTPConnection
import os, json, time
from v5_models import EROS_MODEL, FILES
assert EROS_MODEL.startswith("10Eros_")
print(sum(size for _, _, size in FILES), "bytes")
cookie = {"Cookie": "__Host-kendo=pagekey", "X-Kendo-V5":"1"}
def get(path, status=200, headers=None, body=None, port=13000):
    conn = HTTPConnection("127.0.0.1", port, timeout=5)
    conn.request("GET" if body is None else "POST", path, body, headers or {})
    res = conn.getresponse()
    data = res.read()
    conn.close()
    assert res.status == status, (res.status, path, data[:300])
    return res, data
for _ in range(60):
    try:
        get("/healthz", port=3001)
        get("/", headers=cookie)
        break
    except (OSError, AssertionError):
        time.sleep(.25)
get("/",403)
get("/api/v5/connection",403,{"X-Kendo-V5":"1"})
get("/",403,port=18188)
assert "__Host-kendo=pagekey;" in get("/open/pagekey",303)[0].getheader("Set-Cookie")
assert b'V5.1' in get("/",headers=cookie)[1]
assert get("/open-comfy",303,cookie)[0].getheader("Location") == "https://comfy.example/open/comfykey"
assert "comfykey" in get("/open/comfykey",303,port=18188)[0].getheader("Set-Cookie")
path = "/mcp/" + os.environ["KENDO_V5_MCP_CODE"]
assert json.loads(get("/api/v5/connection",headers=cookie)[1])["url"] == "https://page.example" + path
get("/mcp/invalid",404)
get("/download/downloadkey/api/v5/connection",403)
def rpc(method, **params):
    body = json.dumps(dict(jsonrpc="2.0", id=1, method=method, params=params))
    return json.loads(get(path,200,{"Content-Type":"application/json","Accept":"application/json, text/event-stream"},body)[1])["result"]
tools = {t["name"] for t in rpc("tools/list")["tools"]}
assert {"kendo_v5_generate","kendo_v5_upscale"} <= tools and not any("runpod" in name for name in tools)
def call(name):
    return rpc("tools/call", name=name, arguments={})["structuredContent"]
for kind in ["local","upscale"]:
    link = call("kendo_v5_create_" + kind + "_upload")["upload_url"]
    assert link.startswith("https://page.example/local-upload/")
    get(link.removeprefix("https://page.example"))
video = call("kendo_v5_list_videos")["videos"][0]["url"]
assert video.startswith("https://page.example/download/downloadkey/api/v5/video?file="), video
PY
