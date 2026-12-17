"""Provider-reported quota windows, independent of observed token totals."""

import json
from hashlib import sha256
import os
from tempfile import NamedTemporaryFile
import time


PROVIDERS = ("Codex", "Claude Code")
RECENT_SECONDS = 120


def account_scope(workspace, user):
    if isinstance(workspace, str) and workspace and isinstance(user, str) and user:
        return sha256((workspace + "\0" + user).encode()).hexdigest()[:24]
    return None


def window(minutes, used, reset):
    if type(minutes) is not int or minutes <= 0 or type(used) not in (int, float) or not 0 <= used <= 100:
        return None
    return dict(minutes=minutes, used=used, reset=reset if type(reset) is int and reset > 0 else None)


def codex_reading(raw, stamp):
    if not isinstance(raw, dict) or raw.get("limit_id") not in (None, "codex"):
        return None
    windows = []
    for name in ("primary", "secondary"):
        data = raw.get(name)
        if isinstance(data, dict):
            item = window(data.get("window_minutes"), data.get("used_percent"), data.get("resets_at"))
            if item:
                windows.append(item)
    if windows:
        return dict(observed=stamp, windows=windows)
    return None


def claude_reading(payload, stamp):
    raw = payload.get("rate_limits") if isinstance(payload, dict) else None
    if not isinstance(raw, dict):
        return None
    windows = []
    for name, duration in (("five_hour", 300), ("seven_day", 10080)):
        data = raw.get(name)
        if isinstance(data, dict):
            item = window(duration, data.get("used_percentage"), data.get("resets_at"))
            if item:
                windows.append(item)
    if windows:
        return dict(observed=stamp, windows=windows)
    return None


def capture_claude(stream, path):
    """Keep only the reported percentages and timestamps from stdin."""
    data = stream.read(1024 * 1024 + 1)
    if len(data) > 1024 * 1024:
        raise ValueError("Status line input is too large")
    reading = claude_reading(json.loads(data), time.time())
    if reading:
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8") as file:
            temporary = file.name
            json.dump(reading, file)
        try:
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
    return reading


def load_claude(path):
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(raw, dict):
        return None
    stamp, entries = raw.get("observed"), raw.get("windows")
    if type(stamp) not in (int, float) or not 0 < stamp <= time.time() + 60 or not isinstance(entries, list):
        return None
    windows = []
    for data in entries:
        if isinstance(data, dict):
            item = window(data.get("minutes"), data.get("used"), data.get("reset"))
            if item and item["minutes"] in (300, 10080):
                windows.append(item)
    return dict(observed=stamp, windows=windows) if windows else None


def is_active(row, now):
    last_event = row["timeline"][-1][1] if row["timeline"] else ""
    return 0 <= now - row["end"] < RECENT_SECONDS and last_event not in ("Turno finalizado", "Interrumpido")


def widget_activity(rows, claude, now, account=None, profile=None):
    result = {name: dict(active=0, tokens=0, quota=None) for name in PROVIDERS}
    result["Claude Code"]["quota"] = claude
    result["Codex"]["account"] = account["label"] if account else None
    for row in rows:
        state = result[row["agent"]]
        if row["agent"] == "Codex" and (
            not account or row.get("quotaScope") != account["scope"] or row.get("codexProfile") != profile
        ):
            continue
        latest = state["quota"]
        reading = row.get("quota")
        if reading and (latest is None or reading["observed"] > latest["observed"]):
            state["quota"] = reading
        if is_active(row, now):
            state["active"] += 1
            state["tokens"] += row["totals"][4]
    return result
