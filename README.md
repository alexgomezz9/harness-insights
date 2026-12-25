# Harness Insights

**See how your coding agents work, from the first prompt to the last tool call.**

[![Windows and macOS checks](https://github.com/alexgomezz9/harness-insights/actions/workflows/checks.yml/badge.svg)](https://github.com/alexgomezz9/harness-insights/actions/workflows/checks.yml)

Harness Insights is a local dashboard for **Codex** and **Claude Code**. Follow sessions as their traces come in, replay delegations, and see where a task spent tokens, retried tools, or needed another human turn. Record whether the work passed your review and use that evidence to decide what to change in your setup.

![Agent map with a lead agent, four delegated tasks, communication links and a message inspector](docs/images/agents.png)

The dotted lines show direct exchanges between agents. Select a message count to inspect who sent it and when, or move the timeline back to replay the handoffs. A card's task name, such as `quality`, comes from the delegation. The role above it, such as `reviewer`, describes the agent that handled it. All screenshots use synthetic data.

## Get running

**[Download the latest release](https://github.com/alexgomezz9/harness-insights/releases/latest).** Pick your platform, extract the archive and open the launcher. The portable download includes Python.

| Platform | Download | Open after extracting |
|---|---|---|
| Windows 10/11, x64 | [Download ZIP](https://github.com/alexgomezz9/harness-insights/releases/latest/download/HarnessInsights-windows-x64.zip) | `Harness Insights.exe` |
| macOS 15+, Apple Silicon | [Download archive](https://github.com/alexgomezz9/harness-insights/releases/latest/download/HarnessInsights-macos-arm64.tar.gz) | `Start Harness Insights.command` |
| macOS 15+, Intel | [Download archive](https://github.com/alexgomezz9/harness-insights/releases/latest/download/HarnessInsights-macos-x64.tar.gz) | `Start Harness Insights.command` |

Keep the extracted folder together. The launcher starts the dashboard locally and opens it in your browser. Close its terminal window to stop it. The release includes SHA-256 checksums. These community builds are unsigned.

### Run from source

Install **Python 3.11 or newer** and Git. The dashboard uses Python's standard library.

**Windows · PowerShell**

```powershell
git clone https://github.com/alexgomezz9/harness-insights.git
cd harness-insights
py -3 -B server.py
```

**macOS · Terminal**

```bash
git clone https://github.com/alexgomezz9/harness-insights.git
cd harness-insights
python3 -B server.py
```

Open [Harness Insights](http://127.0.0.1:18741/). Use **Sesiones** to find a recent task and **Agentes** to replay it. Press Ctrl+C in the terminal to stop the server. On Windows, `Open-HarnessInsights.ps1` is an optional launcher for a browser app window and requires `python.exe` on PATH.

If port 18741 is occupied, append `--port 18742` to the Python command and open the URL printed in your terminal.

| View | What you can do |
|---|---|
| **Resumen** | See today's activity by default, or use **Filtros** to compare earlier dates. |
| **Sesiones** | Find a task by title, project, or model. Inspect its tools and mark the outcome. |
| **Agentes** | Follow delegation live or replay the timeline. Open readable extracts and notes published in the main chat. |
| **Arquitectura · Capacidades** | Explore your local setup and see where skills and tools left evidence of use. |
| **Consumo · Evaluación** | Compare token use, review totals, and compare accepted outcomes across a setup change. |

## Inside the harness

**Overview · Rankings** puts skills, tool calls and delegated roles side by side. Open a ranking to inspect the evidence behind it.

![Top of the overview with skill, tool and delegation rankings](docs/images/overview.png)

**Overview · Trends** compares observed token usage in main sessions and subagents, with activity and review indicators below.

![Lower overview with the activity graph and session indicators](docs/images/overview-activity.png)

**Architecture** shows how instructions and evaluations, skills, MCP servers, tools and models fit together in your local setup. The highlighted model has the most tokens in the selected sessions.

![Harness architecture with layers for instructions, capabilities and execution](docs/images/architecture.png)

**Skill evidence** shows how many sessions referenced, loaded or executed each skill. **Aporte validado** counts accepted sessions where a reviewer credited that skill.

![Skill metrics ranked by validated contribution, with executions, reads and references](docs/images/capabilities.png)

<details>
<summary>Explore the other dashboard views</summary>

![Session list with models and reviews](docs/images/sessions.png)

| Usage | Evaluation |
|---|---|
| ![Observed token use by provider and model](docs/images/usage.png) | ![Acceptance and activity before and after a comparison date](docs/images/evaluation.png) |

</details>

## Desktop quota widget

The portable launcher opens the widget near the bottom left. Drag a bar to move it. Hover to reveal the active account. The fold and close controls stay visible. **Abrir flotante** at the bottom left of the dashboard brings it back. If you run from source, add `--widget` to the launch command.

The blue bar shows the remaining 5-hour quota and the orange bar shows the remaining 7-day quota. Each bar includes a reset countdown. Codex readings are matched to the signed-in user and workspace. Claude Code uses an optional status-line connection. [Setup and freshness details](docs/quota.md)

![Desktop widget with 5-hour and weekly quota bars for Codex and Claude Code](docs/images/widget.png)

## Which sessions show up?

| Provider | Where the app looks |
|---|---|
| Codex Desktop, VS Code and CLI | `~/.codex/sessions` and `~/.codex/archived_sessions`, plus the profile in `CODEX_HOME` if set when the dashboard starts. |
| Claude Code in the terminal or editor | `~/.claude/projects`, plus the profile in `CLAUDE_CONFIG_DIR` if set when the dashboard starts. |

Accounts can share a profile. The dashboard reads every compatible local trace it can access without asking for the account's credentials. For separate profiles, another OS user, or traces stored in WSL or on a remote machine, add readable profile directories to `sources.json` in the dashboard's data folder:

- Windows — `%LOCALAPPDATA%\HarnessInsights\sources.json`
- macOS — `~/Library/Application Support/HarnessInsights/sources.json`. If you already have a database in `~/HarnessInsights`, put the file there.

```json
{
  "codex": ["~/Profiles/codex-work", "~/Profiles/codex-personal"],
  "claude": ["~/Profiles/claude-work"]
}
```

Use absolute paths or paths starting with `~/`. On Windows you can use forward slashes, for example `C:/Profiles/codex-work`. Point each entry at the profile folder containing `sessions` or `projects`. The app deduplicates copies of the same session ID. It can index cloud or remote sessions once compatible JSONL files are accessible locally.

For `.jsonl.zst` rollouts on a configured WSL share, make `zstd` available on the dashboard's `PATH` or set `HARNESS_INSIGHTS_ZSTD` to the executable's path before starting the dashboard.

If a session seems missing, choose **Sesiones → Filtros → Todo el historial**, clear the search box and turn off **Con actividad** if selected. Hit **Actualizar**. The date range uses days with recorded activity, including activity in sessions that started earlier.

## Keep your own data

The server listens on loopback. It reads local traces and stores metrics, project and task labels, and your reviews in local SQLite. The Codex agent map opens readable excerpts on request from local traces, explicitly published notes, and matching results from an optional official hook. The dashboard uses no API key or remote telemetry. Keep raw JSONL, local databases, CSVs and screenshots with real client data out of issues and pull requests. [Delegation notes and hook setup](docs/guide.md#registrar-delegaciones-futuras)

Token totals come from recorded usage. API costs use a static reference where a matching rate exists. In **Evaluación**, use your review to decide whether a change improved the work.

## Build it with us

Try it on a real task and [open an issue](https://github.com/alexgomezz9/harness-insights/issues/new) with your OS, client, expected result and what you saw. A small synthetic trace makes parser issues much easier to reproduce. Promising first contributions include new trace fixtures, clearer tool evidence and accessibility fixes.

To contribute a change, fork the repo, run the checks below and open a small pull request. Point reviewers to the session, control or metric that changed. GitHub runs the checks on Windows and macOS.

```bash
python -B -m unittest -v
node --test test_monitor.mjs
```

Use `py -3` on Windows or `python3` on macOS if your terminal has no `python` command. Node.js 24 is used for the JavaScript checks. The dashboard itself needs only Python.

[Detailed guide (Spanish)](docs/guide.md) · [Research and third-party credits](RESEARCH.md)
