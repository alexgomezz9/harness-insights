"""Small desktop companion. Tk owns the UI, one worker reads the local index."""

import platform
import sys
import sqlite3
import threading
import time
import tkinter as tk
from tkinter import font as tkfont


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


def capsule(canvas, width, height, color):
    if width <= 0 or height <= 0:
        return
    if width <= height:
        canvas.create_oval(0, 0, width, height, fill=color, outline="")
        return
    radius = height / 2
    canvas.create_rectangle(radius, 0, width - radius, height, fill=color, outline="")
    canvas.create_oval(0, 0, height, height, fill=color, outline="")
    canvas.create_oval(width - height, 0, width, height, fill=color, outline="")


def reset_label(reset, now):
    if not reset:
        return ""
    minutes = (int(reset - now) + 59) // 60
    if reset <= now:
        return "Actualizando…"
    hours, minutes = divmod(minutes, 60)
    if hours >= 24:
        days, hours = divmod(hours, 24)
        return f"{days}d {hours}h"
    return f"{hours}h {minutes:02}m" if hours else f"{minutes} min"


class DesktopWidget:
    def __init__(self, read):
        self.read = read
        self.reopen = threading.Event()
        self.stop = threading.Event()
        self.state = {}
        self.read_failed = False
        self.mode = "manual"
        self.folded = False
        self.position = None
        self.rows = {}
        self.details = {}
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
            elif sys.platform == "darwin" and platform.machine() == "arm64":
                self.root.attributes("-transparent", True)
                backdrop = "systemTransparent"
            else:
                backdrop = BG
        except tk.TclError:
            backdrop = BG
        self.root.configure(bg=backdrop)
        self.root.bind("<Escape>", lambda _event: self.close())
        self.root.bind("<ButtonPress-1>", self.grab)
        self.root.bind("<B1-Motion>", self.drag)
        shell = tk.Canvas(self.root, bg=backdrop, borderwidth=0, highlightthickness=0)
        shell.place(relwidth=1, relheight=1)
        shell.bind("<Configure>", self.frame)
        self.panel = tk.Frame(self.root, bg=BG, padx=3, pady=0)
        self.panel.place(x=11, y=9, relwidth=1, width=-22)
        self.body = tk.Frame(self.panel, bg=BG)
        self.body.pack(fill="x", side="top")
        for name in ("Codex", "Claude Code"):
            section = tk.Frame(self.body, bg=BG)
            if name != "Codex":
                self.label(section, name).pack(fill="x", pady=(4, 0))
            meters = {}
            for minutes, color in ((300, BLUE), (10080, ORANGE)):
                row = tk.Frame(section, bg=BG, pady=1)
                row.pack(fill="x")
                row.columnconfigure(1, weight=1)
                value = tk.Label(row, text="—", bg=BG, fg=color, font=("TkDefaultFont", 10, "bold"),
                                 anchor="e", width=4, padx=0)
                value.grid(row=0, column=2, sticky="e", padx=(7, 0))
                bar = tk.Canvas(row, width=1, height=8, bg=BG, highlightthickness=0)
                bar.grid(row=0, column=1, sticky="ew")
                bar.bind("<Configure>", lambda event, tint=color: self.bar(event.widget, tint))
                reset = self.label(row, "")
                reset.configure(width=7)
                reset.grid(row=0, column=0, sticky="w", padx=(0, 4))
                meters[minutes] = bar, value, reset, color
            self.rows[name] = section, meters
        self.header = tk.Frame(self.panel, bg=BG)
        self.header.pack(fill="x", side="top", before=self.body)
        self.header.columnconfigure(0, weight=1)
        self.note = self.label(self.header, "")
        self.note.configure(font=("TkDefaultFont", 7))
        self.note_font = tkfont.Font(self.root, self.note.cget("font"))
        self.note.configure(takefocus=True)
        self.note.bind("<Return>", lambda _event: self.fold())
        self.note.grid(row=0, column=0, sticky="ew", padx=(0, 5))
        self.icons = {
            "fold": self.icon(((3, 7, 11, 8),)),
            "expand": self.icon(((3, 7, 11, 8), (7, 3, 8, 11))),
            "close": self.icon(tuple((n, n, n + 1, n + 1) for n in range(4, 11))
                               + tuple((14 - n, n, 15 - n, n + 1) for n in range(4, 11))),
        }
        self.fold_button = self.button(self.header, "Plegar", self.fold, "fold")
        self.fold_button.grid(row=0, column=1)
        self.close_button = self.button(self.header, "Cerrar", self.close, "close")
        self.close_button.grid(row=0, column=2)
        self.root.bind("<Enter>", self.pointer)
        self.root.bind("<Leave>", self.pointer)
        self.root.bind("<FocusIn>", self.pointer)
        self.root.bind("<FocusOut>", self.pointer)

    def label(self, parent, text):
        return tk.Label(parent, text=text, bg=BG, fg=MUTED, font=("TkDefaultFont", 8),
                        anchor="w", padx=0)

    def icon(self, marks):
        image = tk.PhotoImage(master=self.root, width=14, height=14)
        for area in marks:
            image.put(MUTED, to=area)
        return image

    def button(self, parent, text, action, icon):
        return tk.Button(parent, text=text, image=self.icons[icon], command=action, bg=BG, fg=FG,
                         activebackground=TRACK, highlightcolor=BLUE, padx=2, pady=0,
                         borderwidth=0, takefocus=True)

    def pointer(self, _event):
        self.root.after_idle(self.update_header)

    def update_header(self):
        pointer = self.root.winfo_containing(*self.root.winfo_pointerxy())
        hover = pointer is not None and pointer.winfo_toplevel() == self.root
        account, stamp, compact = self.details.get("Codex", ("", "", ""))
        detail = account if hover and account else stamp
        if self.folded and compact:
            detail = compact
        elif self.header.winfo_width() > 1:
            space = self.header.winfo_width() - self.control_width()
            if self.note_font.measure(detail) > space:
                while detail and self.note_font.measure(detail + "…") > space:
                    detail = detail[:-1]
                detail = detail + "…" if detail else ""
        self.note.configure(text=detail or ("Sin lectura" if self.read_failed else "Leyendo…"))

    def control_width(self):
        return sum(button.winfo_reqwidth() for button in (self.fold_button, self.close_button)) + 5

    def frame(self, event):
        event.widget.delete("all")
        rounded(event.widget, 1, 1, event.width - 2, event.height - 2, 22,
                fill=BG, outline=TRACK, width=1)

    def grab(self, event):
        if event.widget in (self.fold_button, self.close_button):
            return
        self.offset = event.x_root - self.root.winfo_x(), event.y_root - self.root.winfo_y()

    def drag(self, event):
        if not hasattr(self, "offset") or event.widget in (self.fold_button, self.close_button):
            return
        self.position = max(0, event.x_root - self.offset[0]), max(0, event.y_root - self.offset[1])
        self.place()

    def place(self):
        self.root.update_idletasks()
        width = max(115, self.header.winfo_reqwidth() + 28) if self.folded else 192
        height = self.panel.winfo_reqheight() + 18
        x, y = self.position or (18, max(0, self.root.winfo_screenheight() - height - 116))
        self.root.geometry(f"{width}x{height}+{x}+{y}")

    def close(self):
        self.mode = "closed"
        self.root.withdraw()

    def fold(self):
        self.folded = not self.folded
        if self.folded:
            self.body.pack_forget()
        else:
            self.body.pack(fill="x", side="top", after=self.header)
        self.fold_button.configure(text="Expandir" if self.folded else "Plegar",
                                   image=self.icons["expand" if self.folded else "fold"])
        self.update_header()
        self.place()

    def update_provider(self, name, data, now):
        section, meters = self.rows[name]
        reading = data["quota"]
        if name != "Codex" and not (data["active"] or reading):
            section.pack_forget()
            return
        section.pack(fill="x")
        account = data.get("account")
        windows = {item["minutes"]: item for item in (reading or {}).get("windows", [])}
        values = []
        for minutes, (bar, value, reset, color) in meters.items():
            item = windows.get(minutes)
            remaining = None
            if item and (not item["reset"] or item["reset"] > now):
                remaining = 100 - item["used"]
            text = f"{remaining:g}%" if remaining is not None else "—"
            values.append(text)
            value.configure(text=text)
            reset.configure(text=reset_label(item["reset"], now) if item else "")
            if getattr(bar, "remaining", None) != remaining:
                bar.remaining = remaining
                self.bar(bar, color)
        stamp = "Sin lectura" if account else "Verificando cuenta…"
        if reading:
            when = time.localtime(reading["observed"])
            same_day = when[:3] == time.localtime(now)[:3]
            stamp = time.strftime("%H:%M" if same_day else "%d/%m %H:%M", when)
        self.details[name] = account or "", stamp, f"5h {values[0]}  ·  7d {values[1]}"

    def bar(self, canvas, color):
        width, height = canvas.winfo_width(), canvas.winfo_height()
        remaining = getattr(canvas, "remaining", None)
        canvas.delete("all")
        capsule(canvas, width, height, TRACK)
        if remaining:
            capsule(canvas, width * remaining / 100, height, color)

    def refresh(self):
        if self.reopen.is_set():
            self.reopen.clear()
            self.mode = "manual"
            if self.folded:
                self.fold()
        now = time.time()
        for name, data in self.state.items():
            self.update_provider(name, data, now)
        self.update_header()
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
