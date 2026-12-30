# Estimate pending transfer sizes and completion times.


import json
from datetime import datetime
from functools import lru_cache
from math import ceil
from pathlib import Path

from trisbackup.messages import message_text
from trisbackup.ui.pending import size as normal_size


# Convert data volume to legible units.
def size(n):
    if 0 < n < 1000:
        return f"{ceil(n)} B"
    if 1000 <= n < 100000:
        return f"{ceil(n / 1000)} KB"
    return normal_size(n)


# Reacts the date registered at the source.
@lru_cache(maxsize=30000)
def date(s):
    return datetime.fromisoformat(s)


# Thought how many videos would be prepared with available data.
def estimate(rows, minutes, mb):
    # The date cuts and the gaps close the group as well as with an engine.
    end = day = None
    amount = n = total = 0
    step = mb * 1000000 or minutes * 60
    if step <= 0:
        raise ValueError(message_text("estimates.size_or_duration_must_be_positive"))
    for b, e, weight in rows:
        if b != end or day != b[:10]:
            n += ceil(amount / step)
            amount = 0
        amount += weight if mb else max(0, (date(e) - date(b)).total_seconds())
        total += weight
        end = e
        day = b[:10]
    return n + ceil(amount / step), total


# Computes what remains to be transferred.
def remaining(rows, minutes, mb):
    # To accumulate the number of cuts still outstanding in inverse order.
    n = units = 0
    start = None
    step = mb * 1000000 or minutes * 60
    counts = []
    for b, e, weight in reversed(rows):
        if start != e or start[:10] != b[:10]:
            n += ceil(units / step)
            units = 0
        units += weight if mb else max(0, (date(e) - date(b)).total_seconds())
        start = b
        counts.append(n + ceil(units / step))
    return list(reversed(counts)) + [0]


# Formata the duration of the interval.
def duration(seconds):
    if seconds is None:
        return message_text("estimates.measuring_speed")
    if seconds <= 0:
        return "0 s"
    if seconds < 60:
        return f"≈ {ceil(seconds)} s"
    m = ceil(seconds / 60)
    if m < 60:
        return f"≈ {m} min"
    h, m = divmod(m, 60)
    return f"≈ {h} h {m:02} min"


# Thought how many videos would be prepared with available data.
def videos(num):
    return message_text("estimates.video_count", str(num)) + ("s" if num != 1 else "")


# The Commission considers that the Commission will have an important role to play in this area and that it will have to be more focused and more focused and more focused.
class Progress:
    # Initialize this object's state and dependencies.
    def __init__(self, base):
        self.path = Path(base) / "speeds.json"
        try:
            saved = json.loads(self.path.read_text(encoding="utf8"))
            self.rates = {
                k: v
                for k, v in saved.items()
                if k in ("up", "down") and isinstance(v, (int, float)) and 0 < v < 1e12
            }
        except (OSError, ValueError, AttributeError):
            self.rates = {}
        self.reset()

    # Relays the status of the credit valuation.
    def reset(self):
        self.left = {}
        self.count = {}
        self.names = {}
        self.started = False

    # Calculates remaining time with measured speeds.
    def eta(self, d, u=0):
        if d and not self.rates.get("down") or d + u and not self.rates.get("up"):
            return None
        return max(d / self.rates.get("down", 1), (d + u) / self.rates.get("up", 1))

    # Integrates an event into progress metrics.
    def observe(self, e):
        if "reset" in e or "retry28" in e:
            self.reset()
        if "errors" in e:
            if not e["errors"]:
                self.reset()
            try:
                if self.rates:
                    tmp = self.path.with_suffix(".tmp")
                    tmp.write_text(json.dumps(self.rates), encoding="utf8")
                    tmp.replace(self.path)
            except OSError:
                pass
        if "queue36" in e:
            k = e["queue36"]
            self.count[k] = e["count"]
            self.left[k] = e["size"]
            self.names[k] = e["name"]
            self.started = True
        if "remaining36" in e:
            self.count["down"] = e["remaining36"]
        k = e.get("kind")
        if k in ("down", "up"):
            self.started = True
            self.left[k] = max(0, e["total"] - e.get("bytes29", int(e["total"] * e["pct"] / 100)))
            if not self.left[k]:
                self.count[k] = 0

            if e.get("rate36", 0) > 0 and e.get("elapsed36", 0) > 1 and e["total"] >= 1000000:
                self.rates[k] = e["rate36"]
        if e.get("pair28"):
            self.count["up"] = max(0, self.count.get("up", 0) - 1)

    # Summarize how much data remains to be transferred.
    def text(self):
        d, u = [self.left.get(k, 0) for k in ("down", "up")]
        if not (d or u):
            return ""
        parts = []
        if d:
            parts.append(
                message_text("estimates.sd_card", after=" ")
                + videos(self.count.get("down", 0))
                + " · "
                + size(d)
            )
        if u:
            parts.append(
                message_text("estimates.cloud", after=" ")
                + videos(self.count.get("up", 0))
                + " · "
                + size(u)
            )
        return "    /    ".join(parts) + "    ·    " + duration(self.eta(d, u))

    # Summarize how much data remains to be transferred.
    def manual(self, rows, minutes, mb):
        n, total = estimate(rows, minutes, mb)
        return (
            ("≈ " + videos(n) + "   ·   " + size(total) + "   ·   " + duration(self.eta(total)))
            if n
            else message_text("estimates.no_pending_clips")
        )


# Prepare the details that appear after passing the pointer.
def tooltip(rows, default):
    result = []
    for key, arrow in [("down", "↓"), ("up", "↑")]:
        if key not in rows:
            continue
        r = rows[key]
        name = r["text"].split("    ")[0][:12]
        speed = r.get("speed", 0)
        rate = f" {speed * 8e-6:.1f} Mbps" if speed else ""
        result.append(
            f"{arrow} {name} {min(r['pct'], 99.9):.1f}% {size(r.get('done', 0))}/{size(r.get('total', 0))}{rate}"[
                :55
            ]
        )
    return "\n".join(result) or default
