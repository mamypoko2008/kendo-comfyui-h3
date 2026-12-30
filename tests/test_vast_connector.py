"""Public DNS, TLS, tunnel and credential handling. No network or GPU needed."""
import io
import json
import os
import socket
import unittest
from contextlib import redirect_stdout
from unittest.mock import MagicMock, patch, call

with patch.dict(os.environ, KENDO_V5_MCP_CODE='1' * 48):
    import vast_connector as vc

ORIGIN = 'https://synthetic.trycloudflare.com'


class ConnectorTest(unittest.TestCase):
    def test_dns_fallback(self):
        with patch.object(vc, 'public_addresses', return_value=['1.1.1.1']) as resolve, patch.object(
                vc, 'request', side_effect=[socket.gaierror(), b'expected',
                json.dumps({'result': {'tools': [{'name': name} for name in vc.TOOLS]}})]) as req:
            self.assertEqual(vc.verify_public(ORIGIN, 'expected'), 'DNS over HTTPS')
            resolve.assert_called_once_with('synthetic.trycloudflare.com')
            self.assertEqual(req.call_args_list[1:], [
                call(ORIGIN, '/kendo-probe', address='1.1.1.1'),
                call(ORIGIN, '/mcp/' + vc.CODE, True, address='1.1.1.1')])

    def test_no_secret_sent_to_wrong_gateway(self):
        with patch.object(vc, 'public_addresses', return_value=['1.1.1.1']), patch.object(
                vc, 'request', side_effect=[socket.gaierror(), b'wrong']) as req:
            with self.assertRaises(ValueError):
                vc.verify_public(ORIGIN, 'expected')
            self.assertTrue(all(c.args[1] == '/kendo-probe' for c in req.call_args_list))

    def test_addresses(self):
        with patch.object(vc, 'ResolvedHTTPS') as cls:
            res = cls.return_value.getresponse.return_value
            res.status = 200
            res.read.side_effect = [b'{"Status":3}',json.dumps({'Status':0,'Answer':[
                {'type':1,'data':ip} for ip in ['127.0.0.1','169.254.169.254','10.1.0.1','8.8.8.8']]})]
            self.assertEqual(list(vc.public_addresses('example.org')), ['8.8.8.8'])

    def test_cert_and_hostname(self):
        conn = vc.ResolvedHTTPS('example.org', '1.1.1.1')
        self.assertTrue(conn._context.check_hostname)
        self.assertEqual(conn._context.verify_mode, vc.ssl.CERT_REQUIRED)
        with patch.object(socket, 'create_connection') as tcp, patch.object(conn._context, 'wrap_socket') as tls:
            conn.connect()
            self.assertEqual(tcp.call_args.args[0], ('1.1.1.1',443))
            tls.assert_called_once_with(tcp.return_value, server_hostname='example.org')

    def test_wait_past_old_cutoff(self):
        child = MagicMock()
        child.poll.return_value = None
        log = io.StringIO()
        class Done(Exception):
            pass
        errors = [socket.gaierror()] * 13
        with patch.object(vc.time,'sleep'), patch.object(vc.time,'monotonic',side_effect=range(0,150,10)), \
             patch.object(vc,'verify_public',side_effect=errors+['system DNS', Done()]), redirect_stdout(log):
            with self.assertRaises(Done):
                vc.monitor(child,child,child,ORIGIN,'proof')
        self.assertEqual(log.getvalue().count('/mcp/'+vc.CODE),1)

    def test_no_broken_link(self):
        child = MagicMock()
        child.poll.return_value = None
        log = io.StringIO()
        with patch.object(vc.time,'sleep'), patch.object(vc.time,'monotonic',side_effect=[0,60,120,180]), \
             patch.object(vc,'verify_public',side_effect=socket.gaierror()), redirect_stdout(log):
            vc.monitor(child,child,child,ORIGIN,'proof')
        self.assertNotIn(vc.CODE,log.getvalue())
        self.assertIn('Reconnecting',log.getvalue())

    def test_named_tunnel_secret_scope(self):
        with patch.dict(os.environ, KENDO_CF_TUNNEL_TOKEN='synthetic-token', KENDO_MCP_HOSTNAME='mcp.example.com'), \
             patch.object(vc,'process') as start, patch.object(vc,'monitor'), patch.object(vc,'discover') as discover:
            vc.connect(None,'proof','http2',{})
            discover.assert_not_called()
            cloud, node = start.call_args_list
            self.assertEqual(cloud.kwargs['env']['TUNNEL_TOKEN'],'synthetic-token')
            self.assertNotIn('synthetic-token',repr(cloud.args))
            self.assertNotIn('synthetic-token',repr(node))
            self.assertEqual(node.kwargs['env']['VAST_MCP_ORIGIN'],'https://mcp.example.com')
            os.environ['KENDO_MCP_HOSTNAME'] = 'http://bad.example/path'
            with self.assertRaises(ValueError):
                vc.tunnel_config()


if __name__ == '__main__':
    unittest.main()
