# Display cycle history, storage usage and coverage.
import contextlib
import json
import os
import queue
import shutil
import sqlite3
import threading
import tkinter as tk
from collections import defaultdict
from datetime import datetime as D
from datetime import timedelta as T
from pathlib import Path
from tkinter import messagebox as msg
from tkinter import ttk

from trisbackup.backup import coverage as cov
from trisbackup.backup.engine import dt
from trisbackup.cloud.accounts import CloudAccount
from trisbackup.messages import message_text

navy = "#122d43"
teal = "#007daf"
paper = "#f0f4f7"
gold = "#a84a09"


# Read the data required by the cycle history.
def read(p):
    try:
        return json.loads(p.read_text(encoding="utf-8-sig"))
    except Exception:
        return {}


# Load the recent lines of the register.
def lines(p):
    if p.is_file():
        with p.open(encoding="utf-8-sig", errors="replace") as f:
            for line in f:
                try:
                    yield json.loads(line)
                except Exception:
                    continue


# Keeping track of the result of the operation.
def record(base, obj):
    with (base / "cycles.jsonl").open("a", encoding="utf8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")


# Check the requested interval logs.
def query(p, sql, args=()):
    if not p.is_file():
        return []
    with contextlib.closing(
        sqlite3.connect(p.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)
    ) as db:
        return db.execute(sql, args).fetchall()


# Convert data volume to legible units.
def size(n):
    return f"{n / 1e9:.2f} GB" if n >= 1e9 else f"{n / 1e6:.1f} MB"


# Calculates the status of the catalog's records.
def complete38(entry):
    files = entry.get("files", [])
    return (
        len(files) == 2
        and all(f.get("rid") and not f.get("attempt") for f in files)
        and {Path(f["path"]).suffix.lower() for f in files} == {".mp4", ".csv"}
    )


# Calculates the status of the catalog's records.
def counts38(remote, c, current):
    regular = history = other = 0
    for code, entry in remote.items():
        if not code.startswith(c["id"] + "/"):
            continue
        if any(
            "batches" in Path(f.get("local") or "").as_posix().lower().split("/")
            for f in entry["files"]
        ):
            history += 1
        elif code in current:
            regular += 1
        else:
            other += 1
    return regular, history, other, regular + history + other


# Builds an inventory of cycle history.
def scan(base, profiles, accounts):
    remote = defaultdict(dict)
    total = defaultdict(int)
    for a, k, v in query(base / "cloud.sqlite", "SELECT account,code,data FROM catalog"):
        x = json.loads(v)
        if complete38(x):
            remote[a][k] = x
            total[a] += x["size"]
    stats = []
    videos = []
    days = defaultdict(set)
    for c in profiles:
        root = Path(c["dir"])
        db = root / "history.sqlite"
        name = c["name"]
        aid = c["account"]
        raw = query(
            db, "SELECT substr(b,1,10),max(e),sum(m),sum(bytes),count(*) FROM source GROUP BY 1"
        )
        for day, *rest in raw:
            days[name].add(day)
        used = sum(row[3] for row in raw)
        current = set()
        n = backed = 0
        end = max((r[1] for r in raw), default="—")
        for vid, b, e, m, path, h, ch, protected in query(db, "select * from video order by b"):
            p = root / path
            if not p.resolve().is_relative_to(root.resolve()) or p.suffix.lower() != ".mp4":
                continue
            csvfile = p.with_suffix(".csv")
            if not csvfile.resolve().is_relative_to(root.resolve()):
                continue
            present = p.is_file() and csvfile.is_file()
            if present:
                used += p.stat().st_size + csvfile.stat().st_size
            if m != c["mins"]:
                continue
            current.add(c["id"] + "/" + vid)
            found = c["id"] + "/" + vid in remote[aid]
            n += 1
            backed += int(found)
            days[name].add(b[:10])
            videos.append(
                dict(
                    name=name,
                    b=b,
                    e=e,
                    p=p,
                    state=message_text("panel.missing_file")
                    if not present
                    else message_text("panel.registered")
                    if found
                    else message_text("panel.no_copy")
                    if aid
                    else message_text("access.local"),
                    protected=protected,
                )
            )
        account = next(
            (a["alias"] for a in accounts if a["id"] == aid), message_text("panel.local_only")
        )
        stats.append(
            (
                name,
                account,
                end,
                sum(r[4] for r in raw),
                n,
                sum(r[2] for r in raw),
                size(used),
                str(backed) + " / " + str(n) if aid else "—",
                used,
                *counts38(remote[aid], c, current),
            )
        )
    return stats, videos, days, total


# Build the results table.
def tree(w, cols, h=4, expand=False):
    f = ttk.Frame(w)
    f.pack(fill="both" if expand else "x", expand=expand, pady=4)
    from trisbackup.ui import workspace as workspace_module

    t = workspace_module.Paged(
        f, columns=list(range(len(cols))), show="headings", height=h, selectmode="browse"
    )
    for i, (k, width) in enumerate(cols):
        t.heading(i, text=k, anchor="w")
        t.column(i, width=width, minwidth=25)
    sc = ttk.Scrollbar(f, orient="vertical", command=t.yview)
    sc.pack(side="right", fill="y")
    t.config(yscrollcommand=sc.set)
    t.pack(fill="both", expand=True)
    t.tag_configure("warn", foreground=gold)
    t.tag_configure("ok", foreground=teal)
    return t


# Grouping controls into a stock bar.
def strip(w):
    f = ttk.Frame(w)
    f.pack(fill="x", pady=5)
    return f


# Build Section Header.
def title(w, text):
    ttk.Label(w, text=text, font=("Segoe UI Semibold", 12)).pack(side="left", padx=(0, 10))


# Creates a button and links the corresponding action.
def btn(w, text, fn, go=False):
    ttk.Button(w, text=text, command=fn, style="Go.TButton" if go else "TButton").pack(
        side="left", padx=3
    )


# Clean data from cycle history that no longer corresponds.
def clear(t):
    t.delete(*t.get_children())


# Builds a row of information about cycle history.
def row(t, v, tag=""):
    return t.insert("", "end", values=v, tags=(tag,))


# Manages the storage and cycle history.
class Panel:
    # Initialize this object's state and dependencies.
    def __init__(self, app, book, base, home, cams, accounts, rc):
        self.app = app
        self.base = base
        self.cams = cams
        self.accounts = accounts
        self.rc = rc
        self.q = queue.Queue()
        self.trial = home.parent / "Ensayo24"
        self.work = home.parent.parent / "work"
        self.running = False
        self.checking = False
        self.days = {}
        self.vids = []
        self.history = []
        self.book = book
        self.day = D.now().date()
        self.month = self.day.replace(day=1)

        # Displays the elements of the requested page.
        def page(s):
            w = ttk.Frame(book, padding=(18, 10))
            book.add(w, text=s)
            return w

        self.dash = page(message_text("appearance.overview"))
        self.hist = page(message_text("appearance.history"))
        self.test = ttk.Frame(book)
        from trisbackup.ui import workspace as workspace_module

        w = workspace_module.scroller(self.dash)
        f = strip(w)
        title(f, message_text("panel.backup_status"))
        btn(f, message_text("calendar.refresh"), self.update)
        btn(f, message_text("panel.check_cloud_storage"), self.space, True)
        self.stamp = ttk.Label(f)
        self.stamp.pack(side="right")
        f = strip(w)
        self.labels = []
        for i, s in enumerate(
            [
                message_text("profiles.cameras"),
                message_text("panel.cloud_videos"),
                message_text("panel.from_historical_batches"),
                message_text("panel.current_profile_disk"),
            ]
        ):
            bg = navy if i != 1 else teal
            tile = tk.Frame(f, bg=bg, padx=14, pady=10)
            tile.grid(row=0, column=i, sticky="nsew", padx=(0, 6))
            f.columnconfigure(i, weight=1, uniform="cards")
            tk.Label(tile, text=s, bg=bg, fg="#cae3e9", font=("Segoe UI", 10)).pack(anchor="w")
            n = tk.Label(tile, text="—", bg=bg, fg="white", font=("Segoe UI Semibold", 19))
            n.pack(anchor="w")
            self.labels.append(n)
        self.trialtext = ttk.Label(w, font=("Segoe UI Semibold", 10), foreground=teal)
        self.trialtext.pack(anchor="w", pady=6)
        self.trialtext.pack_forget()
        self.coverage = cov.Card(w)
        f = strip(w)
        title(f, message_text("panel.videos_by_camera_all_dates"))
        btn(f, message_text("panel.open_library"), self.jump)
        self.table = tree(
            w,
            [
                (message_text("accounts.camera"), 114),
                (message_text("activity.account"), 105),
                (message_text("panel.last_local_segment"), 161),
                (message_text("panel.current_profile"), 100),
                (message_text("panel.batches"), 76),
                (message_text("panel.other"), 68),
                (message_text("panel.cloud_total"), 95),
            ],
            2,
        )
        ttk.Label(
            w,
            text=message_text("panel.current_profile_backed_up_prepared_batches_historical"),
            wraplength=960,
        ).pack(anchor="w")
        self.camera_cards = ttk.Frame(self.table.master.master)
        self.camera_cards.pack(fill="x", before=self.table.master)
        self.table.bind("<Double-1>", lambda e: self.jump())
        f = strip(w)
        title(f, message_text("panel.storage"))
        self.disk = ttk.Label(f)
        self.disk.pack(side="right")
        self.cloud = tree(
            w,
            [
                (message_text("profiles.service"), 125),
                (message_text("profiles.profile"), 120),
                (message_text("panel.registered"), 100),
                (message_text("panel.limit"), 95),
                (message_text("panel.retention"), 115),
                (message_text("panel.available_in_account"), 130),
                (message_text("panel.checked"), 140),
            ],
            2,
        )
        self.account_cards = ttk.Frame(self.cloud.master.master)
        self.account_cards.pack(fill="x", before=self.cloud.master)
        ttk.Label(w, text=message_text("panel.a_video_counts_once_both_its_mp")).pack(anchor="w")
        self.notice = ttk.Label(w, foreground=gold, wraplength=880)
        self.notice.pack(anchor="w", pady=5)
        w = workspace_module.scroller(self.hist)
        f = strip(w)
        title(f, message_text("panel.sync_history"))
        self.only = tk.BooleanVar()
        ttk.Checkbutton(
            f, text=message_text("panel.issues_only"), variable=self.only, command=self.historyview
        ).pack(side="left")
        btn(f, message_text("calendar.refresh"), self.update)
        self.th = tree(
            w,
            [
                (message_text("player.home"), 155),
                (message_text("player.end"), 145),
                (message_text("engine.source"), 135),
                (message_text("panel.result"), 115),
                (message_text("panel.details"), 335),
            ],
            10,
            True,
        )
        self.detail = tk.Text(
            w,
            height=6,
            bg=navy,
            fg="white",
            font=(message_text("activity.consoles"), 10),
            padx=10,
            pady=8,
            wrap="word",
            state="disabled",
        )
        self.detail.pack(fill="x")
        self.th.bind("<<TreeviewSelect>>", self.details)
        f = strip(w)
        btn(
            f,
            message_text("panel.open_application_log"),
            lambda: self.open(self.base / "activity.txt"),
        )
        w = self.test
        f = strip(w)
        title(f, message_text("panel.test_progress"))
        btn(f, message_text("panel.report"), lambda: self.open(self.trial / "Informe.txt"))
        btn(f, message_text("panel.activity"), lambda: self.open(self.trial / "Actividad.txt"))
        btn(f, message_text("panel.stop_test"), self.cancel)
        self.progress = ttk.Progressbar(w)
        self.progress.pack(fill="x", pady=6)
        self.report = tk.Text(
            w,
            bg=navy,
            fg="#eff9fa",
            font=(message_text("activity.consoles"), 11),
            padx=18,
            pady=14,
            wrap="word",
            state="disabled",
        )
        self.report.pack(fill="both", expand=True)
        self.poll()
        self.tick()

    # Cancels action without confirming changes.
    def cancel(self):
        if not self.active():
            return
        if msg.askyesno(
            message_text("panel.stop_test"),
            message_text("panel.stop_the_test_early_existing_files_will"),
        ):
            (self.trial / "Detener.flag").touch()

    # Indicates if jobs are unfinished.
    def active(self):
        s = read(self.trial / "Estado.json")
        return self.inprogress(s) and D.now() - dt(s["updated"]) < T(minutes=30)

    # Indicates if jobs are unfinished.
    def inprogress(self, s):
        return s.get("phase", "").startswith(
            (
                message_text("backup.in_progress_f9ade3"),
                message_text("application.syncing"),
                message_text("summary.waiting"),
                message_text("panel.verification"),
            )
        )

    # Open the viewing of cycle history with current selection.
    def open(self, p):
        try:
            if p.suffix.lower() not in (".mp4", ".csv", ".txt") or not p.is_file():
                raise ValueError(message_text("panel.file_unavailable"))
            os.startfile(p)
        except Exception as e:
            msg.showerror(message_text("tray.open"), str(e))

    # Moves the view to the select destination.
    def jump(self):
        self.book.select(0)

    # Creates a pawned view of cycles.
    def historyview(self):
        clear(self.th)
        self.entries = {}
        for h in self.history:
            errors = h.get("errors", [])
            notes = h.get("cobertura", []) + h.get(
                message_text("synchronization.issues_5d92ea"), []
            )
            if self.only.get() and not errors and not notes:
                continue
            info = (
                errors[0]
                if errors
                else notes[0]
                if notes
                else h.get(
                    "detail",
                    message_text(
                        "panel.originals_pairs_in_the_cloud",
                        f"{h.get('originales', 0)}",
                        f"{h.get('pares', 0)}",
                    ),
                )
            )
            i = row(
                self.th,
                (
                    h["inicio"],
                    h.get("fin", ""),
                    h.get("origin", message_text("panel.hour_test")),
                    message_text("panel.notification")
                    if errors
                    else message_text("activity.issue")
                    if h.get(message_text("synchronization.issues_5d92ea"))
                    else message_text("activity.coverage")
                    if notes
                    else message_text("panel.no_alerts"),
                    info,
                ),
                "warn" if errors else "ok",
            )
            self.entries[i] = h
        if self.entries:
            self.th.selection_set(next(iter(self.entries)))
        else:
            self.write(self.detail, message_text("panel.no_sync_cycles_for_this_selection"))

    # Updating the shown record.
    def write(self, w, txt):
        w.config(state="normal")
        w.delete("1.0", "end")
        w.insert("end", txt)
        w.config(state="disabled")

    # Display the details of the select row.
    def details(self, event):
        if not self.th.selection():
            return
        h = self.entries.get(self.th.selection()[0])
        if not h:
            return
        self.write(self.detail, "\n".join(f"{k}   {v}" for k, v in h.items() if v != []))

    # Check the space used and available.
    def space(self):
        if self.checking:
            return
        self.checking = True
        ac = [dict(a) for a in self.accounts]
        self.notice.config(text=message_text("panel.checking_linked_accounts"))

        # Executs the operation of cycle history and communicates its result.
        def run():
            data = read(self.base / "balances.json")
            errors = []
            for a in ac:
                try:
                    free = CloudAccount(self.base, a, self.rc).info()[1]
                    data[a["id"]] = [free, str(D.now())[:16]]
                except Exception:
                    errors.append(a["alias"])
            try:
                (self.base / "balances.json").write_text(json.dumps(data), encoding="utf8")
            except Exception:
                errors.append(message_text("panel.local_cache"))
            self.q.put(("space", errors))

        threading.Thread(target=run, daemon=True).start()

    # Updates the visible data from cycle history.
    def update(self):
        if self.running:
            return
        self.running = True
        profiles = [dict(c) for c in self.cams]
        accounts = [dict(a) for a in self.accounts]

        # Executs the operation of cycle history and communicates its result.
        def run():
            try:
                status = read(self.trial / "Estado.json")
                stats, videos, days, total = scan(self.base, profiles, accounts)
                records = list(lines(self.base / "cycles.jsonl")) + list(
                    lines(self.trial / "Historial.jsonl")
                )
                records = [
                    h for h in records if isinstance(h, dict) and isinstance(h.get("inicio"), str)
                ]
                records.sort(key=lambda h: h["inicio"], reverse=True)
                self.q.put(
                    (
                        "refresh",
                        (
                            stats,
                            videos,
                            days,
                            total,
                            records,
                            status,
                            cov.load(self.base, profiles, query),
                        ),
                    )
                )
            except Exception as e:
                self.q.put(("error", str(e)))

        threading.Thread(target=run, daemon=True).start()

    # Refreshes current data from the online cycle history.
    def render(self, values):
        stats, self.vids, self.days, total, self.history, s, days37 = values
        self.coverage.set(days37)
        self.stamp.config(text=D.now().strftime(message_text("panel.check_local_h_m_s")))
        for l, v in zip(
            self.labels,
            [
                len(stats),
                sum(r[12] for r in stats),
                sum(r[10] for r in stats),
                size(sum(r[8] for r in stats)),
            ],
        ):
            l.config(text=v)
        clear(self.table)
        clear(self.cloud)
        for r in stats:
            row(
                self.table,
                (
                    *r[:3],
                    f"{r[9]} / {r[4]}" if r[1] != message_text("panel.local_only") else "—",
                    *r[10:13],
                ),
            )
        balances = read(self.base / "balances.json")
        for a in self.accounts:
            free, date = balances.get(a["id"], [None, "—"])
            if s.get("cam", {}).get("account") == a["id"] and free is None:
                free = s.get("libreInicial")
                date = s["begin"][:16]
            row(
                self.cloud,
                (
                    message_text("folders.onedrive")
                    if a["provider"] == "onedrive"
                    else message_text("folders.google_drive"),
                    a["alias"],
                    size(total[a["id"]]),
                    str(a["gb"]) + " GB" if a["gb"] else message_text("profiles.unlimited"),
                    str(a["days"]) + message_text("panel.days", before=" ")
                    if a["days"]
                    else message_text("profiles.no_expiry"),
                    size(free) if free is not None else "—",
                    date,
                ),
            )
        if hasattr(self.app, "ui50"):
            from trisbackup.ui import workspace as workspace_module

            self.summary50 = [self.table.item(i, "values") for i in self.table.get_children()]
            self.balance50 = [
                (self.cloud.item(i, "values"), a)
                for i, a in zip(self.cloud.get_children(), self.accounts)
            ]
            workspace_module.show_summary(self)
        self.disk.config(
            text=size(shutil.disk_usage(self.base).free)
            + message_text("panel.available_on_the_app_drive", before=" ")
        )
        self.historyview()
        if getattr(self, "jump51", None):
            from trisbackup.ui import incidents as incident_panel

            self.app.after_idle(lambda: incident_panel.select_event(self))
        if s:
            until = D.now() if self.inprogress(s) else dt(s["updated"])
            percent = min(100, max(0, (until - dt(s["begin"])).total_seconds() / 864))
            self.progress["value"] = percent
            delayed = self.inprogress(s) and (D.now() - dt(s["updated"])) > T(minutes=25)
            note = (
                message_text("panel.no_recent_updates_check_the_process") if delayed else s["phase"]
            )
            self.trialtext.config(
                text=message_text(
                    "panel.hour_test_cycles_with_alerts_estimated_end",
                    f"{note}",
                    f"{s['cycles']}",
                    f"{s['warnings']}",
                    f"{s['deadline']}",
                ),
                foreground=gold if delayed or s["warnings"] else teal,
            )
            txt = (
                (self.trial / "Informe.txt").read_text(encoding="utf8")
                if (self.trial / "Informe.txt").is_file()
                else ""
            )
            recovery = self.trial.parent / "Recuperacion7.txt"
            if recovery.is_file():
                txt = (
                    recovery.read_text(encoding="utf-8-sig")
                    + message_text("panel.history_report_at_test_stop", before="\n\n", after="\n\n")
                    + txt
                )
            self.write(
                self.report,
                note
                + "   ·   "
                + message_text("panel.of_time_elapsed", f"{percent:.1f}", after="\n\n")
                + txt,
            )
        else:
            self.trialtext.config(text=message_text("panel.set_up_cameras_and_destinations_on_the"))
            self.write(self.report, message_text("panel.no_test_found_in_this_installation"))

    # Processes available results without blocking the interface.
    def poll(self):
        while not self.q.empty():
            action, arg = self.q.get()
            if action == "space":
                self.checking = False
                self.notice.config(
                    text=message_text("panel.no_response_from", after=" ") + ", ".join(arg)
                    if arg
                    else message_text("panel.storage_figures_updated")
                )
                self.update()
            else:
                self.running = False
                if action == "error":
                    self.notice.config(
                        text=message_text("calendar.could_not_read_catalog", after=" ") + arg
                    )
                else:
                    self.render(arg)
        self.app.after(250, self.poll)

    # Caters to regular update of cycle history.
    def tick(self):
        self.update()
        self.app.after(45000, self.tick)
