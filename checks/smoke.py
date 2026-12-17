"""Verify that the normal entry point serves the dashboard over loopback."""

from pathlib import Path
import subprocess
import sys
from threading import Timer
from urllib.error import HTTPError
from urllib.request import build_opener, ProxyHandler, Request


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    client = build_opener(ProxyHandler({}))
    bundled = bool(sys.argv[1:])
    command = sys.argv[1:] or [sys.executable, "-B", "server.py"]
    command += ["--port", "0", "--no-browser", "--widget" if bundled else "--no-widget"]
    with subprocess.Popen(command, cwd=root, stdout=subprocess.PIPE, text=True) as dashboard:
        deadline = Timer(10, dashboard.terminate)
        deadline.start()
        try:
            url = dashboard.stdout.readline().strip()
            if not url.startswith("http://127.0.0.1:"):
                raise RuntimeError(f"Dashboard did not announce a loopback URL: {url!r}")
            with client.open(url + "health", timeout=2) as response:
                if response.read() != b"Harness Insights 2":
                    raise RuntimeError("The health response came from a different service")
            with client.open(url, timeout=2) as response:
                if b"<title>Harness Insights</title>" not in response.read():
                    raise RuntimeError("The dashboard HTML was not served")
            try:
                client.open(Request(url + "health", headers={"Origin": "https://example.test"}), timeout=2)
            except HTTPError as error:
                if error.code != 403:
                    raise
            else:
                raise RuntimeError("The dashboard accepted an unrelated origin")
            if bundled:
                reopen = Request(url + "widget", data=b"{}", headers={
                    "Origin": url.rstrip("/"), "Content-Type": "application/json",
                })
                with client.open(reopen, timeout=2) as response:
                    if response.status != 200:
                        raise RuntimeError("The bundled native widget did not accept the reopen request")
        finally:
            deadline.cancel()
            dashboard.terminate()
