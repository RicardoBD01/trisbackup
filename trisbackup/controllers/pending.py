# Coordinate historical recording selection and backup.

import math
import tkinter as tk
from tkinter import messagebox as msg
from tkinter import ttk
from typing import TYPE_CHECKING

from trisbackup.backup import batches as lots
from trisbackup.backup import coverage as cov
from trisbackup.backup.engine import dt, require
from trisbackup.cameras import access as access_module
from trisbackup.messages import message_text
from trisbackup.system import history as history_module
from trisbackup.ui import panel
from trisbackup.ui.pending import Chart

if TYPE_CHECKING:
    from .application import Application


# Convert the selection of old recordings into a backup range.
class PendingController:
    # Initialize this object's state and dependencies.
    def __init__(self, ctx: "Application"):
        self.ctx = ctx

    # Creates the range selector, the range options and its preview.
    def setup_ui(self):
        self.ctx.pending = self.ctx.flow.pages["pending"]
        self.ctx.camera_selector = tk.StringVar()
        self.range_start = tk.StringVar()
        self.range_end = tk.StringVar()
        self.batch_limit = tk.StringVar(value="500")
        self.kind = tk.StringVar(value=message_text("pending.minutes"))
        self.value = tk.StringVar(value="60")
        self.ctx.batch_rows = []
        self.ctx.batch_paused = None
        self.ctx.notifier = None
        self.ctx.batch_row = self.ctx.row(self.ctx.pending)
        self.choose = ttk.Combobox(
            self.ctx.batch_row, textvariable=self.ctx.camera_selector, state="readonly", width=20
        )
        self.choose.pack(side="left", padx=(0, 8))
        self.choose.bind("<<ComboboxSelected>>", self.reload_data)
        self.ctx.button(
            self.ctx.batch_row, message_text("pending.refresh_list"), lambda: self.run_batch(True)
        )
        self.info = ttk.Label(self.ctx.pending, justify="left")
        self.info.pack(anchor="w", fill="x")
        self.total = ttk.Label(self.ctx.pending, font=("Segoe UI Semibold", 11))
        self.total.pack(anchor="w", fill="x", pady=(2, 5))
        self.graph = Chart(self.ctx.pending, self.choose_range, self.ctx.app.factor30)
        self.graph.c.configure(height=round(91 * self.ctx.app.factor30))
        self.batch_panel = ttk.Frame(self.ctx.pending)
        self.batch_panel.pack(fill="both", expand=True, pady=(6, 0))
        self.batch_panel.columnconfigure(0, weight=1)
        self.ctx.left = ttk.Frame(self.batch_panel)
        self.ctx.left.grid(row=0, column=0, sticky="new", padx=(0, 14))
        self.ctx.left.columnconfigure(1, weight=1)
        self.group_title(0, message_text("pending.choose_a_time_range"))
        self.batch_fields = []
        for self.index, (self.slot, self.field_name, self.var) in enumerate(
            [
                (1, message_text("pending.from"), self.range_start),
                (2, message_text("pending.to"), self.range_end),
                (6, message_text("pending.split_by"), self.kind),
                (7, message_text("pending.minutes_per_video"), self.value),
                (8, message_text("pending.batch_limit_mb"), self.batch_limit),
            ]
        ):
            self.lab = ttk.Label(self.ctx.left, text=self.field_name)
            self.lab.grid(row=self.slot, column=0, sticky="w", padx=(0, 12))
            if self.index == 3:
                self.unit = self.lab
            self.input_field = (
                ttk.Combobox(
                    self.ctx.left,
                    textvariable=self.var,
                    values=[message_text("pending.minutes"), message_text("pending.approx_mb")],
                    state="readonly",
                    width=16,
                )
                if self.var == self.kind
                else ttk.Entry(self.ctx.left, textvariable=self.var, width=19)
            )
            self.input_field.grid(row=self.slot, column=1, sticky="ew", pady=2)
            self.batch_fields.append(self.input_field)
        self.ctx.quick = ttk.Frame(self.ctx.left)
        self.ctx.quick.grid(row=3, columnspan=2, sticky="w", pady=(4, 2))
        self.ctx.button(
            self.ctx.quick,
            message_text("pending.first_day"),
            lambda: (
                self.ctx.batch_rows and self.choose_range(*[self.ctx.batch_rows[0][0][:10]] * 2)
            ),
        )
        self.ctx.button(
            self.ctx.quick,
            message_text("pending.last_day"),
            lambda: (
                self.ctx.batch_rows and self.choose_range(*[self.ctx.batch_rows[-1][0][:10]] * 2)
            ),
        )
        self.ctx.button(self.ctx.quick, message_text("pending.entire_period"), self.choose_range)
        self.group_title(5, message_text("pending.configure_videos"))
        self.batch_help = ttk.Label(
            self.ctx.left,
            text=message_text("pending.the_limit_applies_to_the_entire_batch"),
            justify="left",
            wraplength=350,
        )
        self.batch_help.grid(row=9, columnspan=2, sticky="we", pady=(6, 0))
        self.ctx.left.bind(
            "<Configure>", lambda e: self.batch_help.config(wraplength=max(180, e.width - 5))
        )
        self.ctx.batch_card = tk.Frame(self.batch_panel, bg="#102e43", padx=16, pady=12)
        self.ctx.batch_card.grid(row=0, column=1, sticky="new")
        self.batch_text(message_text("pending.this_batch"), 12, "#79efda", 0)
        self.amount = self.batch_text("", 12, "white", 2)
        self.batch_bar = ttk.Progressbar(self.ctx.batch_card, style="Space.Horizontal.TProgressbar")
        self.batch_bar.pack(fill="x", pady=(5, 0))
        self.usage = self.batch_text("")
        self.previewLabel = self.batch_text("", 10, "white", 7)
        self.dest = self.batch_text("", 10, "#79efda", 5)
        self.ctx.tip = self.batch_text(
            message_text("pending.estimate_based_on_source_size_and_measured"),
            9,
        )
        self.ctx.batch_card.bind("<Configure>", self.wrap_text)
        self.ctx.sync_button = ttk.Button(
            self.ctx.batch_card,
            text=message_text("pending.sync_now"),
            command=self.run_batch,
            style="Go.TButton",
        )
        self.ctx.sync_button.pack(fill="x", pady=(9, 0))
        self.ctx.batch_row = ttk.Frame(self.batch_panel)
        self.ctx.batch_row.grid(row=1, column=1, sticky="ew", pady=5)
        self.ctx.button(
            self.ctx.batch_row,
            message_text("activity.pause"),
            lambda: self.ctx.sync_controller.pause(),
        )
        self.ctx.button(
            self.ctx.batch_row,
            message_text("pending.view_uploads"),
            lambda: self.ctx.book.select(self.ctx.uploads.page),
        )
        for self.variable in (
            self.range_start,
            self.range_end,
            self.batch_limit,
            self.kind,
            self.value,
        ):
            self.variable.trace_add("write", self.preview_batch)
        self.ctx.button(
            self.ctx.batch_row, message_text("pending.change_selection"), self.release_batch
        )
        self.batch_panel.bind("<Configure>", self.adjust_width, add="+")
        self.ctx.flow.nav["pending"].config(command=self.open_pending)

    # Open the selection of outstanding recordings.
    def open_pending(self):
        self.ctx.windows.restore()
        self.ctx.book.select(self.ctx.main)
        self.ctx.flow.show("pending")
        self.reload_data()

    # Deliver the notice to the set-up channel.
    def send_notification(self, title, text, warning=False, action=None):
        self.ctx.notification_delivery.send(
            self.ctx.notifier, self.ctx.tray, title, text, warning, action
        )

    # Find the select profile from the pending items panel.
    def selected_camera(self):
        return next(
            (c for c in self.ctx.flow.valid() if c["name"] == self.ctx.camera_selector.get()), None
        )

    # Updating selection and card index.
    def reload_data(self, *args):
        names = [c["name"] for c in self.ctx.flow.valid()]
        self.choose.config(values=names)
        if self.ctx.camera_selector.get() not in names:
            self.ctx.camera_selector.set(names[0] if names else "")
        c = self.selected_camera()
        self.ctx.batch_rows = []
        if not c:
            self.graph.load([], False)
            self.preview_batch()
            self.info.config(text=message_text("pending.link_a_camera_to_an_account_to"))
            return
        info = lots.load(lots.path(self.ctx.base, c, "indice"))
        job = lots.load(lots.path(self.ctx.base, c, "plan"))
        self.ctx.batch_rows = info.get("rows", [])
        self.info.config(
            text=("VMS · " if c.get("link41") == access_module.REMOTE else "")
            + (
                str(len(self.ctx.batch_rows))
                + message_text("pending.clips_checked", before=" ", after=" ")
                + info["stamp"]
                if info
                else message_text("pending.not_checked")
            )
        )
        self.graph.load(self.ctx.batch_rows, bool(job))
        self.ctx.app.loading32 = True
        for w in self.ctx.quick.winfo_children():
            w.config(state="disabled" if job else "normal")
        for w in self.ctx.batch_row.winfo_children():
            if w.cget("text") == message_text("pending.change_selection"):
                if job:
                    w.pack(side="left")
                else:
                    w.pack_forget()
        sel = job.get("rows") or self.ctx.batch_rows
        self.range_start.set(sel[0][0] if sel else "")
        self.range_end.set(sel[-1][1] if sel else "")
        mb = job.get("mb", c.get("size31", 0))
        self.kind.set(message_text("pending.approx_mb") if mb else message_text("pending.minutes"))
        self.value.set(str(mb or job.get("mins", c["mins"])))
        self.batch_limit.set(str(c.get("batch31") or 500))
        if job:
            self.batch_limit.set(
                str(job.get("cap33", math.ceil(sum((r[2] for r in sel)) / 1000000.0)))
            )
        for w in self.batch_fields:
            w.config(
                state="disabled" if job else "readonly" if isinstance(w, ttk.Combobox) else "normal"
            )
        self.ctx.app.loading32 = False
        self.ctx.sync_button.config(
            text=message_text("pending.resume_batch") if job else message_text("pending.sync_now")
        )
        self.preview_batch()

    # Figure out what fragments fit into the pits.
    def selected_item(self):
        c = self.selected_camera()
        require(c, message_text("pending.choose_a_camera"))
        job = lots.load(lots.path(self.ctx.base, c, "plan"))
        if job:
            return job
        n = int(self.value.get())
        size = self.kind.get() != message_text("pending.minutes")
        require(n > 0, message_text("pending.enter_a_positive_value"))
        return lots.plan(
            c,
            lots.select(
                self.ctx.batch_rows,
                dt(self.range_start.get()),
                dt(self.range_end.get()),
                int(self.batch_limit.get()),
            ),
            c["mins"] if size else n,
            n if size else 0,
        )

    # Shows an estimated range and size before synchronization.
    def preview_batch(self, *args):
        if getattr(self.ctx.app, "loading32", False):
            return
        c = self.selected_camera()
        try:
            n36 = int(self.value.get())
            mb36 = self.kind.get() != message_text("pending.minutes")
            self.total.config(
                text=message_text("pending.entire_list", after="    ")
                + self.ctx.progress.manual(
                    self.ctx.batch_rows, 1 if mb36 else n36, n36 if mb36 else 0
                )
                if self.ctx.batch_rows
                else message_text("pending.no_clips_listed_click_refresh_list_to")
            )
        except (ValueError, OverflowError):
            self.total.config(text=message_text("pending.choose_a_valid_duration_or_size"))
        self.graph.lo = self.range_start.get()[:10]
        self.graph.hi = self.range_end.get()[:10]
        self.graph.draw()
        self.unit.config(
            text=message_text("pending.minutes_per_video")
            if self.kind.get() == message_text("pending.minutes")
            else message_text("pending.mb_per_video_approx")
        )
        a = next((a for a in self.ctx.accounts if c and a["id"] == c["account"]), None)
        self.dest.config(
            text=message_text("pending.destination", after="   ")
            + self.ctx.label(a)
            + " / "
            + (c.get("cloud") or message_text("pending.default"))
            if a
            else ""
        )
        try:
            plan36 = self.selected_item()
            selected = plan36["rows"]
            n = sum((r[2] for r in selected))
            limit = int(self.batch_limit.get())
            pct = min(100, n / 10000 / limit)
            self.amount.config(
                text=self.ctx.progress.manual(selected, plan36["mins"], plan36["mb"])
            )
            self.batch_bar.config(value=pct)
            self.usage.config(
                text=message_text(
                    "pending.of_the_limit_of_mb", f"{pct:.0f}", f"{limit}", after="   "
                )
                + str(len(selected))
                + (
                    message_text("pending.clip", before=" ")
                    if len(selected) == 1
                    else message_text("pending.clips", before=" ")
                )
            )
            text = (
                message_text("pending.from", after="   ")
                + selected[0][0]
                + message_text("pending.to", before="\n", after="    ")
                + selected[-1][1]
            )
            self.ctx.sync_button.config(state="normal")
        except Exception as e:
            self.amount.config(text=message_text("pending.no_selection"))
            self.batch_bar.config(value=0)
            self.usage.config(text="")
            self.ctx.sync_button.config(state="disabled")
            text = (
                message_text("pending.refresh_the_list_to_check_the_sd")
                if not self.ctx.batch_rows
                else message_text("pending.use_yyyy_mm_dd_hh_mm_ss")
                if "invalid" in str(e).lower()
                else str(e)
            )
        self.previewLabel.config(text=text)

    # Check the available recordings on the card.
    def index_recordings(self, c, force=False):
        info = lots.scan(self.ctx.base, c, self.ctx.stop, self.ctx.log, force)
        rows = list(lots.uncovered(info["rows"], lots.spans(self.ctx.base, c)))
        self.ctx.events.put(
            dict(
                index31=c,
                count=len(rows),
                fresh37=cov.pending_notice(self.ctx.base, lots.scope(c), rows),
            )
        )

    # Starts or renews the transfer of the chosen batch.
    def run_batch(self, scan=False):
        c = self.selected_camera()
        if not c:
            return
        if self.ctx.busy and (
            self.ctx.in_cycle
            or self.ctx.status.get() != message_text("connection.automatic_backup_on")
        ):
            return msg.showinfo(
                message_text("application.task_in_progress"),
                message_text("pending.wait_for_the_check_to_finish_or"),
            )
        auto = self.ctx.busy and (not self.ctx.stop.is_set())
        if not scan:
            try:
                job = self.selected_item()
            except Exception as e:
                return msg.showwarning(message_text("pending.check_the_selection"), str(e))
            a = next((a for a in self.ctx.accounts if a["id"] == c["account"]))
            if not msg.askyesno(
                message_text("pending.sync_a_batch"),
                c["name"]
                + " → "
                + self.ctx.label(a)
                + "\n"
                + self.amount.cget("text")
                + " · "
                + self.usage.cget("text")
                + "\n"
                + self.previewLabel.cget("text")
                + message_text("pending.staging_files_will_remain_on_disk_account", before="\n\n"),
                default="no",
            ):
                return
            job.setdefault("cap33", int(self.batch_limit.get()))
            auto = (auto or job.get("auto33", False)) and self.ctx.modevar.get() == message_text(
                "application.automatic"
            )
            job["auto33"] = auto
            lots.save(lots.path(self.ctx.base, c, "plan"), job)

        # Starts operation of selection of pending items.
        def launch():
            if self.ctx.windows.closing:
                return
            if self.ctx.busy:
                self.ctx.app.after(300, launch)
                return
            self.ctx.batch_paused = auto

            # Performing the homework with the face and the face.
            def work():
                if scan:
                    self.index_recordings(c, True)
                    return
                started = history_module.now()
                self.ctx.events.put({"reset": True, "job28": "batch"})
                try:
                    issues = lots.run(
                        self.ctx.base,
                        self.ctx.rc,
                        c,
                        a,
                        job,
                        self.ctx.stop,
                        self.ctx.log,
                        self.ctx.events.put,
                    )
                except InterruptedError:
                    panel.record(
                        self.ctx.base,
                        dict(
                            **{"inicio": started},
                            **{"fin": history_module.now()},
                            origin=message_text("pending.sd_batch"),
                            errors=[message_text("engine.pause_requested")],
                        ),
                    )
                    raise
                except Exception as ex:
                    issues = [str(ex)]
                    self.ctx.log("ERROR · " + str(ex))
                panel.record(
                    self.ctx.base,
                    dict(
                        **{"inicio": started},
                        **{"fin": history_module.now()},
                        origin=message_text("pending.sd_batch"),
                        errors=issues,
                        detail=c["name"] + " → " + self.ctx.label(a),
                    ),
                )
                self.ctx.events.put({"errors": issues, "next28": None})
                self.ctx.events.put({"index23": True})

            self.ctx.profile_controller.task(
                message_text("application.reading_sd_card_index")
                if scan
                else message_text("application.syncing_a_batch"),
                work,
            )
            if not scan:
                self.ctx.book.select(self.ctx.uploads.page)

        if self.ctx.busy:
            self.ctx.sync_controller.pause()
        launch()

    # Transfer the range from the graph to the form.
    def choose_range(self, first=None, last=None):
        if (
            not self.ctx.batch_rows
            or lots.path(self.ctx.base, self.selected_camera(), "plan").exists()
        ):
            return
        r = [x for x in self.ctx.batch_rows if not first or first <= x[0][:10] <= last]
        if r:
            self.range_start.set(r[0][0])
            self.range_end.set(r[-1][1])

    # Build Section Header.
    def group_title(self, n, title):
        ttk.Label(self.ctx.left, text=title, font=("Segoe UI Semibold", 12)).grid(
            row=n, columnspan=2, sticky="w", pady=(4, 4)
        )

    # Creates an estimate card label.
    def batch_text(self, t, size=10, color="#d5e6ef", gap=4):
        w = tk.Label(
            self.ctx.batch_card,
            text=t,
            bg="#102e43",
            fg=color,
            font=("Segoe UI Semibold", size),
            anchor="w",
            justify="left",
        )
        w.pack(fill="x", pady=(gap, 0))
        return w

    # Adjust the outstanding panel to the available width.
    def wrap_text(self, e):
        for w in (
            self.amount,
            self.previewLabel,
            self.dest,
            self.ctx.tip,
            self.usage,
        ):
            w.config(wraplength=max(170, e.width - 34))

    # Free paused selection to choose another interval.
    def release_batch(self):
        c = self.selected_camera()
        if not c:
            return
        if self.ctx.busy and (
            self.ctx.in_cycle
            or self.ctx.status.get() != message_text("connection.automatic_backup_on")
        ):
            return msg.showinfo(
                message_text("pending.active_batch"),
                message_text("pending.click_pause_and_wait_for_the_transfer"),
            )
        p = lots.path(self.ctx.base, c, "plan")
        if p.exists() and msg.askyesno(
            message_text("pending.change_selection"),
            message_text("pending.this_batch_will_no_longer_resume_backups"),
            default="no",
        ):
            p.unlink(missing_ok=True)
            self.reload_data()

    # Adjust the outstanding panel to the available width.
    def adjust_width(self, e):
        if e.width < 50:
            return
        for label in (self.info, self.total):
            label.configure(wraplength=e.width - 10)
        compact = e.width < max(
            895 * self.ctx.app.factor30, 2 * self.ctx.quick.winfo_reqwidth() + 80
        )
        if getattr(self.batch_panel, "compact57", None) == compact:
            return
        self.batch_panel.compact57 = compact
        self.batch_panel.columnconfigure(0, weight=1, uniform="" if compact else "side")
        self.batch_panel.columnconfigure(
            1, weight=0 if compact else 1, uniform="" if compact else "side"
        )
        self.ctx.left.grid_configure(padx=(0, 0 if compact else 12))
        self.ctx.batch_card.grid_configure(
            row=1 if compact else 0, column=0 if compact else 1, pady=(10 if compact else 0, 0)
        )
        self.ctx.batch_row.grid_configure(row=2 if compact else 1, column=0 if compact else 1)
