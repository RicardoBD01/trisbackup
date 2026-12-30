# Draw the selected recording range and batch estimates.
import tkinter as tk
from datetime import date, timedelta

from trisbackup.messages import message_text


# Convert data volume to legible units.
def size(n):
    return (f"{n / 1e9:.2f} GB" if n >= 1e9 else f"{n / 1e6:.1f} MB").replace(".", ",")


# Draw the distribution of outstanding recordings by date.
class Chart:
    # Initialize this object's state and dependencies.
    def __init__(self, parent, select, scale):
        self.select = select
        self.days = {}
        self.ranges = []
        self.lo = self.hi = ""
        self.lock = False
        c = self.c = tk.Canvas(
            parent, height=int(113 * scale), width=1, bg="#102e43", highlightthickness=0
        )
        c.pack(fill="x", pady=(6, 0))
        c.bind("<Configure>", self.draw)
        c.bind("<Button-1>", self.pick)
        c.bind("<Motion>", self.hover)
        c.bind("<Leave>", lambda _: self.draw())

    # Reforms the saved status of outstanding recordings.
    def load(self, rows, locked):
        self.days = {}
        self.lock = locked
        for b, e, n in rows:
            self.days[b[:10]] = self.days.get(b[:10], 0) + n
        self.draw()

    # Gets an active selection of outstanding recordings.
    def pick(self, e):
        if self.lock:
            return
        for l, r, a, b, n in self.ranges:
            if l <= e.x < r and n:
                self.select(a, b)
                return

    # Updating your preview under your pointer.
    def hover(self, e):
        for l, r, a, b, n in self.ranges:
            if l <= e.x < r:
                self.c.config(cursor="hand2" if n and not self.lock else "")
                self.c.itemconfig(
                    "help", text=(a if a == b else a + " → " + b) + "    ·    " + size(n)
                )
                return

    # Redraw the control using the current layout and theme.
    def draw(self, *_):
        c = self.c
        c.delete("all")
        w = c.winfo_width()
        h = c.winfo_height()
        self.ranges = []
        if w < 120:
            return

        # Prepare the label that identifies the selection.
        def label(x, y, t, anchor="w", col="white", tag="txt"):
            c.create_text(
                x, y, text=t, anchor=anchor, fill=col, font=("Segoe UI Semibold", 10), tags=tag
            )

        label(
            15,
            h * 0.16,
            (
                message_text("pending.pending_on_sd_card", after="    ")
                if w >= 700
                else message_text("pending.sd_card", after=" ")
            )
            + size(sum(self.days.values())),
        )
        label(
            w - 15,
            h * 0.16,
            message_text("pending.batch_saved")
            if self.lock
            else message_text("pending.select_a_bar_to_filter_by_date")
            if w >= 700
            else message_text("pending.filter_by_day"),
            "e",
            "#8feadf",
            "help",
        )
        if not self.days:
            label(w / 2, h * 0.6, message_text("pending.no_pending_clips_in_the_list"), "center")
            return
        start = date.fromisoformat(min(self.days))
        span = (date.fromisoformat(max(self.days)) - start).days + 1
        slots = max(1, min(span, w // 33))
        step = (w - 28) / slots
        bars = []
        for i in range(slots):
            a = start + timedelta(days=i * span // slots)
            b = start + timedelta(days=(i + 1) * span // slots - 1)
            n = sum(v for k, v in self.days.items() if str(a) <= k <= str(b))
            bars.append((a, b, n))
        peak = max(1, max(n for a, b, n in bars))
        for i, (a, b, n) in enumerate(bars):
            l = 14 + step * i
            r = l + step
            cx = (l + r) / 2
            self.ranges.append((l, r, str(a), str(b), n))
            color = "#53dac5" if self.lo <= str(b) and self.hi >= str(a) else "#527187"
            bw = min(step * 0.73, 68)
            c.create_rectangle(
                cx - bw / 2,
                h * 0.75 - max(2, h * 0.44 * n / peak),
                cx + bw / 2,
                h * 0.75,
                fill=color if n else "#395266",
                outline="",
            )
            if i % max(1, int(64 / step) + 1) == 0:
                label(cx, h * 0.88, a.strftime("%d/%m"), "center", "#d3e4f2")
