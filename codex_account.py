"""Identify the signed-in Codex account through the official local app-server."""

from functools import lru_cache
import json
import os
from pathlib import Path
from queue import Empty, Queue
import shutil
import subprocess
import sys
import threading
import time

from quota import account_scope


@lru_cache(maxsize=1)
def codex_binary():
    home = Path.home()
    installed = shutil.which("codex.exe" if sys.platform == "win32" else "codex")
    if installed and "Microsoft/WindowsApps" not in Path(installed).as_posix():
        return installed
    dirs = (home / ".vscode/extensions", home / ".vscode-insiders/extensions")
    name = "codex.exe" if sys.platform == "win32" else "codex"
    for folder in dirs:
        for path in sorted(folder.glob(f"openai.chatgpt-*/bin/*/{name}"), reverse=True):
            if path.is_file():
                return str(path)
    if sys.platform == "darwin":
        for apps in (Path("/Applications"), home / "Applications"):
            path = apps / "Codex.app/Contents/Resources/codex"
            if path.is_file():
                return str(path)
    if sys.platform == "win32":
        appdata = Path(os.environ.get("APPDATA") or home)
        npm = appdata / "npm/node_modules/@openai/codex/node_modules"
        for path in npm.glob("@openai/codex-win32-*/vendor/*/bin/codex.exe"):
            if path.is_file():
                return str(path)
        try:
            query = "(Get-AppxPackage OpenAI.Codex).InstallLocation"
            result = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", query],
                capture_output=True, text=True, timeout=4, creationflags=subprocess.CREATE_NO_WINDOW,
            )
            if result.returncode == 0 and result.stdout.strip():
                path = Path(result.stdout.strip()) / "app/resources/codex.exe"
                if path.is_file():
                    return str(path)
        except (OSError, subprocess.SubprocessError):
            pass
    return None


def account_label(account):
    workspace = account.get("workspaceName")
    if isinstance(workspace, str) and workspace.strip():
        return " ".join(workspace.split())[:28]
    email = account.get("email")
    if isinstance(email, str) and "@" in email:
        name, domain = email.split("@", 1)
        return f"{name[:2]}…@{domain[:1]}…"
    return "Cuenta de Codex"


def active_account(query):
    response = query("account/read", {"refreshToken": False})
    account = response.get("account") or {}
    if account.get("type") != "chatgpt":
        return None
    routing = response.get("workspaceRouting") or {}
    workspace, user = routing.get("chatgptAccountId"), response.get("userId")
    if not (workspace and user):
        sessions = query("accountSession/list", {"refreshWorkspaceMetadata": False})
        active_id = sessions.get("activeSessionId")
        active = next((item for item in sessions.get("sessions", [])
                       if item.get("isActive") or (active_id and item.get("sessionId") == active_id)), {})
        if user and active.get("userId") not in (None, user):
            return None
        workspace = workspace or active.get("selectedWorkspaceAccountId")
        user = user or active.get("userId")
    scope = account_scope(workspace, user)
    return {"scope": scope, "label": account_label(account)} if scope else None


def read_account(binary, profile):
    """Run a bounded read-only RPC session. Codex owns credential access."""
    env = dict(os.environ, CODEX_HOME=str(profile))
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    with subprocess.Popen([binary, "app-server", "--listen", "stdio://"], env=env,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          encoding="utf-8", creationflags=flags) as process:
        messages = Queue()
        deadline = time.monotonic() + 8
        sequence = 0

        def listen():
            try:
                for line in process.stdout:
                    message = json.loads(line)
                    if "id" in message and "method" not in message:
                        messages.put(message)
            except (OSError, ValueError):
                pass
            finally:
                messages.put({})

        def publish(message):
            process.stdin.write(json.dumps(message) + "\n")
            process.stdin.flush()

        def query(method, params):
            nonlocal sequence
            sequence += 1
            publish({"id": sequence, "method": method, "params": params})
            while time.monotonic() < deadline:
                try:
                    response = messages.get(timeout=max(0.01, deadline - time.monotonic()))
                except Empty:
                    break
                if not response:
                    break
                if response.get("id") == sequence:
                    return response.get("result") or {}
            return {}

        worker = threading.Thread(target=listen, daemon=True)
        worker.start()
        try:
            if not query("initialize", {
                "clientInfo": {"name": "harness_insights", "title": "Harness Insights", "version": "0.2.0"},
                "capabilities": {"experimentalApi": True},
            }):
                return None
            publish({"method": "initialized"})
            return active_account(query)
        finally:
            process.terminate()
            worker.join(timeout=2)


class CodexAccount:
    def __init__(self):
        self.cached = None
        self.signature = None
        self.checked = 0

    def read(self, profile):
        try:
            auth_version = (profile / "auth.json").stat().st_mtime_ns
        except OSError:
            auth_version = None
        signature = profile, auth_version
        now = time.monotonic()
        if self.signature != signature or now - self.checked >= 15:
            self.checked, self.signature = now, signature
            binary = codex_binary()
            try:
                self.cached = read_account(binary, profile) if binary else None
            except (OSError, subprocess.SubprocessError, ValueError):
                self.cached = None
        return self.cached
