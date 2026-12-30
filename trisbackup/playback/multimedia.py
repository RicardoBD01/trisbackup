# Resolve media tools and inspect audio and video streams.

import contextlib
import ctypes as ct
import functools
import queue
import re
import subprocess
import tempfile
from pathlib import Path

from trisbackup.cameras.live import FF
from trisbackup.messages import message_text


# Start FFmPeg with necessary channels.
def spawn(args):
    return subprocess.Popen(
        [FF, "-nostdin", "-hide_banner", "-loglevel", "error", *map(str, args)],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        creationflags=0x08000000,
    )


# Consultation resolution, length and file clues.
@functools.lru_cache(maxsize=96)
def metadata(p):
    raw = subprocess.run(
        [FF, "-hide_banner", "-i", str(p)],
        capture_output=True,
        creationflags=0x08000000,
        timeout=45,
    ).stderr.decode(errors="replace")
    m = re.search(r"(\d+(?:\.\d+)?) fps", raw)
    return (min(60, float(m[1])) if m else 12), "Audio:" in raw


# Decods available video data.
def decode(p, at, rate, w, h, still=False, dual=False):
    fps = metadata(p)[0]
    speed = min(30, (12 if dual else fps) * rate)
    vf = f"setpts=(PTS-STARTPTS)/{rate},fps={speed},scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2"
    return spawn(
        [
            "-threads",
            3,
            "-ss",
            f"{at:.4f}",
            "-i",
            p,
            "-an",
            "-vf",
            vf,
            *(["-frames:v", 1] if still else []),
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "pipe:1",
        ]
    ), speed


# Stops FFmPeg's process and looks forward to its release.
def finish(p):
    if p and p.poll() is None:
        with contextlib.suppress(OSError):
            p.kill()
    if p:
        p.wait()
        with contextlib.suppress(OSError):
            p.stdout.close()


# Extract a frame for the preview.
def thumbnail(p, at):
    proc, _ = decode(p, at, 1, 128, 72, True)
    try:
        return proc.communicate(timeout=45)[0]
    finally:
        finish(proc)


# Save the select range at the chosen destination.
def export(p, dest, at, end=None):
    dest = Path(dest)
    if dest.exists():
        raise ValueError(message_text("multimedia.file_already_exists_choose_another_name"))
    if end is not None and not 0 <= at < end:
        raise ValueError(message_text("multimedia.check_the_interval"))
    with tempfile.TemporaryDirectory(dir=dest.parent) as td:
        tmp = Path(td) / ("clip.mp4" if end is not None else "image.png")
        args = ["-ss", f"{at:.5f}", "-i", p, "-map", "0:v:0", "-map_chapters", "-1"]
        if end is None:
            args += ["-frames:v", 1]
        else:
            args += [
                "-t",
                f"{end - at:.5f}",
                "-map",
                "0:a:0?",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                18,
                "-c:a",
                "aac",
                "-ar",
                48000,
                "-movflags",
                "+faststart",
            ]
        proc = spawn(args + [tmp])
        proc.communicate()
        if proc.returncode or not tmp.is_file() or not tmp.stat().st_size:
            raise ValueError(message_text("multimedia.could_not_save_check_ffmpeg_and_free"))
        tmp.rename(dest)


# Describes the audio structure that Windows expects.
class Wave(ct.Structure):
    _fields_ = [
        ("fmt", ct.c_ushort),
        ("channels", ct.c_ushort),
        ("rate", ct.c_uint32),
        ("bytes", ct.c_uint32),
        ("align", ct.c_ushort),
        ("bits", ct.c_ushort),
        ("extra", ct.c_ushort),
    ]


# Describes the audio structure that Windows expects.
class Header(ct.Structure):
    _fields_ = [
        ("data", ct.c_void_p),
        ("length", ct.c_uint32),
        ("recorded", ct.c_uint32),
        ("user", ct.c_size_t),
        ("flags", ct.c_uint32),
        ("loops", ct.c_uint32),
        ("next", ct.c_void_p),
        ("reserved", ct.c_size_t),
    ]


# Deliver data as a playback.
def stream(p, at, rate, w, h, stop, q, play, dual=False):
    # Deliver the frame to the tail as long as the playback remains activated.
    def put(val):
        while not stop.is_set():
            try:
                q.put(val, timeout=0.1)
                return
            except queue.Full:
                pass

    proc = None
    i = 0
    try:
        proc, fps = decode(p, at, rate, w, h, not play, dual)
        while not stop.is_set():
            data = proc.stdout.read(w * h * 3)
            if len(data) != w * h * 3:
                break
            put((i / fps, at + i * rate / fps, data))
            i += 1
            if not play:
                break
    except Exception:
        pass
    finally:
        finish(proc)
        put("end" if i else "error")
