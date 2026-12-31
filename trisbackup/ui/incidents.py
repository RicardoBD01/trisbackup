# Link recording problems to the affected synchronization cycle.

import queue
import sqlite3
import threading
import tkinter as tk
from contextlib import closing
from datetime import datetime as D
from pathlib import Path
from tkinter import messagebox, ttk

from trisbackup.backup import batches as batches_module
from trisbackup.messages import message_text
from trisbackup.ui import panel
from trisbackup.ui import workspace as desk


# Trace the three successive stages without implying coverage across recording gaps.
def draw_stages(event):
    canvas = event.widget
    canvas.delete("all")
    w = event.width
    canvas.create_line(w / 6, 17, 5 * w / 6, 17, fill="#476492", width=2)
    for index, (symbol, color) in enumerate(
        zip(("↓", "▶", "↑"), ("#80caff", "#abbaff", "#63e7c3"))
    ):
        x = (2 * index + 1) * w / 6
        canvas.create_oval(x - 13, 4, x + 13, 30, fill=color, outline="")
        canvas.create_text(x, 17, text=symbol, font=("Segoe UI Semibold", 10), fill="#102039")


# Gets an instant from the current status.
def snapshot(base, c):
    db = Path(c["dir"]) / "history.sqlite"
    src = mp4 = cloud = None
    events = []
    spans = batches_module.spans(base, c) if c.get("account") else []
    if db.is_file():
        with closing(
            sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)
        ) as con:
            tables = {
                r[0] for r in con.execute("select name from sqlite_master where type='table'")
            }
            if "source" in tables:
                src = con.execute("select max(e) from source").fetchone()[0]
            if "video" in tables:
                mp4 = con.execute(
                    "select max(e) from video where minutes=?", (c["mins"],)
                ).fetchone()[0]
            if "incident51" in tables:
                events = list(
                    con.execute(
                        "select id,b,e,reason,status,detail from incident51 order by b desc"
                    )
                )
                if {"source", "video"} <= tables:
                    from trisbackup.backup import clips as clips_module

                    proven = clips_module.evidence(con, db.parent)
                    events = [
                        (
                            i,
                            b,
                            e,
                            clips_module.LABEL,
                            message_text("incidents.recovered"),
                            clips_module.DETAIL,
                        )
                        if i in proven
                        else x
                        for x in events
                        for i, b, e, *_ in [x]
                    ]
            if "gaps" in tables:
                from trisbackup.backup.coverage import remaining56

                gaps = [
                    (D.fromisoformat(l), D.fromisoformat(r))
                    for l, r in con.execute("select b,e from gaps")
                ]
                for l, r in remaining56(gaps, spans):
                    b, e = str(l), str(r)
                    events.append(
                        (
                            "",
                            b,
                            e,
                            message_text("incidents.gap_on_sd_card"),
                            message_text("incidents.no_recording"),
                            message_text(
                                "incidents.interval_missing_from_the_camera_index_recovered"
                            ),
                        )
                    )
    if c.get("account"):
        cloud = max((str(r) for l, r in spans), default=None)
    return (src, mp4, cloud), sorted(events, key=lambda x: x[1], reverse=True)


# Locates the cycle for the select notice.
def closest(items, stamp, text):
    try:
        at = D.fromisoformat(str(stamp))
    except ValueError:
        return
    matches = []
    for i, rec in items.items():
        try:
            delta = abs((D.fromisoformat(rec.get("fin") or rec["inicio"]) - at).total_seconds())
        except (ValueError, KeyError, TypeError):
            continue
        try:
            if (
                D.fromisoformat(rec["inicio"])
                <= at
                <= D.fromisoformat(rec.get("fin") or rec["inicio"])
            ):
                delta = 0
        except (ValueError, TypeError):
            pass
        key = (
            text.split(" · ", 1)[-1].split(" · ")[0]
            if text.startswith(message_text("activity.issue"))
            else text.split(message_text("incidents.more", before=" "))[0]
        )
        notes = (
            rec.get("errors", [])
            + rec.get("cobertura", [])
            + rec.get(message_text("synchronization.issues_5d92ea"), [])
        )
        if (
            message_text("diagnostics.issues_during_sync") in text
            and delta <= 2
            and rec.get("errors")
        ) or any(key and (key in n or str(n) in key) for n in notes):
            matches.append((delta, i))
    if matches and min(matches)[0] <= 300:
        return min(matches)[1]


# Locates the cycle for the select notice.
def select_event(view):
    if not getattr(view, "jump51", None):
        return
    stamp, text = view.jump51
    view.jump51 = None
    t = view.th
    i = closest(view.entries, stamp, text)
    if i in t.ids:
        t.page(t.ids.index(i) // t.size)
        t.selection_set(i)
        t.focus(i)
        t.see(i)
        view.details(None)
    else:
        t.selection_remove(*t.selection())
        view.write(
            view.detail,
            message_text("incidents.exact_sync_cycle_not_found_alert_from", after=" ")
            + str(stamp)
            + "\n"
            + text,
        )


# Formulates the value for your presentation.
def fmt(v):
    return D.fromisoformat(v).strftime("%d/%m  %H:%M:%S") if v else message_text("coverage.no_data")


# Displays the coverage and incidents of each camera.
class Health:
    # Initialize this object's state and dependencies.
    def __init__(self, app, base, cams, flow, recovery, view, action):
        self.app = app
        self.base = base
        self.cams = cams
        self.view = view
        self.action = action
        self.why52 = {}
        self.widgets52 = {}
        self.cache = {}
        self.hosts = []
        self.jobs = queue.Queue()
        self.running = False
        self.sheet = None
        app.ui50.routes[message_text("synchronization.issues")] = (
            message_text("incidents.review_damaged_files_gaps_and_recovered_segments"),
            self.open,
        )
        self.flow53 = flow
        for parent, first in [(flow.more53, False), (recovery.host51, True)]:
            host = ttk.Frame(parent, padding=(0, 8))
            host.pack(fill="x", **({"before": parent.pack_slaves()[0]} if first else {}))
            self.hosts.append(host)
        self.refresh()

    # Advance to the next available range.
    def advance(self, event):
        cid = event["cid"]
        stage = event["stage52"]
        # To show confirmation just after consuming the event, even if the
        # Catalogue prior consultation is currently under way. Do not back up for old pits.
        ob = self.cache.get(cid)
        if ob:
            times = list(ob[0])
            index = ("sd", "mp4", "cloud").index(stage)
            if not times[index] or D.fromisoformat(event["end"]) > D.fromisoformat(times[index]):
                times[index] = event["end"]
                for host in self.hosts:
                    label = self.widgets52.get((host, cid, index))
                    if label and label.winfo_exists():
                        label.configure(text=fmt(event["end"]))
                if stage != "mp4":
                    self.cache[cid] = (tuple(times), ob[1])

        if stage == "mp4" and ob and times[1] == event["end"]:
            self.why52[cid] = event.get("why", "")
            self.cache[cid] = (tuple(times), ob[1])
            self.draw()
        self.refresh()

    # Moves the view to the select destination.
    def jump(self, t, s):
        self.app.ui50.go(message_text("appearance.history"))
        self.view.only.set(False)
        self.view.jump51 = (t, s)
        self.view.update()

    # Updates the visible data from the incident panel.
    def refresh(self):
        if self.running:
            self.again = True
            return
        self.again = False
        cams = [dict(c) for c in self.cams]
        self.running = True

        # Run the task in a background thread.
        def worker():
            result = {}
            why = {}
            for c in cams:
                try:
                    result[c["id"]] = snapshot(self.base, c)
                    from trisbackup.ui import diagnostics as diagnostics_module

                    db = Path(c["dir"]) / "history.sqlite"
                    if db.is_file():
                        with closing(
                            sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)
                        ) as cx:
                            latest = cx.execute(
                                "select b,e,minutes,path from video where minutes=? order by e desc limit 1",
                                (c["mins"],),
                            ).fetchone()
                            if latest:
                                b, e, m, path = latest
                                csv = (db.parent / path).with_suffix(".csv").resolve()
                                if csv.is_relative_to(db.resolve().parent):
                                    why[c["id"]] = diagnostics_module.explain(
                                        dict(
                                            b=D.fromisoformat(b),
                                            e=D.fromisoformat(e),
                                            mins=m,
                                            csv=csv,
                                        )
                                    )

                except Exception:
                    result[c["id"]] = None
            self.jobs.put((result, why))

        threading.Thread(target=worker, daemon=True).start()
        self.app.after(150, self.poll)

    # Processes available results without blocking the interface.
    def poll(self):
        try:
            result, why = self.jobs.get_nowait()
        except queue.Empty:
            self.app.after(150, self.poll)
            return
        self.running = False
        if self.again:
            self.refresh()
            return
        if self.cache != result or self.why52 != why:
            self.why52 = why
            self.cache = result
            self.draw()
            ctr = getattr(self.app, "center30", None)
            if ctr and ctr.win and ctr.win.winfo_exists():
                ctr.render()
            if self.sheet and self.sheet.winfo_exists():
                if self.cams:
                    self.fill()
                else:
                    self.sheet.destroy()

    # Redraw the control using the current layout and theme.
    def draw(self):
        from trisbackup.ui import home as home_module

        home_module.review(self.flow53, self)
        self.widgets52 = {}
        for parent in self.hosts:
            for w in parent.winfo_children():
                w.destroy()
            for c in self.cams:
                card = ttk.Frame(parent, padding=10, relief="solid", borderwidth=1)
                card.pack(fill="x", pady=3)
                ob = self.cache.get(c["id"])
                if not ob:
                    ttk.Label(
                        card,
                        text=c["name"]
                        + message_text("incidents.catalog_unavailable", before="   "),
                    ).pack(anchor="w")
                    continue
                values, rows = ob
                top = panel.strip(card)
                panel.title(top, c["name"] + "    /    " + message_text("charts.stages"))
                ttk.Button(
                    top,
                    text=message_text("incidents.issues", after="  ") + str(len(rows)) + "   ›",
                    command=lambda c=c: self.open(c),
                ).pack(side="right")
                timeline = tk.Canvas(card, height=34, width=1, highlightthickness=0, bg="#152854")
                timeline.pack(fill="x", pady=(8, 2))
                timeline.bind("<Configure>", draw_stages)
                line = panel.strip(card)
                for i, (label, v) in enumerate(
                    zip(
                        (
                            message_text("incidents.downloaded"),
                            message_text("incidents.mp_ready"),
                            message_text("incidents.cloud_copy_verified"),
                        ),
                        values,
                    )
                ):
                    line.columnconfigure(i, weight=1, uniform="step")
                    ttk.Label(line, text=label).grid(row=0, column=i)
                    label52 = ttk.Label(line, text=fmt(v), font=("Segoe UI Semibold", 12))
                    label52.grid(row=1, column=i)
                    self.widgets52[(parent, c["id"], i)] = label52
                why = self.why52.get(c["id"])
                if why:
                    ttk.Label(
                        card,
                        text=message_text(
                            "incidents.last_mp_configured_block_length_min",
                            f"{why}",
                            f"{c['mins']}",
                        ),
                        wraplength=790,
                    ).pack(anchor="w", pady=(6, 0))
                q = sum(
                    x[4] in (message_text("cycle.quarantined"), message_text("incidents.retry"))
                    for x in rows
                )
                g = sum(not x[0] for x in rows)
                ttk.Label(
                    card,
                    text=message_text("incidents.to_review_gaps_on_the_sd_card", f"{q}", f"{g}"),
                    wraplength=820,
                ).pack(anchor="w", pady=(8, 0))

    # Open the face of the incident panel with the current selection.
    def open(self, cam=None):
        if not self.cams:
            return messagebox.showinfo(
                message_text("synchronization.issues"),
                message_text("incidents.add_a_camera_to_view_recordings"),
            )
        if self.sheet and self.sheet.winfo_exists():
            self.sheet.lift()
            return
        w = self.sheet = desk.Sheet(self.app)
        w.title(message_text("incidents.recording_issues"))
        host = ttk.Frame(w, padding=16)
        host.pack(fill="both", expand=True)
        bar = panel.strip(host)
        panel.title(bar, message_text("incidents.recording_diagnostics"))
        self.pick = ttk.Combobox(bar, state="readonly", values=[c["name"] for c in self.cams])
        self.pick.current(self.cams.index(cam) if cam in self.cams else 0)
        self.pick.pack(side="left")
        self.pick.bind("<<ComboboxSelected>>", lambda e: self.fill())
        panel.btn(bar, message_text("calendar.refresh"), self.refresh)
        self.grid = panel.tree(
            host,
            [
                (message_text("pending.from"), 150),
                (message_text("pending.to"), 150),
                (message_text("incidents.reason"), 185),
                (message_text("history.status"), 140),
            ],
            8,
        )
        self.info = ttk.Label(host, wraplength=790, justify="left")
        self.info.pack(anchor="w", pady=10)
        self.grid.bind("<<TreeviewSelect>>", self.show)
        bar = panel.strip(host)
        self.retry = ttk.Button(
            bar, text=message_text("incidents.retry_recovery"), style="Go.TButton", command=self.run
        )
        self.retry.pack(side="left")
        panel.btn(
            bar,
            message_text("incidents.view_pending_recordings"),
            lambda: self.app.ui50.go(message_text("activity.pending_eaf186")),
        )
        panel.btn(
            bar,
            message_text("incidents.view_library"),
            lambda: self.app.ui50.go(message_text("appearance.library")),
        )
        ttk.Label(
            host,
            text=message_text("incidents.if_a_short_take_falls_within_a"),
            wraplength=780,
        ).pack(anchor="w", pady=8)
        self.fill()
        self.refresh()

    # Filling the panel with the results of the consultation.
    def fill(self):
        self.cam = self.cams[min(max(self.pick.current(), 0), len(self.cams) - 1)]
        self.entries = {}
        panel.clear(self.grid)
        ob = self.cache.get(self.cam["id"])
        for x in ob[1] if ob else []:
            i = panel.row(
                self.grid,
                (fmt(x[1]), fmt(x[2]), x[3], x[4]),
                "warn" if x[4] == message_text("cycle.quarantined") else "",
            )
            self.entries[i] = x
        if self.entries:
            self.grid.selection_set(next(iter(self.entries)))
        self.show()

    # Displays an incident panel with available data.
    def show(self, e=None):
        self.item = self.entries.get(next(iter(self.grid.selection()), None))
        self.retry.state(
            [
                "!disabled"
                if self.item and self.item[4] == message_text("cycle.quarantined")
                else "disabled"
            ]
        )
        x = self.item
        self.info.config(
            text=(x[1] + "  →  " + x[2] + "\n" + x[-1])
            if x
            else message_text("incidents.no_issues_logged_for_this_camera")
            if self.cache.get(self.cam["id"])
            else message_text("incidents.checking_local_catalog")
        )

    # Runs the operation of the incident panel and communicates the result.
    def run(self):
        if (
            self.item
            and self.item[4] == message_text("cycle.quarantined")
            and self.action(self.cam, self.item[0])
        ):
            self.sheet.destroy()
