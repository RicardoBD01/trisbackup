# Route worker messages to progress indicators and the activity log.

import sys
import tkinter as tk
import tkinter.scrolledtext as st
from datetime import datetime as D
from tkinter import messagebox as msg
from tkinter import ttk
from typing import TYPE_CHECKING

from trisbackup.backup import batches as lots
from trisbackup.backup import coverage as cov
from trisbackup.backup import estimates as estimates_module
from trisbackup.backup.retries import Agenda
from trisbackup.cameras import connection as connection_module
from trisbackup.cloud import folders as folders_module
from trisbackup.messages import message_text
from trisbackup.notifications.center import Center
from trisbackup.playback.player import Viewer as Explorer
from trisbackup.system import history as history_module
from trisbackup.ui import imports as imports_module
from trisbackup.ui import state as state_module
from trisbackup.ui import uploads as uploads_module
from trisbackup.ui.transfers import Summary

if TYPE_CHECKING:
    from .application import Application


# Processes the messages of the workers and refreshes the transfers.
class ActivityController:
    # Initialize this object's state and dependencies.
    def __init__(self, ctx: "Application"):
        self.ctx = ctx

    # Connects the uploading history with pause and resumption actions.
    def setup_transfers(self):
        self.ctx.explorer = Explorer(self.ctx.view)
        self.ctx.uploads = uploads_module.Uploads(self.ctx.book, self.ctx.base)
        self.ctx.app.uploads = self.ctx.uploads
        ttk.Button(
            self.ctx.uploads.head,
            text=message_text("activity.vms_imports"),
            command=lambda: imports_module.show(self.ctx.app, self.ctx.base, self.ctx.cams),
        ).pack(side="left", padx=10)
        self.upload_bar = ttk.Frame(self.ctx.uploads.head.master)
        self.upload_bar.pack(fill="x", before=self.ctx.uploads.head)
        self.pauseButton = ttk.Button(
            self.upload_bar,
            text=message_text("activity.pause"),
            command=lambda: self.ctx.sync_controller.pause(),
        )
        self.pauseButton.pack(side="left", padx=4)
        self.pick = ttk.Combobox(self.upload_bar, state="readonly", width=20)
        self.resumeButton = ttk.Button(
            self.upload_bar,
            text=message_text("activity.resume"),
            style="Go.TButton",
            command=self.resume_sync,
        )
        self.resumeButton.pack(side="left", padx=4)
        self.ctx.button(
            self.upload_bar,
            message_text("activity.view_pending_recordings"),
            self.ctx.pending_controller.open_pending,
        )
        ttk.Button(
            self.upload_bar,
            text=message_text("folders.open_cloud_folder"),
            command=self.open_upload_folder,
        ).pack(side="right")
        self.ctx.app.center30 = self.ctx.center = self.ctx.explorer.center = Center(
            self.ctx.app, self.ctx.top, self.ctx.sty, self.ctx.explorer, self.ctx.base
        )
        self.ctx.app.transfers35 = self.ctx.transfers = Summary(
            self.ctx.app,
            self.ctx.top,
            self.ctx.badgeLabel,
            dict(down=self.open_downloads, up=lambda: self.ctx.book.select(self.ctx.uploads.page)),
        )
        self.ctx.flow.transfers35 = self.ctx.transfers

    # Initiates monitoring of cover interruptions.
    def prepare_app(self):
        self.cuts = {}

    # Creates event record and the download filter.
    def setup_log(self):
        self.ctx.bars = {}
        for self.passkey, self.row_title in [
            ("down", message_text("activity.sd_card")),
            ("up", message_text("estimates.cloud")),
        ]:
            self.track = ttk.Frame(self.ctx.flow.tracks)
            self.track.pack(fill="x", pady=2)
            ttk.Label(self.track, text=self.row_title, width=10).pack(side="left")
            self.toolbar = ttk.Progressbar(self.track, length=190)
            self.toolbar.pack(side="left", padx=6)
            self.msg_ = ttk.Label(self.track, text=message_text("summary.waiting"))
            self.msg_.pack(side="left")
            self.ctx.bars[self.passkey] = (self.toolbar, self.msg_)
        self.ctx.progress = estimates_module.Progress(self.ctx.base)
        self.ctx.flow.progress = self.ctx.progress
        self.batch_summary = ttk.Label(self.ctx.flow.more53, font=("Segoe UI Semibold", 10))
        self.cloud_slide = state_module.Confirmed(
            lambda v: self.ctx.bars["up"][0].configure(value=v)
        )
        self.ctx.heading(self.ctx.journal, message_text("activity.recent_activity"))
        self.ctx.instructions(
            self.ctx.journal,
            message_text("activity.last_lines_and_current_activity_see_history"),
        )
        self.journalRow = self.ctx.row(self.ctx.journal)
        self.ctx.button(
            self.journalRow, message_text("activity.back_to_backup"), self.ctx.go_home, True
        )
        self.only = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            self.journalRow,
            text=message_text("activity.downloads_only"),
            variable=self.only,
            command=self.filter_log,
        ).pack(side="left", padx=9)
        self.ctx.alert = ttk.Label(
            self.ctx.journal,
            text=message_text("activity.no_checks_this_session"),
            font=("Segoe UI Semibold", 10),
            anchor="w",
        )
        self.ctx.alert.pack(fill="x", pady=6)
        self.out = st.ScrolledText(
            self.ctx.journal,
            bg=self.ctx.navy,
            fg="#e4f5f3",
            font=(message_text("activity.consoles"), 10),
            padx=10,
            pady=8,
            height=5,
            state="disabled",
            wrap="word",
        )
        self.out.pack(fill="both", expand=True)
        self.out.config(state="normal")
        self.out.insert("end", "".join(history_module.tail(self.ctx.base / "activity.txt", 500)))
        self.out.see("end")
        self.out.config(state="disabled")

    # Determines if an entry from the registry corresponds to a download.
    def is_download(self, line):
        return (
            " Regular " in line
            or message_text("engine.motion", before=" ", after=" ") in line
            or message_text("activity.downloaded") in line
            or (message_text("cycle.checking", after=" ") in line)
            or (message_text("activity.sd_priority") in line)
        )

    # Upgrade the visible lines as per the filter.
    def filter_log(self):
        lines = history_module.tail(self.ctx.base / "activity.txt", 500)
        self.out.config(state="normal")
        self.out.delete("1.0", "end")
        self.out.insert(
            "end", "".join((x for x in lines if not self.only.get() or self.is_download(x)))
        )
        self.out.see("end")
        self.out.config(state="disabled")

    # Apply the workers ' events to their views and their history.
    def pump(self):
        before55 = {k: r.copy() for k, r in self.ctx.transfers.rows.items()}
        if (
            not self.ctx.busy
            and ("--prueba-inicio" not in sys.argv)
            and self.ctx.status.get().startswith(
                (message_text("activity.manual_sync"), message_text("activity.test_running"))
            )
        ):
            self.ctx.status.set(
                message_text("activity.test_running_separate_process")
                if self.ctx.view.active()
                else message_text("activity.sync_paused")
            )
        while not self.ctx.events.empty():
            item = self.ctx.events.get()
            if isinstance(item, dict):
                if "reset" in item:
                    self.cuts.clear()
                if "stage52" in item:
                    self.ctx.app.inc51.advance(item)
                    continue
                if "incident51" in item:
                    self.ctx.center.add(
                        message_text("activity.issue"), item["name"] + " · " + item["incident51"]
                    )
                    continue
                if "coverage37" in item:
                    self.cuts[item["coverage37"]] = item["name"]
                    continue
                self.ctx.progress.observe(item)
                if "queue36" in item or "remaining36" in item:
                    continue
                if "errors" in item and self.ctx.batch_rows:
                    self.ctx.pending_controller.preview_batch()
                self.ctx.transfers.observe(item)
                if item.get("kind") == "clip54":
                    continue
                if "end35" in item:
                    k = item["end35"]
                    if item.get("failed35"):
                        if k == "up":
                            self.ctx.uploads.finish(message_text("activity.awaiting_verification"))
                        self.ctx.bars[k][1].config(
                            text=message_text("activity.interrupted_check_the_log")
                        )
                    continue
                if "index31" in item:
                    cam = item["index31"]
                    n = item["count"]
                    if n and item.get("fresh37", True):
                        note31 = (
                            message_text("activity.pending_clip", cam["name"])
                            if n == 1
                            else message_text(
                                "activity.clips_without_backups_open_pending_to_choose",
                                f"{cam['name']}",
                                f"{n}",
                            )
                        )
                        self.ctx.center.add(message_text("activity.backup"), note31)

                        # Moves the view to the select destination.
                        def go31(name=cam["name"]):
                            self.ctx.camera_selector.set(name)
                            self.ctx.pending_controller.open_pending()

                        self.ctx.pending_controller.send_notification(
                            message_text("activity.pending_recordings"), note31, False, go31
                        )
                    self.ctx.flow.nav["pending"].config(
                        text=message_text("activity.pending")
                        if n
                        else message_text("activity.pending_eaf186")
                    )
                    if not self.ctx.camera_selector.get() or (
                        self.ctx.camera_selector.get() == cam["name"] and (not self.ctx.batch_rows)
                    ):
                        self.ctx.pending_controller.reload_data()
                    continue
                if "job28" in item:
                    self.ctx.flow.begin(item["job28"], False)
                if item.get("kind") == "block29" and self.ctx.flow.job == "batch":
                    continue
                self.ctx.flow.observe(item)
                if item.get("kind") == "block29":
                    continue
                if "pair28" in item:
                    self.ctx.app.inc51.refresh()
                if "pair28" in item or "stage28" in item or "retry28" in item:
                    continue
                if "linkerror" in item:
                    self.ctx.app.cloud27 = item["linkerror"]
                    self.ctx.alert.config(text=self.ctx.app.cloud27, foreground="#a43714")
                    msg.showwarning(
                        message_text("activity.account_linking"),
                        self.ctx.app.cloud27,
                        parent=self.ctx.app,
                    )
                    continue
                if "linked" in item:
                    self.ctx.profile_controller.linked_account(item["linked"])
                    continue
                if "index23" in item:
                    self.ctx.sync_controller.refresh_index()
                    continue
                if item.get("kind") == "upload-file":
                    self.ctx.uploads.file(item)
                    continue
                if item.get("kind") == "up":
                    self.ctx.uploads.progress(item)
                    if 99.9 < item["pct"] < 100:
                        item["pct"] = 99.9
                if "reset" in item:
                    self.ctx.in_cycle = True
                    self.cloud_slide.set(0)
                    for bar, txt in self.ctx.bars.values():
                        bar["value"] = 0
                        txt.config(text=message_text("summary.waiting"))
                    self.ctx.alert.config(
                        text=message_text("activity.checking_backups"), foreground=self.ctx.teal
                    )
                elif "errors" in item:
                    self.ctx.uploads.finish(
                        message_text("activity.awaiting_verification")
                        if item["errors"]
                        else message_text("activity.sync_complete")
                    )
                    self.ctx.in_cycle = False
                    self.cloud_slide.set(0)
                    for bar, txt in self.ctx.bars.values():
                        bar["value"] = 0
                        txt.config(text=message_text("activity.no_active_transfer"))
                    if not item["errors"]:
                        self.ctx.bars["up"][1].config(
                            text=message_text("activity.no_pending_uploads")
                        )
                    self.ctx.view.update()
                    self.ctx.recovery.reload()
                    self.ctx.app.inc51.refresh()
                    issues = item["errors"]
                    fresh, newerrors = cov.changes(
                        self.ctx.base, self.cuts, issues, item.get("full37", False)
                    )
                    if fresh:
                        detail = cov.describe(self.cuts[fresh[0]], fresh[0])
                        if len(fresh) > 1:
                            detail += message_text("activity.more", f"{len(fresh) - 1}", before=" ")
                        self.ctx.center.add(message_text("activity.coverage"), detail)
                        if not newerrors:
                            self.ctx.pending_controller.send_notification(
                                message_text("activity.sd_card_coverage"),
                                detail,
                                False,
                                lambda: self.ctx.book.select(self.ctx.view.dash),
                            )
                    if newerrors:
                        detail = str(newerrors[0])
                        self.ctx.center.add(message_text("accounts.error"), detail)
                        camera53 = next(
                            (c for c in self.ctx.cams if detail.startswith(c["name"] + " · ")), None
                        )
                        action53 = (
                            (lambda c=camera53: self.ctx.app.inc51.open(c))
                            if camera53 and message_text("cycle.quarantined") in detail
                            else lambda t=history_module.now(), s=detail: self.ctx.app.inc51.jump(
                                t, s
                            )
                        )
                        self.ctx.pending_controller.send_notification(
                            message_text("activity.check_your_backup"), detail, True, action53
                        )
                    elif not issues and self.ctx.flow.confirmed:
                        self.ctx.center.add(
                            message_text("activity.backup"),
                            self.ctx.flow.last + " · " + self.ctx.flow.result,
                        )
                        self.ctx.pending_controller.send_notification(
                            message_text("activity.backup_complete"),
                            self.ctx.flow.last.rsplit("  ·  ", 1)[0]
                            + message_text(
                                "activity.video_and_index_verified_click_to_open", before=" "
                            ),
                            action=self.ctx.open_library,
                        )
                    covered37 = bool(self.cuts)
                    self.cuts.clear()
                    self.ctx.center.check()
                    self.ctx.alert.config(
                        text=message_text("activity.issue_count", str(len(issues)), after=" ")
                        + issues[0][:90]
                        if issues
                        else message_text("activity.transfer_successful_see_coverage_in_overview")
                        if covered37
                        else message_text("activity.check_finished_without_issues", after=" ")
                        + D.now().strftime("%H:%M:%S"),
                        foreground="#a43714" if issues else self.ctx.teal,
                    )
                    due = Agenda(self.ctx.base).next(
                        [
                            (a, None)
                            for a in self.ctx.accounts
                            if any((c["account"] == a["id"] for c in self.ctx.cams))
                        ]
                    )
                    self.ctx.flow.retry = (
                        message_text("activity.cloud_retry", after=" ")
                        + D.fromtimestamp(due).strftime("%H:%M:%S")
                        if due and self.ctx.flow.deadline
                        else ""
                    )
                    if due:
                        self.ctx.alert.config(
                            text=message_text(
                                "activity.pending_cloud_uploads_retry_from", after=" "
                            )
                            + D.fromtimestamp(due).strftime("%d/%m %H:%M:%S")
                            + message_text("activity.with_automatic_sync_active", before=" "),
                            foreground="#a43714",
                        )
                else:
                    bar, txt = self.ctx.bars[item["kind"]]
                    value = item["pct"] if item.get("total", 1) else 0
                    if item["kind"] == "up" and (value >= 100 or not item.get("total")):
                        self.cloud_slide.set(0)
                        txt.config(text=message_text("activity.no_pending_uploads"))
                        continue
                    if item["kind"] == "up":
                        self.cloud_slide.set(value)
                    else:
                        bar["value"] = value
                    detail = item["text"]
                    if item["kind"] == "up" and item.get("total"):
                        if value == 0:
                            detail = message_text("activity.waiting_for_the_first_verified_block")
                        elif value >= 99.9 and value < 100:
                            detail = message_text("activity.checking_the_latest_data")
                    txt.config(text=detail)
                continue
            if isinstance(item, tuple):
                self.ctx.profile_controller.askdrive(*item)
                continue
            if item is None:
                self.ctx.progress.reset()
                self.ctx.transfers.observe({"reset": True})
                if self.ctx.flow.state in ("working", "waiting"):
                    self.ctx.flow.state = "idle"
                    self.ctx.flow.deadline = None
                    self.ctx.flow.retry = ""
                    self.ctx.flow.pending = False
                    self.cloud_slide.set(0)
                    for bar, txt in self.ctx.bars.values():
                        bar["value"] = 0
                        txt.config(text=message_text("activity.paused"))
                if self.ctx.batch_paused is not None:
                    auto31 = self.ctx.batch_paused
                    self.ctx.batch_paused = None
                    self.ctx.pending_controller.reload_data()
                    if auto31 and (not self.ctx.stop.is_set()) and (not self.ctx.windows.closing):
                        self.ctx.app.after_idle(self.ctx.sync_controller.schedule)
                self.ctx.in_cycle = False
                self.ctx.uploads.finish(
                    message_text("activity.paused")
                    if self.ctx.stop.is_set()
                    else message_text("activity.transfer_finished")
                )
                self.ctx.busy = False
                self.ctx.status.set(message_text("activity.sync_paused"))
                self.ctx.flow.paint()
                self.ctx.profile_controller.refresh()
                self.ctx.view.update()
                self.ctx.recovery.reload()
                continue
            if item.startswith(message_text("activity.operation_paused")):
                self.ctx.center.add(
                    message_text("activity.backup"),
                    message_text("activity.operation_paused_b9d542"),
                )
            if (
                item.startswith(message_text("activity.operation_paused"))
                and self.ctx.batch_paused is not None
            ):
                self.ctx.log(message_text("activity.pause_saved_resume_from_uploads"))
                self.ctx.pending_controller.send_notification(
                    message_text("activity.pause_saved"),
                    message_text("activity.continue_under_uploads_resume"),
                )
            if item.startswith(message_text("activity.operation_paused")):
                self.ctx.alert.config(
                    text=message_text("activity.interrupted_pending_items_will_be_checked_on"),
                    foreground="#a43714",
                )
            if item.startswith("ERROR") and (not self.ctx.in_cycle):
                self.ctx.center.add(message_text("accounts.error"), item)
                self.ctx.pending_controller.send_notification(
                    message_text("activity.review_the_operation"), item, True
                )
            line = history_module.now() + "  " + item + "\n"
            if not self.only.get() or self.is_download(line):
                self.out.config(state="normal")
                self.out.insert("end", line)
                self.out.see("end")
                self.out.config(state="disabled")
            with (self.ctx.base / "activity.txt").open("a", encoding="utf8") as f:
                f.write(line)
        text36 = self.ctx.progress.text()
        if text36 and not self.ctx.transfers.rows:
            self.batch_summary.configure(
                text=message_text("activity.pending_now", after="    ") + text36
            )
            if not self.batch_summary.winfo_manager():
                self.batch_summary.pack(anchor="w", before=self.ctx.flow.tracks, pady=1)
        elif self.batch_summary.winfo_manager():
            self.batch_summary.pack_forget()
        if before55 != self.ctx.transfers.rows:
            self.ctx.flow.paint()
        if self.ctx.tray:
            self.ctx.tray.offline = self.ctx.app.profiles50.alert
            self.ctx.tray.retry50 = self.ctx.app.profiles50.reconnect
            self.ctx.tray.status(
                connection_module.tip(
                    self.ctx.cams,
                    self.ctx.monitor,
                    self.ctx.modevar.get(),
                    self.ctx.busy,
                    self.ctx.in_cycle,
                    self.ctx.status.get(),
                    self.ctx.stop.is_set(),
                    self.ctx.flow,
                ),
                self.ctx.transfers.rows,
            )
        self.refresh_controls()
        self.ctx.app.after(300, self.pump)

    # The outstanding work of today's selection continues.
    def resume_sync(self):
        if self.ctx.busy and (
            self.ctx.in_cycle
            or self.ctx.status.get() != message_text("connection.automatic_backup_on")
        ):
            return
        name = self.pick.get()
        if name in (message_text("activity.general_backup"), ""):
            if not self.ctx.busy:
                self.ctx.start_backup()
            return
        c = next(
            (
                x
                for x in self.ctx.flow.valid()
                if x["name"] == name and lots.path(self.ctx.base, x, "plan").exists()
            ),
            None,
        )
        if not c:
            return msg.showinfo(
                message_text("activity.batch"),
                message_text("activity.selection_no_longer_available_refresh_pending"),
            )
        self.ctx.camera_selector.set(name)
        self.ctx.pending_controller.reload_data()
        self.ctx.pending_controller.run_batch()

    # Adjust pause buttons and resume work status.
    def refresh_controls(self):
        if self.ctx.book.select() != str(self.ctx.uploads.page):
            return
        jobs = [
            x["name"] for x in self.ctx.flow.valid() if lots.path(self.ctx.base, x, "plan").exists()
        ]
        opts = jobs + ([message_text("activity.general_backup")] if not self.ctx.busy else [])
        if tuple(self.pick.cget("values") or ()) != tuple(opts):
            self.pick.configure(values=opts)
            self.pick.set(
                self.ctx.camera_selector.get()
                if self.ctx.camera_selector.get() in jobs
                else opts[0]
                if opts
                else ""
            )
        waiting = not self.ctx.busy or (
            not self.ctx.in_cycle
            and self.ctx.status.get() == message_text("connection.automatic_backup_on")
            and (not self.ctx.stop.is_set())
        )
        self.resumeButton.config(state="normal" if opts and waiting else "disabled")
        self.pauseButton.config(
            state="normal" if self.ctx.busy and (not self.ctx.stop.is_set()) else "disabled"
        )
        if len(opts) > 1 and (not self.pick.winfo_manager()):
            self.pick.pack(side="left", before=self.resumeButton, padx=4)
        elif len(opts) <= 1:
            self.pick.pack_forget()
        if waiting and jobs and (not self.ctx.busy):
            self.ctx.uploads.state.config(
                text=message_text("activity.batch_saved", after=" ") + self.pick.get()
                if self.pick.get() in jobs
                else message_text("activity.main_backup_paused")
            )

    # Open the cloud path of the chosen file.
    def open_upload_folder(self):
        selection = self.ctx.uploads.tree.selection()
        if not selection:
            return folders_module.choose(
                self.ctx.profile_controller.win,
                self.ctx.base,
                self.ctx.rc,
                self.ctx.cams,
                self.ctx.accounts,
            )
        iid = selection[0]
        alias = self.ctx.uploads.tree.set(iid, message_text("activity.account"))
        value = self.ctx.uploads.paths.get(iid, "")
        try:
            if not value.startswith(alias + "   /   "):
                raise ValueError(message_text("activity.refresh_the_selected_history_entry"))
            a, path = folders_module.historical(alias, value[len(alias) + 7 :], self.ctx.accounts)
        except ValueError as ex:
            return msg.showinfo(message_text("activity.upload_folder"), str(ex))
        folders_module.launch(
            self.ctx.profile_controller.win,
            self.ctx.base,
            self.ctx.rc,
            a,
            path,
            self.ctx.uploads.tree.set(iid, message_text("accounts.camera")),
        )

    # Sail to card downloads.
    def open_downloads(self):
        self.ctx.book.select(self.ctx.main)
        if "down" in self.ctx.transfers.rows:
            self.ctx.flow.show("home")
            self.ctx.flow.paint()
        else:
            self.only.set(True)
            self.filter_log()
            self.ctx.flow.show("log")
