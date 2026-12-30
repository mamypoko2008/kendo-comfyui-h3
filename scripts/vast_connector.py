"""Keep the GPU worker independent from Cloudflare and publish only a verified connector."""
import http.client
import ipaddress
import json
import socket
import ssl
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


class ResolvedHTTPS(http.client.HTTPSConnection):
    """Connect to a DNS answer while keeping the original TLS SNI and HTTP Host."""

    def __init__(self, host, address, timeout=6):
        super().__init__(host, timeout=timeout, context=ssl.create_default_context())
        self.address = address

    def connect(self):
        raw = socket.create_connection((self.address, self.port), self.timeout)
        try:
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
        except BaseException:
            raw.close()
            raise


def public_addresses(host):
    # Only the hostname goes to the resolver. Never send URLs, keys or media.
    for resolver, address, route in [('cloudflare-dns.com', '1.1.1.1', '/dns-query'),
                                     ('dns.google', '8.8.8.8', '/resolve')]:
        conn = ResolvedHTTPS(resolver, address, timeout=3)
        try:
            conn.request('GET', f'{route}?name={host}&type=A', headers={'Accept': 'application/dns-json'})
            response = conn.getresponse()
            if response.status != 200:
                continue
            data = json.loads(response.read(32768))
            if data.get('Status') != 0:
                continue
            for answer in data.get('Answer', []):
                if answer.get('type') != 1:
                    continue
                ip = ipaddress.IPv4Address(answer['data'])
                if ip.is_global and not ip.is_multicast:
                    yield str(ip)
                    break
        except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError, AttributeError):
            continue
        finally:
            conn.close()


def request(origin, path, rpc=False, address=None):
    target = urlsplit(origin)
    cls = http.client.HTTPSConnection if target.scheme == 'https' else http.client.HTTPConnection
    if address:
        if target.scheme != 'https' or target.port not in (None, 443):
            raise ValueError('Expected HTTPS')
        conn = ResolvedHTTPS(target.hostname, address)
    else:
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


def verify(origin, proof, address=None):
    # Verify this exact gateway over TLS before sending the private connector path.
    if request(origin, '/kendo-probe', address=address) != proof.encode():
        raise ValueError('Gateway mismatch')
    result = json.loads(request(origin, '/mcp/' + CODE, True, address=address))
    if not TOOLS.issubset({tool['name'] for tool in result['result']['tools']}):
        raise ValueError('MCP tool list incomplete')


def verify_public(origin, proof):
    try:
        verify(origin, proof)
        return 'system DNS'
    except socket.gaierror:
        for address in public_addresses(urlsplit(origin).hostname):
            try:
                verify(origin, proof, address)
                return 'DNS over HTTPS'
            except OSError:
                continue
        raise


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


def tunnel_config():
    host = os.environ.get("KENDO_MCP_HOSTNAME", "").strip().lower()
    token = os.environ.get("KENDO_CF_TUNNEL_TOKEN", "").strip()
    if not host and not token:
        return None, None
    if (not token or not re.fullmatch(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}', host)
            or len(host) > 253 or host.endswith('.trycloudflare.com')):
        raise ValueError("Set both private KENDO_CF_TUNNEL_TOKEN and KENDO_MCP_HOSTNAME (hostname only).")
    return 'https://' + host, token


def monitor(gateway, tunnel, mcp, origin, proof):
    published = False
    unavailable_since = None
    attempts = 0
    while all(child.poll() is None for child in (gateway, tunnel, mcp)):
        try:
            route = verify_public(origin, proof)
        except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError) as error:
            now = time.monotonic()
            if unavailable_since is None:
                unavailable_since = now
            elapsed = int(now - unavailable_since)
            if elapsed >= 180:
                print('[Kendo] HTTPS unavailable for 3 minutes. Reconnecting.')
                return
            attempts += 1
            if attempts in (1, 3) or attempts % 5 == 0:
                reason = 'DNS pending' if isinstance(error, socket.gaierror) else type(error).__name__
                print(f'[Kendo] {reason} ({elapsed}s). Keeping this tunnel while verifying HTTPS.')
            delay = min(5 + attempts, 15)
        else:
            if not published or attempts:
                print(f'[Kendo] Verified HTTPS and MCP tools via {route}. Keep this URL private.')
                print(f'[Kendo] MCP URL: {origin}/mcp/{CODE}', flush=True)
            published = True
            unavailable_since = None
            attempts = 0
            delay = 60
        for _ in range(delay):
            if any(child.poll() is not None for child in (gateway, tunnel, mcp)):
                return
            time.sleep(1)


def connect(gateway, proof, protocol, env):
    origin, token = tunnel_config()
    cmd = ['cloudflared', 'tunnel', '--no-autoupdate', '--protocol', protocol]
    child_env = env.copy()
    if token:
        cmd.append('run')
        child_env['TUNNEL_TOKEN'] = token
    else:
        cmd.extend(['--url', 'http://127.0.0.1:13000'])
    with tempfile.TemporaryFile() as log, process(cmd, stdout=log, stderr=subprocess.STDOUT, env=child_env) as tunnel:
        if not origin:
            origin = discover(tunnel, log)
        settings = dict(env, VAST_MCP_ORIGIN=origin, KENDO_V5_MCP_CODE=CODE,
                        KENDO_DOWNLOAD_KEY=DOWNLOAD_KEY)
        with process(['/opt/node/bin/node', '/opt/kendo-mcp/v5.mjs'], env=settings) as mcp:
            monitor(gateway, tunnel, mcp, origin, proof)


def stop(*_):
    raise SystemExit(0)


def main():
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    if not re.fullmatch('[a-f0-9]{48}', CODE):
        raise ValueError('Invalid MCP key')
    named_origin, _ = tunnel_config()
    print('[Kendo] MCP mode:', 'Named Cloudflare Tunnel' if named_origin else 'Automatic Quick Tunnel')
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
