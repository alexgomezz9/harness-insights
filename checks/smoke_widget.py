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
        widget = DesktopWidget(lambda: {}, origin)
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
            widget.state = {"Codex": {
                "account": "Trabajo",
                "active": 2, "tokens": 408000,
                "quota": {"observed": time.time(), "windows": [
                    {"minutes": 300, "used": 68, "reset": int(time.time()) + 900},
                ]},
            }}
            widget.refresh()
            widget.root.update()
            assert widget.root.state() == "normal"
            assert widget.title["text"] == "Codex · Trabajo"
            labels = widget.rows["Codex"][2].winfo_children()[0].winfo_children()
            assert any(label["text"] == "32%"
                       for label in labels if label.winfo_class() == "Label")
            widget.state["Codex"]["quota"]["windows"][0]["used"] = 0
            widget.refresh()
            widget.root.update()
            labels = widget.rows["Codex"][2].winfo_children()[0].winfo_children()
            assert any(label["text"] == "100%" for label in labels if label.winfo_class() == "Label")
            original = widget.root.winfo_height()
            widget.fold_button.invoke()
            widget.root.update()
            assert widget.root.winfo_height() < original
            widget.fold_button.invoke()

            title = widget.panel.winfo_children()[0].winfo_children()[0]
            x, y = widget.root.winfo_x(), widget.root.winfo_y()
            title.event_generate("<ButtonPress-1>", rootx=x + 15, rooty=y + 12)
            title.event_generate("<B1-Motion>", rootx=x + 87, rooty=y - 30)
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
