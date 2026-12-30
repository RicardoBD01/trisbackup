# Display a preview for the selected recording.

import queue
import threading
import time
import tkinter as tk
from collections import OrderedDict
from datetime import timedelta as T

from trisbackup.messages import message_text
from trisbackup.playback import multimedia as multimedia_module
from trisbackup.playback.adaptive import predict
from trisbackup.playback.calendar import clock, offset
from trisbackup.ui.activity import spin


# Loan the miniature corresponding to the current selection.
class Preview:
    # Initialize this object's state and dependencies.
    def __init__(self, v):
        self.v = v
        self.q = queue.Queue()
        self.buf = OrderedDict()
        self.c = tk.Canvas(
            v.page,
            width=164,
            height=121,
            bg="#0b273c",
            bd=0,
            highlightthickness=1,
            highlightbackground="#297397",
        )
        self.current = None
        self.delayed = None
        self.inflight = False
        self.request = None
        self.loading = False
        self.image = None
        self.target = None
        self.rise = 0
        v.timeline.bind("<Motion>", self.hover, add="+")
        v.timeline.bind("<Leave>", lambda e: self.hide(), add="+")
        v.timeline.bind("<ButtonRelease-1>", lambda e: self.hide(), add="+")
        v.app.after(42, self.poll)

    # Hide the face as soon as the face's up.
    def hide(self):
        if self.delayed:
            self.v.app.after_cancel(self.delayed)
            self.delayed = None
        self.c.place_forget()
        self.current = self.request = None
        self.loading = False
        self.image = None

    # Updating your preview under your pointer.
    def hover(self, e, at=None):
        v = self.v
        if not getattr(v, "scale", 0):
            return
        t = max(0, min(86399, int(v.left + e.x / v.scale if at is None else at)))
        clip = next((x for x in v.clips if x["l"] <= t < x["r"]), None)
        target = (v.account.get(), v.camera.get(), v.day, t)
        x = v.timeline.winfo_rootx() - v.page.winfo_rootx() + e.x
        y = v.timeline.winfo_rooty() - v.page.winfo_rooty()
        if self.current is None:
            self.rise = 10
        self.base_y = y - 123
        self.c.place(x=max(2, min(x - 82, v.page.winfo_width() - 168)), y=self.base_y + self.rise)
        tk.Misc.lift(self.c)
        if target == self.current:
            return
        self.hide_pending()
        self.target = predict(self.current, target, clip)
        self.clip = clip
        self.current = target
        self.c.delete("all")
        self.image = None
        alarm = any(l <= t < r for l, r in v.eventlist)
        self.c.create_text(
            82,
            105,
            text=("●   " if alarm else "") + clock(t),
            fill="#ff8a77" if alarm else "#e0f6ff",
            font=("Segoe UI Semibold", 10),
        )
        if not clip:
            self.message(message_text("calendar.not_backed_up"))
            return
        if target in self.buf:
            self.paint(self.buf[target])
            return
        self.loading = True
        self.delayed = v.app.after(185, lambda: self.start(target, clip, v.zero + T(seconds=t)))

    # Cancel the preview that was stopped being selected.
    def hide_pending(self):
        if self.delayed:
            self.v.app.after_cancel(self.delayed)
        self.delayed = self.request = None
        self.loading = False

    # Starts the operation of the video's preview.
    def start(self, target, clip, when):
        self.delayed = None
        if self.current != target:
            return
        self.request = (target, clip, when)
        self.issue()

    # Requests the most recent miniature.
    def issue(self):
        if self.inflight or not self.request:
            return
        target, clip, when = self.request
        self.request = None
        self.inflight = True
        owner = self.current
        at = offset(clip, when)

        # Run the task in a background thread.
        def worker():
            buf = None
            try:
                p = clip["p"] or self.v.player.prepare(clip).url
                if self.current == owner:
                    buf = multimedia_module.thumbnail(p, at)
            except Exception:
                pass
            self.q.put((target, buf))

        threading.Thread(target=worker, daemon=True).start()

    # Reg the result of the miniature reading.
    def message(self, s):
        self.loading = False
        self.c.delete("spin")
        self.c.create_text(82, 43, text=s, fill="#bacfde", font=("Segoe UI", 10))

    # Refreshes the current data from the preview of the video on screen.
    def paint(self, buf):
        self.loading = False
        self.c.delete("spin")
        self.image = tk.PhotoImage(data=b"P6\n128 72\n255\n" + buf, format="PPM")
        self.c.create_image(82, 45, image=self.image)
        if self.target and self.target not in self.buf and not self.v.pending:
            target = self.target
            clip = self.clip
            owner = self.current

            # Advance the data from the following position.
            def preload():
                self.delayed = None
                if self.current != owner or self.inflight or self.v.warming or self.v.meter.offline:
                    return
                if (
                    self.v.playing
                    and getattr(self.v, "waiting", False)
                    and time.monotonic() - self.v.last_frame > 0.35
                ):
                    return
                self.request = (target, clip, self.v.zero + T(seconds=target[-1]))
                self.issue()

            self.delayed = self.v.app.after(420, preload)

    # Advance the lively activity indicator.
    def animate(self, n):
        if self.current and self.rise:
            self.rise //= 2
            self.c.place_configure(y=self.base_y + self.rise)
        if self.loading:
            spin(self.c, 82, 44, 13, n)

    # Processes available results without blocking the interface.
    def poll(self):
        while not self.q.empty():
            target, buf = self.q.get()
            self.inflight = False
            if self.current == target:
                if buf and len(buf) == 27648:
                    self.buf[target] = buf
                    if len(self.buf) > 24:
                        self.buf.popitem(last=False)
                    self.paint(buf)
                else:
                    self.message(message_text("preview.no_preview"))
            elif self.current and target == self.target and buf and len(buf) == 27648:
                self.buf[target] = buf
                if len(self.buf) > 24:
                    self.buf.popitem(last=False)
            self.issue()
        self.v.app.after(42, self.poll)
