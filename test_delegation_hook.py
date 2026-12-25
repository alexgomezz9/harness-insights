import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from delegation_hook import append_dispatch, capture, dispatch_path, read_dispatches
from metrics import key


def payload(**updates):
    return {
        "hook_event_name": "PreToolUse",
        "session_id": "session-demo",
        "tool_use_id": "call-demo",
        "tool_name": "spawn_agent",
        "tool_input": {"task_name": "helper", "message": "Review the test."},
        **updates,
    }


class TestDelegationHook(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.profile = Path(directory.name)
        self.path = dispatch_path(self.profile)

    def test_capture_keeps_only_index_keys_tool_and_redacted_text(self):
        incoming = payload(tool_input={
            "task_name": "helper",
            "message": "Review the test.\npassword: not-for-output\nVisit https://example.test/work",
            "context": "Do not retain unrelated fields.",
        }, transcript_path="Do not read this path")
        self.assertEqual(capture(incoming), {
            "thread": key("session-demo"),
            "call": key("call-demo"),
            "tool": "spawn_agent",
            "text": "Review the test.\n[línea protegida]\nVisit [dato protegido]",
        })

    def test_capture_redacts_compound_names_in_settings_and_json(self):
        record = capture(payload(tool_input={
            "task_name": "helper",
            "message": 'Review the test.\nDB_PASSWORD=demo\nACCESS_TOKEN=sample\n{"serviceToken": "fixture"}',
        }))
        self.assertEqual(record["text"], "Review the test.\n" + "\n".join(["[línea protegida]"] * 3))

    def test_other_events_opaque_messages_and_indirect_fields_are_ignored(self):
        self.assertIsNone(capture(payload(hook_event_name="SubagentStop")))
        self.assertIsNone(capture(payload(tool_name="Bash")))
        self.assertIsNone(capture(payload(tool_use_id=None)))
        self.assertIsNone(capture(payload(tool_input={"message": "c" * 140})))
        self.assertIsNone(capture(payload(tool_input={"message": "password: ignored"})))
        self.assertIsNone(capture(payload(tool_input={"prompt": "Not the supported field."})))
        self.assertIsNone(capture(payload(tool_input={"input": {"message": "Nested."}})))
        self.assertIsNone(capture(payload(tool_name="Agent", tool_input={"message": "Unmatched."})))
        self.assertEqual(capture(payload(tool_name="Agent"))["tool"], "spawn_agent")

    def test_reader_uses_exact_session_call_and_tool_after_append(self):
        self.assertEqual(read_dispatches(self.profile), {})
        append_dispatch(self.path, capture(payload()))
        entries = read_dispatches(self.profile)
        match = (key("session-demo"), key("call-demo"), "spawn_agent")
        self.assertEqual(entries[match], "Review the test.")
        self.assertNotIn((match[0], match[1], "followup_task"), entries)
        self.assertNotIn((match[0], key("foreign-call"), match[2]), entries)
        append_dispatch(self.path, capture(payload(tool_use_id="follow", tool_name="followup_task")))
        self.assertEqual(len(read_dispatches(self.profile)), 2)

    def test_incomplete_jsonl_does_not_hide_next_valid_dispatch(self):
        append_dispatch(self.path, capture(payload()))
        with self.path.open("ab") as stream:
            stream.write(b'{"thread":"unfinished')
        self.assertEqual(len(read_dispatches(self.profile)), 1)
        append_dispatch(self.path, capture(payload(tool_use_id="next")))
        self.assertEqual(len(read_dispatches(self.profile)), 2)

    def test_simultaneous_hook_writers_preserve_each_record(self):
        records = [capture(payload(tool_use_id=f"call-{i}")) for i in range(12)]
        with ThreadPoolExecutor(max_workers=4) as writers:
            results = [writers.submit(append_dispatch, self.path, record) for record in records]
            for result in results:
                result.result(timeout=12)
        self.assertEqual(len(read_dispatches(self.profile)), len(records))

    def test_command_hook_replies_without_a_permission_decision(self):
        response = subprocess.run(
            [sys.executable, "-s", "-B", str(Path(__file__).with_name("delegation_hook.py")),
             "--output", str(self.path)],
            input=json.dumps(payload()).encode(),
            capture_output=True,
            check=True,
            timeout=10,
        )
        self.assertEqual(json.loads(response.stdout), {})
        self.assertEqual(response.stderr, b"")
        self.assertEqual(len(read_dispatches(self.profile)), 1)
