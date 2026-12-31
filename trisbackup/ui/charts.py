# Draw independent transfer rings and recent throughput for the backup dashboard.
import tkinter as tk
from collections import deque
from math import ceil, cos, isfinite, sin, tau
from time import monotonic
from tkinter import ttk

from trisbackup.backup import estimates, summary
from trisbackup.messages import message_text

NAVY = "#152854"
COLORS = {"down": "#80caff", "up": "#63e7c3"}


# A fixed-width time series keeps memory bounded during long transfers.
class Trend:
    # Keep one peak sample per second for the last minute.
    def __init__(self):
        self.samples = deque(maxlen=60)

    # Exclude unavailable readings and remove stale peaks across pauses.
    def record(self, second, speed):
        while self.samples and self.samples[0][0] <= second - 60:
            self.samples.popleft()
        if not isfinite(speed) or speed < 0:
            return
        if self.samples and second == self.samples[-1][0]:
            speed = max(speed, self.samples.pop()[1])
        self.samples.append((second, speed))


# Collect the key metrics without combining uploads and downloads into one percentage.
def metrics(kind, row):
    camera = summary.short(row.get("camera", ""))
    account = summary.short(row.get("account54", ""))
    source = camera if kind == "down" else " → ".join(filter(None, (camera, account)))
    period = summary.span(row.get("begin54"), row.get("end54"))
    if row.get("index54"):
        period = message_text("summary.motion_index") + "   " + period
    done, total = row["done"], row["total"]
    speed = row.get("speed", 0)
    if row.get("phase"):
        status = row["phase"]
    elif kind == "up" and row["pct"] >= 99.9:
        status = message_text("summary.waiting_for_confirmation")
    elif speed > 0 and isfinite(speed):
        status = f"{speed * 8 / 1e6:.2f} Mbps".replace(".", ",")
        if (row.get("elapsed55") or 0) >= 1.5 or row.get("elapsed55") is None:
            eta = summary.remaining(done, total, speed)
            if eta:
                status += "   ·   " + eta
    else:
        status = message_text("summary.calculating_speed")
    volume = summary.volume(min(done, total), total)
    if row.get("batch54"):
        volume = message_text("charts.batch", after="   ") + volume
    return source, period, volume, status


# One direction of a live backup, with a gauge and a matching speed graph.
class Lane:
    # Use theme-aware text in Details and a consistent contrast on the navy header.
    def __init__(self, top, lower, kind, scale):
        self.kind = kind
        self.color = COLORS[kind]
        self.trend = Trend()
        self.scale = scale
        self.frame = tk.Frame(top, bg=NAVY)
        self.frame.columnconfigure(1, weight=1)
        side = round(102 * scale)
        self.ring = tk.Canvas(self.frame, width=side, height=side, bg=NAVY, highlightthickness=0)
        self.ring.grid(row=0, column=0, rowspan=4, padx=(0, 12))
        self.title = (
            "↓  " + message_text("summary.download")
            if kind == "down"
            else "↑  " + message_text("summary.upload")
        )
        self.labels = []
        for i, color in enumerate([self.color, "#ffffff", "#c9def7", "#ffffff"]):
            label = tk.Label(
                self.frame,
                anchor="w",
                justify="left",
                bg=NAVY,
                fg=color,
                font=("Segoe UI Semibold" if i in (0, 3) else "Segoe UI", 10),
            )
            label.grid(row=i, column=1, sticky="ew")
            self.labels.append(label)
        self.frame.bind("<Configure>", self.wrap)
        self.lower = ttk.Frame(lower, style="Card49.TFrame", padding=(12, 9))
        self.caption = ttk.Label(self.lower, style="Title49.TLabel", text=self.title)
        self.caption.pack(anchor="w")
        self.graph = tk.Canvas(
            self.lower, height=round(54 * scale), width=1, bg=NAVY, highlightthickness=0
        )
        self.graph.pack(fill="x", pady=6)
        self.graph.bind("<Configure>", lambda e: self.plot())
        self.pending = ttk.Label(self.lower, style="Sub49.TLabel")
        self.pending.pack(anchor="w")
        self.last = None

    # Let long camera names wrap instead of widening the dashboard.
    def wrap(self, event):
        for label in self.labels:
            label.configure(wraplength=max(125, event.width - round(102 * self.scale) - 20))

    # Paint the fraction of bytes confirmed in this direction.
    def render(self, row, progress):
        values = metrics(self.kind, row)
        fraction = min(99.9, max(0, row["pct"]))
        if self.last != (fraction, values):
            self.last = (fraction, values)
            source, period, volume, status = values
            for label, text in zip(
                self.labels,
                (self.title + ("    " + source if source else ""), period, volume, status),
            ):
                label.configure(text=text)
            ring = self.ring
            ring.delete("all")
            side = int(ring["width"])
            box = (7, 7, side - 7, side - 7)
            stroke = max(5, round(7 * self.scale))
            ring.create_oval(*box, outline="#334d7b", width=stroke)
            if fraction:
                # Windows can turn a subpixel arc into a full ellipse. A polyline
                # has no wraparound when the first and last pixels coincide.
                steps = max(1, ceil(fraction * 1.5))
                radius = side / 2 - 7
                points = []
                for step in range(steps + 1):
                    angle = tau * fraction / 100 * step / steps
                    points.extend((side / 2 + radius * sin(angle), side / 2 - radius * cos(angle)))
                ring.create_line(*points, fill=self.color, width=stroke, joinstyle="round")
            whole, decimal = f"{fraction:.1f}".split(".")
            ring.create_text(
                side / 2,
                side / 2,
                text=message_text("charts.percent", whole, decimal),
                fill="white",
                font=("Segoe UI Semibold", 12),
            )
        self.trend.record(int(monotonic()), row.get("speed", 0))
        left = max(0, row["total"] - row["done"])
        count = progress.count.get(self.kind) if progress else None
        parts = [message_text("charts.queue"), estimates.size(left)]
        if count:
            parts.append(estimates.videos(count))
        self.pending.configure(text="   ·   ".join(parts))
        if self.graph.winfo_ismapped():
            self.plot()

    # Scale the time axis to one minute and annotate each chart with its own peak.
    def plot(self):
        c = self.graph
        width, height = c.winfo_width(), c.winfo_height()
        if width < 20 or not self.trend.samples:
            return
        c.delete("all")
        end = self.trend.samples[-1][0]
        peak = max(y for _, y in self.trend.samples)
        for x in range(1, 4):
            c.create_line(width * x / 4, 0, width * x / 4, height, fill="#304971")
        coords = []
        for t, y in self.trend.samples:
            x = 5 + (width - 10) * (1 - (end - t) / 59)
            y = height - 5 - (height - 25) * y / max(1, peak)
            coords.extend((x, y))
        if len(coords) >= 4:
            c.create_polygon(
                coords[0],
                height,
                *coords,
                x,
                height,
                fill="#24517b" if self.kind == "down" else "#185363",
            )
            c.create_line(*coords, fill=self.color, width=2)
        c.create_oval(x - 3, y - 3, x + 3, y + 3, fill=self.color, outline="")
        c.create_text(
            8,
            2,
            anchor="nw",
            fill="#ffffff",
            font=("Segoe UI", 9),
            text=message_text("charts.peak", f"{peak * 8 / 1e6:.2f}"),
        )


# Reflow simultaneous transfers while preserving independent history and status.
class Dashboard:
    # Mount both charts once so progress updates never recreate controls.
    def __init__(self, flow):
        self.scale = getattr(flow.app, "factor30", 1)
        self.top = tk.Frame(flow.title.master, bg=NAVY)
        self.details = ttk.Frame(flow.more53)
        self.heading = ttk.Label(
            self.details, text=message_text("charts.rate"), font=("Segoe UI Semibold", 11)
        )
        self.heading.pack(anchor="w", pady=(6, 5))
        self.lower = ttk.Frame(self.details)
        self.lower.pack(fill="x")
        self.lanes = {k: Lane(self.top, self.lower, k, self.scale) for k in COLORS}
        self.active = ()
        self.top.bind("<Configure>", self.layout)
        self.tracks = flow.tracks

    # Switch to stacked rows before the two charts can overlap.
    def layout(self, event=None):
        columns = 2 if self.top.winfo_width() >= 850 * self.scale else 1
        for box in (self.top, self.lower):
            box.columnconfigure(0, weight=1, uniform="direction")
            box.columnconfigure(
                1,
                weight=int(columns == 2 and len(self.active) > 1),
                uniform="direction" if columns == 2 and len(self.active) > 1 else "",
            )
        for i, k in enumerate(self.active):
            for panel in (self.lanes[k].frame, self.lanes[k].lower):
                panel.grid(
                    row=i // columns,
                    column=i % columns,
                    sticky="nsew",
                    padx=(0, 10 if columns == 2 and not i and len(self.active) > 1 else 0),
                    pady=4,
                )

    # Hide inactive directions and discard their samples once the transfer ends.
    def update(self, rows, progress):
        active = tuple(k for k in self.lanes if k in rows)
        if active != self.active:
            self.active = active
            for k, lane in self.lanes.items():
                if k not in active:
                    lane.frame.grid_forget()
                    lane.lower.grid_forget()
                    lane.trend.samples.clear()
            if active:
                for child in self.tracks.winfo_children():
                    child.pack_forget()
                self.top.pack(fill="x", pady=(6, 0))
                self.details.pack(fill="x", before=self.tracks)
                self.layout()
            else:
                for child in self.tracks.winfo_children():
                    child.pack(fill="x", pady=2)
                self.top.pack_forget()
                self.details.pack_forget()
        for kind in active:
            self.lanes[kind].render(rows[kind], progress)
