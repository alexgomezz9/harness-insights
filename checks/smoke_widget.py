"""Verify the native Tk controls and same-origin reopening with synthetic data."""

import threading
import time
from urllib.error import HTTPError
from urllib.request import build_opener, ProxyHandler, Request

from desktop_widget import DesktopWidget
from server import Handler, LoopbackHTTPServer, LOOPBACK


if __name__ == "__main__":
    with LoopbackHTTPServer((LOOPBACK, 0), Handler) as server:
        origin = f"http://{LOOPBACK}:{server.server_port}"
        widget = DesktopWidget(lambda: {})
        callback_errors = []
        widget.root.report_callback_exception = lambda _kind, error, _trace: callback_errors.append(error)
        server.widget_request = widget.reopen
        http = threading.Thread(target=server.serve_forever, daemon=True)
        http.start()
        try:
            assert widget.root.state() == "withdrawn"
            widget.refresh()
            widget.root.update()
            assert widget.root.state() == "normal"
            account = "Área de trabajo de una cuenta con un nombre largo"
            widget.state = {"Codex": {
                "account": account,
                "active": 2, "tokens": 408000,
                "quota": {"observed": time.time(), "windows": [
                    {"minutes": 300, "used": 68, "reset": int(time.time()) + 900},
                    {"minutes": 10080, "used": 67, "reset": int(time.time()) + 250000},
                ]},
            }}
            widget.refresh()
            widget.root.update()
            assert widget.root.state() == "normal"
            assert widget.details["Codex"][0] == account
            bar, value, reset, _ = widget.rows["Codex"][1][300]
            assert value["text"] == "32%" and reset["text"].endswith("min")
            assert [bar.type(item) for item in bar.find_all()].count("oval") == 4
            week_bar, week_value, week_reset, _ = widget.rows["Codex"][1][10080]
            assert week_value["text"] == "33%"
            assert bar.winfo_rootx() == week_bar.winfo_rootx()
            assert reset.winfo_rootx() == week_reset.winfo_rootx()
            assert reset.winfo_rootx() < bar.winfo_rootx()
            assert bar.winfo_width() == week_bar.winfo_width()
            for gauge, percent, countdown in ((bar, value, reset), (week_bar, week_value, week_reset)):
                mid_bar = gauge.winfo_rooty() + gauge.winfo_height() / 2
                mid_text = percent.winfo_rooty() + percent.winfo_height() / 2
                assert abs(mid_bar - mid_text) <= 1
                assert abs(mid_bar - (countdown.winfo_rooty() + countdown.winfo_height() / 2)) <= 1
            previous = widget.root.winfo_containing
            widget.root.winfo_containing = lambda *_: widget.root
            widget.update_header()
            widget.root.update_idletasks()
            assert widget.note["text"].endswith("…")
            for button in (widget.fold_button, widget.close_button):
                assert button.winfo_ismapped()
                assert button.winfo_width() == button.winfo_reqwidth()
                assert button.winfo_rooty() < bar.winfo_rooty()
            widget.root.winfo_containing = lambda *_: None
            widget.update_header()
            assert widget.fold_button["image"] == str(widget.icons["fold"])
            assert widget.close_button["image"] == str(widget.icons["close"])
            widget.root.winfo_containing = previous
            widget.state["Codex"]["quota"]["windows"][0]["used"] = 0
            widget.refresh()
            widget.root.update()
            assert value["text"] == "100%"
            original = widget.root.winfo_height()
            widget.fold_button.invoke()
            widget.root.update()
            assert widget.root.winfo_height() < original
            assert widget.note["text"] == "5h 100%  ·  7d 33%"
            assert widget.fold_button["image"] == str(widget.icons["expand"])
            assert widget.root.winfo_width() < 192
            widget.fold_button.invoke()

            x, y = widget.root.winfo_x(), widget.root.winfo_y()
            bar.event_generate("<ButtonPress-1>", rootx=x + 15, rooty=y + 12)
            bar.event_generate("<B1-Motion>", rootx=x + 87, rooty=y - 30)
            widget.root.update()
            assert widget.root.winfo_x() == x + 72

            widget.close()
            assert widget.root.state() == "withdrawn"
            client = build_opener(ProxyHandler({}))
            for source in ("https://example.test", origin):
                request = Request(origin + "/widget", data=b"{}", headers={
                    "Content-Type": "application/json", "Origin": source,
                })
                try:
                    with client.open(request, timeout=2) as response:
                        assert source == origin and response.status == 200
                except HTTPError as error:
                    assert source != origin and error.code == 403
            assert widget.reopen.is_set()
            widget.refresh()
            widget.root.update()
            assert not widget.reopen.is_set() and widget.root.state() == "normal"
            assert not callback_errors, callback_errors
        finally:
            widget.root.destroy()
            server.shutdown()
            http.join()
