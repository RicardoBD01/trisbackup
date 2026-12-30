# Exercise audio behavior in an isolated test environment.


import queue
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from trisbackup.cameras.live import FF
from trisbackup.playback.clock import Sync
from trisbackup.playback.multimedia import stream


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
        for rate in (0.5, 1, 2, 4, 8):
            run(p, rate)
