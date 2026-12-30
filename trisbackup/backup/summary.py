# Report the current video block and pending recording time.

from datetime import datetime
from math import ceil, isfinite

from trisbackup.messages import message_text
from trisbackup.ui.transfers import percent


# Expand the name of the recap for the recap.
def short(name):
    return name if len(name) <= 28 else name[:26] + "…"


# Calculates the time interval covered.
def span(start, end):
    try:
        b = datetime.fromisoformat(start)
        e = datetime.fromisoformat(end)
    except (ValueError, TypeError):
        return ""
    if e <= b:
        return ""
    fmt = "%H:%M:%S" if b.second or e.second else "%H:%M"
    return (
        b.strftime("%d/%m  " + fmt)
        + "–"
        + e.strftime(("" if b.date() == e.date() else "%d/%m  ") + fmt)
    )


# Convert data volume to legible units.
def volume(n, total):
    scale, dec, unit = (
        (1e9, 2, "GB")
        if total >= 1e9
        else (1e6, 1, "MB")
        if total >= 1e6
        else (1e3, 1, "KB")
        if total >= 1000
        else (1, 0, "B")
    )
    if 0 < n < scale * 0.05 and dec == 1:
        return message_text("summary.of_e9f2f4", f"{total / scale:.1f}", f"{unit}").replace(
            ".", ","
        )
    return message_text(
        "summary.of", f"{n / scale:.{dec}f}", f"{total / scale:.{dec}f}", f"{unit}"
    ).replace(".", ",")


# Computes what remains to be transferred.
def remaining(done, total, speed):
    if not (isfinite(speed) and speed > 0 and 0 < done < total):
        return ""
    sec = ceil((total - done) / speed)
    h, rest = divmod(sec, 3600)
    m, s = divmod(rest, 60)
    t = f"{h} h {m:02} min" if h else f"{m} min {s:02} s" if m else f"{s} s"
    return message_text("summary.remaining", after=" ") + t


# Builds an information row from the activity report.
def line(kind, row, dual=False):
    down = kind == "down"
    camera = short(row.get("camera", ""))
    target = short(row.get("account54", ""))
    label = (
        (message_text("summary.download") if down else message_text("summary.upload"))
        if dual
        else ""
    )
    if down:
        identity = camera
    else:
        identity = " → ".join(x for x in [camera, target] if x)
    what = (
        (message_text("engine.motion") if down else message_text("summary.motion_index"))
        if row.get("index54")
        else message_text("summary.video")
    )
    period = span(row.get("begin54"), row.get("end54"))
    head = "   ·   ".join(
        x for x in (label, identity, what + "  " + period if period else what) if x
    )
    n, total = row.get("done", 0), row["total"]
    pct = row["pct"]
    speed = row.get("speed", 0)
    phase = row.get("phase", "")
    if phase:
        status = (
            message_text("summary.verifying")
            if phase.startswith(
                (message_text("summary.verifying"), message_text("summary.verified_file"))
            )
            else message_text("summary.waiting")
        )
    elif pct >= 99.9 and not down:
        status = message_text("summary.waiting_for_confirmation")
    elif speed > 0 and isfinite(speed):
        status = f"{speed * 8 / 1e6:.2f} Mbps".replace(".", ",")
        elapsed = row.get("elapsed55")
        eta = remaining(n, total, speed) if elapsed is None or elapsed >= 1.5 else ""
        if eta:
            status += "   ·   " + eta
    elif not down and n >= total:
        status = message_text("summary.waiting_for_confirmation")
    else:
        status = message_text("summary.calculating_speed")
    # The application's accountants are the file set.
    progress = percent(pct) + (
        message_text("summary.of_batch", before=" ") if row.get("batch54") else ""
    )
    return head + "\n" + "   ·   ".join([progress, volume(min(n, total), total), status])


# Summarize the status of the activity summary to show to the user.
def describe(rows):
    return "\n".join(line(k, rows[k], len(rows) > 1) for k in ("down", "up") if k in rows)
