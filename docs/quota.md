# Desktop quota widget

The widget follows the dashboard's local profiles. It checks for activity and new readings every four seconds, and refreshes the reset countdown while it is visible. The 5-hour and weekly bars appear when the provider reports those windows. The most recent reported value is labelled with its age. After a reset time passes, the widget waits for the next provider reading. It never uses the token count to estimate a percentage.

## Codex

Run the portable launcher or add `--widget` to the source launch command. Use Codex as usual. The widget shows the latest general Codex quota reading across the configured profiles. If you switch accounts, the previous reading can remain visible until the new account writes a rate-limit event. The percentage is a single provider snapshot.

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
