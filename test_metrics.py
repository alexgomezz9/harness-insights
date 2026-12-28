import json
import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from metrics import key, subagent_reply_key
from server import snapshot, excerpt


class TestMetrics(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = self.root / "data.db"
        self.path = self.root / ".codex/sessions/rollout-one.jsonl"
        self.path.parent.mkdir(parents=True)
        self.add("session_meta", id="one", source="cli", cwd="C:/demo")
        self.add("event_msg", type="task_started")
        self.add(
            "response_item",
            type="message",
            role="user",
            content=[dict(text="SECRET_EXAMPLE")],
        )

    def add(self, event, *, stamp="2026-01-01T10:00:00Z", **payload):
        with self.path.open("a") as out:
            out.write(
                json.dumps(
                    dict(timestamp=stamp, type=event, payload=payload)
                )
                + "\n"
            )

    def get(self):
        return snapshot(self.root, self.db)

    def test_subagent_replies_index_only_own_completed_final_answers(self):
        def final_answer(text):
            self.add("response_item", type="message", role="assistant", phase="final_answer",
                     content=[dict(type="output_text", text=text)])

        final_answer("PARENT_REPLY")
        self.add("event_msg", type="task_complete")
        self.path = self.path.with_name("rollout-replies.jsonl")
        self.add("session_meta", id="child", parent_thread_id="one",
                 source=dict(subagent={}), subagent_history_start_ordinal=5)
        self.add("session_meta", id="one", source="cli")
        self.add("event_msg", type="task_started", turn_id="inherited")
        final_answer("INHERITED_REPLY")
        self.add("event_msg", type="task_complete", turn_id="inherited")
        self.add("event_msg", type="task_started", turn_id="first")
        self.add("response_item", type="reasoning",
                 content=[dict(type="reasoning_text", text="REASONING_FIXTURE")])
        self.add("response_item", type="message", role="assistant", phase="commentary",
                 content=[dict(type="output_text", text="PROGRESS_FIXTURE")])
        final_answer("FIRST_REPLY\npassword=fake")
        self.assertEqual(next(row for row in self.get()["rows"] if row["parent"])["subagentReplies"], [])
        self.add("event_msg", type="task_complete", turn_id="first")
        self.add("event_msg", type="task_started", turn_id="aborted")
        final_answer("ABORTED_REPLY")
        self.add("event_msg", type="turn_aborted", turn_id="aborted")
        self.add("event_msg", type="task_started", turn_id="followup",
                 stamp="2026-01-01T10:00:15Z")
        self.add("response_item", type="message", role="assistant", phase="final_answer",
                 stamp="2026-01-01T10:00:16Z", content=[dict(type="output_text", text="FOLLOWUP_REPLY")])
        self.add("event_msg", type="task_complete", turn_id="followup",
                 stamp="2026-01-01T10:00:17Z")

        result = self.get()
        child = next(row for row in result["rows"] if row["parent"])
        parent = next(row for row in result["rows"] if not row["parent"])
        self.assertEqual(parent["subagentReplies"], [])
        self.assertEqual(child["publicNotes"], [])
        self.assertEqual(len(child["subagentReplies"]), 2)
        (first, initial), (second, followup) = child["subagentReplies"]
        self.assertLess(first, second)
        self.assertEqual(excerpt(child["id"], initial, self.root, self.db), "FIRST_REPLY\n[línea protegida]")
        self.assertEqual(excerpt(child["id"], followup, self.root, self.db), "FOLLOWUP_REPLY")
        for line in (3, 6, 7, 11):
            with self.assertRaises(ValueError):
                excerpt(child["id"], subagent_reply_key(key("child"), "2026-01-01T10:00:00Z", line),
                        self.root, self.db)
        with self.assertRaises(ValueError):
            excerpt(parent["id"], initial, self.root, self.db)
        self.assertNotIn("FIRST_REPLY", json.dumps(result))
        self.assertNotIn(b"FOLLOWUP_REPLY", self.db.read_bytes())

    def test_codex_native_skill_instructions_count_as_a_read(self):
        skill = self.root / ".agents/skills/feature-workflow/SKILL.md"
        skill.parent.mkdir(parents=True)
        instructions = "---\nname: feature-workflow\ndescription: Fixture.\n---\n\nReview the diff.\n"
        skill.write_text(instructions, encoding="utf-8")
        self.add(
            "response_item", type="message", role="user",
            content=[dict(text="Use $feature-workflow")],
        )
        self.add(
            "response_item", type="message", role="user",
            content=[dict(text=f"<skill>\n<name>feature-workflow</name>\n<path>{skill}</path>\n"
                               f"{instructions}</skill>")],
            internal_chat_message_metadata_passthrough=dict(
                content_item_kinds=["skills.selected_skill_instructions"]
            ),
        )
        self.add(
            "response_item", type="message", role="user",
            content=[dict(text="<skill>\n<name>pasted</name>\n"
                               "<path>/demo/pasted/SKILL.md</path>\nSample text.\n</skill>")],
            internal_chat_message_metadata_passthrough=dict(content_item_kinds=["user.text"]),
        )
        row = self.get()["rows"][0]
        self.assertEqual(row["skills"], {"feature-workflow": ["explicit", "load", "mention"]})
        self.assertEqual(row["counts"]["human"], 2)

    def test_migrated_agent_context_before_start(self):
        self.path = self.path.with_name("rollout-old.jsonl")
        self.add("session_meta", id="sub", parent_thread_id="one", source=dict(subagent={}))
        self.add("turn_context", turn_id="own", model="recorded", effort="high")
        self.add("event_msg", type="task_started", turn_id="rollout-5")
        self.add("token_usage_record", thread_id="sub", turn_id="own", response_id="r",
                 usage=dict(input_tokens=2, output_tokens=1))
        sub = next(r for r in self.get()["rows"] if r["parent"])
        self.assertEqual(sub["efforts"][0][1:], ["recorded", "high"])

    def test_effort_tracks_turns_even_on_same_model(self):
        for value in ("medium", "high", "high", None):
            self.add("turn_context", model="gpt-test", effort=value)
        history = self.get()["rows"][0]["efforts"]
        self.assertEqual([e[2] for e in history], ["medium", "high", ""])

    def test_mcp_evidence(self):
        for i,prefix in enumerate(["text((await ", "if(false) text((await "]):
            self.add("response_item", type="custom_tool_call", name="exec", call_id=str(i),
                     input=prefix+"tools.mcp__serena__find_symbol({})).content)")
            self.add("response_item", type="custom_tool_call_output", call_id=str(i),
                     output="Script completed\nWall time: 0.1 seconds\nOutput:\nok")
        stat=self.get()["rows"][0]["tools"]["mcp__serena__find_symbol"]
        self.assertEqual(stat["inferred"],2)
        self.assertEqual(stat["observed"],1)

    def test_model_history_ignores_foreign_thread(self):
        self.add("turn_context", model="first")
        self.add("token_usage_record", thread_id="another", model="other")
        self.add("turn_context", model="first")
        self.add("turn_context", model="latest")
        row = self.get()["rows"][0]
        self.assertEqual([x[1] for x in row["modelHistory"]], ["first", "latest"])
        self.assertEqual(row["lastModel"], "latest")

    def test_title_is_live_and_not_persisted(self):
        index = self.root / ".codex/session_index.jsonl"
        index.write_text('{"id":"one","thread_name":"PRIVATE_TITLE"}\n{')
        self.assertEqual(self.get()["rows"][0]["title"], "PRIVATE_TITLE")
        self.assertNotIn(b"PRIVATE_TITLE", self.db.read_bytes())
        index.write_text('{"id":"one","thread_name":"first"}\n{"id":"one","thread_name":"second"}')
        data = self.get()
        self.assertEqual(data["changed"], 0)
        self.assertEqual(data["rows"][0]["title"], "second")

    def test_pulse_tracks_appends_and_removal(self):
        first = self.get()
        self.assertEqual(first["revision"], self.get()["revision"])
        self.add("event_msg", type="task_complete")
        second = self.get()
        self.assertNotEqual(first["revision"], second["revision"])
        self.assertEqual(second["changed"], 1)
        self.path.unlink()
        self.assertNotEqual(second["revision"], self.get()["revision"])

    def test_activity_is_counted_on_the_day_it_happened_in_an_existing_chat(self):
        skill = self.root / ".agents/skills/feature-workflow/SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text("---\nname: feature-workflow\ndescription: Fixture.\n---\n")
        # Fix the clock relative to the server's local day.
        self.path.write_text("")
        day_one = datetime(2026, 1, 1, 23, 55).astimezone().isoformat()
        day_two = datetime(2026, 1, 2, 0, 5).astimezone().isoformat()
        self.add("session_meta", stamp=day_one, id="one", source="cli")
        for day in (day_one, day_two):
            self.add("response_item", stamp=day, type="message", role="user",
                     content=[dict(text="Use $feature-workflow")])
        self.add("token_usage_record", stamp=day_one, response_id="first",
                 model="model-one", usage=dict(input_tokens=6, output_tokens=2))
        initial = self.get()
        self.add("token_usage_record", stamp=day_two, response_id="first",
                 model="model-one", usage=dict(input_tokens=6, output_tokens=2))
        self.add("token_usage_record", stamp=day_two, response_id="second",
                 model="model-two", usage=dict(input_tokens=30, output_tokens=5))
        self.add("response_item", stamp=day_two, type="message", role="user",
                 content=[dict(text="<skill>\n<name>feature-workflow</name>\n"
                               "<path>/demo/feature-workflow/SKILL.md</path>\n"
                               "Review the diff.\n</skill>")],
                 internal_chat_message_metadata_passthrough=dict(
                     content_item_kinds=["skills.selected_skill_instructions"]
                 ))
        self.add("response_item", stamp=day_two, type="function_call",
                 name="fixture_tool", call_id="seen", arguments="{}")
        updated = self.get()
        r = updated["rows"][0]
        self.assertNotEqual(initial["revision"], updated["revision"])
        self.assertEqual(r["day"], "2026-01-01")
        self.assertEqual(r["totals"][4], 43)
        first, second = r["daily"].values()
        self.assertEqual((first["totals"][4], second["totals"][4]), (8, 35))
        self.assertEqual(list(second["models"]), ["model-two"])
        self.assertEqual(first["skills"]["feature-workflow"], ["explicit", "mention"])
        self.assertEqual(second["skills"]["feature-workflow"], ["explicit", "load", "mention"])
        self.assertEqual(first["tools"], {})
        self.assertEqual(second["tools"], {"fixture_tool": {"calls": 1}})
        self.assertEqual(second["followups"], 1)

    def test_mirrored_human_message_across_midnight_is_counted_once(self):
        self.path.write_text("")
        before = datetime(2026, 1, 1, 23, 59, 59).astimezone().isoformat()
        after = datetime(2026, 1, 2, 0, 0, 1).astimezone().isoformat()
        self.add("session_meta", stamp=before, id="one", source="cli")
        self.add("response_item", stamp=before, type="message", role="user",
                 content=[dict(text="Review the example.")])
        self.add("event_msg", stamp=after, type="user_message", message="Review the example.")

        row = self.get()["rows"][0]
        self.assertEqual(row["counts"]["human"], 1)
        first, second = row["daily"].values()
        self.assertEqual((first["counts"]["human"], second["counts"]["human"]), (1, 0))
        self.assertEqual((first["followups"], second["followups"]), (0, 0))

    def test_daily_counts_keep_the_more_complete_legacy_message_stream(self):
        self.path.write_text("")
        before = datetime(2026, 1, 1, 23, 55).astimezone().isoformat()
        after = datetime(2026, 1, 2, 0, 5).astimezone().isoformat()
        self.add("session_meta", stamp=before, id="one", source="cli")
        self.add("event_msg", stamp=before, type="user_message", message="Start the example.")
        self.add("event_msg", stamp=after, type="user_message", message="Continue the example.")
        self.add("response_item", stamp=after, type="message", role="user",
                 content=[dict(text="Continue the example.")])

        row = self.get()["rows"][0]
        self.assertEqual(row["counts"]["human"], 2)
        first, second = row["daily"].values()
        self.assertEqual((first["counts"]["human"], second["counts"]["human"]), (1, 1))
        self.assertEqual((first["followups"], second["followups"]), (0, 1))

    def test_excerpt_only_for_indexed_message(self):
        self.add("response_item", type="function_call", call_id="to1", name="send_message",
                 arguments=json.dumps(dict(target="child", message="PRIVATE_TEST\npassword=fake")))
        row = self.get()["rows"][0]
        self.assertNotIn("PRIVATE_TEST", json.dumps(row))
        self.assertNotIn(b"PRIVATE_TEST", self.db.read_bytes())
        text = excerpt(row["id"], row["messages"][0][6], self.root, self.db)
        self.assertEqual(text, "PRIVATE_TEST\n[línea protegida]")
        for invalid in ("0"*16, "../other"):
            with self.assertRaises(ValueError):
                excerpt(row["id"], invalid, self.root, self.db)

    def test_initial_assignment_readable_with_inline_redaction(self):
        prompt = "Review report 12345678 in https://example.test/a and reply."
        self.add("response_item", type="custom_tool_call", name="spawn_agent", call_id="s",
                 input=json.dumps(dict(task_name="review", message=prompt)))
        self.add("response_item", type="custom_tool_call_output", call_id="s", output="")
        row = self.get()["rows"][0]
        message = row["messages"][0]
        self.assertEqual(message[1], "spawn_agent")
        self.assertEqual(message[4], "returned")
        self.assertNotIn(prompt.encode(), self.db.read_bytes())
        self.assertEqual(
            excerpt(row["id"], message[6], self.root, self.db),
            "Review report [dato protegido] in [dato protegido] and reply.",
        )

    def test_opaque_message_records_the_exchange_without_a_preview(self):
        body = "Ab0_" * 40
        self.add("response_item", type="function_call", name="send_message", call_id="s",
                 arguments=json.dumps(dict(target="review", message=body)))
        row = self.get()["rows"][0]
        message = row["messages"][0]
        self.assertEqual(message[7], "opaque")
        self.assertNotIn(body.encode(), self.db.read_bytes())
        with self.assertRaises(ValueError):
            excerpt(row["id"], message[6], self.root, self.db)

    def test_only_explicit_public_commentary_has_an_indexed_note(self):
        examples = [
            ("Encargo", "para", "Check the sample.\npassword=fixture", "Check the sample.\n[línea protegida]"),
            ("Seguimiento", "para", "Confirm the total.", "Confirm the total."),
            ("Resultado", "de", "The fixture passed.", "The fixture passed."),
        ]
        for stage, preposition, body, _ in examples:
            self.add("response_item", type="message", role="assistant", phase="commentary",
                     content=[dict(type="output_text", text=f"**{stage} {preposition} review**  \n{body}")])
        rejected = "**Encargo para review**\nUnindexed example."
        for item, role, phase, part, text in [
            ("message", "assistant", "final_answer", "output_text", rejected),
            ("message", "assistant", None, "output_text", rejected),
            ("message", "user", "commentary", "output_text", rejected),
            ("message", "assistant", "commentary", "input_text", rejected),
            ("reasoning", "assistant", "commentary", "output_text", rejected),
            ("message", "assistant", "commentary", "output_text", "A different first line.\n" + rejected),
        ]:
            self.add("response_item", type=item, role=role, phase=phase, content=[dict(type=part, text=text)])
        row = self.get()["rows"][0]
        self.assertEqual(row["messages"], [])
        self.assertEqual([(n[1], n[2]) for n in row["publicNotes"]],
                         [(stage, "review") for stage, *_ in examples])
        ids = [note[3] for note in row["publicNotes"]]
        self.assertEqual(len(set(ids)), len(examples))
        store = self.db.read_bytes()
        for (_, _, body, expected), note_id in zip(examples, ids):
            self.assertNotIn(body.splitlines()[0], json.dumps(row))
            self.assertNotIn(body.splitlines()[0].encode(), store)
            self.assertEqual(excerpt(row["id"], note_id, self.root, self.db), expected)
        self.assertNotIn(b"Unindexed example.", store)
        with self.assertRaises(ValueError):
            excerpt("0" * 16, ids[0], self.root, self.db)

    def test_graph_uses_own_events_and_hides_message_bodies(self):
        self.add("response_item", type="function_call", name="spawn_agent", call_id="s",
                 arguments=json.dumps(dict(task_name="review", agent_type="reviewer")))
        call = dict(type="function_call", name="send_message", call_id="to1",
                    arguments=json.dumps(dict(target="review", message="PRIVATE_BODY")))
        self.add("response_item", **call)
        self.add("response_item", type="function_call_output", call_id="to1", output="")
        self.path = self.path.with_name("rollout-child.jsonl")
        self.add("session_meta", id="two", parent_thread_id="one",
                 agent_path="/root/review", cwd="C:/demo",
                 source=dict(subagent=dict(thread_spawn=dict(agent_role="reviewer"))))
        self.add("response_item", **call)
        self.add("event_msg", type="task_started")
        self.add("event_msg", type="task_complete")
        parent, child = sorted(self.get()["rows"], key=lambda r: r["role"])
        self.assertEqual(parent["id"], child["parent"])
        self.assertEqual(child["agentRole"], "reviewer")
        self.assertEqual(child["task"], "review")
        self.assertEqual(parent["messages"][0][4], "returned")
        self.assertEqual(parent["messages"][0][5], parent["end"])
        self.assertEqual(child["origin"], "other")
        config = self.root / ".codex/agents/custom.toml"
        config.parent.mkdir()
        config.write_text('name = "reviewer"')
        self.assertEqual(next(r for r in self.get()["rows"] if r["parent"])["origin"], "profile")
        self.assertEqual(child["address"], parent["messages"][0][2])
        self.assertEqual(child["messages"], [])
        self.assertEqual(child["timeline"][-1][1], "Turno finalizado")
        self.assertNotIn(b"PRIVATE_BODY", self.db.read_bytes())

    def test_default_requires_spawn_evidence(self):
        parent = self.path
        self.path = self.path.with_name("rollout-default.jsonl")
        self.add("session_meta", id="two",
                 source=dict(subagent=dict(thread_spawn=dict(
                     parent_thread_id="one", agent_path="/root/helper"))))
        self.add("event_msg", type="task_started")
        def origin():
            return next(r for r in self.get()["rows"] if r["parent"])["origin"]
        self.assertEqual(origin(), "unknown")
        self.path = parent
        for i in [1,2]:
            self.add("response_item", type="function_call", name="spawn_agent", call_id=str(i),
                     arguments=json.dumps(dict(task_name="helper")))
            self.assertEqual(origin(), "default" if i == 1 else "unknown")

    def test_migrated_fork(self):
        self.path = self.path.with_name("rollout-migrated.jsonl")
        self.add("session_meta", id="child", parent_thread_id="one",
                 source=dict(subagent={}))
        self.add("turn_context", turn_id="inherited")
        self.add("event_msg", type="task_started", turn_id="rollout-5")
        self.add("response_item", type="function_call", name="exec", call_id="copy", arguments="{}")
        self.add("event_msg", type="task_started", turn_id="own")
        self.add("token_usage_record", thread_id="child", turn_id="own", response_id="r",
                 usage=dict(input_tokens=2, output_tokens=1))
        self.add("event_msg", type="task_complete", completed_at=1767262000)
        row = next(r for r in self.get()["rows"] if r["parent"])
        self.assertNotIn("exec", row["tools"])
        self.assertEqual(row["totals"][4], 3)
        self.assertEqual(row["counts"]["grouped"], 1)

    def test_tokens(self):
        amount = dict(
            input_tokens=20,
            output_tokens=9,
            reasoning_output_tokens=5,
            cached_input_tokens=10,
        )
        for i in range(2):
            self.add(
                "event_msg",
                type="token_count",
                info=dict(total_token_usage=amount, last_token_usage=amount),
            )
        self.assertEqual(self.get()["rows"][0]["totals"][4], 29)
        self.assertEqual(self.get()["changed"], 0)
        for i in range(2):
            self.add(
                "token_usage_record",
                response_id="r",
                thread_id="one",
                usage=dict(input_tokens=2, output_tokens=1),
            )
        self.add("token_usage_record", response_id="x", thread_id="other", usage=amount)
        self.add("event_msg", type="unknown")
        with self.path.open("a") as out:
            out.write('{"x":')
        self.path.with_name("rollout-copy.jsonl").write_bytes(self.path.read_bytes())
        with ThreadPoolExecutor(2) as pool:
            for data in pool.map(lambda _: self.get(), range(2)):
                self.assertEqual(data["duplicates"], 1)
                self.assertEqual(data["rows"][0]["totals"][4], 3)
                self.assertEqual(data["rows"][0]["counts"]["invalid"], 1)
        self.assertNotIn(b"SECRET_EXAMPLE", self.db.read_bytes())

    def test_claude(self):
        other = self.root / ".claude/projects/demo/one.jsonl"
        other.parent.mkdir(parents=True)
        msg = dict(
            id="id1",
            model="claude",
            usage=dict(
                input_tokens=7,
                cache_read_input_tokens=5,
                cache_creation_input_tokens=3,
                output_tokens=2,
            ),
            content=[],
        )
        other.write_text(
            "".join(
                json.dumps(
                    dict(
                        type="assistant",
                        sessionId="c",
                        message=msg,
                        timestamp="2026-01-01T00:00:00Z",
                        uuid=str(i),
                    )
                )
                + "\n"
                for i in range(2)
            )
        )
        self.assertEqual(
            next(r for r in self.get()["rows"] if r["agent"] == "Claude Code")[
                "totals"
            ],
            [15, 5, 2, 0, 17, 3],
        )

    def test_profiles_from_environment_and_settings(self):
        codex = self.root / "Codex alternate"
        desktop = self.root / "Codex desktop"
        claude = self.root / "Claude alternate"
        for root, folder, identity, client in (
            (codex, "archived_sessions", "editor", "vscode"),
            (desktop, "sessions", "desktop", "desktop"),
        ):
            trace = root / folder / ("rollout-" + identity + ".jsonl")
            trace.parent.mkdir(parents=True)
            trace.write_text(
                self.path.read_text().replace('"one"', json.dumps(identity))
                .replace('"cli"', json.dumps(client))
            )
        (codex / "session_index.jsonl").write_text(
            json.dumps(dict(id="editor", thread_name="Editor fixture")) + "\n"
        )
        trace = claude / "projects/demo/claude.jsonl"
        trace.parent.mkdir(parents=True)
        trace.write_text(
            json.dumps(dict(
                type="user", sessionId="claude", timestamp="2026-01-01T10:00:00Z",
                message=dict(content="Review the example"),
            )) + "\n"
        )
        settings = self.root / "sources.json"
        settings.write_text(json.dumps(dict(codex=[str(codex), str(desktop)], claude=[str(claude)])))
        with patch.dict("os.environ", {"CODEX_HOME": str(codex), "CLAUDE_CONFIG_DIR": str(claude)}):
            data = self.get()
            self.assertEqual(len(data["rows"]), 4)
            self.assertTrue(any(r.get("title") == "Editor fixture" for r in data["rows"]))
            self.assertEqual({r["agent"] for r in data["rows"]}, {"Codex", "Claude Code"})
            self.assertEqual(data["files"], 4)
            self.assertEqual(self.get()["changed"], 0)
            settings.write_text("{")
            self.assertEqual(self.get()["warnings"], 1)
            settings.write_text("{}")
            self.assertEqual(len(self.get()["rows"]), 3)

    def test_skill(self):
        self.add(
            "response_item",
            type="custom_tool_call",
            name="exec",
            call_id="a",
            input='await tools.exec_command({cmd:"Get-Content /skills/example/SKILL.md"})',
        )
        self.add(
            "response_item",
            type="custom_tool_call_output",
            call_id="a",
            output=[
                dict(
                    type="input_text",
                    text='{"wall_time_seconds":1,"output":"ok","exit_code":0}',
                )
            ],
        )
        row = self.get()["rows"][0]
        self.assertIn("load", row["skills"]["example"])
        self.assertNotIn("used", row["skills"]["example"])
        self.assertEqual(row["tools"]["exec_command"], {"inferred": 1})
        review = dict(
            id=row["id"], case="R1", result="pass", skill="example", variant="B"
        )
        snapshot(self.root, self.db, review)
        self.assertEqual(
            self.get()["rows"][0]["review"],
            {k: v for k, v in review.items() if k != "id"},
        )
        with self.assertRaises(ValueError):
            snapshot(self.root, self.db, dict(review, case="../blocked"))

    def test_reads_system_skills_from_escaped_windows_commands(self):
        root = r"C:\profile\.codex\skills"
        for call, command, status, output in (
            ("system", rf"Get-Content '{root}\.system\openai-docs\SKILL.md' -Raw", 0,
             "---\nname: openai-docs\ndescription: Docs\n---\nUse the guide."),
            ("missing", rf"Get-Content '{root}\debugging\SKILL.md' -Raw", 1, "Path not found"),
            ("mention", rf"echo '{root}\code-review\SKILL.md'", 0, "A path only"),
        ):
            arguments = json.dumps(command)
            self.add("response_item", type="custom_tool_call", name="exec", call_id=call,
                     input=f"await tools.exec_command({{cmd:{arguments}}})")
            self.add("response_item", type="custom_tool_call_output", call_id=call,
                     output=json.dumps(dict(wall_time_seconds=1, output=output, exit_code=status)))

        row = self.get()["rows"][0]
        self.assertEqual(row["skills"], {
            "debugging": ["mention"],
            "openai-docs": ["load", "mention"],
        })

    def test_batch_confirms_only_skills_with_evidence_of_a_read(self):
        source = (
            'await Promise.allSettled(['
            'tools.exec_command({cmd:"Get-Content /skills/.system/openai-docs/SKILL.md"}),'
            'tools.exec_command({cmd:"Get-Content /skills/debugging/SKILL.md"})])'
        )
        self.add("response_item", type="custom_tool_call", name="exec", call_id="batch", input=source)
        read = dict(wall_time_seconds=1, output="---\nname: openai-docs\ndescription: Docs\n---", exit_code=0)
        missing = dict(wall_time_seconds=1, output="Path not found", exit_code=1)
        output = "Script completed\nWall time: 1 seconds\nOutput:\n" + json.dumps([
            dict(status="fulfilled", value=read),
            dict(status="fulfilled", value=missing),
        ])
        self.add("response_item", type="custom_tool_call_output", call_id="batch", output=output)
        self.assertEqual(self.get()["rows"][0]["skills"], {
            "debugging": ["mention"],
            "openai-docs": ["load", "mention"],
        })

    def test_ambiguous_wrapper(self):
        self.add(
            "response_item",
            type="message",
            role="user",
            content=[dict(text="$secret-client-label")],
        )
        for i in range(2):
            self.add(
                "response_item",
                type="custom_tool_call",
                name="exec",
                call_id="a",
                input='if(false) tools.exec_command({cmd:"python /skills/ghost/scripts/tool.py"}); tools.exec_command({cmd:"echo ok"})',
            )
            self.add(
                "response_item",
                type="custom_tool_call_output",
                call_id="a",
                output='{"wall_time_seconds":1,"output":"ok","exit_code":0}',
            )
        self.add(
            "event_msg",
            type="token_count",
            info=dict(total_token_usage=dict(input_tokens=20, output_tokens=10)),
        )
        row = self.get()["rows"][0]
        self.assertEqual(row["totals"][4], 30)
        self.assertEqual(row["tools"]["exec"]["calls"], 1)
        self.assertNotIn("secret-client-label", row["skills"])
        self.assertNotIn("used", row["skills"]["ghost"])
