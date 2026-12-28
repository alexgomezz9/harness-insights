"""Passively measure recent Codex rollouts. Output is fixed-schema and aggregate only."""

import argparse
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import hashlib
import json
import ntpath
import os
from pathlib import Path
import re
import stat


FIELDS = ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens", "total_tokens")
ZERO = (0,) * len(FIELDS)
DEFAULT_HOME = str(Path.home())
EVENTS = {"task_started", "task_complete", "turn_aborted", "error", "context_compacted"}
EXEC_TOOLS = {"exec_command", "functions.exec_command"}
WRAPPER_TOOLS = {"exec", "functions.exec"}
WAIT_TOOLS = {"wait", "functions.wait", "write_stdin", "functions.write_stdin"}
SHELL_CALL = re.compile(r"""\btools\s*\.\s*exec_command\s*\(\s*\{\s*(?:"cmd"|'cmd'|cmd)\s*:\s*("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`[^`]*`)""")
RTK_COMMAND = re.compile(r"\A[ \t]*(?:&[ \t]+)?rtk(?:\.exe)?(?:[ \t]+|$)([\w-]+)?", re.I)
NON_FILTER_RTK = {"gain", "discover", "doctor", "config", "init", "update", "help", "version"}
READ_COMMAND = re.compile(r"\A[ \t]*(?:&[ \t]+)?(?:Get-Content|cat|more|rg|Get-ChildItem)(?:\.exe)?(?:[ \t]+|$)", re.I)
WRAPPER_HEADER = re.compile(r"\AScript completed\r?\nWall time:[^\r\n]*\r?\nOutput:\r?\n")
EXEC_FAILURE = re.compile(r"\A(?:Chunk ID:[^\r\n]*\r?\n)?Wall time:[^\r\n]*\r?\nProcess exited with code (-?\d+)\b")
ROLLOUT_ID = re.compile(r"([a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12})\.jsonl\Z", re.I)


def utc(value):
    if not isinstance(value, str):
        return None
    try:
        result = datetime.fromisoformat(value)
        return result.astimezone(timezone.utc) if result.tzinfo else None
    except ValueError:
        return None


def usage(value):
    if not isinstance(value, dict):
        return None
    fields = tuple(value.get(name) for name in FIELDS)
    if any(type(number) is not int or number < 0 for number in fields):
        return None
    if fields[1] > fields[0] or fields[3] > fields[2] or fields[0] + fields[2] != fields[4]:
        return None
    return fields


def difference(top, base):
    result = tuple(end - start for end, start in zip(top, base))
    if min(result) < 0 or result[1] > result[0] or result[3] > result[2]:
        return None
    return result


def project_bucket(cwd, home):
    if not isinstance(cwd, str):
        return "other_or_chat"
    clean = ntpath.normcase(ntpath.normpath(cwd.removeprefix("\\\\?\\")))
    for name in ("Projects",):
        root = ntpath.normcase(ntpath.join(home, name))
        if clean == root or clean.startswith(root + "\\"):
            return name
    return "other_or_chat"


def role_for(source):
    if isinstance(source, dict) and "subagent" in source:
        subagent = source["subagent"]
        if isinstance(subagent, dict) and subagent.get("other") == "guardian":
            return "guardian"
        return "child"
    if source in ("vscode", "cli", "exec", "app_server", "desktop", "mcp"):
        return "main"
    return "unknown"


def text_parts(output):
    if isinstance(output, str):
        yield output
    elif isinstance(output, list):
        for item in output:
            if isinstance(item, dict) and item.get("type") in ("text", "input_text", "output_text"):
                value = item.get("text")
                if isinstance(value, str):
                    yield value


def decoded_wrapper_lines(body):
    for line in body.splitlines():
        line = line.lstrip()
        if not line.startswith(("{", "[")):
            continue
        try:
            yield json.loads(line)
        except ValueError:
            continue


def known_shell_results(value):
    if isinstance(value, list):
        for item in value:
            yield from known_shell_results(item)
    elif isinstance(value, dict):
        if type(value.get("exit_code")) is int and "wall_time_seconds" in value and "output" in value:
            yield value
        elif value.get("status") == "fulfilled":
            yield from known_shell_results(value.get("value"))


def known_shell_outcomes(value):
    yield from (result["exit_code"] for result in known_shell_results(value))


def recorded_commands(kind, data):
    if not isinstance(data, str):
        return []
    if kind == "shell":
        try:
            args = json.loads(data)
        except ValueError:
            return []
        if isinstance(args, dict) and isinstance(args.get("cmd"), str):
            return [args["cmd"]]
        return []
    return [
        shell_match.group(1)[1:-1]
        for shell_match in SHELL_CALL.finditer(data)
        if "${" not in shell_match.group(1)
    ]


@dataclass
class Rollout:
    identity: str
    project: str
    role: str
    has_parent: bool
    started: datetime | None
    forked: bool
    own_task_started: bool = False
    first: tuple | None = None
    first_last: tuple | None = None
    before: tuple | None = None
    latest: tuple | None = None
    latest_at: datetime | None = None
    previous: tuple | None = None
    resets: bool = False
    observed: bool = False
    events: Counter = field(default_factory=Counter)
    calls: dict = field(default_factory=dict)
    failures: set = field(default_factory=set)

    def observe_token(self, data, at, cutoff):
        total = usage(data.get("total_token_usage"))
        if total is None:
            if at >= cutoff:
                self.events["unusable_token_events"] += 1
            return
        if self.previous is not None and difference(total, self.previous) is None:
            self.resets = True
        self.previous = total
        if self.first is None:
            self.first = total
            self.first_last = usage(data.get("last_token_usage"))
        if at < cutoff:
            self.before = total
        else:
            self.latest, self.latest_at = total, at
            self.events["usable_token_events"] += 1

    def token_delta(self, cutoff):
        if self.latest is None:
            return None, "no_usable_window_event"
        if self.resets:
            return None, "counter_discontinuity"
        if self.before is not None:
            baseline, method = self.before, "prior_window_snapshot"
        elif self.started is None or self.started < cutoff or self.first_last is None:
            return None, "baseline_unavailable"
        else:
            baseline = difference(self.first, self.first_last)
            method = "first_event_zero_base" if baseline == ZERO else "first_event_carried_base"
        result = difference(self.latest, baseline) if baseline is not None else None
        return (result, method) if result is not None else (None, "inconsistent_delta")

    def observe_response(self, value):
        kind = value.get("type")
        call_id = value.get("call_id")
        if kind in ("function_call", "custom_tool_call"):
            self.events["tool_calls"] += 1
            name = value.get("name")
            if name in EXEC_TOOLS:
                tool_kind = "shell"
            elif name in WRAPPER_TOOLS:
                tool_kind = "wrapper"
            elif name in WAIT_TOOLS:
                tool_kind = "wait"
            else:
                return
            commands = recorded_commands(tool_kind, value.get("arguments", value.get("input")))
            self.events["simple_shell_literals"] += len(commands)
            rtk_matches = [found for cmd in commands if (found := RTK_COMMAND.match(cmd))]
            rtk_filter_count = sum(bool(found[1] and not found[1].startswith("-") and found[1].casefold() not in NON_FILTER_RTK) for found in rtk_matches)
            self.events["rtk_shell_literals"] += len(rtk_matches)
            self.events["rtk_filter_shell_literals"] += rtk_filter_count
            self.events["read_or_search_shell_literals"] += sum(bool(READ_COMMAND.match(cmd)) for cmd in commands)
            signature = hashlib.sha256(commands[0].encode("utf-8")).digest() if len(commands) == 1 else None
            if signature is not None and signature in self.failures:
                self.events["repeat_after_observed_failure"] += 1
                self.failures.discard(signature)
            if isinstance(call_id, str):
                self.calls[call_id] = (tool_kind, signature, len(commands) == rtk_filter_count == 1)
        elif kind in ("function_call_output", "custom_tool_call_output"):
            self.events["tool_outputs"] += 1
            parts = list(text_parts(value.get("output")))
            self.events["tool_output_text_chars"] += sum(map(len, parts))
            blank = (None, None, False)
            tool_kind, signature, single_rtk_filter = self.calls.pop(call_id, blank) if isinstance(call_id, str) else blank
            if tool_kind is None:
                return
            exits = []
            wrapper_failed = False
            for index, text in enumerate(parts):
                if tool_kind in ("wrapper", "wait"):
                    wrapper_failed |= bool(re.match(r"\AScript (?:failed|error)\b", text))
                    header = WRAPPER_HEADER.match(text)
                    if header:
                        for item in decoded_wrapper_lines(text[header.end():]):
                            exits.extend(known_shell_outcomes(item))
                    elif index > 0 and parts[0].startswith("Script completed"):
                        for item in decoded_wrapper_lines(text):
                            exits.extend(known_shell_outcomes(item))
                elif direct := EXEC_FAILURE.match(text):
                    exits.append(int(direct.group(1)))
            self.events["shell_exit_codes_recorded"] += len(exits)
            self.events["shell_nonzero_exit_codes"] += sum(code != 0 for code in exits)
            self.events["explicit_wrapper_failures"] += int(wrapper_failed)
            self.events["rtk_filter_zero_exit_evidence"] += int(single_rtk_filter and exits == [0])
            if signature is not None and (wrapper_failed or any(code != 0 for code in exits)):
                self.failures.add(signature)


def parse_file(path, cutoff, end, home, diagnostics):
    rollout = None
    filename_id = ROLLOUT_ID.search(path.name)
    if filename_id is None:
        diagnostics["unrecognized_rollout_names"] += 1
        return None
    try:
        with path.open(encoding="utf-8") as stream:
            for line in stream:
                try:
                    row = json.loads(line)
                except ValueError:
                    diagnostics["malformed_lines"] += 1
                    continue
                if not isinstance(row, dict):
                    continue
                at = utc(row.get("timestamp"))
                if at is None or at > end:
                    continue
                kind = row.get("type")
                value = row.get("payload")
                if not isinstance(value, dict):
                    continue
                if kind == "session_meta" and isinstance(value.get("id"), str):
                    if value["id"].casefold() != filename_id[1].casefold():
                        diagnostics["inherited_meta_ignored"] += 1
                        continue
                    if rollout is not None:
                        continue
                    source = value.get("source")
                    nested = source.get("subagent") if isinstance(source, dict) else None
                    spawn = nested.get("thread_spawn") if isinstance(nested, dict) else None
                    parent = value.get("parent_thread_id") or (spawn.get("parent_thread_id") if isinstance(spawn, dict) else None)
                    rollout = Rollout(value["id"], project_bucket(value.get("cwd"), home), role_for(source), bool(parent), utc(value.get("timestamp")) or at, bool(value.get("forked_from_id")))
                    rollout.observed = at >= cutoff
                elif rollout is not None:
                    if kind == "event_msg" and value.get("type") == "task_started":
                        started_at = value.get("started_at")
                        copied_start = (
                            rollout.forked
                            and rollout.started is not None
                            and type(started_at) is int
                            and started_at < int(rollout.started.timestamp())
                        )
                        if not copied_start:
                            rollout.own_task_started = True
                    if rollout.forked and not rollout.own_task_started:
                        if kind == "response_item" and value.get("type") in ("function_call", "custom_tool_call", "function_call_output", "custom_tool_call_output"):
                            diagnostics["inherited_tool_envelopes_ignored"] += 1
                        continue
                    if kind == "event_msg" and value.get("type") == "token_count" and isinstance(value.get("info"), dict):
                        rollout.observe_token(value["info"], at, cutoff)
                    if at < cutoff:
                        continue
                    rollout.observed = True
                    if kind == "event_msg" and value.get("type") in EVENTS:
                        rollout.events[value["type"]] += 1
                    elif kind == "compacted":
                        rollout.events["compacted_records"] += 1
                    elif kind == "response_item":
                        rollout.observe_response(value)
    except (OSError, UnicodeError):
        diagnostics["unreadable_files"] += 1
        return None
    return rollout if rollout is not None and rollout.observed else None


def summarize(rows, cutoff):
    groups = {}
    for row in rows:
        group = groups.setdefault((row.project, row.role), Counter())
        group.update(row.events)
        group["rollouts"] += 1
        group["children_with_parent_link"] += int(row.role == "child" and row.has_parent)
        group["rollouts_with_compaction_record"] += int(bool(row.events["compacted_records"] or row.events["context_compacted"]))
        group["rollouts_with_tool_failure_evidence"] += int(bool(row.events["shell_nonzero_exit_codes"] or row.events["explicit_wrapper_failures"]))
        delta, basis = row.token_delta(cutoff)
        group[basis] += 1
        if delta is not None:
            group["rollouts_with_counted_usage"] += 1
            group.update(dict(zip(FIELDS, delta)))
    return {" / ".join(key): dict(counts) for key, counts in sorted(groups.items())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=7, choices=range(1, 15))
    parser.add_argument("--home", type=Path, default=Path(DEFAULT_HOME), help="Use a synthetic Windows home for fixture runs.")
    args = parser.parse_args()
    end = datetime.now(timezone.utc)
    cutoff = end - timedelta(days=args.days)
    root = args.home / ".codex" / "sessions"
    diagnostics = Counter()
    rows = {}
    try:
        for directory, folders, files in os.walk(root, followlinks=False, onerror=lambda _: diagnostics.update(["unreadable_directories"])):
            folders[:] = [name for name in folders if not is_reparse(Path(directory, name))]
            for filename in files:
                if not (filename.startswith("rollout-") and filename.endswith(".jsonl")):
                    continue
                path = Path(directory, filename)
                try:
                    if is_reparse(path) or path.stat().st_mtime < cutoff.timestamp():
                        continue
                    if path.stat().st_size > 64 * 1024 * 1024:
                        diagnostics["skipped_oversize_files"] += 1
                        continue
                except OSError:
                    diagnostics["unreadable_files"] += 1
                    continue
                diagnostics["candidate_files"] += 1
                row = parse_file(path, cutoff, end, str(args.home), diagnostics)
                if row is None:
                    diagnostics["files_without_recent_rollout"] += 1
                    continue
                old = rows.get(row.identity)
                if old is not None:
                    diagnostics["duplicate_session_files"] += 1
                    if (old.latest_at or datetime.min.replace(tzinfo=timezone.utc)) >= (row.latest_at or datetime.min.replace(tzinfo=timezone.utc)):
                        continue
                rows[row.identity] = row
    except OSError:
        diagnostics["traversal_aborted"] += 1
    aggregate = summarize(rows.values(), cutoff)
    overall = Counter()
    for group in aggregate.values():
        overall.update(group)
    print(json.dumps({
        "window_start_utc": cutoff.isoformat(),
        "window_end_utc": end.isoformat(),
        "diagnostics": dict(diagnostics),
        "overall": dict(overall),
        "aggregate": aggregate,
    }, ensure_ascii=True, indent=2))


def is_reparse(path):
    try:
        return bool(path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    except OSError:
        return True


if __name__ == "__main__":
    main()
