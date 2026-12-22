"""Exercise the headless gateway, JSON-RPC settings and upload routes without renting a GPU."""
import json
import os
from pathlib import Path
import secrets
import tempfile
import time
import http.client
from unittest.mock import patch

os.environ['KENDO_V5_MCP_CODE'] = secrets.token_hex(24)
import vast_connector as vc

base = 'http://127.0.0.1:13000'
def call(name, **params):
    conn = http.client.HTTPConnection('127.0.0.1', 13000, timeout=4)
    body = json.dumps(dict(jsonrpc='2.0', id=1, method='tools/call', params=dict(name='kendo_v5_'+name, arguments=params)))
    conn.request('POST', '/mcp/'+vc.CODE, body, {'Content-Type':'application/json','Accept':'application/json, text/event-stream'})
    response = json.loads(conn.getresponse().read())
    conn.close()
    return response['result']['structuredContent']

with tempfile.TemporaryDirectory() as folder:
    os.environ.update(KENDO_V5_ROOT=folder, KENDO_PROBE='probe-test', KENDO_DOWNLOAD_KEY='download-test',
                      VAST_MCP_ORIGIN='https://example.invalid')
    root = Path(folder)
    (root/'mcp-code').write_text(vc.CODE)
    videos = root/'output/KendoV5'
    videos.mkdir(parents=True)
    (videos/'Draft_1122334455667788_00001_.mp4').touch()
    with vc.process(['caddy','run','--config','mcp-only.Caddyfile','--adapter','caddyfile']), \
         vc.process(['/opt/magi2/venv/bin/python','v5_page.py']), \
         vc.process(['/opt/node/bin/node','/opt/kendo-mcp/v5.mjs']):
        for _ in range(60):
            try:
                vc.verify(base,'probe-test')
                vc.request('http://127.0.0.1:3000','/api/v5/status')
                break
            except OSError:
                time.sleep(.25)
        else:
            raise RuntimeError('MCP failed to start')
        for path in ['/', '/open/key', '/api/v5/connection', '/api/v5/status','/mcp/bad','/system_stats']:
            try:
                vc.request(base,path)
                raise AssertionError(path)
            except ConnectionError as error:
                assert str(error)=='HTTP 404'
        assert call('get_settings')['defaults']['steps']==10
        assert call('set_settings',steps=20,seed=0,ratio='16:9')['defaults']['seed']==0
        assert call('get_settings')['defaults']['steps']==20
        assert call('set_settings',steps=40)['defaults']['ratio']=='16:9'
        assert call('reset_settings')['defaults']['steps']==10
        assert call('status')['files_total']==9
        for kind in ('local','upscale'):
            link=call('create_'+kind+'_upload')['upload_url']
            assert link.startswith('https://example.invalid/local-upload/')
            assert vc.request(base,link.removeprefix('https://example.invalid'))
        assert call('list_videos')['videos'][0]['url'].startswith('https://example.invalid/download/download-test/api/v5/video?')
        with patch.object(vc, 'request', return_value=b'incorrect') as test:
            try:
                vc.verify(base,'probe-test')
                raise AssertionError('unexpected challenge accepted')
            except ValueError:
                assert test.call_count==1
print('Verified MCP settings, routing, upload and video URLs.')
