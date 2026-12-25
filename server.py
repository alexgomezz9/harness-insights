"""Harness Insights. Local dashboard for Python 3.11+."""

import argparse
from contextlib import closing
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import shutil
from socketserver import TCPServer
import sqlite3
import sys
import threading
import time
import tomllib
import webbrowser
from metrics import (
    COLLABORATION_TEXT,
    collaboration_args,
    collaboration_text_status,
    key,
    label,
    parse,
    public_note,
    public_note_key,
    subagent_reply,
    subagent_reply_key,
)
from codex_account import CodexAccount
from delegation_hook import dispatch_path, protected_excerpt, read_dispatches
from quota import capture_claude, is_active, load_claude, widget_activity
from trace_io import trace_lines

ROOT = Path(__file__).resolve().parent
INDEX_VERSION = "subagent-message-timeline-v1"
PORT = 18741
LOOPBACK = "127.0.0.1"
LOCK = threading.Lock()
USER_ROOT = Path.home()


def data_dir(home):
    if configured := os.environ.get("HARNESS_INSIGHTS_DATA_DIR"):
        return Path(configured).expanduser()
    legacy = home / "HarnessInsights"
    if sys.platform == "darwin" and not (legacy / "insights.sqlite").is_file():
        return home / "Library/Application Support/HarnessInsights"
    return Path(os.environ.get("LOCALAPPDATA") or home) / "HarnessInsights"


DB = data_dir(USER_ROOT) / "insights.sqlite"
CODEX_ACCOUNT = CodexAccount()
ASSETS = {
    "monitor.css": "text/css",
    "monitor.js": "text/javascript",
    "architecture.js": "text/javascript",
    "insights.ico": "image/x-icon",
    "vendor/icons.svg": "image/svg+xml",
    "vendor/space.woff2": "font/woff2",
    "vendor/manrope.woff2": "font/woff2",
    "vendor/mono.woff2": "font/woff2",
    "graph.js": "text/javascript",
    "period.js": "text/javascript",
    "index.html": "text/html",
    "app.js": "text/javascript",
    "style.css": "text/css",
    "vendor/anomaly.mjs": "text/javascript",
    "vendor/date-key.mjs": "text/javascript",
}


@lru_cache(maxsize=1)
def terminal_tools(minute):
    return tuple(name for name in "rg rtk gitleaks prek git uv gh python node npm ast-grep".split()
                 if shutil.which(name))


def inventory(home):
    codex = home / ".codex"
    claude = home / ".claude"
    items = {}
    warnings = []

    def add(group, name, path=None, details=""):
        name = label(name, "")
        if not name:
            return
        if path:
            details = path.read_bytes()
        items[group + "/" + name] = key(details)

    for base in [
        home / ".agents/skills",
        codex / "skills",
        codex / "skills/.system",
        claude / "skills",
    ]:
        for path in base.glob("*/SKILL.md"):
            if not path.is_symlink():
                add("Skill", path.parent.name, path)
    for path in (codex / "plugins/cache").glob("*/*/*/skills/*/SKILL.md"):
        if not path.is_symlink():
            add("Plugin", path.parent.name, path)
    for base in (codex, claude):
        for path in (base / "agents").glob("*"):
            if path.suffix in (".toml", ".md"):
                role = path.stem
                if path.suffix == ".toml":
                    try:
                        role = tomllib.loads(path.read_text(encoding="utf-8-sig")).get("name") or role
                    except (ValueError, OSError):
                        warnings.append(path.name)
                        continue
                add("Subagente" if base == codex else "Agente-Claude", role, path)
    for source in [
        codex / "config.toml",
        codex / "hooks.json",
        claude / "settings.json",
        home / ".claude.json",
    ]:
        if source.is_file():
            try:
                raw = source.read_text(encoding="utf-8-sig")
                settings = (
                    tomllib.loads(raw) if source.suffix == ".toml" else json.loads(raw)
                )
                for name, config in (
                    settings.get("mcp_servers") or settings.get("mcpServers") or {}
                ).items():
                    if isinstance(config, dict) and config.get("enabled", True):
                        add("MCP", name, details=config)
                if source.suffix == ".toml":
                    for name, config in settings.get("plugins", {}).items():
                        if isinstance(config, dict) and config.get("enabled"):
                            add("Extensión", name.split("@")[0], details=config)
                    for name, config in settings.get("agents", {}).items():
                        if isinstance(config, dict):
                            add("Subagente", name, details=config)
                else:
                    for name, config in settings.get("hooks", {}).items():
                        add("Hook", name, details=config)
            except (ValueError, AttributeError, OSError):
                warnings.append(source.name)
    for file in [
        codex / "AGENTS.md",
        claude / "CLAUDE.md",
        codex / "harness/methodologies.md",
        codex / "harness/README.md",
        codex / "harness/inventory.md",
        codex / "harness/decisions.md",
        *(codex / "rules").glob("*.rules"),
    ]:
        if file.is_file():
            add("Guía", file.name, file)
    for file in (codex / "harness/evals").glob("*.py"):
        add("Evaluador", file.name, file)
    for name in terminal_tools(int(time.monotonic() // 60)):
        add("Terminal", name)
    methods = codex / "harness/methodologies.md"
    if methods.is_file():
        text = methods.read_text(encoding="utf-8-sig", errors="replace")
        for section in re.split(r"(?m)^## ", text)[1:]:
            title = section.splitlines()[0].strip() if section else ""
            if re.fullmatch(r"[\w áéíóúüñÁÉÍÓÚÜÑ.,()-]{2,80}", title):
                add("Método", title.replace(" ", "_"), details=section)
    changes = codex / "harness/CHANGELOG.md"
    dates = (
        re.findall(r"^## (\d{4}-\d\d-\d\d)", changes.read_text(encoding="utf-8"), re.M)
        if changes.exists()
        else []
    )
    return items, dates, warnings


def chat_names(profile, warnings):
    """Use only the current local title. Never copy a prompt or persist the index."""
    titles = {}
    source = profile / "session_index.jsonl"
    try:
        with source.open("rb") as stream:
            for line in stream:
                try:
                    item = json.loads(line)
                    name = item["thread_name"]
                    if not isinstance(name, str) or not item["id"]:
                        continue
                    name = " ".join(name.split())[:120]
                    if re.search(r"(?i)sk-|ghp_|github_pat_|bearer |[a-z0-9_-]{36,}|password=|token=", name):
                        name = "Título protegido"
                    titles[key(item["id"])] = name
                except (KeyError, TypeError, ValueError, RecursionError):
                    continue
    except FileNotFoundError:
        pass
    except OSError:
        warnings.append("titles")
    return titles


def trace_profiles(home, settings, warnings):
    try:
        profiles = json.loads(settings.read_text(encoding="utf-8-sig"))
        if not isinstance(profiles, dict):
            raise ValueError()
    except FileNotFoundError:
        profiles = {}
    except (OSError, ValueError, RecursionError):
        warnings.append("sources.json")
        profiles = {}

    roots = {}
    for kind, name, variable in (
        ("Codex", "codex", "CODEX_HOME"),
        ("Claude Code", "claude", "CLAUDE_CONFIG_DIR"),
    ):
        candidates = [home / ("." + name)]
        if configured := os.environ.get(variable):
            candidates.append(Path(configured))
        extra = profiles.get(name, [])
        if not isinstance(extra, list) or not all(isinstance(p, str) and p.strip() for p in extra):
            warnings.append(name)
            extra = []
        candidates.extend(Path(p) for p in extra)
        paths = []
        for path in candidates:
            try:
                path = path.expanduser()
                if path.is_absolute():
                    paths.append(path)
                else:
                    warnings.append(name)
            except (OSError, RuntimeError, ValueError):
                warnings.append(name)
        roots[kind] = tuple(dict.fromkeys(paths))
    return roots


def sources(profiles):
    for root in profiles["Codex"]:
        yield "Codex", root / "sessions"
        yield "Codex", root / "archived_sessions"
    for root in profiles["Claude Code"]:
        yield "Claude Code", root / "projects"


def trace_files(agent, root):
    yield from root.rglob("*.jsonl")
    if agent == "Codex" and root.as_posix().lower().startswith(("//wsl.localhost/", "//wsl$/")):
        yield from root.rglob("rollout-*.jsonl.zst")


def pulse(profiles, settings):
    # Read file metadata only. The client requests a snapshot only on change.
    stamps = []
    def mark(path):
        try:
            s = path.stat()
            stamps.append((str(path), s.st_size, s.st_mtime_ns))
        except FileNotFoundError:
            pass
    mark(settings)
    for agent, root in sources(profiles):
        for path in trace_files(agent, root):
            if not path.is_symlink():
                mark(path)
    for profile in profiles["Codex"]:
        mark(profile / "session_index.jsonl")
        try:
            mark(dispatch_path(profile))
        except OSError:
            pass
    return key((INDEX_VERSION, sorted(stamps)))


def collect(home, db, settings):
    items, dates, warnings = inventory(home)
    profiles = trace_profiles(home, settings, warnings)
    revision = pulse(profiles, settings)
    available = {
        k.split("/", 1)[1] for k in items if k.startswith(("Skill/", "Plugin/"))
    }
    previous = dict(db.execute("SELECT source,signature FROM files"))
    found = set()
    changed = 0
    for agent, root in sources(profiles):
        for path in trace_files(agent, root):
            if path.is_symlink() or (
                agent == "Codex" and not path.name.startswith("rollout-")
            ):
                continue
            source = key(str(path))
            found.add(source)
            try:
                state = path.stat()
                signature = f"{INDEX_VERSION}-{state.st_size}-{state.st_mtime_ns}"
                if previous.get(source) == signature:
                    continue
                row = parse(path, agent, available)
                if row and agent == "Codex":
                    row["codexProfile"] = key(str(root.parent))
                db.execute(
                    "INSERT OR REPLACE INTO files VALUES (?,?,?)",
                    (
                        source,
                        signature,
                        json.dumps(row, ensure_ascii=False) if row else None,
                    ),
                )
                changed += 1
            except OSError:
                warnings.append(source)
    if not warnings:
        db.executemany(
            "DELETE FROM files WHERE source=?", [(s,) for s in previous.keys() - found]
        )
    baseline = db.execute(
        "SELECT snapshot FROM revisions ORDER BY rowid DESC LIMIT 1"
    ).fetchone()
    snapshot = json.dumps(items, sort_keys=True)
    if not baseline or snapshot != baseline[0]:
        prior = json.loads(baseline[0]) if baseline else {}
        diff = (
            sorted(
                k for k in prior.keys() | items.keys() if prior.get(k) != items.get(k)
            )
            if prior
            else []
        )
        db.execute(
            "INSERT INTO revisions VALUES (?,?,?)",
            (int(time.time()), snapshot, json.dumps(diff)),
        )
    sessions = {}
    duplicates = 0
    for (data,) in db.execute("SELECT body FROM files WHERE body IS NOT NULL"):
        row = json.loads(data)
        old = sessions.get(row["id"])
        if old:
            duplicates += 1
            if (old["end"], old["steps"]) >= (row["end"], row["steps"]):
                continue
        sessions[row["id"]] = row
    titles = {}
    for profile in reversed(profiles["Codex"]):
        titles.update(chat_names(profile, warnings))
    dispatches = {key(str(profile)): read_dispatches(profile) for profile in profiles["Codex"]}
    for row in sessions.values():
        if row["agent"] == "Codex" and row["messages"]:
            available_calls = dispatches.get(row.get("codexProfile"), {})
            row["hookCalls"] = [
                call[6] for call in row["messages"]
                if len(call) > 7 and call[7] != "readable"
                and (row["id"], call[6], call[1]) in available_calls
            ]
        if row["agent"] == "Codex" and row["role"] == "principal":
            row["title"] = titles.get(row["id"], "")
        if row["role"] != "subagente":
            continue
        parent = sessions.get(row["parent"], {})
        requests = parent.get("spawns", {}).get(row["address"], [])
        requested = requests[0] if len(requests) == 1 else ""
        row["requested"] = requested
        role = row["agentRole"] or requested
        group = "Subagente" if row["agent"] == "Codex" else "Agente-Claude"
        if requested and row["agentRole"] and requested != row["agentRole"]:
            row["origin"] = "conflict"
        elif role == "default":
            row["origin"] = "default"
        elif role and f"{group}/{role}" in items:
            row["origin"] = "profile"
        else:
            row["origin"] = "other" if role else "unknown"
    for identity, body in db.execute("SELECT id,body FROM reviews"):
        if identity in sessions:
            sessions[identity]["review"] = json.loads(body)
    history = [
        dict(time=t, changes=json.loads(diff))
        for t, diff in db.execute(
            "SELECT stamp,changes FROM revisions ORDER BY rowid DESC LIMIT 40"
        )
    ]
    return dict(
        rows=list(sessions.values()),
        revision=revision,
        inventory=sorted(items),
        history=history,
        dates=dates,
        refreshed=int(time.time()),
        changed=changed,
        duplicates=duplicates,
        warnings=len(warnings),
        files=len(found),
        excluded=len(found) - len(sessions) - duplicates,
    )


def excerpt(thread, call, home=USER_ROOT, path=DB):
    """Fetch one indexed communication on explicit local request."""
    if not all(re.fullmatch(r"[a-f0-9]{16}", part) for part in (thread, call)):
        raise ValueError()
    allowed = {}
    hook_candidates = set()
    with closing(sqlite3.connect(path, timeout=5)) as db:
        for source, body in db.execute("SELECT source,body FROM files WHERE body IS NOT NULL"):
            row = json.loads(body)
            if row["agent"] != "Codex" or row["id"] != thread:
                continue
            if any(note[3] == call for note in row.get("publicNotes", ())):
                allowed[source] = "public"
            elif row["role"] == "subagente" and any(
                reply[1] == call for reply in row.get("subagentReplies", ())
            ):
                allowed[source] = "subagent"
            elif any(
                len(m) > 7 and m[6] == call and m[7] == "readable" and m[1] in COLLABORATION_TEXT
                for m in row["messages"]
            ):
                allowed[source] = "native"
            else:
                hook_candidates.update(
                    (row.get("codexProfile"), m[1]) for m in row["messages"]
                    if len(m) > 7 and m[6] == call and m[1] in COLLABORATION_TEXT
                )
    profiles = trace_profiles(home, path.with_name("sources.json"), [])
    if not allowed:
        for profile in profiles["Codex"]:
            candidates = [tool for identifier, tool in hook_candidates if identifier == key(str(profile))]
            if not candidates:
                continue
            dispatches = read_dispatches(profile)
            for tool in candidates:
                if text := dispatches.get((thread, call, tool)):
                    return protected_excerpt(text)
        raise ValueError()
    for agent, root in sources(profiles):
        if agent != "Codex":
            continue
        for file in trace_files(agent, root):
            note_source = allowed.get(key(str(file)))
            if (not note_source or not file.name.startswith("rollout-")
                    or file.is_symlink() or not file.resolve().is_relative_to(root.resolve())):
                continue
            with trace_lines(file) as stream:
                session_verified = False
                for line_number, line in enumerate(stream):
                    try:
                        event = json.loads(line)
                        item = event["payload"]
                        if event["type"] == "session_meta":
                            if not session_verified:
                                if key(item.get("id")) != thread:
                                    break
                                session_verified = True
                            continue
                        if not session_verified or event["type"] != "response_item":
                            continue
                        if note_source == "subagent":
                            if subagent_reply_key(thread, event["timestamp"], line_number) == call:
                                if message := subagent_reply(item):
                                    return protected_excerpt(message)
                            continue
                        if note_source == "public":
                            note = public_note(item)
                            if note:
                                stage, task, message = note
                                if public_note_key(thread, event["timestamp"], line_number, stage, task) == call:
                                    return protected_excerpt(message)
                            continue
                        if (item.get("type") not in ("function_call", "custom_tool_call")
                                or item.get("name") not in COLLABORATION_TEXT
                                or key(item.get("call_id")) != call):
                            continue
                        args = collaboration_args(item.get("arguments") or item.get("input"))
                        message = args.get("message")
                        if collaboration_text_status(message) == "readable":
                            return protected_excerpt(message)
                    except (KeyError, AttributeError, TypeError, ValueError, RecursionError):
                        continue
    raise ValueError()


def snapshot(home=USER_ROOT, path=DB, review=None):
    path.parent.mkdir(exist_ok=True, parents=True)
    with LOCK, closing(sqlite3.connect(path, timeout=60)) as db, db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS files(source TEXT PRIMARY KEY,signature TEXT,body TEXT);
        CREATE TABLE IF NOT EXISTS revisions(stamp INTEGER,snapshot TEXT,changes TEXT);
        CREATE TABLE IF NOT EXISTS reviews(id TEXT PRIMARY KEY,body TEXT);
        """)
        db.execute("BEGIN IMMEDIATE")
        data = collect(home, db, path.with_name("sources.json"))
        if review is not None:
            row = next((r for r in data["rows"] if r["id"] == review.get("id")), None)
            if not row or review.get("result") not in ("pending", "pass", "fail"):
                raise ValueError()
            if not re.fullmatch(r"[\w.-]{0,40}", review.get("case", "")):
                raise ValueError()
            if review.get("skill") and review["skill"] not in row["skills"]:
                raise ValueError()
            if review.get("variant") not in ("A", "B", ""):
                raise ValueError()
            row["review"] = {
                k: review[k] for k in ("result", "case", "variant", "skill")
            }
            db.execute(
                "INSERT OR REPLACE INTO reviews VALUES(?,?)",
                (row["id"], json.dumps(row["review"])),
            )
        return data


class LoopbackHTTPServer(ThreadingHTTPServer):
    widget_request = None

    def server_bind(self):
        # A local-only listener does not need HTTPServer's reverse DNS lookup.
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_body(self, body, mime):
        self.send_response(200)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; object-src 'none'",
        )
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.end_headers()
        self.wfile.write(body)

    def serve(self, post=False):
        host = f"{LOOPBACK}:{self.server.server_port}"
        origin = "http://" + host
        open_dashboard = (
            not post and self.path == "/" and self.headers.get("Sec-Fetch-Mode") == "navigate"
            and self.headers.get("Sec-Fetch-Dest") == "document"
        )
        if (
            self.headers.get("Host") != host
            or self.headers.get("Origin", origin) != origin
            or (not open_dashboard and self.headers.get("Sec-Fetch-Site") not in (None, "same-origin", "none"))
        ):
            return self.send_error(403)
        if not post and self.path == "/health":
            return self.send_body(b"Harness Insights 2", "text/plain")
        if not post and self.path == "/pulse":
            try:
                settings = DB.with_name("sources.json")
                profiles = trace_profiles(USER_ROOT, settings, [])
                return self.send_body(pulse(profiles, settings).encode(), "text/plain")
            except OSError:
                return self.send_error(503)
        if not post and self.path in ["/", *("/" + name for name in ASSETS)]:
            file = self.path[1:] or "index.html"
            return self.send_body((ROOT / file).read_bytes(), ASSETS[file])
        if self.path not in (("/review", "/excerpt", "/widget") if post else ("/data",)):
            return self.send_error(404)
        try:
            review = None
            if post:
                if (
                    self.headers.get("Origin") != origin
                    or self.headers.get_content_type() != "application/json"
                ):
                    return self.send_error(403)
                length = int(self.headers.get("Content-Length", "0"))
                if not 1 <= length <= 1024:
                    return self.send_error(400)
                review = json.loads(self.rfile.read(length))
                if not isinstance(review, dict) or any(
                    not isinstance(v, str) for v in review.values()
                ):
                    raise ValueError()
                if self.path == "/widget":
                    if self.server.widget_request is None:
                        return self.send_error(404)
                    if review:
                        raise ValueError()
                    self.server.widget_request.set()
                    return self.send_body(b"{}", "application/json")
                if self.path == "/excerpt":
                    if self.headers.get("Sec-Fetch-Site") != "same-origin":
                        return self.send_error(403)
                    return self.send_body(excerpt(review["id"], review["call"]).encode(), "text/plain")
            result = snapshot(review=review)
            result["widget"] = self.server.widget_request is not None
            for row in result["rows"]:
                for internal in ("quota", "quotaScope", "codexProfile"):
                    row.pop(internal, None)
            return self.send_body(json.dumps(result).encode(), "application/json")
        except (ValueError, TypeError, KeyError):
            return self.send_error(400)
        except (OSError, sqlite3.Error):
            return self.send_error(503)

    def do_GET(self):
        self.serve()

    def do_POST(self):
        self.serve(True)


def load_widget():
    profiles = trace_profiles(USER_ROOT, DB.with_name("sources.json"), [])["Codex"]
    roots = {key(str(profile)): profile for profile in profiles}
    rows = snapshot()["rows"]
    now = time.time()
    activity = [row for row in rows if row.get("codexProfile") in roots and is_active(row, now)]
    preferred = Path(os.environ["CODEX_HOME"]).expanduser() if os.environ.get("CODEX_HOME") else profiles[0]
    profile = (roots[max(activity, key=lambda row: row["end"])["codexProfile"]]
               if activity else preferred if preferred in profiles else profiles[0])
    return widget_activity(rows, load_claude(DB.with_name("claude-quota.json")), now,
                           CODEX_ACCOUNT.read(profile), key(str(profile)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=PORT,
                        metavar="PORT", help=f"loopback port (default {PORT}, 0 chooses a free port)")
    parser.add_argument("--browser", action=argparse.BooleanOptionalAction,
                        default=getattr(sys, "frozen", False), help="open the dashboard in your browser")
    parser.add_argument("--widget", action=argparse.BooleanOptionalAction,
                        default=getattr(sys, "frozen", False), help="show the native quota widget during activity")
    parser.add_argument("--claude-status", action="store_true", help="read the Claude Code status line JSON on stdin")
    args = parser.parse_args()
    if args.claude_status:
        try:
            reading = capture_claude(sys.stdin.buffer, DB.with_name("claude-quota.json"))
        except (OSError, ValueError, RecursionError):
            reading = None
        quota = " | ".join(f"{item['minutes'] // 60}h {100 - item['used']:g}% left" if item["minutes"] < 1440
                           else f"{item['minutes'] // 1440}d {100 - item['used']:g}% left"
                           for item in reading["windows"]) if reading else ""
        print("Claude" + (" | " + quota if quota else ""))
        sys.exit(0)
    if not 0 <= args.port <= 65535:
        parser.error("--port must be between 0 and 65535")
    with LoopbackHTTPServer((LOOPBACK, args.port), Handler) as server:
        url = f"http://{LOOPBACK}:{server.server_port}/"
        widget = None
        if args.widget:
            try:
                from desktop_widget import DesktopWidget
                widget = DesktopWidget(load_widget)
                server.widget_request = widget.reopen
            except (ImportError, RuntimeError) as error:
                print(f"Widget: {error}", file=sys.stderr)
        print(url, flush=True)
        if args.browser:
            webbrowser.open(url)
        try:
            if widget:
                http = threading.Thread(target=server.serve_forever, daemon=True)
                http.start()
                try:
                    widget.run()
                finally:
                    server.shutdown()
                    http.join()
            else:
                server.serve_forever()
        except KeyboardInterrupt:
            pass
