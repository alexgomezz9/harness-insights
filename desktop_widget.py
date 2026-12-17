"""Small desktop companion. Tk owns the UI, one worker reads the local index."""

import threading
import time
import sys
import tkinter as tk
import webbrowser
import sqlite3


BG = "#151c2a"
FG = "#f3f1fa"
MUTED = "#b1bdd2"
BLUE = "#78caff"
ORANGE = "#ffc38a"
TRACK = "#334157"


def rounded(canvas, x, y, extent_x, extent_y, radius, **options):
    if extent_x <= 0 or extent_y <= 0:
        return
    radius = min(radius, extent_x / 2, extent_y / 2)
    right, bottom = x + extent_x, y + extent_y
    points = [
        x + radius, y, right - radius, y, right - radius, y, right, y,
        right, y + radius, right, y + radius, right, bottom - radius, right, bottom - radius,
        right, bottom, right - radius, bottom, right - radius, bottom, x + radius, bottom,
        x + radius, bottom, x, bottom, x, bottom - radius, x, bottom - radius,
        x, y + radius, x, y + radius, x, y, x + radius, y,
    ]
    return canvas.create_polygon(points, smooth=True, splinesteps=18, **options)


def minutes_label(minutes):
    if minutes % 1440 == 0:
        days = minutes // 1440
        return "1 día" if days == 1 else f"{days} días"
    if minutes % 60 == 0:
        return f"{minutes // 60} h"
    return f"{minutes} min"


def reset_label(reset, now):
    if not reset:
        return "Reinicio sin fecha"
    minutes = (int(reset - now) + 59) // 60
    if reset <= now:
        return "Esperando lectura"
    hours, minutes = divmod(minutes, 60)
    if hours >= 24:
        days, hours = divmod(hours, 24)
        return f"En {days}d {hours}h"
    return f"En {hours}h {minutes:02}m" if hours else f"En {minutes} min"


class DesktopWidget:
    def __init__(self, read, url):
        self.read = read
        self.reopen = threading.Event()
        self.stop = threading.Event()
        self.state = {}
        self.read_failed = False
        self.mode = "manual"
        self.folded = False
        self.position = None
        self.rows = {}
        try:
            self.root = tk.Tk(className="HarnessInsights")
        except tk.TclError as error:
            raise RuntimeError("No se pudo abrir la ventana de escritorio.") from error
        self.root.withdraw()
        self.root.title("Harness Insights · Uso")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        backdrop = "#010203"
        try:
            if sys.platform == "win32":
                self.root.attributes("-transparentcolor", backdrop)
            elif sys.platform == "darwin":
                self.root.attributes("-transparent", True)
                backdrop = "systemTransparent"
        except tk.TclError:
            backdrop = BG
        self.root.configure(bg=backdrop)
        self.root.bind("<Escape>", lambda _event: self.close())
        shell = tk.Canvas(self.root, bg=backdrop, borderwidth=0, highlightthickness=0)
        shell.place(relwidth=1, relheight=1)
        shell.bind("<Configure>", self.frame)
        self.panel = tk.Frame(self.root, bg=BG, padx=3, pady=0)
        self.panel.place(x=10, y=8, relwidth=1, width=-20)
        top = tk.Frame(self.panel, bg=BG)
        top.pack(fill="x")
        title = self.title = self.label(top, "Cuota disponible", bold=True)
        title.pack(side="left", fill="x", expand=True)
        title.configure(cursor="fleur")
        title.bind("<ButtonPress-1>", self.grab)
        title.bind("<B1-Motion>", self.drag)
        self.button(top, "Cerrar", self.close).pack(side="right")
        self.fold_button = self.button(top, "Plegar", self.fold)
        self.fold_button.pack(side="right", padx=(0, 4))
        self.body = tk.Frame(self.panel, bg=BG)
        self.body.pack(fill="x")
        for name in ("Codex", "Claude Code"):
            section = tk.Frame(self.body, bg=BG, pady=6)
            provider = self.label(section, name, bold=True)
            if name != "Codex":
                provider.pack(fill="x")
            limits = tk.Frame(section, bg=BG)
            limits.pack(fill="x")
            detail = self.label(section, "", muted=True)
            detail.pack(fill="x")
            self.rows[name] = (section, provider, limits, detail)
        foot = tk.Frame(self.body, bg=BG)
        foot.pack(fill="x", side="bottom")
        self.button(foot, "Abrir panel", lambda: webbrowser.open(url)).pack(side="left")
        self.note = self.label(foot, "", muted=True)
        self.note.pack(side="right")
        self.drawn = {}

    def label(self, parent, text, *, bold=False, muted=False):
        return tk.Label(parent, text=text, bg=BG, fg=MUTED if muted else FG,
                        font=("TkDefaultFont", 10 if bold else 9, "bold" if bold else "normal"),
                        anchor="w", padx=0)

    def button(self, parent, text, action):
        return tk.Button(parent, text=text, command=action, bg=BG, fg=FG, activebackground=TRACK,
                         activeforeground=BLUE, highlightcolor=BLUE, padx=5, pady=1,
                         borderwidth=0, font=("TkDefaultFont", 9))

    def frame(self, event):
        event.widget.delete("all")
        rounded(event.widget, 1, 1, event.width - 2, event.height - 2, 17,
                fill=BG, outline=TRACK, width=1)

    def grab(self, event):
        self.offset = event.x_root - self.root.winfo_x(), event.y_root - self.root.winfo_y()

    def drag(self, event):
        self.position = max(0, event.x_root - self.offset[0]), max(0, event.y_root - self.offset[1])
        self.place()

    def place(self):
        self.root.update_idletasks()
        width = 342
        height = self.panel.winfo_reqheight() + 18
        x, y = self.position or (18, max(0, self.root.winfo_screenheight() - height - 76))
        self.root.geometry(f"{width}x{height}+{x}+{y}")

    def close(self):
        self.mode = "closed"
        self.root.withdraw()

    def fold(self):
        self.folded = not self.folded
        if self.folded:
            self.body.pack_forget()
        else:
            self.body.pack(fill="x")
        self.fold_button.configure(text="Expandir" if self.folded else "Plegar")
        self.place()

    def update_provider(self, name, data, now):
        section, _, limits, detail = self.rows[name]
        reading = data["quota"]
        if name != "Codex" and not (data["active"] or reading):
            section.pack_forget()
            return
        section.pack(fill="x")
        account = data.get("account")
        if name == "Codex":
            compact = " · ".join(f"{minutes_label(item['minutes'])} {100 - item['used']:g}%" for item in
                                 (reading or {}).get("windows", []) if not item["reset"] or item["reset"] > now)
            self.title.configure(text="Codex · " + (compact if self.folded and compact else account or "Cuota"))
        windows = reading.get("windows", []) if reading else []
        styles = [(item["minutes"], None if item["reset"] and item["reset"] <= now else 100 - item["used"],
                   reset_label(item["reset"], now)) for item in sorted(windows, key=lambda x: x["minutes"])]
        if self.drawn.get(name) != styles:
            for child in limits.winfo_children():
                child.destroy()
            for minutes, remaining, reset in styles:
                row = tk.Frame(limits, bg=BG, pady=3)
                row.pack(fill="x")
                period = self.label(row, minutes_label(minutes), bold=True)
                period.configure(width=6)
                period.pack(side="left")
                color = BLUE if minutes <= 300 else ORANGE
                value = tk.Label(row, text=f"{remaining:g}%" if remaining is not None else "—",
                                 bg=BG, fg=color, font=("TkDefaultFont", 16, "bold"), anchor="e", width=5, padx=0)
                value.pack(side="right")
                center = tk.Frame(row, bg=BG)
                center.pack(side="left", fill="x", expand=True, padx=8)
                bar = tk.Canvas(center, width=1, height=6, bg=BG, highlightthickness=0)
                bar.pack(fill="x", pady=(1, 0))
                bar.bind("<Configure>", lambda event, value=remaining, tint=color: self.bar(event, value, tint))
                self.label(center, reset, muted=True).pack(fill="x")
            self.drawn[name] = styles
        text = ""
        if reading:
            when = time.localtime(reading["observed"])
            same_day = when[:3] == time.localtime(now)[:3]
            stamp = time.strftime("%H:%M" if same_day else "%d/%m %H:%M", when)
            text = f"Disponible · Lectura {stamp}"
        if not reading:
            if name == "Codex":
                text = "Esperando lectura de esta cuenta" if account else "Verificando cuenta de Codex…"
            else:
                text = "Cuota disponible con status line"
        detail.configure(text=text)

    def bar(self, event, remaining, color):
        canvas = event.widget
        canvas.delete("all")
        rounded(canvas, 0, 0, event.width, event.height, 3, fill=TRACK)
        if remaining:
            rounded(canvas, 0, 0, event.width * remaining / 100, event.height, 3, fill=color)

    def refresh(self):
        if self.reopen.is_set():
            self.reopen.clear()
            self.mode = "manual"
            if self.folded:
                self.fold()
        now = time.time()
        for name, data in self.state.items():
            self.update_provider(name, data, now)
        self.note.configure(text="Leyendo…" if not self.state else "Lectura interrumpida" if self.read_failed else "")
        if self.mode == "manual":
            self.place()
            if self.root.state() == "withdrawn":
                self.root.deiconify()
        elif self.root.state() != "withdrawn":
            self.root.withdraw()
        self.root.after(500, self.refresh)

    def watch(self):
        while not self.stop.is_set():
            try:
                self.state = self.read()
                self.read_failed = False
            except (OSError, ValueError, sqlite3.Error):
                self.read_failed = True
            self.stop.wait(4)

    def run(self):
        worker = threading.Thread(target=self.watch, daemon=True)
        worker.start()
        self.refresh()
        try:
            self.root.mainloop()
        finally:
            self.stop.set()
