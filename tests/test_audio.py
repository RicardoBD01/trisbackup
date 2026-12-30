# Exercise audio behavior in an isolated test environment.


import ctypes as ct
import queue
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import Mock, patch

from trisbackup.cameras.live import FF
from trisbackup.playback.clock import Sync
from trisbackup.playback.multimedia import stream


# Model only WinMM buffer completion on workers without audio hardware.
# FFmpeg still decodes real video and PCM, and Sync drives the playback clock.
class SimulatedOutput:
    # Track queued PCM buffers and their completion times.
    def __init__(self):
        self.pending = []
        self.end = 0.0

    # Accept the same format used by the real output device.
    def waveOutOpen(self, handle, device, fmt, *args):
        return 0

    # The caller owns the buffer for the entire playback interval.
    def waveOutPrepareHeader(self, *args):
        return 0

    # Queue mono 16-bit PCM at 16 kHz.
    def waveOutWrite(self, handle, pointer, size):
        header = pointer._obj
        self.end = max(self.end, time.monotonic()) + header.length / 32000
        self.pending.append((self.end, header))
        return 0

    # Exercise the clock's fallback to the number of completed samples.
    def waveOutGetPosition(self, *args):
        while self.pending and self.pending[0][0] <= time.monotonic():
            _, header = self.pending.pop(0)
            header.flags |= 1
        return 1

    # Release simulated buffers when playback stops.
    def waveOutReset(self, handle):
        self.pending.clear()
        return 0

    waveOutClose = waveOutReset
    waveOutUnprepareHeader = waveOutPrepareHeader


# Verify that an unavailable audio device releases video playback.
def unavailable(path):
    device = Mock()
    device.waveOutOpen.return_value = 1
    notices = []
    with patch.object(ct.windll, "winmm", device):
        audio = Sync(threading.Event(), notices.append, True).start(path, 1, 1)
        audio.worker.join(4)
        assert audio.finished and audio.error and not audio.device
        assert audio.due(1) and notices
        device.waveOutWrite.assert_not_called()


# Run the audio test operation and report its result.
def run(p, rate):
    q = queue.Queue(3)
    stop = threading.Event()
    t = time.monotonic()
    th = threading.Thread(target=stream, args=(p, 1.0, rate, 320, 180, stop, q, True), daemon=True)
    th.start()
    audio = Sync(stop, lambda s: None, True).start(p, 1.0, rate)
    n = 0
    error = 0
    first = None
    position = 0.0
    try:
        while n == 0 or position < 1 + rate * 2.5:
            f = q.get(timeout=10)
            assert not isinstance(f, str), f
            target, position, _ = f
            while not audio.due(target):
                assert time.monotonic() - t < 12
                time.sleep(0.004)
            if first is None:
                first = time.monotonic()
            audio.present(target)
            n += 1
            error = max(error, abs(target - audio.played))
        print(rate, n, audio.nonzero, round(error, 3))
        assert (
            audio.device
            and not audio.error
            and audio.nonzero
            and error < 0.15
            and 2.3 < time.monotonic() - first < 3.3
        )
    finally:
        stop.set()
        th.join(4)
        audio.worker.join(4)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "signal.mp4"
        subprocess.run(
            [
                FF,
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc=size=160x90:rate=12:duration=25",
                "-f",
                "lavfi",
                "-i",
                "anoisesrc=duration=25:sample_rate=8000:amplitude=0.01",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                str(p),
            ],
            check=True,
            creationflags=0x08000000,
        )
        unavailable(p)
        devices = ct.windll.winmm.waveOutGetNumDevs()
        print("WinMM output devices", devices)
        for rate in (0.5, 1, 2, 4, 8):
            with patch.object(ct.windll, "winmm", SimulatedOutput()):
                run(p, rate)
            if devices:
                run(p, rate)
