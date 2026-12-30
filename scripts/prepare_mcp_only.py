"""Adapt the digest-pinned Vast V5.1.9 release without touching RunPod."""
from pathlib import Path

def change(path, old, new):
    p = Path(path)
    text = p.read_text()
    if text.count(old) != 1:
        raise RuntimeError(f'Base version changed in {path}: {old!r}')
    p.write_text(text.replace(old, new))

def section(path, begin, end, replacement):
    text = Path(path).read_text()
    start = text.index(begin)
    change(path, text[start:text.index(end, start)], replacement)

# Private JSON workflow API. No static site, MCP credential or public Comfy URL.
api = 'v5_page.py'
section(api, 'def public_origin(', 'def files(', '')
change(api, ', comfy_url=public_origin(8188)', '')
section(api, '            if request.path == "/api/v5/connection"', '            if request.path.startswith("/api/v5/jobs/")', '')
change(api, '    def do_GET(self):', '''    def do_HEAD(self):
        return self.send_error(404)

    def do_GET(self):
        if not self.path.startswith("/api/v5/"):
            return self.send_error(404)''')
change(api, '        return shared.base.KendoPageHandler.do_GET(self)\n\n    def from_page',
       '        return self.send_error(404)\n\n    def from_page')

entry = 'v5_entrypoint.sh'
change(entry, 'set -Eeuo pipefail', '''set -Eeuo pipefail
connector_token="${KENDO_CF_TUNNEL_TOKEN:-}"
unset KENDO_CF_TUNNEL_TOKEN''')
section(entry, '/opt/node/bin/node /opt/kendo-mcp/v5.mjs', 'mcp=$!',
        '''KENDO_CF_TUNNEL_TOKEN="$connector_token" "$python" -u /opt/kendo-v5/vast_connector.py &
unset connector_token
''')

mcp = '../kendo-mcp/v5.mjs'
change(mcp, "import { createPodLifecycle } from './v51-pod-lifecycle.mjs';",
       "import { registerSettings, withSettings } from './v51-settings.mjs';")
section(mcp, '  const podLifecycle =', '  return createServer(', '')
section(mcp, '    if (podLifecycle)', "    tool('kendo_v5_list_videos'", '    registerSettings(tool);\n')
change(mcp, 'process.env.VAST_PAGE_URL', 'process.env.VAST_MCP_ORIGIN')
change(mcp, 'shared Page/MCP queue', 'ComfyUI queue')
for value in ['5', "'0.7'", "'9:16'"]:
    change(mcp, '.default(' + value + ')', '.optional()')
change(mcp, 'Defaults to 10.', 'At least one image, video or audio is required. Omitted settings use kendo_v5_get_settings.')
change(mcp, "params => request('generate', params)", "params => request('generate', withSettings(params))")
change(mcp, '      seed,\n    }, params => request(\'generate\'', "      seed: seed.nullable(),\n    }, params => request('generate'")
p = Path(mcp)
p.write_text(p.read_text().replace('the Page or MCP', 'MCP'))
change(mcp, 'Kendo H3 V5 MCP ready', 'Kendo MCP listening internally. Waiting for HTTPS verification.')
