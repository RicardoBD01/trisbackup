# Derive user-facing status from backup activity.


import json
import sqlite3
import time
from contextlib import closing
from datetime import datetime

from trisbackup.messages import message_text


# Convert data volume to legible units.
def size(n):
    if n < 1000:
        return f"{n} B"
    if n < 1_000_000:
        return f"{n / 1000:.2f} KB"
    return f"{n / 1e6:.2f} MB"


# Formata the duration of the interval.
def duration(s):
    m, s = divmod(max(0, int(s)), 60)
    return f"{m} min {s:02} s" if s else f"{m} min"


# Calculates the advance of the recording block.
def block_info(name, start, end, minutes):
    seconds = int((end - start).total_seconds())
    if seconds <= 0:
        return None
    target = minutes * 60
    return (name, seconds, target)


# Summarize the status of backup status to show to the user.
def description(block):
    name, done, target = block
    if done >= target:
        return message_text("state.finishing_the_block_at_the_next_video", f"{name}")
    return message_text(
        "state.of_saved_locally_remaining_of_recording",
        f"{name[:24]}",
        f"{duration(done)}",
        f"{duration(target)}",
        f"{duration(target - done)}",
    )


# Find the most recent record.
def latest(base, accounts, cams):

    db = base / "cloud.sqlite"
    if not db.is_file():
        return ""
    names = {(c.get("account"), c["id"]): c["name"] for c in cams if not c.get("detached")}
    labels = {a["id"]: a["alias"] for a in accounts}
    best = None
    try:
        with closing(
            sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.15)
        ) as cx:
            for aid, key, raw in cx.execute("SELECT account,code,data FROM catalog"):
                name = names.get((aid, key.split("/")[0]))
                if not name or aid not in labels:
                    continue
                try:
                    x = json.loads(raw)
                    files = x["files"]
                    if len(files) != 2 or not all(
                        f.get("rid") and not f.get("attempt") for f in files
                    ):
                        continue
                    if {f["path"].lower().rsplit(".", 1)[-1] for f in files} != {"mp4", "csv"}:
                        continue
                    stamp = x.get("verified29")
                    when = datetime.fromisoformat(stamp or x["end"])
                    entry = (bool(stamp), when, name, labels[aid])
                    if best is None or entry > best:
                        best = entry
                except (ValueError, TypeError, KeyError, AttributeError):
                    continue
    except sqlite3.Error:
        return ""
    if not best:
        return ""
    exact, when, name, label = best
    return (
        f"{name[:24]} → {label[:24]}  ·  "
        + ("" if exact else message_text("home.end_of_video", after=" "))
        + when.strftime("%d/%m/%Y %H:%M:%S")
    )


# Updating visible progress from data received.
class Confirmed:
    # The bar, ring and figures have to show the same progress event.
    # Initialize this object's state and dependencies.
    def __init__(self, draw):
        self.draw = draw
        self.value = 0

    # Apply the new status of backup.
    def set(self, target):
        self.value = target
        self.draw(target)


# Updating visible progress from data received.
class Smooth:
    # Initialize this object's state and dependencies.
    def __init__(self, widget, draw):
        self.widget = widget
        self.draw = draw
        self.value = 0
        self.job = None

    # Apply the new status of backup.
    def set(self, target):
        if self.job is not None:
            self.widget.after_cancel(self.job)
            self.job = None
        origin = self.value
        if target <= origin or target >= 100:
            self.value = target
            self.draw(target)
            return
        start = time.monotonic()

        # Displays the next step of animation.
        def frame():
            self.job = None
            t = min(1, (time.monotonic() - start) / 0.65)
            self.value = target if t == 1 else origin + (target - origin) * t * (2 - t)
            self.draw(self.value)
            if t < 1:
                self.job = self.widget.after(25, frame)

        frame()
