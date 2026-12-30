# Coordinate simultaneous playback sessions.

import queue
import threading
import time
import tkinter as tk
from datetime import timedelta as T

from trisbackup.messages import message_text
from trisbackup.playback import multimedia as multimedia_module
from trisbackup.playback.calendar import clock, offset


# Combines sign cancellation of a playback.
class Cancel:
    # Initialize this object's state and dependencies.
    def __init__(self, parent):
        self.parent = parent
        self.local = False

    # Check the cancellation sign.
    def is_set(self):
        return self.local or self.parent.is_set()


# The operation of simultaneous playback begins.
def start(view, panes, when, w, h, stop, Sync):
    a = view
    rate = a.rate
    fps = min(30, 12 * rate)
    initial = (when - a.zero).total_seconds()

    # Keeps the decoder independent from a view.
    class Lane:
        # Initialize this object's state and dependencies.
        def __init__(self, i, x):
            self.i = i
            self.x = x
            self.last = -1
            self.failures = 0
            self.lost = False
            self.count = 0
            self.launch(0)

        # The operation of simultaneous playback begins.
        def launch(self, t):
            self.base = t
            self.q = queue.Queue(8)
            self.stop = Cancel(stop)
            self.next = None
            self.ended = False
            self.attempt = time.monotonic()
            at = offset(self.x, when + T(seconds=t * rate))
            threading.Thread(
                target=multimedia_module.stream,
                args=(self.x["p"], at, rate, w, h, self.stop, self.q, True, True),
                daemon=True,
            ).start()

        # Read the data required by simultaneous playback.
        def read(self, t):
            result = None
            for _ in range(8):
                if self.next is None:
                    try:
                        self.next = self.q.get_nowait()
                    except queue.Empty:
                        break
                if isinstance(self.next, str):
                    if not self.ended:
                        self.retry = time.monotonic() + min(10, 1 << min(3, self.failures))
                    self.ended = True
                    break
                ts = self.base + self.next[0]
                if ts > t + 0.0001:
                    break
                if ts >= t - 0.0001:
                    result = self.next[2]
                self.next = None
            return result

        # Displays an overview of playback simultaneously with available data.
        def show(self, t, data):
            if self.lost:
                a.tasks.put(("notice", message_text("simultaneous.view_restored", f"{self.i + 1}")))
            self.last = t
            self.lost = False
            self.failures = 0
            self.count += 1
            pic = tk.PhotoImage(data=f"P6\n{w} {h}\n255\n".encode() + data, format="PPM")
            if not self.i:
                a.pic = pic
            else:
                a.tiles[self.i] = pic
                if self.i == 1:
                    a.extra = pic

        # Check the conditions necessary for simultaneous playback.
        def check(self, t, now):
            if self.last >= 0 and t - self.last < 0.45 and not self.ended:
                return
            if not self.lost:
                self.lost = True
                a.tasks.put(("notice", message_text("simultaneous.view_waiting", f"{self.i + 1}")))
            if self.ended and now >= self.retry:
                self.stop.local = True
                self.failures += 1
                self.launch(t)

    lanes = a.lanes = [Lane(i, x) for i, x in enumerate(panes)]
    wall = None
    tick = 0
    waiting = None
    audio = None
    audio_base = 0

    # Updates the visible data from simultaneous playback.
    def update():
        nonlocal wall, tick, waiting, audio, audio_base
        if stop.is_set():
            return
        now = time.monotonic()
        t = tick / fps
        if wall is not None and now < wall + t - 0.002:
            a.app.after(max(1, int(1000 * (wall + t - now))), update)
            return
        pos = initial + t * rate
        if pos >= panes[0]["r"] or (a.motion_end and a.zero + T(seconds=pos) >= a.motion_end):
            a.advance(panes[0])
            return
        if any(a.zero + T(seconds=pos) >= x["e"] for x in panes[1:]):
            a.seek(pos, True)
            return
        for lane in lanes:
            if getattr(lane, "ready", None) is None:
                lane.ready = lane.read(t)
        ready = [l for l in lanes if l.ready is not None]
        if len(ready) < len(lanes):
            if waiting is None:
                waiting = now
            if (
                not ready
                or now - waiting < (0.8 if wall is None else 0.015)
                and any(not l.lost and l.ready is None for l in lanes)
            ):
                for l in lanes:
                    if l.ended or (not ready and now - waiting > 0.8):
                        l.check(t, now)
                a.app.after(6, update)
                return
        if wall is None or now - wall - t > 0.24:
            wall = now - t
        waiting = None
        for l in lanes:
            if l.ready is None:
                l.check(t, now)
            else:
                l.show(t, l.ready)
                l.ready = None
        if audio and (lanes[0].lost or (audio.ready and t - audio_base - audio.played > 0.6)):
            audio.stop.set()
            audio = None
        if not a.mute and not lanes[0].lost:
            if not audio:
                audio_base = t
                gen = a.generation
                audio = a.av = Sync(threading.Event(), lambda s: a.tasks.put(("audio", (gen, s))))
                a.mosaic_audio = audio
                audio.start(panes[0]["p"], offset(panes[0], when + T(seconds=t * rate)), rate)
            audio.present(t - audio_base)
        a.pos = pos
        a.frame_skew = max(l.last for l in lanes) - min(l.last for l in lanes)
        a.last_frame = now
        a.waiting = True
        a.time.set(clock(pos))
        a.paint()
        a.draw_frame()
        tick += 1
        a.app.after(2, update)

    a.app.after(12, update)
