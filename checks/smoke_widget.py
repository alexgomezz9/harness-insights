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
        server.widget_request = widget.reopen
        http = threading.Thread(target=server.serve_forever, daemon=True)
        http.start()
        try:
            assert widget.root.state() == "withdrawn"
            widget.state = {"Codex": {
                "active": 2, "tokens": 408000,
                "quota": {"observed": time.time(), "windows": [
                    {"minutes": 300, "used": 68, "reset": int(time.time()) + 900},
                ]},
            }}
            widget.refresh()
            widget.root.update()
            assert widget.root.state() == "normal"
            assert "408,000" in widget.rows["Codex"][1]["text"]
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
        finally:
            widget.root.destroy()
            server.shutdown()
            http.join()
