# Desktop quota widget

The widget checks for new readings every four seconds and refreshes the reset countdown while visible. Both bars show quota **remaining**. A provider reading of 17% used appears as 83% remaining. The footer shows when the provider last supplied a reading. When the reported reset time passes, the widget waits for a new reading before displaying a percentage. Token counts are tracked separately in the dashboard.

## Codex

Run the portable launcher or add `--widget` to the source launch command. The widget prefers the most recently active local profile, or the default active profile when the dashboard is idle. It uses the official local Codex app-server to identify the signed-in user and workspace, then displays the latest general rate-limit event attached to that same pair. It rechecks identity every 15 seconds and when it observes a changed credential-file timestamp. The launcher leaves the current account and credentials under Codex's control.

After you switch accounts, the widget waits for a reading scoped to the new account. If identification fails or the local client has no account-scoped history, send a turn in Codex and check for a new reading. Quota follows the most recent provider event available locally. Clients can emit new readings while they run, and the widget displays the event time so you can see how current it is.

## Claude Code

In the settings for the profile you want to monitor, configure a [Claude Code status line](https://code.claude.com/docs/en/statusline) to feed the launcher its JSON input. This step is optional. If you already have a status line, keep it and forward a copy of the input from your script to the launcher. An example for a portable Windows install:

```json
{
  "statusLine": {
    "type": "command",
    "command": "\"C:/Tools/Harness Insights/Harness Insights.exe\" --claude-status"
  }
}
```

In a source checkout, set the command to `python3 -B "/path/to/harness-insights/server.py" --claude-status` on macOS, or use `py -3` on Windows. The portable macOS `Start Harness Insights.command` launcher also accepts `--claude-status`.

The helper stores window length, percent used, reset time and receipt time in `claude-quota.json` in the dashboard's data folder. It prints a short summary for the status line. It drops the rest of the input. If your plan or client does not supply these windows, the widget shows that it is awaiting a reading.

## Relevant implementations

| Project | Pattern worth adapting |
|---|---|
| [Usage Overlay](https://github.com/haroonsulahri/usage-overlay) | A narrow companion that can follow the active application. Its Claude status-line mode shows reading age. |
| [Usage Monitor](https://github.com/tiennm99/usage-monitor) | Compact window, edge snapping, fullscreen suppression and a way to restore a hidden widget. |
| [QuotaMonitor](https://github.com/xzwj1699/QuotaMonitor) | Report the source and duration, and present quota pace using measured history. |
| [Codex App Server](https://learn.chatgpt.com/docs/app-server#6-rate-limits-chatgpt) | An official rate-limit snapshot could supplement local traces when the widget needs a reading before the next recorded turn. |

The first release takes its readings from local traces and Claude's status-line output. Useful follow-ups are fullscreen suppression, one notification per threshold crossing, and a per-profile selector that keeps observed quota windows separate.
