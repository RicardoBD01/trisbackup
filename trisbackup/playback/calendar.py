# Select recording dates and highlight available days.

import calendar
import csv
import queue
import tempfile
import threading
import time
import tkinter as tk
from datetime import datetime as D
from datetime import timedelta as T
from tkinter import ttk

from trisbackup.backup.engine import dt
from trisbackup.messages import message_text
from trisbackup.ui.panel import btn, strip

BLUE = "#009b87"
ORANGE = "#405fe1"
RED = "#f04b77"
INK = "#20304c"
LIGHT = "#dce4f1"


# Turn the instant into an hour's camera.
def clock(s):
    return str(T(seconds=int(s))).zfill(8) if s < 86400 else "24:00:00"


# Organizes the recordings for the calendar.
def catalog(view):
    # The only playback ratio comes from the cloud account.
    return [], {}, {}


# Locates the appropriate interval at the requested instant.
def index(p):
    rows = []
    if p:
        try:
            with p.with_suffix(".csv").open(encoding="utf-8-sig") as f:
                for r in csv.DictReader(f):
                    rows.append(
                        (
                            dt(r[message_text("clips.from_camera")]),
                            dt(r[message_text("clips.camera_end_time")]),
                            float(r[message_text("engine.mp_start_s")]),
                            float(r[message_text("engine.mp_end_s")]),
                            r[message_text("engine.type")] == message_text("engine.motion"),
                        )
                    )
        except (OSError, ValueError, KeyError, csv.Error):
            return []
    return rows


# Calculates the position from which the reading will continue.
def offset(v, t):
    for b, e, l, r, _ in v["rows"]:
        if b <= t < e:
            return l + (r - l) * (t - b) / (e - b)
    return max(0, (t - v["b"]).total_seconds())


# Turn the video's position at camera time.
def camera_time(v, s):
    for b, e, l, r, _ in v["rows"]:
        if l <= s < r:
            return b + (e - b) * ((s - l) / (r - l))
    return v["b"] + T(seconds=s)


# Coordinates the camera's time and schedule.
class Explorer:
    # Initialize this object's state and dependencies.
    def __init__(self, view):
        self.view = view
        self.app = view.app
        self.book = view.book
        self.page = f = ttk.Frame(self.book, padding=(12, 9))
        self.book.insert(0, f, text=message_text("calendar.playback"))
        from trisbackup.ui import workspace as workspace_module

        f = workspace_module.scroller(f)
        self.items = []
        self.gaps = {}
        self.devices = {}
        self.clips = []
        self.day = D.now().date()
        self.month = self.day.replace(day=1)
        self.zero = D.combine(self.day, D.min.time())
        self.pos = 43200
        self.span = 14400
        self.playing = False
        self.holes = []
        self.eventlist = []
        self.pic = None
        self.current = None
        self.generation = 0
        self.queue = queue.Queue()
        self.busy = False
        self.cache = {}
        self.stop = threading.Event()
        self.tmp = tempfile.TemporaryDirectory(prefix="TrisPlayer-")
        top = strip(f)
        self.camera = ttk.Combobox(top, state="readonly", width=31)
        self.camera.pack(side="left")
        self.camera.bind("<<ComboboxSelected>>", lambda e: self.latest())
        btn(top, message_text("pending.last_day"), self.latest)
        btn(top, message_text("calendar.refresh"), self.refresh)
        self.info = ttk.Label(top, foreground="#33607a")
        self.info.pack(side="right")
        low = ttk.Frame(f)
        low.pack(side="bottom", fill="x")
        bar = strip(low)
        self.datebtn = tk.Button(
            bar,
            command=lambda: self.choose(self.day),
            bg=BLUE,
            fg="white",
            relief="flat",
            padx=14,
            pady=4,
            font=("Segoe UI Semibold", 11),
        )
        self.datebtn.pack(side="left")
        self.time = tk.StringVar(value="12:00:00")
        ent = ttk.Entry(bar, textvariable=self.time, width=10)
        ent.pack(side="left", padx=5)
        ent.bind("<Return>", lambda e: self.go())
        btn(bar, "Ir", self.go)
        btn(bar, "− 1 h", lambda: self.seek(self.pos - 3600))
        btn(bar, "+ 1 h", lambda: self.seek(self.pos + 3600))
        for txt, n in [("24 h", 86400), ("4 h", 14400), ("1 h", 3600), ("15 min", 900)]:
            btn(bar, txt, lambda n=n: self.zoom(n))
        self.timeline = tk.Canvas(low, height=90, bg="white", highlightthickness=0, cursor="hand2")
        self.timeline.pack(fill="x")
        self.timeline.bind("<Configure>", lambda e: self.paint())
        self.timeline.bind("<Button-1>", self.press)
        self.timeline.bind("<B1-Motion>", self.drag)
        self.timeline.bind("<ButtonRelease-1>", self.release)
        self.offset33 = None
        self.timeline.wheel33 = True
        self.timeline.bind("<MouseWheel>", self.wheel33)
        self.timeline.bind("<Shift-MouseWheel>", self.wheel33)
        self.timeline.bind("<Control-MouseWheel>", self.wheel33)
        nav = ttk.Frame(low)
        nav.pack(fill="x")
        ttk.Label(
            nav,
            text=message_text("calendar.scroll_to_move_ctrl_scroll_to_zoom"),
            font=("Segoe UI", 9),
        ).pack(side="left", padx=(0, 10))
        self.scroller33 = ttk.Scrollbar(nav, orient="horizontal", command=self.scroll33)
        self.scroller33.pack(side="left", fill="x", expand=True)
        self.scroller33.wheel33 = True
        self.scroller33.bind("<MouseWheel>", self.wheel33)
        back = ttk.Label(
            nav,
            text=message_text("calendar.back_to_playhead"),
            cursor="hand2",
            font=("Segoe UI Semibold", 9),
        )
        back.pack(side="right", padx=8)
        back.bind("<Button-1>", lambda e: self.follow33())
        leg = strip(low)
        for color, label in [
            (BLUE, message_text("authorization.available")),
            ("#5376eb", message_text("calendar.cloud")),
            (RED, message_text("engine.motion")),
            ("#d5dfe7", message_text("calendar.not_backed_up")),
        ]:
            tk.Label(leg, text="  ", bg=color).pack(side="left", padx=(9, 3))
            ttk.Label(leg, text=label).pack(side="left")
        ttk.Label(leg, text=message_text("calendar.drag_to_scroll_use_the_wheel_to")).pack(
            side="right"
        )
        left = self.dates49 = ttk.Frame(f)
        left.pack(side="right", fill="y", padx=(12, 0))
        h = strip(left)
        btn(h, "‹", lambda: self.move(-1))
        self.monthtext = ttk.Label(h, font=("Segoe UI Semibold", 12), anchor="center", width=10)
        self.monthtext.pack(side="left", expand=True)
        btn(h, "›", lambda: self.move(1))
        self.grid = tk.Frame(left, bg="white")
        self.grid.pack(fill="x")
        self.summary = ttk.Label(left, wraplength=245, foreground=INK)
        self.summary.pack(anchor="w", pady=6)
        box = ttk.Frame(left)
        box.pack(fill="both", expand=True)
        self.list = tk.Listbox(
            box,
            height=3,
            bg="white",
            fg=INK,
            font=("Segoe UI", 10),
            borderwidth=0,
            highlightthickness=0,
            selectbackground=BLUE,
            exportselection=False,
        )
        scroll = ttk.Scrollbar(box, command=self.list.yview)
        scroll.pack(side="right", fill="y")
        self.list.configure(yscrollcommand=scroll.set)
        self.list.pack(fill="both", expand=True)
        self.list.bind("<<ListboxSelect>>", self.pick)
        right = ttk.Frame(f)
        right.pack(fill="both", expand=True)
        self.msg = ttk.Label(right, foreground=INK, anchor="center")
        self.msg.pack(side="bottom", fill="x", pady=4)
        b = strip(right)
        b.pack_configure(side="bottom")
        btn(b, "−10 s", lambda: self.seek(self.pos - 10))
        self.playbtn = ttk.Button(
            b, text=message_text("calendar.play"), style="Go.TButton", command=self.toggle
        )
        self.playbtn.pack(side="left", padx=3)
        btn(b, "+10 s", lambda: self.seek(self.pos + 10))
        btn(b, message_text("calendar.motion"), self.next_event)
        btn(b, message_text("calendar.open_mp"), self.open)
        self.screen = tk.Canvas(right, bg="#090f20", highlightthickness=0)
        self.screen.pack(fill="both", expand=True)
        self.screen.bind("<Configure>", lambda e: self.draw_frame())
        self.book.bind("<<NotebookTabChanged>>", self.tab, add="+")
        self.app.after(70, self.pump)
        self.app.after(250, self.refresh)

    # Ride the time line controls.
    def tab(self, e):
        if self.book.select() != str(self.page):
            if getattr(self, "click29", None):
                self.screen.after_cancel(self.click29)
                self.click29 = None
            self.halt()
            self.pending = None
            self.preview.hide()
        elif self.skip_tab:
            self.skip_tab = False
        elif not self.busy:
            self.refresh()

    # Updating the visible data from the timeline.
    def refresh(self):
        if self.busy or self.playing:
            return
        self.busy = True

        # Performing the time line homework at the background.
        def work():
            try:
                from trisbackup.cloud.catalog import records

                self.queue.put(
                    (
                        "catalog",
                        (
                            *catalog(self.view),
                            records(
                                self.view.base,
                                list(self.view.accounts),
                                list(getattr(self.view, "cams", [])),
                            ),
                        ),
                    )
                )
            except Exception:
                self.queue.put(("error", message_text("calendar.could_not_read_catalog")))

        threading.Thread(target=work, daemon=True).start()

    # Find the most recent record.
    def latest(self):
        options = [x for x in self.items if x["name"] == self.camera.get()]
        self.choose(max((v["b"].date() for v in options), default=D.now().date()))

    # Retiring selection as per user entry.
    def move(self, n):
        self.month = (self.month + T(days=32 if n > 0 else -1)).replace(day=1)
        self.render_month()

    # Distinguish the days with recordings in the calendar.
    def render_month(self):
        self.monthtext.config(text=self.month.strftime("%Y / %m"))
        for w in self.grid.winfo_children():
            w.destroy()
        for i, s in enumerate(
            (
                message_text("calendar.mo"),
                message_text("calendar.tu"),
                message_text("calendar.we"),
                message_text("calendar.th"),
                message_text("calendar.fr"),
                message_text("calendar.sa"),
                message_text("calendar.su"),
            )
        ):
            tk.Label(self.grid, text=s, bg="white", fg="#627989").grid(row=0, column=i, sticky="ew")
        for i, week in enumerate(
            calendar.Calendar().monthdatescalendar(self.month.year, self.month.month)
        ):
            for j, d in enumerate(week):
                filled = any(
                    v["name"] == self.camera.get()
                    and v["b"].date() <= d <= (v["e"] - T(microseconds=1)).date()
                    for v in self.items
                )
                col = ORANGE if d == self.day else BLUE if filled else "#f1f5f8"
                tk.Button(
                    self.grid,
                    command=lambda day=d: self.choose(day),
                    text=d.day,
                    bg=col,
                    fg="white"
                    if filled or d == self.day
                    else "#8396a4"
                    if d.month != self.month.month
                    else INK,
                    relief="flat",
                    width=3,
                    pady=4,
                    cursor="hand2",
                ).grid(row=i + 1, column=j, padx=2, pady=2, sticky="ew")
                self.grid.columnconfigure(j, weight=1)

    # Gets an active selection of the timeline.
    def choose(self, day, at=None, play=False):
        self.halt()
        self.day = day
        self.month = day.replace(day=1)
        self.render_month()
        self.datebtn.config(text=day.strftime("%Y / %m / %d"))
        self.zero = D.combine(day, D.min.time())
        self.clips = []
        self.eventlist = []
        self.list.delete(0, "end")
        self.entries = []
        self.holes = []

        # Convert between screen coordinates and second of the day.
        def sec(t):
            return (t - self.zero).total_seconds()

        # Incorporates an item into the time line registry.
        def add(t, label):
            self.entries.append((max(t, 0), label))

        for v in sorted(self.items, key=lambda x: x["b"]):
            if v["name"] != self.camera.get() or sec(v["e"]) <= 0 or sec(v["b"]) >= 86400:
                continue
            v["l"] = max(0, sec(v["b"]))
            v["r"] = min(86400, sec(v["e"]))
            v["rows"] = index(v.get("csv") or v["p"])
            self.clips.append(v)
            add(
                v["l"],
                v.get("source46", message_text("provenance.unknown"))
                + " · "
                + str(v["e"] - v["b"]).split(".")[0],
            )
            for b, e, _, _, alarm in v["rows"]:
                if alarm and sec(e) > 0 and sec(b) < 86400:
                    self.eventlist.append((max(0, sec(b)), min(86400, sec(e))))
                    add(sec(b), message_text("engine.motion"))
        for l, r in self.gaps.get(self.camera.get(), []):
            x, y = max(0, sec(dt(l))), min(86400, sec(dt(r)))
            if x < y:
                self.holes.append((x, y))
                add(x, message_text("calendar.no_backup_until", after=" ") + clock(y))
        self.entries.sort()
        for t, label in self.entries:
            self.list.insert("end", "  " + clock(t) + "   " + label)
        events = (
            message_text("calendar.motion_8752fa")
            if len(self.eventlist) == 1
            else str(len(self.eventlist)) + message_text("calendar.motion_events", before=" ")
        )
        count = (
            "1 video"
            if len(self.clips) == 1
            else str(len(self.clips)) + message_text("calendar.videos", before=" ")
        )
        self.summary.config(text=f"{count}  ·  {events}")
        self.info.config(
            text=self.devices.get(self.camera.get(), "") + "    " + day.strftime("%d/%m/%Y")
        )
        self.seek(at if at is not None else self.clips[0]["l"] if self.clips else 43200, play)

    # Gets an active selection of the timeline.
    def pick(self, e):
        if self.list.curselection():
            self.seek(self.entries[self.list.curselection()[0]][0], True)

    # Jump to the next detected move.
    def next_event(self):
        if not self.eventlist:
            self.msg.config(text=message_text("calendar.no_motion_events_indexed_for_this_date"))
            return
        self.seek(
            next((b for b, e in self.eventlist if b > self.pos + 0.1), self.eventlist[0][0]), True
        )

    # Moves the view to the select destination.
    def go(self):
        try:
            t = D.strptime(self.time.get().strip(), "%H:%M:%S")
            self.seek(t.hour * 3600 + t.minute * 60 + t.second)
        except ValueError:
            self.msg.config(text=message_text("calendar.use_hh_mm_ss_for_example"))

    # Adjust the place or scale of the time line.
    def follow33(self):
        self.offset33 = None
        self.paint()

    # Adjust the place or scale of the time line.
    def scroll33(self, action, n, kind="units"):
        if getattr(self, "dragging", False):
            return
        if hasattr(self, "preview"):
            self.preview.hide()
        left = (
            86400 * float(n)
            if action == "moveto"
            else self.left + float(n) * self.span * (0.85 if kind == "pages" else 0.10)
        )
        self.offset33 = max(0, min(86400 - self.span, left))
        self.paint()

    # Adjust the place or scale of the time line.
    def wheel33(self, e):
        if e.state & 4:
            self.zoom(min(86400, max(900, self.span * (0.5 if e.delta > 0 else 2))))
        else:
            self.scroll33("scroll", -e.delta / 120)
        return "break"

    # Adjust the place or scale of the time line.
    def zoom(self, n):
        import time

        if getattr(self, "zoom_job", None):
            self.app.after_cancel(self.zoom_job)
        start = time.monotonic()
        old = self.span
        center = self.left + old / 2 if self.offset33 is not None else None
        if hasattr(self, "preview"):
            self.preview.hide()

        # Take care of regular update of the timeline.
        def tick():
            self.zoom_job = None
            t = min(1, (time.monotonic() - start) / 0.16)
            if getattr(self, "dragging", False):
                return
            self.span = n + (old - n) * (1 - t) ** 3
            if center is not None:
                self.offset33 = max(0, min(86400 - self.span, center - self.span / 2))
            self.paint()
            if t < 1:
                self.zoom_job = self.app.after(16, tick)

        tick()

    # Refreshes the current data from the time line on screen.
    def paint(self):
        c = self.timeline
        w = max(c.winfo_width(), 1)
        c.delete("all")
        target = self.pos - self.span / 2 if self.offset33 is None else self.offset33
        self.left = (
            self.anchor
            if getattr(self, "dragging", False)
            else max(0, min(86400 - self.span, target))
        )
        self.scale = w / self.span
        self.scroller33.set(self.left / 86400, (self.left + self.span) / 86400)

        # Convert between screen coordinates and second of the day.
        def x(t):
            return (t - self.left) * self.scale

        c.configure(bg="#141d31" if getattr(self, "dark20", False) else "#f3f6fc")
        c.create_rectangle(
            0, 24, w, 58, fill="#29344b" if getattr(self, "dark20", False) else LIGHT, outline=""
        )
        for l, r in self.holes:
            c.create_rectangle(x(l), 24, x(r), 58, fill="#eeb04c", outline="")
        for v in self.clips:
            c.create_rectangle(
                x(v["l"]), 24, x(v["r"]), 58, fill=BLUE if v["p"] else "#5376eb", outline=""
            )
        for l, r in self.eventlist:
            c.create_rectangle(x(l), 24, max(x(l) + 2, x(r)), 58, fill=RED, outline="")
        step = next(
            i
            for i in (60, 120, 300, 600, 900, 1800, 3600, 7200, 14400, 21600, 43200, 86400)
            if i * self.scale >= 58 or i == 86400
        )
        for t in range(0, 86401, step // 4):
            px = x(t)
            if px < 0 or px > w:
                continue
            c.create_line(px, 48 if t % step == 0 else 53, px, 61, fill="#657e92")
            if t % step == 0:
                c.create_text(
                    min(w - 21, max(21, px)),
                    72,
                    text=clock(t)[:5],
                    fill="#c3dbe8" if getattr(self, "dark20", False) else INK,
                    font=("Segoe UI", 9),
                )
        px = x(self.pos)
        if px < 0 or px > w:
            c.create_text(
                8 if px < 0 else w - 8,
                10,
                anchor="w" if px < 0 else "e",
                text=("‹  " if px < 0 else "") + clock(self.pos) + ("  ›" if px > w else ""),
                fill="#ff818b" if getattr(self, "dark20", False) else "#b90931",
            )
            return
        c.create_line(px, 17, px, 63, fill="#ff627d", width=2)
        c.create_polygon(px - 5, 18, px + 5, 18, px, 25, fill="#ff627d")
        c.create_text(
            min(w - 34, max(34, px)),
            9,
            text=clock(self.pos),
            fill="#ff818b" if getattr(self, "dark20", False) else "#b90931",
            font=("Segoe UI Semibold", 10),
        )

    # Start selection at the press point.
    def press(self, e):
        self.resume_drag = self.playing
        self.halt()
        self.pending = None
        self.anchor = self.left
        self.dragging = True
        self.ratio = self.scale
        self.drag(e)

    # Adjust the place or scale of the time line.
    def drag(self, e):
        if not hasattr(self, "anchor"):
            return
        self.pos = max(0, min(86399, int(self.anchor + e.x / self.ratio)))
        self.time.set(clock(self.pos))
        self.paint()
        self.preview.hover(e, self.pos)

    # Confirm the position by releasing the pointer.
    def release(self, e):
        self.drag(e)
        self.dragging = False
        self.seek(self.pos, getattr(self, "resume_drag", False))
        self.preview.hide()

    # Stops playback and releases the decoder.
    def halt(self):
        self.waiting = False
        self.generation += 1
        self.playing = False
        self.playbtn.config(text=message_text("calendar.play"))
        if getattr(self, "cancel", None):
            self.cancel.set()

    # Advance to the next available range.
    def advance(self, v):
        if v["r"] < 86400 and any(w["l"] == v["r"] for w in self.clips):
            self.seek(v["r"], True)
        else:
            self.halt()
            self.msg.config(text=message_text("calendar.end_of_continuous_segment"))

    # Alterates the select time line option.
    def toggle(self):
        if self.playing:
            self.halt()
        elif self.pending:
            self.pending = None
            self.draw_frame()
            self.msg.config(text=message_text("calendar.playback_canceled"))
            self.playbtn.config(text=message_text("calendar.play"))
        else:
            self.seek(self.pos, True)

    # Open the view of the timeline with the current selection.
    def open(self):
        if self.current and self.current.get("ob"):
            self.download()

    # Frees the active resources of the timeline.
    def close(self):
        self.halt()
        self.stop.set()
        for _ in range(12):
            try:
                self.tmp.cleanup()
                break
            except OSError:
                time.sleep(0.1)
