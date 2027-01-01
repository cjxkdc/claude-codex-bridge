"""One authenticated ToDesk terminal per request. No local Claude fallback."""
import base64
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import subprocess
import sys
import time
import zlib

HERE = Path(__file__).resolve().parent
LOCAL = Path(__file__).resolve().parents[3] / '.local'
ANSI = re.compile(r'\x1b(?:\][^\x07]*\x07|\[[0-?]*[ -/]*[@-~]|[>=])')
PROMPT = r'PS [A-Za-z]:\\[^\r\n>]*> *$'
FRAME = r'~TD\.([A-Z]+):([a-zA-Z0-9.+/=]*)~'


class TransportError(RuntimeError):
    """Safe to report to the client. Never include raw terminal output."""


def load_config(local=LOCAL):
    try:
        cfg = json.loads((local / 'todesk.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raise TransportError('Run the ToDesk installer to configure .local/todesk.json.')
    if not isinstance(cfg, dict):
        raise TransportError('Invalid ToDesk configuration.')
    patterns = {
        'deviceId': r'[0-9]{6,16}',
        'expectedHost': r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?'
    }
    for key, pattern in patterns.items():
        value = cfg.get(key)
        if not isinstance(value, str) or not re.fullmatch(pattern, value):
            raise TransportError('Invalid ToDesk ' + key)
    for key, names in (
        ('cliPath', {'todesk-cli.exe'}),
        ('pythonPath', {'python.exe', 'python3.exe', 'python3.12.exe'}),
        ('powerShellPath', {'pwsh.exe', 'powershell.exe'})
    ):
        value = cfg.get(key)
        if (not isinstance(value, str) or not re.fullmatch(r'[a-zA-Z]:[\\/][^"\x00-\x1f:]+', value)
                or PureWindowsPath(value).name.lower() not in names or not Path(value).is_file()):
            raise TransportError('Missing or invalid ToDesk ' + key)
    return cfg


def open_terminal(cfg, local=LOCAL):
    vendor = local / 'todesk-python'
    if not (vendor / 'winpty' / '__init__.py').is_file():
        raise TransportError('Missing pywinpty in .local/todesk-python. Run the ToDesk installer.')
    sys.path.insert(0, str(vendor))
    try:
        from winpty import PTY, Backend
    except (ImportError, OSError):
        raise TransportError('Cannot load pywinpty. Reinstall with Python 3.12 x64.')
    system = os.environ.get('SystemRoot') or os.environ.get('WINDIR')
    if not system:
        raise TransportError('Windows SystemRoot missing from the MCP environment.')
    os.environ.setdefault('SystemRoot', system)
    os.environ.setdefault('WINDIR', system)
    os.environ.setdefault('COMSPEC', str(Path(system) / 'System32/cmd.exe'))
    os.environ.setdefault('PATHEXT', '.COM;.EXE;.BAT;.CMD')
    # Scope the installer's script policy to this child process and fixed script.
    args = ['-NoLogo', '-NoProfile', '-ExecutionPolicy', 'Bypass',
            '-File', str(HERE / 'Connect-ToDesk.ps1'),
            '-CliPath', cfg['cliPath'], '-DeviceId', cfg['deviceId'], '-Open']
    pty = PTY(200, 60, backend=Backend.ConPTY)
    pty.spawn(cfg['powerShellPath'], cmdline=' ' + subprocess.list2cmdline(args), cwd=str(HERE))
    return pty


def pack(data):
    blob = zlib.compress(data)
    b64 = base64.b64encode(blob).decode()
    return [b64[i:i+1024] for i in range(0, len(b64), 1024)], hashlib.sha256(blob).hexdigest()


class Link:
    def __init__(self, pty, expected_host):
        self.pty = pty
        self.expected_host = expected_host
        self.buf = ''
        self.session = ''
        self.sent = False
        self.shell = False

    def expect(self, pattern, stage, timeout=15):
        until = time.monotonic() + timeout
        while True:
            clean = ANSI.sub('', self.buf)
            match = re.search(pattern, clean)
            if match:
                self.buf = clean[match.end():]
                return match
            if time.monotonic() > until or not self.pty.isalive():
                raise TransportError('ToDesk failed at ' + stage)
            part = self.pty.read(blocking=False)
            if part:
                self.buf += part
                if len(self.buf) > 1_000_000:
                    raise TransportError('Terminal output overflow')
            else:
                time.sleep(.015)

    def line(self, s):
        self.pty.write(s + '\r')

    def connect(self):
        self.session = self.expect(r'Opening (cxclaude-[0-9a-f]{10})\.', 'device check')[1]
        self.expect(PROMPT, 'terminal login', 30)
        self.shell = True
        self.line('hostname')
        answer = self.expect(r'([\s\S]*?)' + PROMPT, 'hostname')[1]
        lines = [s.strip() for s in answer.splitlines() if s.strip()]
        if not lines or lines[-1].lower() != self.expected_host.lower():
            raise TransportError('Unexpected remote hostname. No data sent.')
        # Ship this fixed worker only. Its digest is checked before any request is sent.
        parts, digest = pack((HERE / 'remote.py').read_bytes())
        init = ("import ctypes,msvcrt,sys,base64,zlib,hashlib;"
                "k=ctypes.windll.kernel32;h=ctypes.c_void_p(msvcrt.get_osfhandle(0));m=ctypes.c_uint();"
                "(k.GetConsoleMode(h,ctypes.byref(m)) and k.SetConsoleMode(h,m.value & ~4)) or sys.exit(1);"
                "import atexit;atexit.register(k.SetConsoleMode,h,m.value);print('~TD.'+'BOOT:~');"
                f"b=base64.b64decode(''.join(input() for _ in range({len(parts)})),validate=True);"
                f"hashlib.sha256(b).hexdigest()=='{digest}' or sys.exit(1);"
                "exec(zlib.decompress(b))")
        self.shell = False
        self.line('py -3.12 -I -u -c "' + init + '"')
        self.expect(r'~TD\.BOOT:~', 'remote Python')
        for part in parts:
            self.line(part)
            time.sleep(.08)

    def exchange(self, data):
        parts, digest = pack(data)
        if len(parts) > 512:
            raise TransportError('Request too large')
        self.connect()
        deadline = time.monotonic() + 385
        received, output_hash, index = [], None, 0
        wait = 35
        while True:
            stage = 'Claude reply' if self.sent else 'worker handshake'
            event = self.expect(FRAME, stage, min(wait, deadline - time.monotonic()))
            tag, value = event.groups()
            wait = 15
            if tag == 'READY':
                self.line(str(len(parts)) + '.' + digest)
            elif tag == 'IN' and value == str(index) and index < len(parts):
                # Mark the final write first. A failed write may still have arrived.
                self.sent = index + 1 == len(parts)
                self.line(parts[index])
                index += 1
            elif tag == 'RUN':
                wait = 315
            elif tag == 'OUT':
                output_hash = value
            elif tag == 'DATA' and value.startswith(str(len(received)) + '.'):
                received.append(value.split('.', 1)[1])
            elif tag == 'ACK':
                self.line('ok')
            elif tag == 'DONE':
                break
            else:
                raise TransportError('Unexpected ToDesk frame')
        self.expect(PROMPT, 'worker exit')
        self.shell = True
        raw = base64.b64decode(''.join(received), validate=True)
        if hashlib.sha256(raw).hexdigest() != output_hash:
            raise TransportError('Reply integrity check failed')
        return json.loads(zlib.decompress(raw))

    def close(self):
        if not self.shell and self.session and self.pty.isalive():
            try:
                self.expect(PROMPT, 'recover prompt', 2)
                self.shell = True
            except Exception:
                pass
        if self.shell and self.pty.isalive():
            self.line('exit')
            end = time.monotonic() + 8
            while self.pty.isalive() and time.monotonic() < end:
                self.pty.read(blocking=False)
                time.sleep(.05)
        return self.shell and not self.pty.isalive() and self.pty.get_exitstatus() == 0


def main():
    link = None
    closed = False
    try:
        data = sys.stdin.buffer.read()
        cfg = load_config()
        link = Link(open_terminal(cfg), cfg['expectedHost'])
        response = link.exchange(data)
        if not isinstance(response, dict):
            raise TransportError('Invalid response from remote worker')
    except Exception as exc:
        response = {
            'error': str(exc) if isinstance(exc, TransportError) else type(exc).__name__,
            'delivery': 'uncertain' if link and link.sent else 'not sent'
        }
    finally:
        if link:
            try:
                closed = link.close()
            except Exception:
                pass
    response.update(terminal=link.session if link else '', closed=closed)
    print(json.dumps(response))


if __name__ == '__main__':
    main()
