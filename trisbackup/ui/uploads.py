# Browse upload history and open the selected destination.
from trisbackup.messages import message_text
from trisbackup.ui import tables as tables_module

"""Panel de transferencias y Buscador ONVIF."""
import queue
import sqlite3
import threading
import tkinter as tk
import uuid
from tkinter import ttk

from trisbackup.cameras import network
from trisbackup.system import history as history_module
from trisbackup.ui import state as state_module


# Identifies accessible cameras on local network.
def discover(w, ip):
    box = ttk.Frame(w)
    box.pack(fill="x", pady=(4, 0))
    info = ttk.Label(box, text=message_text("uploads.searching_for_onvif_cameras"))
    info.pack(side="left")
    combo = ttk.Combobox(box, width=16, state="readonly")
    combo.bind("<<ComboboxSelected>>", lambda e: ip.set(combo.get()))
    btn = ttk.Button(box, text=message_text("forms.search_again"))
    btn.pack(side="right")

    # Executs the operation of the transfer history and communicates its result.
    def run():
        btn.config(state="disabled")
        combo.pack_forget()
        info.config(text=message_text("uploads.searching_for_onvif_cameras"))
        q = queue.Queue()

        # Run the task in a background thread.
        def worker():
            try:
                q.put(network.discover())
            except OSError:
                q.put([])

        # Apply the result at the end of the transfer history operation.
        def finish():
            if q.empty():
                w.after(100, finish)
                return
            btn.config(state="normal")
            found = q.get()
            info.config(
                text=message_text("forms.detected_on_network", after="    ")
                if found
                else message_text("uploads.no_cameras_detected_enter_the_ip_address")
            )
            if found:
                combo.config(values=found)
                combo.pack(side="left")
                combo.set(message_text("uploads.choose_ip"))
                if not ip.get() and len(found) == 1:
                    combo.current(0)
                    ip.set(found[0])

        threading.Thread(target=worker, daemon=True).start()
        w.after(100, finish)

    btn.config(command=run)
    run()


# Build an icon with an appropriate visual status.
def icon(c, pct, active):
    c.delete("all")
    col = (
        ("#00695e" if c.cget("bg") in ("#b2eee1", "#e6f0f2", "#d7e8eb") else "#6ef2cc")
        if active
        else "#99b6c5"
    )
    c.create_oval(3, 3, 31, 31, outline="#3b566b", width=3)
    if active:
        if pct >= 100:
            c.create_oval(3, 3, 31, 31, outline=col, width=3, tags="fill")
        elif pct:
            c.create_arc(
                3,
                3,
                31,
                31,
                start=90,
                extent=-3.6 * pct,
                style="arc",
                width=3,
                outline=col,
                tags="fill",
            )
    c.create_line(17, 21, 17, 10, fill=col, width=2)
    c.create_line(11, 16, 17, 10, 23, 16, fill=col, width=2)
    c.create_line(11, 23, 23, 23, fill=col, width=2)


# Linkages active transfers with persisting history.
class Uploads:
    # Initialize this object's state and dependencies.
    def __init__(self, book, base=None):
        self.store = None
        self.offset = 0
        self.token = None
        if base:
            try:
                self.store = history_module.Store(base)
            except sqlite3.Error:
                pass
        self.book = book
        self.page = p = ttk.Frame(book, padding=20)
        book.insert(2, p, text=message_text("tray.uploads"))
        from trisbackup.ui import workspace as workspace_module

        p = workspace_module.scroller(p)
        self.paths = {}
        self.badge = None
        self.active = False
        self.row = None
        self.done = 0
        ttk.Label(
            p, text=message_text("uploads.cloud_uploads"), font=("Segoe UI Semibold", 18)
        ).pack(anchor="w")
        strip = tk.Frame(p, bg="#0d2234", padx=15, pady=12)
        strip.pack(fill="x", pady=14)
        self.large = tk.Canvas(strip, width=35, height=35, bg="#0d2234", highlightthickness=0)
        self.large.pack(side="left")
        icon(self.large, 0, False)
        self.state = tk.Label(
            strip,
            text=message_text("uploads.no_active_uploads"),
            font=("Segoe UI Semibold", 12),
            bg="#0d2234",
            fg="#ddf7f9",
        )
        self.state.pack(side="left", padx=10)
        self.bar = ttk.Progressbar(p)
        self.bar.pack(fill="x")

        # Redraw the control using the current layout and theme.
        def draw(value):
            self.bar["value"] = value
            self.paint(value, True)

        self.slide = state_module.Confirmed(draw)
        self.detail = ttk.Label(
            p, text=message_text("uploads.progress_will_appear_when_a_transfer_starts")
        )
        self.detail.pack(anchor="w", pady=10)
        self.head = ttk.Frame(p)
        self.head.pack(fill="x", pady=8)
        ttk.Label(
            self.head, text=message_text("transfers.upload_history"), font=("Segoe UI Semibold", 12)
        ).pack(side="left")
        self.counter50 = ttk.Label(self.head)
        self.counter50.pack(side="right", padx=8)
        self.older = ttk.Button(
            self.head,
            text=message_text("uploads.next"),
            command=lambda: self.reload(self.offset + 20),
        )
        self.older.pack(side="right")
        self.newer = ttk.Button(
            self.head,
            text=message_text("uploads.previous"),
            command=lambda: self.reload(max(0, self.offset - 20)),
        )
        self.newer.pack(side="right", padx=4)
        f = ttk.Frame(p)
        f.pack(fill="both", expand=True)
        self.location = ttk.Label(
            p, text=message_text("uploads.select_a_file_to_view_its_cloud"), wraplength=820
        )
        self.location.pack(anchor="w", pady=6)
        tree = self.tree = tables_module.Table(
            f,
            columns=(
                message_text("history.time"),
                message_text("accounts.camera"),
                message_text("activity.account"),
                message_text("player.file"),
                "MB",
                message_text("history.status"),
                message_text("engine.source"),
            ),
            show="headings",
        )
        for col, width in zip(tree["columns"], [148, 90, 100, 215, 85, 100, 108]):
            tree.heading(
                col, text=message_text("recovery.size") if col == "MB" else col, anchor="w"
            )
            tree.column(col, width=width, minwidth=55)

        # Gets an active selection of the transfer history.
        def select(e):
            if tree.selection():
                self.location.config(text=self.paths.get(tree.selection()[0], ""))

        tree.bind("<<TreeviewSelect>>", select)
        scroll = ttk.Scrollbar(f, command=tree.yview)
        scroll.pack(side="right", fill="y")
        tree.config(yscrollcommand=scroll.set)
        tree.pack(fill="both", expand=True)
        tree.external = self.order38
        if tree.order is None:
            tree.order = message_text("history.time")
            tree.reverse = True
            ttk.Treeview.heading(
                tree, message_text("history.time"), text=message_text("uploads.time")
            )
        if tree.order is not None:
            self.older.config(text=message_text("profiles.next"))
            self.newer.config(text=message_text("history.previous"))
        self.reload(0)

    # Apply the select command to the track.
    def order38(self):
        if not self.store:
            return False
        self.older.config(text=message_text("profiles.next"))
        self.newer.config(text=message_text("history.previous"))
        self.reload(0, True)
        return True

    # Updating the visible data from the transfer history.
    def reload(self, start, sorting=False):
        if (self.row and not sorting) or not self.store:
            return
        selected = self.tree.selection()
        rows = self.store.rows(start, self.tree.order, self.tree.reverse, True, True, limit=21)
        if not rows and start:
            return
        self.tree.delete(*self.tree.get_children())
        self.paths.clear()
        self.offset = start
        self.counter50.config(text=message_text("uploads.page", f"{start // 20 + 1}"))
        self.older.config(state="normal" if len(rows) > 20 else "disabled")
        self.newer.config(state="normal" if start else "disabled")
        for token, at, cam, alias, path, n, state, source46 in rows[:20]:
            if isinstance(at, str) and at[10:11] == "T":
                at = at.replace("T", " ", 1)
            i = self.tree.insert(
                "",
                "end",
                iid=token,
                values=(
                    at,
                    cam,
                    alias,
                    path.split("/")[-1],
                    state_module.size(n),
                    state,
                    source46,
                ),
            )
            self.paths[i] = alias + "   /   " + path
        if selected and self.tree.exists(selected[0]):
            self.tree.selection_set(selected[0])
        else:
            self.location.config(text=message_text("uploads.select_a_file_to_view_its_cloud"))
        if sorting:
            self.tree.yview_moveto(0)

    # Keeping track of the result of the operation.
    def record(self, msg, item=None):
        if not self.store:
            return
        try:
            self.store.put(self.token, item, msg)
        except sqlite3.Error:
            self.location.config(text=message_text("uploads.could_not_save_upload_history"))

    # An association with the panel with an active job.
    def attach(self, b):
        c = self.badge = tk.Canvas(
            b, width=35, height=35, bg="#0d2234", highlightthickness=0, cursor="hand2"
        )
        c.place(relx=1, x=-4, rely=0.5, anchor="e")
        c.bind("<Button-1>", lambda e: self.book.select(self.page))
        self.paint(0, False)

    # Refreshes current data from the online transfer history.
    def paint(self, pct, active):
        if self.badge and isinstance(self.badge.master, tk.Canvas):
            if active:
                self.badge.place(relx=1, x=-4, rely=0.38, anchor="e")
            else:
                self.badge.place_forget()
        for canvas in [self.badge, self.large]:
            if canvas:
                icon(canvas, pct, active)

    # Apply the result at the end of the transfer history operation.
    def finish(self, msg):
        if self.row and msg not in (
            message_text("activity.paused"),
            message_text("imports.pending"),
            message_text("activity.awaiting_verification"),
        ):
            msg = message_text("imports.pending")
        if self.row:
            self.record(msg)
            if self.tree.exists(self.row):
                self.tree.set(self.row, message_text("history.status"), msg)
            self.row = None
        if self.store and self.tree.order is not None:
            self.reload(self.offset)
        if self.active:
            self.slide.set(0)
            self.state.config(text=msg)
            self.paint(0, False)
            self.active = False

    # Updating the visible data from the transfer history.
    def update38(self, state):
        if self.tree.exists(self.row):
            self.tree.set(self.row, message_text("history.status"), state)
        if self.store and self.tree.order == message_text("history.status"):
            self.reload(self.offset, True)

    # Processes the status change of the current file.
    def file(self, item):
        if item.get("waiting"):
            if self.row:
                if self.tree.exists(self.row):
                    self.tree.set(
                        self.row, message_text("history.status"), message_text("summary.waiting")
                    )
                self.state.config(text=item["waiting"])
            return
        if item.get("checking"):
            if self.row:
                self.record(message_text("summary.verifying"))
                self.update38(message_text("summary.verifying"))
            self.detail.config(text=message_text("uploads.checking_cloud_file"))
            return
        if item.get("verified"):
            if self.row:
                self.record(message_text("authorization.verified"))
                self.update38(message_text("authorization.verified"))
                self.row = None
            return
        if self.row:
            self.record(message_text("imports.pending"))
            self.update38(message_text("imports.pending"))
            self.row = None
        if self.offset:
            self.reload(0)
        self.token = uuid.uuid4().hex
        self.record(message_text("uploads.uploading"), item)
        for iid in self.tree.get_children():
            if (
                self.paths.get(iid) == item["account"] + "   /   " + item["path"]
                and self.tree.set(iid, message_text("accounts.camera")) == item["camera"]
                and self.tree.set(iid, message_text("history.status"))
                in (
                    message_text("activity.paused"),
                    message_text("uploads.interrupted"),
                    message_text("imports.pending"),
                    message_text("activity.awaiting_verification"),
                )
            ):
                self.tree.delete(iid)
                self.paths.pop(iid, None)
        self.row = self.tree.insert(
            "",
            0,
            iid=self.token,
            values=(
                history_module.now(),
                item["camera"],
                item["account"],
                item["path"].split("/")[-1],
                state_module.size(item["size"]),
                message_text("uploads.uploading"),
                item.get("source46", message_text("provenance.unknown")),
            ),
        )
        self.paths[self.row] = item["account"] + "   /   " + item["path"]
        if not self.tree.selection():
            self.location.config(text=self.paths[self.row])
        if self.store and self.tree.order is not None:
            self.reload(0, True)
        elif len(self.tree.get_children()) > 20:
            self.older.config(state="normal")
            old = self.tree.get_children()[-1]
            self.paths.pop(old, None)
            self.tree.delete(old)
        self.current_title = item["camera"] + "    /    " + item["account"]
        self.state.config(text=self.current_title)

    # Upgrade progress with the data from the transfer received.
    def progress(self, item):
        if not item.get("total"):
            return
        pct = 100 if item["pct"] >= 100 else min(99.9, item["pct"])
        self.active = True
        self.slide.set(pct)
        self.detail.config(
            text=f"{pct:.1f}".replace(".", ",")
            + message_text("uploads.batch_percent", before=" ", after="   ")
            + item["text"]
        )
        if pct == 0:
            self.detail.config(
                text=message_text("uploads.starting_upload_waiting_for_the_first_block")
            )
        if pct == 99.9:
            self.detail.config(text=message_text("uploads.of_batch_waiting_for_cloud_confirmation"))
        if pct == 100:
            self.detail.config(
                text=message_text("uploads.of_batch", after="   ")
                + state_module.size(item["total"])
                + message_text("uploads.transfer_complete", before="   ")
            )
        if self.row:
            self.state.config(text=self.current_title)
            if self.tree.exists(self.row):
                self.tree.set(
                    self.row,
                    message_text("history.status"),
                    message_text("summary.verifying")
                    if pct >= 100
                    else message_text("uploads.uploading"),
                )
        if pct >= 100:
            self.state.config(
                text=message_text("uploads.batch_verified", after="   ")
                + item["text"].split("    ")[0]
            )
            self.active = False
            self.slide.set(0)
            self.paint(0, False)
            self.detail.configure(text=message_text("uploads.no_pending_uploads_in_this_batch_see"))
