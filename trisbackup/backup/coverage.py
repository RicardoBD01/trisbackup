# Measure recorded time and gaps using the camera clock.

import hashlib
import json
import re
import tkinter as tk
from collections import defaultdict
from datetime import datetime as D
from datetime import timedelta as T
from pathlib import Path
from tkinter import ttk

from trisbackup.messages import message_text


# Reacts the date registered at the source.
def parse(text):
    if not text.startswith(
        (
            message_text("coverage.gap_in_sd_card_index", after=" "),
            message_text("coverage.gap", after=" "),
        )
    ):
        return
    try:
        b, e = text.split(" · ", 1)[1].split(" / ")
        if D.fromisoformat(b) < D.fromisoformat(e):
            return b, e
    except ValueError:
        pass


# Summarize the status of the record cover to show to the user.
def describe(name, key):
    _, b, e = key
    n = int((D.fromisoformat(e) - D.fromisoformat(b)).total_seconds())
    label = (
        message_text("coverage.brief_gap") if n <= 2 else message_text("coverage.gap_on_sd_card")
    )
    return message_text("coverage.of", f"{name}", f"{label}", f"{span(n)}", f"{b}", after=" ") + (
        e[11:] if b[:10] == e[:10] else e
    )


# Compare cover with last been saved.
def changes(base, gaps, errors, full):
    # Do not save connection information from the alert index.
    # Calculates the print to compare contents.
    def digest(v):
        return hashlib.sha256(json.dumps(v, sort_keys=True).encode()).hexdigest()

    p = Path(base) / "coverage.json"
    try:
        data = json.loads(p.read_text(encoding="utf8"))
        seen = dict.fromkeys(data["cuts"])
        active = set(data["errors"])
    except (OSError, TypeError, ValueError, KeyError):
        seen = {}
        active = set()
    fresh = []
    new = []
    for key in gaps:
        h = digest(key)
        if h not in seen:
            fresh.append(key)
            seen[h] = 1
    current = set()
    for error in errors:
        h = digest(error)
        if h not in active and h not in current:
            new.append(error)
        current.add(h)
    if not full:
        current.update(active)
    try:
        t = p.with_suffix(".tmp")
        t.write_text(
            json.dumps(dict(cuts=list(seen)[-5000:], errors=sorted(current))), encoding="utf8"
        )
        t.replace(p)
    except OSError:
        pass
    return fresh, new


# Calculates the time interval covered.
def span(n):
    h, s = divmod(int(n), 3600)
    m, s = divmod(s, 60)
    return " ".join(
        v
        for v in [
            f"{h} h" if h else "",
            f"{m} min" if m else "",
            f"{s} s" if s or not (h or m) else "",
        ]
        if v
    )


# Unite contiguous or overlap intervals.
def merge(rows):
    out = []
    for b, e in sorted(rows):
        if e <= b:
            continue
        if out and b <= out[-1][1]:
            out[-1] = (out[-1][0], max(e, out[-1][1]))
        else:
            out.append((b, e))
    return out


# Add the duration covered by the intervals.
def length(rows):
    return sum(e - b for b, e in rows)


# Computes what remains to be transferred.
def remaining56(gaps, verified):
    # To subtract the actual cover without changing the original card index.
    result = []
    cursor = 0
    ordered = merge(verified)
    for b, e in merge(gaps):
        while cursor < len(ordered) and ordered[cursor][1] <= b:
            cursor += 1
        pos = cursor
        while pos < len(ordered) and ordered[pos][0] < e:
            l, r = ordered[pos]
            if b < l:
                result.append((b, l))
            b = max(b, r)
            if b >= e:
                break
            pos += 1
        if b < e:
            result.append((b, e))
    return result


# Calculates the cover of available copies.
def measure(data):
    cloud, local, gaps = [merge(x) for x in data]
    gaps = remaining56(gaps, cloud)
    known = merge(cloud + local + gaps)
    if not known:
        return None
    b, e = known[0][0], known[-1][1]
    return dict(
        b=b,
        e=e,
        cloud=cloud,
        local=local,
        gaps=gaps,
        covered=length(cloud),
        pending=length(merge(local + cloud)) - length(cloud),
        pct=100 * length(cloud) / (e - b),
    )


# Reforms the saved status of the record cover.
def load(base, profiles, query):
    indexed = defaultdict(list)
    for a, k, v in query(base / "cloud.sqlite", "SELECT account,code,data FROM catalog"):
        x = json.loads(v)
        files = x.get("files", [])
        if (
            len(files) != 2
            or not all(f.get("rid") and not f.get("attempt") for f in files)
            or {Path(f["path"]).suffix for f in files} != {".mp4", ".csv"}
        ):
            continue
        m = re.search(r"/(\d{4}-\d\d-\d\d)/(\d{6})_", "/" + files[0]["path"])
        if not m:
            continue
        day, t = m.groups()
        indexed[a, k.split("/")[0]].append(
            (day + " " + t[:2] + ":" + t[2:4] + ":" + t[4:], x["end"])
        )
    out = {}
    for c in profiles:
        db = Path(c["dir"]) / "history.sqlite"
        days = defaultdict(lambda: [[], [], []])
        tables = {r[0] for r in query(db, "select name from sqlite_master where type='table'")}
        for i, rows in enumerate(
            [indexed[c.get("account"), c["id"]]]
            + [
                query(db, "select b,e from " + name) if name in tables else []
                for name in ["source", "gaps"]
            ]
        ):
            for b, e in rows:
                try:
                    b, e = D.fromisoformat(b), D.fromisoformat(e)
                except (ValueError, TypeError):
                    continue
                while b < e:
                    start = b.replace(hour=0, minute=0, second=0, microsecond=0)
                    end = min(start + T(days=1), e)
                    days[str(start.date())][i].append(
                        (int((b - start).total_seconds()), int((end - start).total_seconds()))
                    )
                    b = end
        out[c["id"]] = (c["name"], {day: measure(v) for day, v in days.items()})
    return out


# Turn the instant into an hour's camera.
def clock(s):
    return f"{s // 3600:02}:{s // 60 % 60:02}:{s % 60:02}"


# Displays a camera's cover summary.
class Card:
    # Initialize this object's state and dependencies.
    def __init__(self, w):
        self.data = {}
        self.key = None
        self.last = None
        h = ttk.Frame(w)
        h.pack(fill="x", pady=(3, 2))
        ttk.Label(
            h, text=message_text("coverage.cloud_coverage"), font=("Segoe UI Semibold", 12)
        ).pack(side="left")
        self.cam = ttk.Combobox(h, width=18, state="readonly")
        self.cam.pack(side="left", padx=10)
        self.day = ttk.Combobox(h, width=13, state="readonly")
        self.day.pack(side="left")
        self.cam.bind("<<ComboboxSelected>>", lambda _: self.days())
        self.day.bind("<<ComboboxSelected>>", lambda _: self.draw())
        self.score = ttk.Label(h, font=("Segoe UI Semibold", 11))
        self.score.pack(side="right")
        self.bar = tk.Canvas(w, height=20, highlightthickness=0, bg="#405469")
        self.bar.pack(fill="x", pady=5)
        self.bar.bind("<Configure>", lambda _: self.draw())
        self.info = ttk.Label(w)
        self.info.pack(anchor="w")
        self.note = ttk.Label(w)
        self.note.pack(anchor="w")

    # Apply the new value of record cover.
    def set(self, data):
        old = self.key
        latest = self.day.get() == self.last
        self.data = data
        self.cam["values"] = [v[0] for v in data.values()]
        if data:
            self.cam.current(list(data).index(old) if old in data else 0)
        else:
            self.cam.set("")
        self.days(not latest and old in data)

    # Redistribute intervals between calendar days.
    def days(self, keep=False):
        self.key = list(self.data)[self.cam.current()] if self.data else None
        ds = sorted(self.data.get(self.key, ("", {}))[1], reverse=True)
        self.last = ds[0] if ds else ""
        sel = self.day.get()
        self.day["values"] = ds
        self.day.set(sel if keep and sel in ds else self.last)
        self.draw()

    # Refreshes current information about online recording coverage.
    def draw(self):
        c = self.bar
        c.delete("all")
        w = max(1, c.winfo_width())
        r = self.data.get(self.key, ("", {}))[1].get(self.day.get())
        if not r:
            self.score.config(text=message_text("coverage.no_data"))
            self.info.config(
                text=message_text("coverage.no_recorded_intervals_yet_for_this_camera")
            )
            self.note.config(text="")
            return
        a, e = r["b"], r["e"]
        x = lambda v: (v - a) * w / (e - a)
        for kind, color in [("local", "#fbbf50"), ("cloud", "#10bbaa"), ("gaps", "#ff7187")]:
            for b, z in r[kind]:
                c.create_rectangle(x(b), 0, max(x(b) + 2, x(z)), 20, fill=color, outline="")
        pct = r["pct"]
        score = "<100" if 99.95 <= pct < 100 else f"{pct:.1f}".replace(".", ",")
        self.score.config(text=f"{score} %   ·   {clock(a)} – {clock(e)}")
        self.info.config(
            text=message_text(
                "coverage.cloud_local_only_sd_card_gaps",
                f"{span(r['covered'])}",
                f"{span(r['pending'])}",
                f"{len(r['gaps'])}",
                f"{span(length(r['gaps']))}",
            )
        )
        note = message_text("coverage.green_cloud_yellow_local_pink_sd_gap")
        if r["gaps"]:
            b, z = r["gaps"][-1]
            note += message_text("coverage.last", f"{clock(b)}", f"{clock(z)}", before="      ")
        self.note.config(text=note)


# Determines if there are outstanding recordings to notify.
def pending_notice(base, scope, rows):
    # If only the print was saved, migrate without repeating the last notice.
    path = Path(base) / ("pending-" + scope + ".json")
    n = len(rows)
    try:
        previous = json.loads(path.read_text(encoding="ascii"))["count"]
        if type(previous) is not int or previous < 0:
            raise ValueError()
    except (OSError, ValueError, KeyError, TypeError):
        try:
            old = (Path(base) / ("pending-legacy-" + scope + ".txt")).read_text(encoding="ascii")
        except (OSError, UnicodeError):
            old = ""
        previous = n if old and old == hashlib.sha256(json.dumps(rows).encode()).hexdigest() else 0
    if n != previous or not path.exists():
        temp = path.with_suffix(".tmp")
        try:
            temp.write_text(json.dumps({"count": n}), encoding="ascii")
            temp.replace(path)
        except OSError:
            pass
    return n > previous
