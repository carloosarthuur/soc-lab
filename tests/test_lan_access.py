import io
import unittest
from unittest.mock import patch

from simulator import lan_access as lan


class TestLanAccess(unittest.TestCase):
    def test_address(self):
        self.assertEqual(lan.validate_address('192.168.1.10'), '192.168.1.10')
        for ip in ('0.0.0.0', '127.0.0.1', '224.0.0.1', '::1', '169.254.1.1'):
            with self.subTest(ip=ip), self.assertRaises(ValueError):
                lan.validate_address(ip)

    def test_override_only_kibana(self):
        text = (lan.ROOT / 'docker-compose.lan.yml').read_text()
        self.assertIn('  kibana:', text)
        self.assertNotIn('  elasticsearch:', text)
        self.assertNotIn('  filebeat:', text)
        self.assertNotIn('SERVER_SSL', text)
        self.assertIn('${SOC_LAN_IP:?', text)
        self.assertIn('${KIBANA_PORT:-5601}:5601', text)

    @patch.object(lan, 'wait_ready')
    @patch.object(lan, 'compose')
    @patch.object(lan.subprocess, 'run')
    def test_publish_only_kibana(self, run, compose, ready):
        lan.publish(2, '192.168.1.10')
        up = [c for c in compose.call_args_list if 'up' in c.args]
        self.assertEqual([c.args[0] for c in up], ['01', '02'])
        self.assertTrue(all(c.args[-4:] == ('up', '-d', '--no-deps', 'kibana') for c in up))
        self.assertTrue(all(c.kwargs['env']['SOC_LAN_IP'] == '192.168.1.10' for c in up))
        self.assertEqual(ready.call_count, 2)
        self.assertEqual(run.call_count, 1)

    @patch.object(lan, 'wait_ready', side_effect=RuntimeError('failed'))
    @patch.object(lan, 'compose')
    @patch.object(lan.subprocess, 'run')
    def test_failure_restores_local(self, run, compose, ready):
        with self.assertRaises(RuntimeError):
            lan.publish(2, '192.168.1.10')
        self.assertEqual(compose.call_args.args, ('01', 'up', '-d', '--no-deps', 'kibana'))

    @patch.object(lan, 'build_opener')
    def test_health_uses_http(self, build):
        build.return_value.open.return_value = io.BytesIO(b'{"status":{"overall":{"level":"available"}}}')
        lan.wait_ready('192.168.1.10', 5601)
        build.return_value.open.assert_called_once_with('http://192.168.1.10:5601/api/status', timeout=5)
