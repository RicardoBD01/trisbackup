# Coordinate playback timing.


import ctypes as ct
import threading

from trisbackup.messages import message_text
from trisbackup.playback.multimedia import Header, Wave, finish, spawn


# Refreshes the position of the audio device.
class Position(ct.Structure):
    _fields_ = [("mode", ct.c_uint32), ("value", ct.c_uint32), ("reserved", ct.c_uint32)]


# a sync for audio and video.
class Sync:
    # Initialize this object's state and dependencies.
    def __init__(self, stop, notify, silent=False):
        self.stop = stop
        self.notify = notify
        self.silent = silent
        self.video = -1.0
        self.played = 0.0
        self.samples = 0
        self.nonzero = 0
        self.finished = False
        self.ready = False
        self.error = False
        self.draining = False
        self.device = False

    # Starts the operation of the audio watch.
    def start(self, p, at, rate):
        self.worker = threading.Thread(target=self.run, args=(p, at, rate), daemon=True)
        self.worker.start()
        return self

    # Adjust the presentation of each image to the audio clock.
    def due(self, target):
        if self.finished:
            return True
        if not self.ready:
            return False
        return target <= self.played + 0.008

    # Adjust the presentation of each image to the audio clock.
    def present(self, seconds):
        self.video = seconds

    # Runs the operation of the audio watch and communicates its result.
    def run(self, p, at, rate):
        win = ct.windll.winmm
        handle = ct.c_void_p()
        fmt = Wave(1, 1, 16000, 32000, 2, 16, 0)
        active = []
        proc = None
        completed = 0

        # Updating the visible data from the audio watch.
        def update():
            nonlocal completed
            while active and active[0][0].flags & 1:
                h, data = active.pop(0)
                completed += h.length // 2
                win.waveOutUnprepareHeader(handle, ct.byref(h), ct.sizeof(h))
            pos = Position(2, 0, 0)
            sample = completed
            if not win.waveOutGetPosition(handle, ct.byref(pos), ct.sizeof(pos)):
                sample = max(
                    completed,
                    {1: pos.value * 16, 2: pos.value, 4: pos.value // 2}.get(pos.mode, completed),
                )
            self.played = max(self.played, min(self.samples, sample) / 16000)

        try:
            if win.waveOutOpen(ct.byref(handle), -1, ct.byref(fmt), 0, 0, 0):
                raise OSError()
            self.device = True
            tempo = {
                0.5: "atempo=0.5",
                1: "anull",
                2: "atempo=2",
                4: "atempo=2,atempo=2",
                8: "atempo=2,atempo=2,atempo=2",
            }[rate]
            proc = spawn(
                [
                    "-ss",
                    at,
                    "-i",
                    p,
                    "-vn",
                    "-af",
                    "aresample=16000:async=1000:first_pts=0," + tempo,
                    "-ar",
                    16000,
                    "-ac",
                    1,
                    "-f",
                    "s16le",
                    "pipe:1",
                ]
            )
            while not self.stop.is_set():
                buf = proc.stdout.read(1280)
                if not buf:
                    break
                if not self.ready:
                    self.ready = True
                    self.notify(message_text("clock.audio_in_sync"))
                while not self.stop.is_set():
                    update()
                    if len(active) < 5 and (
                        self.draining or self.samples / 16000 < self.video + 0.20
                    ):
                        break
                    self.stop.wait(0.005)
                if self.stop.is_set():
                    return
                if self.silent:
                    self.nonzero += int(any(buf))
                    buf = bytes(len(buf))
                data = ct.create_string_buffer(buf)
                h = Header(ct.addressof(data), len(buf))
                if win.waveOutPrepareHeader(handle, ct.byref(h), ct.sizeof(h)):
                    raise OSError()
                active.append((h, data))
                if win.waveOutWrite(handle, ct.byref(h), ct.sizeof(h)):
                    raise OSError()
                self.samples += len(buf) // 2
            while active and not self.stop.wait(0.006):
                update()
            if not self.stop.is_set() and (not self.samples or proc.wait() != 0):
                raise OSError()
        except Exception:
            if not self.stop.is_set():
                self.error = True
                self.notify(message_text("clock.audio_unavailable"))
        finally:
            self.finished = True
            if self.device:
                win.waveOutReset(handle)
                for h, _ in active:
                    win.waveOutUnprepareHeader(handle, ct.byref(h), ct.sizeof(h))
                win.waveOutClose(handle)
            finish(proc)
