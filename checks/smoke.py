"""Verify that the normal entry point serves the dashboard over loopback."""

from pathlib import Path
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import build_opener, ProxyHandler


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    client = build_opener(ProxyHandler({}))
    url = "http://127.0.0.1:18741"
    with subprocess.Popen([sys.executable, "-B", "server.py"], cwd=root) as dashboard:
        try:
            deadline = time.monotonic() + 10
            while True:
                if dashboard.poll() is not None:
                    raise RuntimeError(f"Dashboard exited with code {dashboard.returncode}")
                try:
                    with client.open(url + "/health", timeout=1) as response:
                        if response.read() != b"Harness Insights 2":
                            raise RuntimeError("The health response came from a different service")
                    break
                except URLError:
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(0.1)
            with client.open(url + "/", timeout=2) as response:
                if b"<title>Harness Insights</title>" not in response.read():
                    raise RuntimeError("The dashboard HTML was not served")
        finally:
            dashboard.terminate()
