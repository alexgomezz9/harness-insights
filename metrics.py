"""Privacy boundary. Emit numbers, short component names and opaque session keys only."""

from collections import Counter, defaultdict
from datetime import datetime
import hashlib
import json
from quota import account_scope, codex_reading
from pathlib import Path
import re
from trace_io import trace_lines
from vendor.audit import (
    utc,
    role_for,
    usage,
    difference,
    recorded_commands,
    known_shell_results,
    decoded_wrapper_lines,
    text_parts,
)

# Adapted from harness-review session-audit (MIT), with Spanish correction cues.
CORRECTION = re.compile(
    r"that'?s (not|wrong)|not what i|why did you|you didn'?t|doesn'?t work|"
    r"still (broken|failing)|please stop|revert|undo|no funciona|sigue (igual|fallando)|"
    r"no (te )?he pedido|no era|te falta|otra vez|corr[ií]ge|revierte|lo has roto|no a ver",
    re.I,
)
CHECK = re.compile(
    r"\b(pytest|unittest|vitest|jest|playwright test|npm(?:\.cmd)? (?:run )?test|pnpm test|go test|cargo test|make check|test_cases\.py|check\.py)\b",
    re.I,
)
SKILL = re.compile(r"[/\\]skills[/\\]+(?:\.system[/\\]+)?([a-z0-9._-]+)[/\\]+(SKILL\.md|scripts[/\\])", re.I)
CODEX_SKILL_INSTRUCTIONS = re.compile(
    r"\s*<skill>\s*<name>(?P<name>[a-z0-9._-]{1,100})</name>\s*"
    r"<path>[^<>\r\n]+[/\\]SKILL\.md</path>(?P<body>.+?)</skill>\s*",
    re.I | re.S,
)
NESTED = re.compile(r"\btools\.([a-zA-Z0-9_]+)\s*\(")
AWAITED_MCP = re.compile(
    r"^\s*(?://[^\n]*\n\s*)*(?:(?:const|let|var)\s+\w+\s*=\s*|text\(\s*)?"
    r"\(?\s*await\s+tools\.(mcp__\w+)\s*\(\s*\{[^()]*?\}\s*\)"
)
SAFE = re.compile(r"[\w.@+-]{1,100}")
COLLABORATION_TEXT = {"spawn_agent", "send_message", "followup_task"}
OPAQUE_MESSAGE = re.compile(r"[A-Za-z0-9_+/-]{128,}={0,2}")
PUBLIC_NOTE_HEADER = re.compile(
    r"\*\*(?:(Encargo|Seguimiento) para |(Resultado) de )([A-Za-z0-9][A-Za-z0-9._-]{0,47})\*\*"
)
PRICES = json.loads((Path(__file__).parent / "vendor/pricing.json").read_text())[
    "models"
]


def key(value):
    return hashlib.sha256(str(value).encode()).hexdigest()[:16]


def label(value, fallback="desconocido"):
    return (
        value
        if isinstance(value, str)
        and SAFE.fullmatch(value)
        and not re.search(r"(?i)sk-|ghp_|github_pat_|[a-z0-9]{36,}", value)
        else fallback
    )


def tokens(value):
    if not isinstance(value, dict):
        return None
    data = dict(cached_input_tokens=0, reasoning_output_tokens=0)
    data.update(value)
    if type(data.get("input_tokens")) is int and type(data.get("output_tokens")) is int:
        data.setdefault("total_tokens", data["input_tokens"] + data["output_tokens"])
    return usage(data)


def cost(model, totals, writes):
    # Exact-model subset of token_dashboard/pricing.py. No tier guesses or subscription billing.
    rate = PRICES.get(model)
    if not rate or writes or not totals[4]:
        return None
    inputs, cached, outputs = totals[:3]
    return round(
        (
            (inputs - cached) * rate["input"]
            + cached * rate["cache_read"]
            + outputs * rate["output"]
        )
        / 1_000_000,
        6,
    )


def classify(text):
    for pattern, kind in [
        (r"error|fall[oa]|bug|corrig|fix\b", "Corrección"),
        (r"audita|revisa|analiza|investiga|compar", "Análisis"),
        (r"implement|desarroll|añad|crea|build", "Desarrollo"),
    ]:
        if re.search(pattern, text, re.I):
            return kind
    return "Otros"


def day_key(stamp):
    return datetime.fromtimestamp(stamp).date().isoformat()


def activity_bucket():
    return dict(counts=Counter(), tools=defaultdict(Counter), skills=defaultdict(set),
                models={}, steps=0)


def add_usage(models, name, amounts):
    row = models.setdefault(name, [0] * 6)
    for i, n in enumerate(amounts):
        row[i] += n


def usage_totals(models):
    return [sum(row[i] for row in models.values()) for i in range(6)]


def usage_cost(models):
    costs = [cost(name, row, row[5]) for name, row in models.items()]
    return sum(costs) if costs and None not in costs else None


def normalize_counts(counts, primary, human_source):
    counts["human"] = counts[human_source] if primary else 0
    counts.pop("legacyHuman", None)
    counts["compact"] = max(counts["compact"], counts.pop("context_compacted", 0))


def collaboration_args(value):
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return {}
    return value if isinstance(value, dict) else {}


def collaboration_text_status(message):
    if not isinstance(message, str) or not message.strip():
        return ""
    return "opaque" if OPAQUE_MESSAGE.fullmatch(message.strip()) else "readable"


def assistant_text(item, phase):
    if (item.get("type") != "message" or item.get("role") != "assistant"
            or item.get("phase") != phase):
        return None
    content = item.get("content")
    if not isinstance(content, list) or not all(
        isinstance(part, dict) and part.get("type") == "output_text"
        and isinstance(part.get("text"), str) for part in content
    ):
        return None
    return "".join(part["text"] for part in content)


def public_note(item):
    """Recognize the explicit marker only in user-visible Codex commentary."""
    heading, _, body = (assistant_text(item, "commentary") or "").partition("\n")
    match = PUBLIC_NOTE_HEADER.fullmatch(heading.rstrip(" \t\r"))
    if match and label(match[3], "") and collaboration_text_status(body) == "readable":
        return match[1] or match[2], match[3], body.strip()
    return None


def public_note_key(thread, timestamp, line_number, kind, task):
    return key(("public-note", thread, timestamp, line_number, kind, task))


def subagent_reply(item):
    text = assistant_text(item, "final_answer")
    if collaboration_text_status(text) == "readable":
        return text.strip()


def subagent_reply_key(thread, timestamp, line_number):
    return key(("subagent-reply", thread, timestamp, line_number))


class Session:
    def __init__(self, agent, identifier):
        self.agent = agent
        self.id = identifier
        self.project = "General"
        self.role = "principal"
        self.agent_role = ""
        self.address = "/root"
        self.messages = []
        self.public_notes = []
        self.subagent_replies = []
        self.subagent_history_start = 0
        self.reply_turn = self.pending_reply = None
        self.exchanges = {}
        self.task_name = self.nickname = ""
        self.spawns = {}
        self.parent = ""
        self.model = "desconocido"
        self.model_history = []
        self.efforts = []
        self.kind = "Otros"
        self.times = []
        self.count = Counter()
        self.days = defaultdict(activity_bucket)
        self.calls = {}
        self.call_ids = set()
        self.available = set()
        self.signatures = set()
        self.records = {}
        self.legacy = []
        self.previous = None
        self.quota = None
        self.quota_scope = None
        self.timeline = []
        self.closed = False
        self.skip = False

    @property
    def activity(self):
        return self.days[day_key(self.time)]

    def increment(self, name, amount=1):
        self.count[name] += amount
        self.activity["counts"][name] += amount

    def record_usage(self, identity, model, amounts, writes=0):
        old = self.records.get(identity)
        stamp = min(old[0], self.time) if old else self.time
        self.records[identity] = (stamp, model, amounts, writes)

    def event(self, name):
        self.timeline.append([self.time, name])

    def observe_model(self, name):
        self.model = label(name, self.model)
        if self.model != "desconocido" and (not self.model_history or self.model_history[-1][1] != self.model):
            self.model_history.append([self.time, self.model])

    def human(self, text):
        if (
            not isinstance(text, str)
            or not text.strip()
            or text.lstrip().startswith(
                (
                    "# AGENTS.md",
                    "<environment_context>",
                    "<permissions",
                    "<subagent",
                    "<turn_aborted",
                    "<skill>",
                    "<collaboration",
                    "<system",
                    "<user_instructions>",
                )
            )
        ):
            return
        if not self.count["human"]:
            self.kind = classify(text[:600])
        elif CORRECTION.search(text[:300]):
            self.increment("corrections")
            self.increment("after", int(self.closed))
            self.event("Posible corrección")
        self.closed = False
        self.increment("human")
        self.event("Mensaje de usuario")
        for name in re.findall(r"\$([\w-]+)", text):
            if name in self.available:
                self.activity["skills"][name].update(("explicit", "mention"))

    def collaboration(self, identity, name, args):
        options = collaboration_args(args)
        text_status = collaboration_text_status(options.get("message")) if name in COLLABORATION_TEXT else ""
        if name == "spawn_agent":
            task = options.get("task_name")
            if not isinstance(task, str) or not task:
                return
            address = key(self.address + "/" + task)
            role = label(options.get("agent_type", "default"), "")
            self.spawns.setdefault(address, []).append(role)
            if not text_status:
                return
            target_id = ""
        else:
            target = options.get("target")
            if not isinstance(target, str) or not target:
                return
            address = key(target if target.startswith("/") else self.address + "/" + target)
            target_id = key(target)
        record = [self.time, name, address, target_id, "pending", None, key(identity), text_status]
        self.messages.append(record)
        self.exchanges[identity] = record

    def call(self, identity, name, args):
        if not identity or identity in self.call_ids:
            return
        self.call_ids.add(identity)
        name = label(name)
        raw = args if isinstance(args, str) else json.dumps(args)
        signature = key((name, raw))
        if signature in self.signatures and name not in (
            "wait",
            "write_stdin",
            "sleep",
        ):
            self.increment("repeat")
        self.signatures.add(signature)
        tools = self.activity["tools"]
        tools[name]["calls"] += 1
        self.event(name)
        if self.agent == "Codex" and (name in COLLABORATION_TEXT or name == "interrupt_agent"):
            self.collaboration(identity, name, args)
        commands = []
        if name in ("exec", "functions.exec"):
            commands = recorded_commands("wrapper", raw)
            for fn in NESTED.findall(raw):
                tools[label(fn)]["inferred"] += 1
        elif name in (
            "exec_command",
            "functions.exec_command",
            "shell_command",
            "Bash",
            "Read",
            "shell",
        ):
            commands = recorded_commands("shell", raw)
            if not commands:
                try:
                    data = json.loads(raw)
                    if isinstance(data, dict):
                        commands = [
                            str(data.get("command") or data.get("file_path") or "")
                        ]
                except ValueError:
                    pass
        hits = []
        if name == "Skill" and isinstance(args, dict):
            hits.append((label(args.get("skill")), "used"))
        for command in commands:
            if re.search(r"(?im)^\s*(?:&\s*)?rtk(?:\.exe)?\s+", command):
                tools["rtk"]["inferred"] += 1
            for skill, part in SKILL.findall(command):
                state = "load" if part.lower() == "skill.md" else "used"
                if state == "used" and not re.search(
                    r"(?im)^\s*(?:&|python|py\b|node|bash|sh\b)", command
                ):
                    continue
                if (
                    state == "load"
                    and name != "Read"
                    and not re.search(
                        r"(?i)\b(Get-Content|cat|more|type|rtk read)\b", command
                    )
                ):
                    continue
                hits.append((label(skill), state))
                self.activity["skills"][label(skill)].add("mention")
        reliable = True
        if name in ("exec", "functions.exec"):
            reliable = (
                len(commands) == 1
                and NESTED.findall(raw) == ["exec_command"]
                and not re.search(
                    r"\b(if|for|while|function|switch)\b|\?|=>|&&|\|\|", raw
                )
            )
        observed = ""
        if name in ("exec", "functions.exec"):
            match = AWAITED_MCP.match(raw)
            if match and len(NESTED.findall(raw)) == 1:
                observed = label(match[1], "")
        if reliable and len(commands) == 1 and re.fullmatch(
            r"(?i)\s*rtk(?:\.exe)?\s+[^\r\n;|&]+", commands[0]
        ):
            observed = "rtk"
        self.calls[identity] = (
            name,
            self.time,
            any(CHECK.search(c) for c in commands),
            hits,
            reliable,
            observed,
        )

    def result(self, identity, value, failed=None):
        call = self.calls.pop(identity, None)
        if not call:
            return
        name, start, check, hits, reliable, observed = call
        activity = self.activity
        stat = activity["tools"][name]
        stat["results"] += 1
        stat["seconds"] += max(0, self.time - start)
        text = "\n".join(text_parts(value))
        outputs = [text]
        codes = re.findall(r"Process exited with code (-?\d+)", text[:1000])
        if name in ("exec", "wait", "functions.exec", "functions.wait"):
            for item in decoded_wrapper_lines(text[:100000]):
                for result in known_shell_results(item):
                    code = result["exit_code"]
                    codes.append(code)
                    if code == 0 and isinstance(result["output"], str):
                        outputs.append(result["output"])
        if failed is None:
            if codes:
                failed = any(int(c) != 0 for c in codes)
            elif re.search(
                r'(?i)^(?:error:|script failed|traceback)|"isError":\s*true', text[:500]
            ):
                failed = True
        if observed and not failed and (
            (observed == "rtk" and codes and not any(codes))
            or (observed != "rtk" and "Script completed" in text[:250])
        ):
            activity["tools"][observed]["observed"] += 1
        if failed:
            stat["errors"] += 1
            self.event("Fallo · " + name)
        if identity in self.exchanges:
            record = self.exchanges.pop(identity)
            record[4:6] = ["error" if failed else "returned", self.time]
        if check:
            self.increment("checks")
            self.increment("passed", int(reliable and failed is False))
        for skill, state in hits:
            if reliable and (
                failed is False
                or (state == "load" and "description:" in text and "name:" in text)
            ):
                activity["skills"][skill].add(state)
            elif state == "load" and any(
                re.search(r"(?m)^name: " + re.escape(skill) + r"\s*$", output)
                for output in outputs
            ):
                activity["skills"][skill].add("load")

    def codex_user_message(self, payload):
        metadata = payload.get("internal_chat_message_metadata_passthrough")
        kinds = metadata.get("content_item_kinds") if isinstance(metadata, dict) else None
        kinds = kinds if isinstance(kinds, list) else []
        user_text = []
        for index, content in enumerate(payload.get("content", [])):
            if not isinstance(content, dict):
                continue
            text = str(content.get("text", ""))
            if index < len(kinds) and kinds[index] == "skills.selected_skill_instructions":
                skill = CODEX_SKILL_INSTRUCTIONS.fullmatch(text)
                if skill and skill["body"].strip():
                    self.activity["skills"][skill["name"]].add("load")
                continue
            user_text.append(text)
        self.human(" ".join(user_text))

    def codex(self, d, line_number=None):
        p = d["payload"]
        kind, t = d["type"], p.get("type")
        if (self.role == "subagente" and line_number is not None
                and line_number >= self.subagent_history_start):
            self.track_subagent_reply(d, line_number)
        if kind == "turn_context":
            self.observe_model(p.get("model"))
            effort = label(p.get("effort") or p.get("reasoning_effort"), "")
            if not self.efforts or self.efforts[-1][1:] != [self.model, effort]:
                self.efforts.append([self.time, self.model, effort])
        elif kind == "token_usage_record" and p.get("thread_id", self.id) == self.id:
            self.observe_model(p.get("model"))
            token = tokens(p.get("usage"))
            if token and p.get("response_id"):
                self.record_usage(
                    p["response_id"],
                    label(p.get("model"), self.model),
                    token,
                )
        elif kind == "event_msg":
            if t == "token_count":
                reading = codex_reading(p.get("rate_limits"), self.time)
                if reading and (self.quota is None or reading["observed"] >= self.quota["observed"]):
                    self.quota = reading
                info = p.get("info") or {}
                total = tokens(info.get("total_token_usage"))
                last = tokens(info.get("last_token_usage"))
                delta = (
                    difference(total, self.previous)
                    if total and self.previous
                    else last
                )
                if (
                    total
                    and self.previous is None
                    and last is None
                    and not self.parent
                    and self.role == "principal"
                ):
                    delta = total
                if delta and delta[4]:
                    self.legacy.append((self.time, self.model, delta, 0))
                if total:
                    self.previous = total
            elif t == "user_message":
                self.increment("legacyHuman")
                if not self.count["human"]:
                    self.kind = classify(str(p.get("message", ""))[:600])
            elif t == "task_complete":
                self.closed = True
                self.increment("completed")
                self.event("Turno finalizado")
            elif t in ("turn_aborted", "task_started", "error", "context_compacted"):
                self.increment(t)
                self.event({"turn_aborted":"Interrumpido","task_started":"Inicio de turno",
                            "error":"Error","context_compacted":"Compactación"}[t])
            elif str(t).startswith("hook_") and t in (
                "hook_started",
                "hook_run_started",
            ):
                self.activity["tools"]["hook." + label(p.get("hook_name") or p.get("event"))][
                    "calls"
                ] += 1
        elif kind == "compacted":
            self.increment("compact")
        elif kind == "response_item":
            if t == "message" and p.get("role") == "user":
                self.codex_user_message(p)
            if line_number is not None and (note := public_note(p)):
                stage, task, _ = note
                identity = public_note_key(key(self.id), d["timestamp"], line_number, stage, task)
                self.public_notes.append([self.time, stage, task, identity])
            if t in ("function_call", "custom_tool_call"):
                self.call(
                    p.get("call_id"),
                    p.get("name"),
                    p.get("arguments") or p.get("input", ""),
                )
            if t in ("function_call_output", "custom_tool_call_output"):
                self.result(p.get("call_id"), p.get("output", ""))

    def track_subagent_reply(self, event, line_number):
        item = event["payload"]
        if event["type"] == "event_msg":
            turn = item.get("turn_id", "")
            if item.get("type") == "task_started":
                self.reply_turn, self.pending_reply = turn, None
            elif turn == self.reply_turn and item.get("type") in ("task_complete", "turn_aborted"):
                if item["type"] == "task_complete" and self.pending_reply:
                    self.subagent_replies.append(self.pending_reply)
                self.reply_turn = self.pending_reply = None
        elif (event["type"] == "response_item" and self.reply_turn is not None
                and subagent_reply(item)):
            reply = subagent_reply_key(key(self.id), event["timestamp"], line_number)
            self.pending_reply = [self.time, reply]

    def claude(self, d):
        msg = d.get("message") or {}
        if d.get("type") == "summary" or d.get("subtype") == "compact_boundary":
            self.increment("compact")
        if d.get("isSidechain"):
            self.role = "subagente"
        if d.get("type") == "assistant":
            self.observe_model(msg.get("model"))
            data = msg.get("usage")
            if data and msg.get("id"):
                cache = data.get("cache_read_input_tokens", 0)
                write = data.get("cache_creation_input_tokens", 0)
                inputs = data["input_tokens"] + cache + write
                total = tokens(
                    dict(
                        input_tokens=inputs,
                        cached_input_tokens=cache,
                        output_tokens=data["output_tokens"],
                    )
                )
                if total:
                    self.record_usage(msg["id"], self.model, total, write)
            if msg.get("stop_reason") == "end_turn":
                self.closed = True
                self.increment("completed")
                self.event("Turno finalizado")
        content = msg.get("content", [])
        if isinstance(content, str):
            content = [dict(type="text", text=content)]
        if (
            d.get("type") == "user"
            and not d.get("isMeta")
            and not d.get("toolUseResult")
        ):
            self.human(
                " ".join(b.get("text", "") for b in content if b.get("type") == "text")
            )
        for b in content:
            if b.get("type") == "tool_use":
                self.call(b.get("id"), b.get("name"), b.get("input", {}))
            if b.get("type") == "tool_result":
                self.result(
                    b.get("tool_use_id"), b.get("content", ""), bool(b.get("is_error"))
                )

    def summary(self):
        if not self.times:
            return None
        primary = self.role == "principal"
        # Codex can mirror a prompt in both streams, even across a day boundary.
        # Select the more complete stream once, preferring native messages on ties.
        human_source = "legacyHuman" if self.count["legacyHuman"] > self.count["human"] else "human"
        normalize_counts(self.count, primary, human_source)
        data = list(self.records.values()) or self.legacy
        models = {}
        for stamp, name, amounts, writes in data:
            bucket = self.days[day_key(stamp)]
            add_usage(bucket["models"], name, (*amounts, writes))
            bucket["steps"] += 1
        tools, skills, days = defaultdict(Counter), defaultdict(set), {}
        seen_human = False
        for day, bucket in sorted(self.days.items()):
            normalize_counts(bucket["counts"], primary, human_source)
            humans = bucket["counts"]["human"]
            bucket["followups"] = humans - int(bool(humans) and not seen_human)
            seen_human |= bool(humans)
            for name, stat in bucket["tools"].items():
                tools[name].update(stat)
            for name, stages in bucket["skills"].items():
                skills[name].update(stages)
            for name, amounts in bucket["models"].items():
                add_usage(models, name, amounts)
            days[day] = {
                **bucket,
                "totals": usage_totals(bucket["models"]),
                "cost": usage_cost(bucket["models"]),
                "skills": {s: sorted(v) for s, v in bucket["skills"].items()},
            }
        total = usage_totals(models)
        price = usage_cost(models)
        start, end = min(self.times), max(self.times)
        if not models:
            models[self.model] = total
        return dict(
            id=key(self.id),
            parent=self.parent,
            agent=self.agent,
            project=self.project,
            role=self.role,
            agentRole=self.agent_role,
            task=self.task_name,
            nickname=self.nickname,
            lastModel=self.model,
            modelHistory=self.model_history,
            efforts=self.efforts,
            address=key(self.address),
            messages=self.messages,
            publicNotes=self.public_notes,
            subagentReplies=self.subagent_replies,
            spawns=self.spawns,
            kind=self.kind,
            day=day_key(start),
            daily=days,
            start=start,
            end=end,
            models=models,
            totals=total,
            quota=self.quota,
            quotaScope=self.quota_scope,
            cost=price,
            method="respuesta" if self.records else "contador" if data else "sin datos",
            steps=len(data),
            counts=self.count,
            tools=tools,
            skills={s: sorted(v) for s, v in skills.items()},
            timeline=self.timeline,
        )


def first_own_turn(path, identity):
    """Some migrated rollouts wrap the copied parent history in a synthetic turn."""
    with trace_lines(path) as stream:
        for line in stream:
            if b"token_usage_record" not in line:
                continue
            try:
                event = json.loads(line)
                payload = event["payload"]
                if event["type"] == "token_usage_record" and payload.get("thread_id") == identity:
                    return payload.get("turn_id")
            except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
                continue


def parse(path, agent, available=()):
    name = path.with_suffix("").stem if path.suffix == ".zst" else path.stem
    session = Session(agent, name)
    session.available = set(available)
    seen = set()
    meta = False
    context = first_turn = None
    floor = 0
    with trace_lines(path) as stream:
        for line_number, line in enumerate(stream):
            try:
                d = json.loads(line)
                if not isinstance(d, dict):
                    raise ValueError()
                stamp = utc(d.get("timestamp"))
                if not stamp:
                    continue
                session.time = stamp.timestamp()
                if agent == "Codex":
                    p = d.get("payload")
                    if not isinstance(p, dict):
                        continue
                    if d.get("type") == "session_meta":
                        if meta:
                            continue
                        meta = True
                        session.id = p.get("id") or name
                        session.address = str(p.get("agent_path") or "/root")
                        role = role_for(p.get("source"))
                        source = p.get("source")
                        if isinstance(source, dict) and isinstance(
                            source.get("subagent"), dict
                        ):
                            spawn = source["subagent"].get("thread_spawn") or {}
                            session.agent_role = label(spawn.get("agent_role") or p.get("agent_role"), "")
                            session.address = str(p.get("agent_path") or spawn.get("agent_path") or "")
                            session.task_name = label(session.address.rsplit("/", 1)[-1], "")
                            session.nickname = label(p.get("agent_nickname") or spawn.get("agent_nickname"), "")
                        if role == "guardian":
                            return None
                        parent = p.get("parent_thread_id") or p.get("forked_from_id")
                        if not parent and role == "child" and isinstance(source["subagent"], dict):
                            parent = spawn.get("parent_thread_id")
                        session.parent = key(parent) if parent else ""
                        session.skip = bool(parent or role == "child")
                        session.role = "subagente" if role == "child" else "principal"
                        history_start = p.get("subagent_history_start_ordinal")
                        if type(history_start) is int and history_start >= 0:
                            session.subagent_history_start = history_start
                        session.created = stamp.timestamp()
                        session.project = project(p.get("cwd"))
                        if p.get("account_scoped") is True:
                            session.quota_scope = account_scope(p.get("creator_account_id"), p.get("creator_user_id"))
                    if d.get("type") == "turn_context":
                        context = p.get("turn_id")
                        saved_context = d
                    synthetic = str(p.get("turn_id", "")).startswith("rollout-")
                    if session.skip:
                        if p.get("type") != "task_started":
                            continue
                        if synthetic:
                            first_turn = first_own_turn(path, session.id)
                        if first_turn and first_turn != (context if synthetic else p.get("turn_id")):
                            continue
                        if not first_turn and (p.get("started_at") or session.time) < int(session.created):
                            continue
                        if synthetic and first_turn and first_turn == context:
                            session.codex(saved_context)
                        session.skip = False
                    if synthetic and p.get("type") == "task_complete":
                        continue
                    if p.get("type") in ("task_started", "task_complete", "turn_aborted"):
                        bound = p.get("completed_at") or p.get("started_at")
                        if type(bound) in (int, float) and floor < bound < 4102444800:
                            floor = bound
                    if session.time < floor:
                        session.count["grouped"] = 1
                        session.time = floor
                    session.codex(d, line_number if meta else None)
                else:
                    if d.get("uuid") in seen:
                        continue
                    if d.get("uuid"):
                        seen.add(d["uuid"])
                    if d.get("sessionId"):
                        if "subagents" in path.parts:
                            session.parent = key(d["sessionId"])
                            session.role = "subagente"
                            session.address = path.stem
                        session.id = d["sessionId"] + (
                            ":" + path.stem if "subagents" in path.parts else ""
                        )
                    if d.get("cwd"):
                        session.project = project(d["cwd"])
                    session.claude(d)
                session.times.append(session.time)
                bucket = session.activity
                bucket["end"] = max(bucket.get("end", 0), session.time)
            except (
                ValueError,
                TypeError,
                KeyError,
                AttributeError,
                OverflowError,
                RecursionError,
            ):
                session.count["invalid"] += 1
    if len(session.timeline) > 10 and len(set(session.times)) == 1:
        session.count["grouped"] = 1
    return session.summary() if meta or agent == "Claude Code" else None


def project(cwd):
    parts = str(cwd or "").replace("\\", "/").strip("/").split("/")
    if "Codex" in parts and "Documents" in parts:
        return "Chats locales"
    return label(parts[-1], "General")
