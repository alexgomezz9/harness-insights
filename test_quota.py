from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from quota import capture_claude, codex_reading, load_claude, widget_activity


class QuotaTests(unittest.TestCase):
    def test_codex_uses_provider_window_duration(self):
        windows = codex_reading({
            "primary": {"window_minutes": 10080, "used_percent": 31.5, "resets_at": 2000},
            "secondary": {"window_minutes": 300, "used_percent": float("nan")},
        }, 500)
        self.assertEqual(windows, {"observed": 500, "windows": [
            {"minutes": 10080, "used": 31.5, "reset": 2000},
        ]})
        self.assertIsNone(codex_reading({"limit_id": "specific_model", "primary": {}}, 500))

    def test_status_line_drops_other_fields_and_keeps_last_reading(self):
        with TemporaryDirectory() as root:
            path = Path(root) / "claude-quota.json"
            payload = {
                "session_id": "private-fixture",
                "rate_limits": {
                    "five_hour": {"used_percentage": 80, "resets_at": 3900},
                    "seven_day": {"used_percentage": 42, "resets_at": 10000},
                },
            }
            reading = capture_claude(BytesIO(json.dumps(payload).encode()), path)
            self.assertEqual(reading, load_claude(path))
            self.assertNotIn("private-fixture", path.read_text())
            self.assertIsNone(capture_claude(BytesIO(b'{"rate_limits":null}'), path))
            self.assertEqual(reading, load_claude(path))

    def test_quota_is_separate_from_activity_and_tokens(self):
        window = {"window_minutes": 300, "used_percent": 92}
        old = codex_reading({"primary": window}, 560)
        latest = codex_reading({"primary": dict(window, used_percent=4)}, 900)
        rows = [
            dict(agent="Codex", end=750, timeline=[], totals=[0, 0, 0, 0, 4000], quota=old),
            dict(agent="Codex", end=920, timeline=[[920, "Turno finalizado"]],
                 totals=[0, 0, 0, 0, 6200], quota=latest),
            dict(agent="Codex", end=901, timeline=[], totals=[0, 0, 0, 0, 200]),
        ]
        state = widget_activity(rows, None, 1000)
        self.assertEqual(state["Codex"], {"active": 1, "tokens": 200, "quota": latest})
        self.assertIsNone(state["Claude Code"]["quota"])

    def test_parser_keeps_rate_limit_only_from_recorded_events(self):
        from metrics import parse

        with TemporaryDirectory() as root:
            path = Path(root) / "rollout-fixture.jsonl"
            path.write_text(
                '{"timestamp":"2026-01-01T10:00:00Z","type":"session_meta","payload":{"id":"fixture"}}\n'
                '{"timestamp":"2026-01-01T10:00:02Z","type":"event_msg","payload":'
                '{"type":"token_count","rate_limits":{"primary":{"used_percent":78,"window_minutes":300}}}}\n'
                '{"timestamp":"2026-01-01T10:00:03Z","type":"event_msg","payload":{"type":"token_count"}}\n',
                encoding="utf-8",
            )
            reading = parse(path, "Codex")["quota"]
            self.assertEqual(reading["windows"], [{"minutes": 300, "used": 78, "reset": None}])
