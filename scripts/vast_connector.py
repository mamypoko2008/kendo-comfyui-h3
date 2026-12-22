"""Keep the GPU worker independent from Cloudflare and publish only a verified connector."""
import http.client
import json
import os
import re
import secrets
import signal
import subprocess
import tempfile
import time
from contextlib import contextmanager
from urllib.parse import urlsplit

CODE = os.environ["KENDO_V5_MCP_CODE"]
TOOLS = {"kendo_v5_status", "kendo_v5_get_settings", "kendo_v5_set_settings", "kendo_v5_upscale"}
if os.environ.get("KENDO_V5_UPSCALE_ONLY") != "1":
    TOOLS.add("kendo_v5_generate")


@contextmanager
def process(cmd, **kwargs):
    child = subprocess.Popen(cmd, **kwargs)
    try:
        yield child
    finally:
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=8)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


def request(origin, path, rpc=False):
    target = urlsplit(origin)
    cls = http.client.HTTPSConnection if target.scheme == 'https' else http.client.HTTPConnection
    conn = cls(target.hostname, target.port, timeout=8)
    try:
        headers = {'Accept': 'application/json, text/event-stream', 'Content-Type': 'application/json'}
        data = '{"jsonrpc":"2.0","method":"tools/list","params":{},"id":1}' if rpc else None
        conn.request('POST' if rpc else 'GET', path, data, headers)
        response = conn.getresponse()
        if response.status != 200:
            raise ConnectionError(f"HTTP {response.status}")
        return response.read(262144)
    finally:
        conn.close()


def verify(origin, proof):
    # Verify this exact gateway over TLS before sending the private connector path.
    if request(origin, '/kendo-probe') != proof.encode():
        raise ValueError('Gateway mismatch')
    result = json.loads(request(origin, '/mcp/' + CODE, True))
    if not TOOLS.issubset({tool['name'] for tool in result['result']['tools']}):
        raise ValueError('MCP tool list incomplete')


def discover(tunnel, stream):
    for _ in range(60):
        if tunnel.poll() is not None:
            break
        data = os.pread(stream.fileno(), 65536, 0)
        found = re.search(rb'https://[a-z0-9-]+\.trycloudflare\.com\b', data)
        if found:
            return found[0].decode()
        time.sleep(1)
    raise ConnectionError('Tunnel unavailable')


def connect(gateway, proof, protocol, env):
    cmd = ['cloudflared', 'tunnel', '--no-autoupdate', '--protocol', protocol, '--url', 'http://127.0.0.1:13000']
    with tempfile.TemporaryFile() as log, process(cmd, stdout=log, stderr=subprocess.STDOUT, env=env) as tunnel:
        origin = discover(tunnel, log)
        settings = dict(env, VAST_MCP_ORIGIN=origin, KENDO_V5_MCP_CODE=CODE,
                        KENDO_DOWNLOAD_KEY=DOWNLOAD_KEY)
        with process(['/opt/node/bin/node', '/opt/kendo-mcp/v5.mjs'], env=settings) as mcp:
            published = False
            failures = 0
            while all(child.poll() is None for child in (gateway, tunnel, mcp)):
                try:
                    verify(origin, proof)
                except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError) as error:
                    failures += 1
                    print(f'[Kendo] HTTPS check {failures} failed ({type(error).__name__}).')
                    if failures >= (4 if published else 9):
                        return
                    time.sleep(8)
                else:
                    if not published:
                        print(f'[Kendo] MCP URL: {origin}/mcp/{CODE}', flush=True)
                        published = True
                    failures = 0
                    for _ in range(60):
                        if any(child.poll() is not None for child in (gateway, tunnel, mcp)):
                            return
                        time.sleep(1)


def stop(*_):
    raise SystemExit(0)


def main():
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    if not re.fullmatch('[a-f0-9]{48}', CODE):
        raise ValueError('Invalid MCP key')
    env = {k: os.environ[k] for k in ['PATH','HOME','LANG','KENDO_V5_ROOT','KENDO_V5_UPSCALE_ONLY',
            'KENDO_IMAGE_VERSION','SSL_CERT_FILE','SSL_CERT_DIR'] if k in os.environ}
    proof = secrets.token_hex(24)
    with process(['caddy','run','--config','/opt/kendo-v5/mcp-only.Caddyfile','--adapter','caddyfile'],
                 env=dict(env, KENDO_PROBE=proof, KENDO_DOWNLOAD_KEY=DOWNLOAD_KEY)) as gateway:
        attempt = 0
        while gateway.poll() is None:
            print('[Kendo] Checking HTTPS access to MCP. Keep the latest verified URL private.')
            try:
                connect(gateway, proof, ('http2','auto')[attempt % 2], env)
            except (OSError, http.client.HTTPException) as error:
                print(f'[Kendo] Tunnel unavailable ({type(error).__name__}).')
            attempt += 1
            print('[Kendo] Connector offline. Retrying in 15 seconds. Queued jobs are unaffected.')
            time.sleep(15)
        raise RuntimeError('MCP gateway stopped')


DOWNLOAD_KEY = secrets.token_hex(24)
if __name__ == '__main__':
    main()
