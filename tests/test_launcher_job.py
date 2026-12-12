import os
from pathlib import Path
import socket
import subprocess
import sys
import unittest


def free_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


@unittest.skipUnless(sys.platform == "win32", "Requires Windows process jobs")
class LauncherJobTests(unittest.TestCase):
    def test_closing_launcher_job_releases_descendant_port(self):
        port = free_port()
        env = {**os.environ, "PATHODESK_TEST_PYTHON": sys.executable, "PATHODESK_TEST_PORT": str(port)}
        script = r"""
$ErrorActionPreference = 'Stop'
. ./scripts/LauncherJob.ps1
$name = 'Local\PathoDesk-Test-' + [guid]::NewGuid().ToString('N')
$job = [PathoDeskLauncherJob]::Create($name)
$python = $env:PATHODESK_TEST_PYTHON
$worker = (Resolve-Path scripts/launcher_child.py).Path
$port = [int]$env:PATHODESK_TEST_PORT
function Listening {
    $tcp = [Net.Sockets.TcpClient]::new()
    try { $tcp.Connect('127.0.0.1', $port); return $true }
    catch { return $false }
    finally { $tcp.Dispose() }
}
try {
    $command = '"{0}" "{1}" "{2}" -m http.server {3} --bind 127.0.0.1' -f $worker,$name,$python,$port
    $process = Start-Process $python -ArgumentList $command -WindowStyle Hidden -PassThru
    for ($i=0; $i -lt 100 -and !(Listening); $i++) {
        if ($process.HasExited) { throw 'Launcher child stopped before listening' }
        Start-Sleep -Milliseconds 50
    }
    if (!(Listening)) { throw 'Launcher child did not listen' }
} finally { $job.Dispose() }
for ($i=0; $i -lt 100 -and (Listening); $i++) { Start-Sleep -Milliseconds 50 }
if (Listening) { throw 'A descendant retained its port' }
"""
        with socket.socket() as unrelated:
            unrelated.bind(("127.0.0.1", 0))
            unrelated.listen()
            result = subprocess.run(
                ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "RemoteSigned", "-Command", script],
                cwd=Path(__file__).resolve().parents[1], env=env, capture_output=True, timeout=30, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            with socket.create_connection(unrelated.getsockname(), timeout=2):
                pass
