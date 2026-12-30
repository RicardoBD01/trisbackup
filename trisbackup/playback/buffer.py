# Manage data buffered for playback.


import time
import tkinter as tk

from trisbackup.messages import message_text
from trisbackup.playback.progressive import M


# Gather contiguous bytes intervals.
def ranges(blocks, size):
    out = []
    for i in sorted(blocks):
        l = i * M
        r = min(l + M, size)
        if not 0 <= l < r:
            continue
        if out and out[-1][1] == l:
            out[-1] = (out[-1][0], r)
        else:
            out.append((l, r))
    return out


# Upgrade progress with the data from the transfer received.
def progress(spans, size, frac, goal=8):
    position = min(size - 1, max(0, int(frac * size)))
    ahead = next((end - position for start, end in spans if start <= position < end), 0)
    total = sum(e - b for b, e in spans)
    return round(100 * min(1, ahead / min(size - position, goal * M))), total / size * 100


# Determines playback rate.
def rate(speed):
    if speed is None:
        return "—"
    return (f"{speed / M:.2f} MiB/s" if speed >= M else f"{speed / 1024:.0f} KiB/s").replace(
        ".", ","
    )


# Draw available intervals and reading progress.
class Buffer:
    # Initialize this object's state and dependencies.
    def __init__(self, view):
        self.view = view
        self.label = ""
        self.key = None
        self.last = None
        self.stamp = 0
        self.spans = []
        self.offline = False
        self.canvas = c = tk.Canvas(view.right, bg="#102839", height=36, highlightthickness=0)
        c.pack(fill="x", side="bottom", before=view.screen)
        self.view.app.after(180, self.refresh)

    # Upgrade the visible data from the player buffer.
    def refresh(self):
        v = self.view
        if v.stop.is_set():
            return
        if v.book.select() == str(v.page):
            try:
                self.draw()
            except (KeyError, OSError, ValueError, AttributeError):
                self.key = None
        v.app.after(300, self.refresh)

    # Redraw the control using the current layout and theme.
    def draw(self):
        v = self.view
        item = v.current
        c = self.canvas
        w = c.winfo_width()
        obj = getattr(item["p"], "video", None) if item else None
        if item and item["ob"] and not obj:
            with v.player.lock:
                obj = next(
                    (
                        x
                        for x in v.player.videos.values()
                        if x.v["aid"] == item["aid"] and x.v["ob"]["files"] == item["ob"]["files"]
                    ),
                    None,
                )
        self.offline = False
        self.label = ""
        c.delete("all")
        if not obj:
            label = (
                (
                    message_text("buffer.preparing_cloud_access")
                    if v.pending or v.warming
                    else message_text("buffer.click_play_to_load_the_video")
                    if item
                    else message_text("buffer.select_a_segment_to_view_preload_progress")
                )
                if not item or item["ob"]
                else message_text("buffer.local_file_no_network_transfer")
            )
            c.create_text(12, 13, text=label, anchor="w", fill="#b6cfda", font=("Segoe UI", 9))
            return
        if self.key != obj.identity or time.monotonic() - self.stamp > 1 or self.last != obj.bytes:
            self.key = obj.identity
            self.stamp = time.monotonic()
            self.last = obj.bytes
            self.spans = ranges(obj.buffered(), obj.n)
        duration = max(0.001, (item["e"] - item["b"]).total_seconds())
        sec = (v.zero - item["b"]).total_seconds() + v.pos
        frac = max(0, min(1, sec / duration))
        goal = obj.window.blocks(obj.host.cache.limit)
        ahead, loaded = progress(self.spans, obj.n, frac, goal)
        self.offline = not obj.reader.online
        status = (
            message_text("buffer.offline_retrying")
            if self.offline
            else message_text("buffer.last_read", after="  ") + rate(obj.reader.speed)
        )
        label = message_text(
            "buffer.estimated_buffer_mib_file", f"{ahead}", f"{goal}", f"{loaded:.1f}"
        ).replace(".", ",")
        self.label = label + "    " + status
        c.create_text(12, 13, anchor="w", text=label, fill="#e0f4fb", font=("Segoe UI Semibold", 9))
        c.create_text(
            w - 12,
            13,
            anchor="e",
            text=status,
            fill="#ffb05b" if self.offline else "#60e5d3",
            font=("Segoe UI Semibold", 9),
        )

    # Draw advance onto player.
    def overlay(self, c, w, h):
        if self.label:
            c.create_rectangle(w / 2 - 300, h - 79, w / 2 + 300, h - 46, fill="#102839", outline="")
            c.create_text(
                w / 2, h - 63, text=self.label, fill="#95eddf", font=("Segoe UI Semibold", 10)
            )
