# List unfinished cloud uploads and recovery actions.
import json
import time
import tkinter as tk
from datetime import datetime as D
from pathlib import Path
from tkinter import messagebox as msg
from tkinter import ttk

from trisbackup.backup.retries import Agenda
from trisbackup.cloud.sessions import checkpoint, load_state
from trisbackup.messages import message_text
from trisbackup.ui.panel import btn, clear, query, read, row, size, strip, teal, title, tree


# Allows to review and retry incomplete backups.
class RecoveryController:
    # Initialize this object's state and dependencies.
    def __init__(self, book, base, view, run):
        self.base = base
        self.view = view
        self.run = run
        self.entries = {}
        f = ttk.Frame(book, padding=(18, 10))
        book.insert(2, f, text=message_text("synchronization.recovery"))
        from trisbackup.ui import workspace as workspace_module

        outer = f
        f = workspace_module.scroller(f)
        self.host51 = f
        bar = strip(f)
        title(bar, message_text("recovery.backup_files"))
        self.filter = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            bar,
            text=message_text("recovery.pending_only"),
            variable=self.filter,
            command=self.reload,
        ).pack(side="left", padx=6)
        btn(bar, message_text("calendar.refresh"), self.reload)
        self.info = ttk.Label(f, foreground=teal, font=("Segoe UI Semibold", 11))
        self.info.pack(anchor="w", pady=8)
        self.queue_label = ttk.Label(f, wraplength=860, foreground="#a43714")
        self.queue_label.pack(anchor="w")
        self.tbl = tree(
            f,
            [
                (message_text("activity.account"), 115),
                (message_text("accounts.camera"), 150),
                (message_text("navigation.date"), 100),
                (message_text("history.time"), 80),
                (message_text("recovery.mp"), 120),
                ("CSV", 120),
                (message_text("recovery.size"), 110),
            ],
            8,
            True,
        )
        self.desc = ttk.Label(f, wraplength=850)
        self.desc.pack(anchor="w", pady=8)
        self.tbl.bind("<<TreeviewSelect>>", self.show)
        bar = strip(f)
        btn(bar, message_text("recovery.check_and_recover_selection"), self.retry, True)
        ttk.Label(
            f,
            text=message_text("recovery.the_queue_is_saved_when_you_quit"),
            wraplength=850,
        ).pack(anchor="w", pady=10)
        book.bind(
            "<<NotebookTabChanged>>",
            lambda ev: self.reload() if book.select() == str(outer) else None,
            add="+",
        )
        self.reload()

    # Updating visible data from backup recovery.
    def reload(self):
        selected = self.tbl.selection()
        prev = self.entries[selected[0]][1] if selected else ""
        clear(self.tbl)
        self.entries = {}
        self.desc.config(text="")
        profiles = list(self.view.cams)
        s = read(self.view.trial / "Estado.json")
        if (
            s
            and s["phase"].startswith(
                (message_text("recovery.interrupted"), message_text("recovery.finished"))
            )
            and Path(s["cam"]["dir"]).resolve() == (self.view.work / "Entrada24").resolve()
        ):
            profiles.append(s["cam"])
        self.delayed = Agenda(self.base).all()
        self.queue_label.config(
            text="   ·   ".join(
                message_text(
                    "recovery.retry_from",
                    f"{a['alias']}",
                    f"{self.delayed[a['id']][0]}",
                    f"{D.fromtimestamp(self.delayed[a['id']][1]):%d/%m %H:%M:%S}",
                )
                for a in self.view.accounts
                if a["id"] in self.delayed
            )
        )
        pending = 0
        try:
            rows = query(self.base / "cloud.sqlite", "SELECT account,code,data FROM catalog")
        except Exception as e:
            self.info.config(text=message_text("recovery.catalog_busy_try_refreshing_again"))
            return
        for aid, code, raw in sorted(rows, key=lambda r: json.loads(r[2])["end"], reverse=True):
            a = next((a for a in self.view.accounts if a["id"] == aid), None)
            if not a:
                continue
            d = json.loads(raw)
            v, z = d["files"]
            c = next(
                (x for x in profiles if code.startswith(x["id"] + "/") and x["account"] == aid),
                None,
            )
            wait = not (v.get("rid") and z.get("rid"))
            pending += int(wait)
            if self.filter.get() and not wait:
                continue

            # Gets the current status of backup recovery.
            def state(f):
                if f.get("rid"):
                    return message_text("panel.registered")
                try:
                    s = load_state(checkpoint(self.base, aid, f["path"]))
                except ValueError:
                    return message_text("recovery.check_session")
                if s and s["sha"] == f["sha"]:
                    return message_text(
                        "recovery.saved_percent", f"{100 * s['offset'] / s['size']:.1f}"
                    )
                return (
                    message_text("recovery.interrupted")
                    if f.get("attempt")
                    else message_text("imports.pending")
                )

            parts = v["path"].split("/")
            t = parts[-1][:6]
            key_ = row(
                self.tbl,
                (
                    a["alias"],
                    c["name"] if c else parts[0].rsplit("_", 1)[0],
                    parts[-2],
                    t[:2] + ":" + t[2:4] + ":" + t[4:],
                    state(v),
                    state(z),
                    size(d["size"]),
                ),
                "warn" if wait else "ok",
            )
            self.entries[key_] = (a, code, c, d)
            if prev == code:
                self.tbl.selection_set(key_)
        self.info.config(
            text=message_text(
                "recovery.pairs_awaiting_confirmation_visible_rows",
                f"{pending}",
                f"{len(self.entries)}",
            )
        )
        if self.entries and not self.tbl.selection():
            self.tbl.selection_set(next(iter(self.entries)))

    # Displays an overview of backup recovery with available data.
    def show(self, event):
        if not self.tbl.selection():
            return
        a, code, c, d = self.entries[self.tbl.selection()[0]]
        text = (
            "TrisBackup / "
            + d["files"][0]["path"]
            + (
                message_text("recovery.no_active_source_for_this_profile_read", before="\n")
                if not c
                else ""
            )
        )
        for f in d["files"]:
            try:
                s = load_state(checkpoint(self.base, a["id"], f["path"]))
            except ValueError:
                continue
            if s and not f.get("rid"):
                text += message_text(
                    "recovery.of_bytes_saved_the_provider_will_be",
                    f"{Path(f['path']).suffix[1:].upper()}",
                    f"{s['offset']:,}",
                    f"{s['size']:,}",
                    before="\n",
                )
        self.desc.config(text=text)

    # Reforms the operation about the data conserved.
    def retry(self):
        if not self.tbl.selection():
            return
        a, code, c, d = self.entries[self.tbl.selection()[0]]
        due = Agenda(self.base).all().get(a["id"])
        if due and due[1] > time.time():
            return msg.showinfo(
                message_text("synchronization.recovery"),
                message_text("recovery.wait_until", after=" ")
                + str(D.fromtimestamp(due[1]))[:19]
                + message_text("recovery.to_respect_the_provider_s_wait_time", before=" "),
            )
        if not c:
            return msg.showinfo(
                message_text("synchronization.recovery"),
                message_text("recovery.source_profile_unavailable_for_this_account"),
            )
        if not msg.askyesno(
            message_text("recovery.isolated_recovery"),
            message_text(
                "recovery.resume_the_video_and_csv_for_in",
                f"{c['name']}",
                f"{a['alias']}",
                after="\n\n",
            )
            + d["files"][0]["path"]
            + message_text("recovery.the_upload_will_resume_from_the_first", before="\n\n"),
        ):
            return
        self.run(a, c, code)
