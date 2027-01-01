"""Transport tests use only an in-memory terminal and a disposable config."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import link


class FakeTerminal:
    def __init__(self, host='test-host', corrupt=False):
        self.alive = True
        self.writes = []
        self.host = host
        self.corrupt = corrupt
        self.prompt = 'PS C:\\Example Project\\Remote Session> '
        self.buffer = 'Opening cxclaude-0123456789.\r\n' + self.prompt
        self.worker_parts, _ = link.pack(Path(__file__).with_name('remote.py').read_bytes())
        self.request_sent = False

    def write(self, text):
        line = text.removesuffix('\r')
        self.writes.append(line)
        if line == 'exit':
            self.alive = False
        elif line == 'hostname':
            self.buffer = 'hostname\r\n' + self.host + '\r\n' + self.prompt
        elif line.startswith('py -3.12 '):
            self.buffer = '~TD.BOOT:~'
        elif self.worker_parts:
            assert line == self.worker_parts.pop(0)
            if not self.worker_parts:
                self.buffer = '~TD.READY:~'
        elif '.' in line:
            self.buffer = '~TD.IN:0~'
        else:
            assert not self.request_sent
            self.request_sent = True
            parts, digest = link.pack(b'{"ok":true,"login":"subscription"}')
            if self.corrupt:
                digest = '0' * 64
            self.buffer = f'~TD.OUT:{digest}~~TD.DATA:0.{parts[0]}~~TD.DONE:~' + self.prompt

    def read(self, blocking):
        if not self.buffer:
            raise AssertionError('No scripted terminal response')
        chunk, self.buffer = self.buffer[:11], self.buffer[11:]
        return chunk

    def isalive(self):
        return self.alive

    def get_exitstatus(self):
        return 0


class TestLink(unittest.TestCase):
    def test_wrong_host_never_receives_worker_or_request(self):
        pty = FakeTerminal(host='different-host')
        channel = link.Link(pty, 'TEST-HOST')
        with self.assertRaisesRegex(link.TransportError, 'hostname'):
            channel.exchange(b'{"check":true}')
        self.assertTrue(channel.close())
        self.assertEqual(pty.writes, ['hostname', 'exit'])
        self.assertFalse(channel.sent)

    @patch.object(link.time, 'sleep')
    def test_framed_exchange(self, _):
        pty = FakeTerminal()
        channel = link.Link(pty, 'TEST-HOST')
        data = b'{"check":true}'
        self.assertEqual(channel.exchange(data), {'ok': True, 'login': 'subscription'})
        self.assertTrue(channel.sent)
        self.assertEqual(pty.writes[-1], link.pack(data)[0][0])
        self.assertTrue(channel.close())

    @patch.object(link.time, 'sleep')
    def test_corrupt_reply_not_retried(self, _):
        pty = FakeTerminal(corrupt=True)
        channel = link.Link(pty, 'TEST-HOST')
        with self.assertRaisesRegex(link.TransportError, 'integrity'):
            channel.exchange(b'{"check":true}')
        self.assertTrue(channel.sent)
        self.assertTrue(channel.close())

    def test_missing_dependency(self):
        with TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(link.TransportError, 'pywinpty'):
                link.open_terminal({}, Path(tmp))

    @patch.object(Path, 'is_file', return_value=True)
    def test_config_validation(self, _):
        valid = dict(deviceId='000000', expectedHost='test-host',
                     cliPath=r'C:\Example App\todesk-cli.exe',
                     powerShellPath=r'C:\Example\pwsh.exe',
                     pythonPath=r'C:\Example\python.exe')
        with TemporaryDirectory() as tmp:
            local = Path(tmp)
            config = local / 'todesk.json'
            with self.assertRaisesRegex(link.TransportError, 'configure'):
                link.load_config(local)
            config.write_text(json.dumps(valid), encoding='utf-8')
            self.assertEqual(link.load_config(local), valid)
            for key, value in [
                ('deviceId', '12345'), ('deviceId', 123456), ('deviceId', '1' * 17),
                ('deviceId', '123456 '), ('expectedHost', 'host\n'), ('expectedHost', '-host'),
                ('expectedHost', 'example.com'), ('cliPath', 'todesk-cli.exe'),
                ('cliPath', r'\\server\shared\todesk-cli.exe'), ('pythonPath', r'C:\other.exe'),
                ('powerShellPath', r'C:\example\pwsh.exe -command')
            ]:
                with self.subTest(key=key, value=value):
                    config.write_text(json.dumps({**valid, key: value}), encoding='utf-8')
                    with self.assertRaisesRegex(link.TransportError, key):
                        link.load_config(local)


if __name__ == '__main__':
    unittest.main()
