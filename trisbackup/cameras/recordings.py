# Associate camera events with recording intervals.
import ctypes as C
import time
from datetime import datetime as D

from trisbackup.messages import message_text

I = C.c_int
P = C.c_void_p
S = C.c_char_p


# Refreshes a file returned by the camera index.
class Record(C.Structure):
    _fields_ = [
        ("ch", I),
        ("size", I),
        ("name", C.c_char * 108),
        ("begin", I * 8),
        ("end", I * 8),
        ("window", P),
        ("stream", I),
    ]


# Reacts the date registered at the source.
def date(t):
    return D(*t[:3], *t[4:7])


# Convert a camera record to local structure.
def entry(r):
    name = r.name.decode("ascii")
    if not name or r.ch != 0 or r.stream or r.size <= 0 or r.size >= 524288 or r.window:
        raise ValueError(message_text("recordings.incompatible_sd_entry"))
    return dict(
        FileName=name,
        FileLength=hex(r.size),
        BeginTime=str(date(r.begin)),
        EndTime=str(date(r.end)),
    )


# Check the requested interval logs.
def query(api, h, b, e):
    info = (I * 128)(0, 0, *b.timetuple()[:6], *e.timetuple()[:6])
    records = (Record * 256)()
    count = I()
    rc = api["FindFile"](h, info, records, 64, C.byref(count), 20000)
    if rc < 0 or not 0 <= count.value <= 64:
        raise ConnectionError(
            message_text("recordings.index_error", after=" ") + str(api["GetLastError"]())
        )
    return [(entry(r), r) for r in records[: count.value]]


# Download the select recording to the requested destination.
def download(api, h, rec, target):
    size = rec.size * 1024
    handle = api["GetFileByName"](h, C.byref(rec), str(target).encode("mbcs"), None, 0, None)
    if handle == 0:
        raise ConnectionError(
            message_text("recordings.download_failed", after=" ") + str(api["GetLastError"]())
        )
    try:
        stamp = time.monotonic()
        last = 0
        while True:
            time.sleep(0.25)
            pos = api["GetDownloadPos"](handle)
            done = target.stat().st_size if target.is_file() else 0
            if done > size:
                raise ValueError(message_text("recordings.file_larger_than_expected"))
            if done == size or pos >= 100:
                break
            if done > last:
                last = done
                stamp = time.monotonic()
            if pos < 0 or time.monotonic() - stamp > 45:
                raise ConnectionError(message_text("recordings.download_interrupted"))
    finally:
        api["StopGetFile"](handle)
    if not target.is_file() or target.stat().st_size != size:
        raise ConnectionError(message_text("recordings.incomplete_file"))
