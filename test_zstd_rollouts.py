"""Verify that compressed WSL rollouts can be indexed and read on demand."""

import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch

from metrics import key
from server import excerpt, snapshot


class TestZstdRollouts(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.home = Path(directory)
        self.profile = self.home / ".codex"
        root = self.profile / "sessions"
        root.mkdir(parents=True)
        self.trace = root / "rollout-fixture.jsonl.zst"
        self.trace.write_bytes(b"\x28\xb5\x2f\xfd synthetic compressed fixture")
        self.db = self.home / "insights.sqlite"
        self.enterContext(patch("server.trace_profiles", return_value={
            "Codex": (self.profile,), "Claude Code": (),
        }))
        as_posix = Path.as_posix
        self.enterContext(patch.object(Path, "as_posix", lambda path: (
            "//wsl.localhost/Fixture/sessions" if path == root else as_posix(path)
        )))
        records = [
            ("session_meta", {"id": "test-thread", "source": "cli"}),
            ("response_item", {
                "type": "function_call",
                "name": "spawn_agent",
                "call_id": "test-call",
                "arguments": json.dumps({"task_name": "helper", "message": "Read the example."}),
            }),
            ("response_item", {
                "type": "message",
                "role": "assistant",
                "phase": "commentary",
                "content": [{"type": "output_text", "text": "**Encargo para helper**\nCheck the notes."}],
            }),
        ]
        self.decoded = "".join(json.dumps({
            "type": kind, "timestamp": "2026-02-20T12:00:00Z", "payload": payload,
        }) + "\n" for kind, payload in records).encode()

    def decoder(self, status=0):
        process = MagicMock()
        process.__enter__.return_value = process
        process.stdout = io.BytesIO(self.decoded)
        process.wait.return_value = status
        process.poll.side_effect = lambda: status if process.wait.called else None
        return process

    def test_compressed_rollout_can_be_indexed_and_excerpted(self):
        indexer, reader, note_reader = (self.decoder() for _ in range(3))
        with patch.dict(os.environ, {"HARNESS_INSIGHTS_ZSTD": "fixture-zstd"}), patch(
            "trace_io.subprocess.Popen", side_effect=[indexer, reader, note_reader]
        ) as popen:
            data = snapshot(self.home, self.db)
            self.assertEqual(data["warnings"], 0)
            self.assertEqual(len(data["rows"]), 1)
            row = data["rows"][0]
            self.assertEqual(row["id"], key("test-thread"))
            self.assertEqual(excerpt(row["id"], key("test-call"), self.home, self.db), "Read the example.")
            self.assertEqual(excerpt(row["id"], row["publicNotes"][0][3], self.home, self.db), "Check the notes.")
        self.assertEqual(popen.call_count, 3)
        self.assertEqual(popen.call_args.args[0], ["fixture-zstd", "-d", "-q", "-c", "--", str(self.trace)])
        indexer.wait.assert_called_once()
        indexer.kill.assert_not_called()
        reader.kill.assert_called_once()
        note_reader.kill.assert_called_once()

    def test_decoder_failures_are_retried_without_changing_the_rollout(self):
        with patch.dict(os.environ, {"HARNESS_INSIGHTS_ZSTD": ""}), patch(
            "trace_io.shutil.which", return_value=None
        ):
            missing = snapshot(self.home, self.db)
            self.assertEqual(missing["warnings"], 1)
            self.assertEqual(missing["rows"], [])
        with patch.dict(os.environ, {"HARNESS_INSIGHTS_ZSTD": "fixture-zstd"}), patch(
            "trace_io.subprocess.Popen", side_effect=[self.decoder(1), self.decoder()]
        ):
            failed = snapshot(self.home, self.db)
            self.assertEqual(failed["warnings"], 1)
            self.assertEqual(failed["rows"], [])
            retried = snapshot(self.home, self.db)
            self.assertEqual(retried["warnings"], 0)
            self.assertEqual(len(retried["rows"]), 1)
