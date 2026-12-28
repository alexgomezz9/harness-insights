"""Verify that the official-hook reader requires a matching indexed call."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from delegation_hook import append_dispatch, dispatch_path
from metrics import key
from server import excerpt, snapshot


class TestHookExcerpt(unittest.TestCase):
    def test_exact_thread_call_tool_and_profile(self):
        with TemporaryDirectory() as temp:
            home = Path(temp)
            primary = home / ".codex"
            secondary = home / "other-profile"
            db = home / "insights.sqlite"
            trace = primary / "sessions" / "rollout-synthetic.jsonl"
            trace.parent.mkdir(parents=True)
            records = [
                ("session_meta", {"id": "test-thread", "source": "cli"}),
                ("response_item", {
                    "type": "function_call",
                    "name": "spawn_agent",
                    "call_id": "test-call",
                    "arguments": json.dumps({"task_name": "helper", "message": "Ab0_" * 40}),
                }),
            ]
            trace.write_text("".join(json.dumps({
                "type": kind, "timestamp": "2026-02-20T12:00:00Z", "payload": payload,
            }) + "\n" for kind, payload in records), encoding="utf-8")
            db.with_name("sources.json").write_text(json.dumps({"codex": [str(secondary)]}), encoding="utf-8")
            thread, call = key("test-thread"), key("test-call")
            captured = dict(thread=thread, call=call, tool="spawn_agent", text="Check the example.")

            append_dispatch(dispatch_path(secondary), captured)
            append_dispatch(dispatch_path(primary), {**captured, "tool": "send_message"})
            early = snapshot(home, db)
            self.assertEqual(early["rows"][0]["hookCalls"], [])
            with self.assertRaises(ValueError):
                excerpt(thread, call, home, db)

            append_dispatch(dispatch_path(primary), captured)
            matched = snapshot(home, db)
            self.assertNotEqual(early["revision"], matched["revision"])
            self.assertEqual(matched["rows"][0]["hookCalls"], [call])
            self.assertNotIn(captured["text"], json.dumps(matched))
            self.assertNotIn(captured["text"].encode(), db.read_bytes())
            self.assertEqual(excerpt(thread, call, home, db), captured["text"])
            with self.assertRaises(ValueError):
                excerpt(thread, key("unknown-call"), home, db)
