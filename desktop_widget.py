"""Small desktop companion. Tk owns the UI, one worker reads the local index."""

import threading
import time
import tkinter as tk
import webbrowser
import sqlite3


BG = "#161922"
FG = "#f3f1fa"
MUTED = "#b5b4ca"
ACCENT = "#ae98fa"
TRACK = "#303446"


def minutes_label(minutes):
    if minutes % 1440 == 0:
        return f"{minutes // 1440}d"
    if minutes % 60 == 0:
        return f"{minutes // 60}h"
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
        self.mode = "auto"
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
        self.root.configure(bg=TRACK)
        self.root.bind("<Escape>", lambda _event: self.close())
        self.panel = tk.Frame(self.root, bg=BG, padx=12, pady=9)
        self.panel.pack(fill="both", expand=True, padx=1, pady=1)
        top = tk.Frame(self.panel, bg=BG)
        top.pack(fill="x")
        title = self.label(top, "Uso en directo", bold=True)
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
        return tk.Button(parent, text=text, command=action, bg=TRACK, fg=FG, activebackground=ACCENT,
                         activeforeground=BG, highlightcolor=ACCENT, padx=5, pady=1,
                         borderwidth=0, font=("TkDefaultFont", 9))

    def grab(self, event):
        self.offset = event.x_root - self.root.winfo_x(), event.y_root - self.root.winfo_y()

    def drag(self, event):
        self.position = max(0, event.x_root - self.offset[0]), max(0, event.y_root - self.offset[1])
        self.place()

    def place(self):
        self.root.update_idletasks()
        width = 342
        height = self.panel.winfo_reqheight() + 2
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
        section, provider, limits, detail = self.rows[name]
        reading = data["quota"]
        if not (data["active"] or reading or self.mode == "manual"):
            section.pack_forget()
            return
        section.pack(fill="x")
        token_text = f" · {data['tokens']:,} tokens en hilos activos" if data["active"] else ""
        provider.configure(text=name + token_text)
        windows = reading.get("windows", []) if reading else []
        styles = [(item["minutes"], item["used"], reset_label(item["reset"], now)) for item in windows]
        if self.drawn.get(name) != styles:
            for child in limits.winfo_children():
                child.destroy()
            for minutes, used, reset in styles:
                row = tk.Frame(limits, bg=BG, pady=2)
                row.pack(fill="x")
                self.label(row, f"{minutes_label(minutes)}  ·  {used:g}%").pack(side="left")
                self.label(row, reset, muted=True).pack(side="right")
                bar = tk.Canvas(row, width=82, height=6, bg=TRACK, highlightthickness=0)
                bar.create_rectangle(0, 0, used * 0.82, 6, outline="", fill=ACCENT if used < 90 else "#ffc381")
                bar.pack(side="right", padx=8)
            self.drawn[name] = styles
        age = max(0, int(now - reading["observed"])) if reading else 0
        text = f"Última lectura hace {age // 60} min" if age >= 60 else "Cuota reportada por el proveedor"
        if not reading:
            text = "Cuota aún sin lectura" if name == "Codex" else "Cuota disponible con status line"
        detail.configure(text=text)

    def refresh(self):
        if self.reopen.is_set():
            self.reopen.clear()
            self.mode = "manual"
        now = time.time()
        for name, data in self.state.items():
            self.update_provider(name, data, now)
        self.note.configure(text="Leyendo…" if not self.state else "Lectura interrumpida" if self.read_failed else "")
        visible = self.mode == "manual" or (self.mode == "auto" and any(d["active"] for d in self.state.values()))
        if visible:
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
