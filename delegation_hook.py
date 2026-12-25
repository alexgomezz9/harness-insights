"""Opt-in receiver for readable arguments in Codex's documented PreToolUse hook."""

from contextlib import contextmanager
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import stat
import sys
import time

from metrics import COLLABORATION_TEXT, collaboration_text_status, key


HOOK_INPUT_LIMIT = 64 * 1024
LINE_LIMIT = 64 * 1024
READ_LIMIT = 8 * 1024 * 1024
NATIVE_ID = re.compile(r"[A-Za-z0-9_:.~-]{1,160}")
INDEX_KEY = re.compile(r"[a-f0-9]{16}")
TASK_SLUG = re.compile(r"[a-z0-9_-]{1,100}")


def dispatch_path(profile):
    return Path(profile) / "harness-insights" / "agent-dispatches.jsonl"


PROTECTED_LINE = re.compile(
    r"\b(?:authorization|bearer\s|password|passwd|secret|contraseña|api[_-]?key|"
    r"token\s*[:=]|private key)",
    re.I,
)
PROTECTED_VALUE = re.compile(
    r"https?://[^\s<>\"']+|\S+@\S+|(?:sk-|ghp_|github_pat_)[\w-]+|[\w-]{36,}|\d{8,}",
    re.I,
)
EXCERPT_LIMIT = 4000


def protected_excerpt(message):
    parts = [
        "[línea protegida]" if PROTECTED_LINE.search(line)
        else PROTECTED_VALUE.sub("[dato protegido]", line)
        for line in message.splitlines()
    ]
    text = "\n".join(parts)
    return text[:EXCERPT_LIMIT] + ("…" if len(text) > EXCERPT_LIMIT else "")


def safe_excerpt(message):
    if collaboration_text_status(message) != "readable":
        return None
    text = protected_excerpt(message)
    remainder = text.replace("[dato protegido]", "").replace("[línea protegida]", "").strip()
    return text if remainder else None


def capture(payload):
    """Keep only intentionally exposed, readable delegation arguments."""
    if not isinstance(payload, dict) or payload.get("hook_event_name") != "PreToolUse":
        return None
    tool, args = payload.get("tool_name"), payload.get("tool_input")
    if not isinstance(tool, str) or not isinstance(args, dict):
        return None
    if tool == "Agent":
        task = args.get("task_name")
        if not isinstance(task, str) or not TASK_SLUG.fullmatch(task):
            return None
        tool = "spawn_agent"
    if tool not in COLLABORATION_TEXT:
        return None
    thread, call = payload.get("session_id"), payload.get("tool_use_id")
    if not all(isinstance(value, str) and NATIVE_ID.fullmatch(value) for value in (thread, call)):
        return None
    text = safe_excerpt(args.get("message"))
    if text is None:
        return None
    return {"thread": key(thread), "call": key(call), "tool": tool, "text": text}


@contextmanager
def append_lock(path):
    flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags, 0o600)
    try:
        if os.name == "nt":
            import msvcrt
        else:
            import fcntl

        deadline = time.monotonic() + 0.25
        while True:
            try:
                if os.name == "nt":
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                else:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except (BlockingIOError, PermissionError):
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.01)
        yield
    finally:
        os.close(fd)


def append_dispatch(path, record):
    path = Path(path)
    line = json.dumps(record, separators=(",", ":"), ensure_ascii=True).encode("ascii") + b"\n"
    if len(line) > LINE_LIMIT:
        return
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock_path = path.with_suffix(".lock")
    if path.is_symlink() or lock_path.is_symlink():
        return
    flags = os.O_CREAT | os.O_APPEND | os.O_RDWR | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    with append_lock(lock_path):
        with os.fdopen(os.open(path, flags, 0o600), "r+b", buffering=0) as stream:
            # Isolate a fragment left by an interrupted writer.
            if stream.seek(0, os.SEEK_END):
                stream.seek(-1, os.SEEK_END)
                if stream.read(1) != b"\n":
                    line = b"\n" + line
            stream.write(line)


def read_dispatches(profile):
    """Return sanitized text keyed by (thread, call, tool) for exact matching."""
    path = dispatch_path(profile)
    try:
        if path.is_symlink() or not path.resolve().is_relative_to(Path(profile).resolve()):
            return {}
        info = path.stat()
        if not stat.S_ISREG(info.st_mode):
            return {}
        return _read_dispatches(path, info.st_size, info.st_mtime_ns, info.st_ino)
    except (OSError, RuntimeError, ValueError):
        return {}


@lru_cache(maxsize=4)
def _read_dispatches(path, size, mtime_ns, inode):
    with path.open("rb") as stream:
        start = max(0, size - READ_LIMIT)
        midline = False
        if start:
            stream.seek(start - 1)
            midline = stream.read(1) != b"\n"
        lines = stream.read(size - start).split(b"\n")
    result = {}
    for line in lines[1 if midline else 0 : -1]:
        if not line or len(line) > LINE_LIMIT:
            continue
        try:
            record = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if not isinstance(record, dict):
            continue
        thread, call, tool = (record.get(field) for field in ("thread", "call", "tool"))
        if not all(isinstance(value, str) and INDEX_KEY.fullmatch(value) for value in (thread, call)):
            continue
        if not isinstance(tool, str) or tool not in COLLABORATION_TEXT:
            continue
        text = safe_excerpt(record.get("text"))
        if text is not None:
            result[(thread, call, tool)] = text
    return result


def main():
    try:
        if len(sys.argv) == 3 and sys.argv[1] == "--output":
            data = sys.stdin.buffer.read(HOOK_INPUT_LIMIT + 1)
            if len(data) <= HOOK_INPUT_LIMIT:
                record = capture(json.loads(data))
                if record is not None:
                    append_dispatch(sys.argv[2], record)
    except (OSError, ValueError, RecursionError):
        # A logging failure must never affect the tool permission decision.
        pass
    print("{}")


if __name__ == "__main__":
    main()
