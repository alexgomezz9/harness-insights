# Harness Insights

**See how your coding agents work, from the first prompt to the last tool call.**

[![Windows and macOS checks](https://github.com/alexgomezz9/harness-insights/actions/workflows/checks.yml/badge.svg)](https://github.com/alexgomezz9/harness-insights/actions/workflows/checks.yml)

Harness Insights is a local dashboard for **Codex** and **Claude Code**. Follow sessions as their traces come in, replay delegations, and see where a task spent tokens, retried tools, or needed another human turn. Record whether the work passed your review and use that evidence to decide what to change in your setup.

## Get running

**[Download the latest release](https://github.com/alexgomezz9/harness-insights/releases/latest).** Pick your platform, extract the archive and open the launcher. The portable download includes Python.

| Platform | Download | Open after extracting |
|---|---|---|
| Windows 10/11, x64 | `HarnessInsights-windows-x64.zip` | `Harness Insights.exe` |
| macOS 15+, Apple Silicon | `HarnessInsights-macos-arm64.tar.gz` | `Start Harness Insights.command` |
| macOS 15+, Intel | `HarnessInsights-macos-x64.tar.gz` | `Start Harness Insights.command` |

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
| **Resumen** | Spot changes in activity, token use, follow-ups, and failures. |
| **Sesiones** | Find a task by title, project, or model. Inspect its tools and mark the outcome. |
| **Agentes** | Follow delegation live or replay the timeline. Codex exposes more detail for roles, models and messages. |
| **Arquitectura · Capacidades** | Explore your local setup and see where skills and tools left evidence of use. |
| **Consumo · Evaluación** | Compare token use, review totals, and compare accepted outcomes across a setup change. |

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

If a session seems missing, go to **Sesiones → Filtros → Limpiar**, clear the search box and turn off **Con actividad** if selected. Hit **Actualizar**. **Hasta** filters by the session's start date, and **Agente** can hide the other provider.

## Keep your own data

The server listens on loopback. It reads local traces and stores metrics, project and task labels, and your reviews in local SQLite. The Codex agent map can read a private message excerpt on demand. The dashboard uses no API key or remote telemetry. Keep raw JSONL, local databases, CSVs and screenshots with real client data out of issues and pull requests.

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
