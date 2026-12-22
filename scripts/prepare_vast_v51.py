"""Adapt the pinned release at image build time. Fail on unexpected upstream changes."""
from pathlib import Path


def replace(path, before, after):
    source = Path(path).read_text()
    if source.count(before) != 1:
        raise RuntimeError(f"Unexpected V5.1 source in {path}: {before!r}")
    Path(path).write_text(source.replace(before, after))


replace("v5_entrypoint.sh", "--listen 0.0.0.0", "--listen 127.0.0.1")
replace("v5_page.py",
        '    return f"https://{POD}-{port}.proxy.runpod.net" if POD else f"http://127.0.0.1:{port}"',
        '    return os.environ["VAST_PAGE_URL"] + ("/open-comfy" if port == 8188 else "")')
mcp = "/opt/kendo-mcp/v5.mjs"
text = Path(mcp).read_text()
start = text.index("  const origin = process.env.RUNPOD_POD_ID")
end = text.index("  createV5Mcp(code, page, origin, mcpOrigin).listen", start)
replace(mcp, text[start:end], """  const mcpOrigin = process.env.VAST_PAGE_URL;
  const origin = mcpOrigin + '/download/' + process.env.KENDO_DOWNLOAD_KEY;
""")
replace(mcp, ".listen(port, '0.0.0.0'", ".listen(port, '127.0.0.1'")
