# Schedule, pause and resume synchronization.

import contextlib
import msvcrt
import sys
import time
import tkinter as tk
from datetime import datetime as D
from pathlib import Path
from tkinter import messagebox as msg
from tkinter import ttk
from typing import TYPE_CHECKING

from trisbackup.backup import batches as lots
from trisbackup.backup import coverage as cov
from trisbackup.backup import exports as exports_module
from trisbackup.backup import incidents as incidents_module
from trisbackup.backup import recover_clips as recover_clips_module
from trisbackup.backup.cycle import awake, cycle, meter, wait_pending
from trisbackup.backup.engine import Backup, require
from trisbackup.cameras import access as access_module
from trisbackup.cloud import destinations as destinations_module
from trisbackup.cloud.accounts import CloudAccount, reconcile
from trisbackup.messages import message_text
from trisbackup.system import history as history_module
from trisbackup.ui import panel
from trisbackup.ui.recovery import RecoveryController

if TYPE_CHECKING:
    from .application import Application


# Start, program and pause back and recovery cycles.
class SyncController:
    # Initialize this object's state and dependencies.
    def __init__(self, ctx: "Application"):
        self.ctx = ctx

    # Creates monitoring of the interval, automatic mode and manual actions.
    def setup_ui(self):
        self.ctx.pending_auto = None
        self.ctx.hintbar(self.ctx.options)
        self.ctx.heading(
            self.ctx.options, message_text("synchronization.when_do_you_want_to_copy_videos")
        )
        self.ctx.instructions(
            self.ctx.options,
            message_text("synchronization.automatic_mode_checks_the_sd_card_when"),
        )
        self.ctx.header_row = self.ctx.row(self.ctx.options)
        self.optmode = tk.StringVar(value=self.ctx.modevar.get())
        self.minutes = tk.StringVar(value=self.ctx.period.get())
        self.ctx.modevar.trace_add("write", lambda *_: self.optmode.set(self.ctx.modevar.get()))
        self.selector = ttk.Combobox(
            self.ctx.header_row,
            textvariable=self.optmode,
            values=[message_text("application.automatic"), message_text("connection.manual")],
            state="readonly",
            width=16,
        )
        self.selector.pack(side="left", padx=(0, 12))
        ttk.Label(self.ctx.header_row, text=message_text("synchronization.every")).pack(side="left")
        self.interval_entry = ttk.Entry(self.ctx.header_row, textvariable=self.minutes, width=6)
        self.interval_entry.pack(side="left", padx=6)
        ttk.Label(self.ctx.header_row, text=message_text("synchronization.minutes")).pack(
            side="left", padx=(0, 12)
        )
        self.ctx.button(
            self.ctx.header_row,
            message_text("synchronization.save_and_return"),
            self.apply_mode,
            True,
        )
        self.optmode.trace_add("write", self.enable_interval)
        self.enable_interval()
        self.choice_key(
            message_text("synchronization.preview_backup"),
            message_text("synchronization.compare_prepared_files_on_this_computer_with"),
            lambda: self.execute("preview"),
        )

    # Linkage the recovery view with backup jobs.
    def prepare_app(self):
        self.ctx.recovery = RecoveryController(
            self.ctx.book, self.ctx.base, self.ctx.view, self.recover
        )

    # Starts the chosen cycle and communicates the results with an event tail.
    def execute(self, mode, automatic=False):
        if self.ctx.busy:
            return
        if not self.ctx.cams:
            return msg.showinfo(
                message_text("profiles.cameras"),
                message_text("synchronization.add_at_least_one_camera_profile"),
            )
        try:
            require(
                self.ctx.period.get().strip().isdecimal(),
                message_text("synchronization.enter_the_interval_in_whole_minutes_between"),
            )
            interval = int(self.ctx.period.get())
            require(
                1 <= interval <= 1440,
                message_text("synchronization.interval_must_be_between_and_minutes"),
            )
        except Exception as e:
            return msg.showerror(message_text("synchronization.interval"), str(e))
        enabled = [c for c in self.ctx.cams if not c.get("detached")]
        if not enabled:
            return msg.showinfo(
                message_text("synchronization.no_destination"),
                message_text("synchronization.edit_the_camera_and_choose_an_account"),
            )
        try:
            active = destinations_module.routes(enabled, self.ctx.accounts)
        except ValueError as e:
            self.ctx.log(str(e))
            if not automatic:
                msg.showwarning(message_text("synchronization.settings"), str(e))
            else:
                self.ctx.alert.config(text=str(e), foreground="#a43714")
            return
        if mode == "preview" and (not active):
            return msg.showinfo(
                message_text("synchronization.preview"),
                message_text("synchronization.assign_an_account_to_a_camera_to"),
            )
        if mode != "preview" and self.ctx.view.active():
            tc = panel.read(self.ctx.view.trial / "Estado.json").get("cam", {})
            if any(
                (
                    c["ip"] == tc.get("ip")
                    and c["direct"]
                    or Path(c["dir"]).resolve() == Path(tc.get("dir", ".")).resolve()
                    for c in self.ctx.cams
                )
            ):
                return msg.showwarning(
                    message_text("activity.test_running"),
                    message_text("synchronization.entrada_is_already_in_the_test_check"),
                )
        if mode != "preview" and active and (not automatic):
            text = self.ctx.profile_controller.summary() + message_text(
                "synchronization.active_limits_may_delete_older_cloud_and", before="\n\n"
            )
            if not msg.askyesno(
                message_text("synchronization.confirm_session"),
                message_text("synchronization.start_backup_with_these_destinations", after="\n")
                + text,
            ):
                return
        self.ctx.data["interval"] = interval
        self.ctx.saved()
        self.ctx.flow.begin(mode)

        # Runs the work of synchronization at the background.
        def work():
            while not self.ctx.stop.is_set():
                started = str(D.now())[:19]
                coverage = []
                incidents = []
                if mode == "loop":
                    self.ctx.wake_event.clear()

                # Keeping track of the camera's progress with the cycle.
                def track37(event):
                    if "incident51" in event:
                        incidents.append(event["name"] + " · " + event["incident51"])
                    if "coverage37" in event:
                        coverage.append(cov.describe(event["name"], event["coverage37"]))
                    self.ctx.events.put(event)

                operation = {
                    "preview": message_text("synchronization.preview_367816"),
                    "loop": message_text("synchronization.automatic"),
                    "once": message_text("connection.manual"),
                }[mode]
                self.ctx.events.put({"reset": True, "job28": mode})
                if (
                    automatic
                    and self.ctx.data.get("consent") != self.ctx.profile_controller.signature()
                ):
                    self.ctx.log(
                        message_text("synchronization.automatic_cleanup_is_off_confirm_the_limits")
                    )
                try:
                    watch46 = exports_module.watch(enabled) if mode == "loop" else None
                    errors = cycle(
                        self.ctx.base,
                        self.ctx.rc,
                        enabled,
                        active,
                        self.ctx.stop,
                        self.ctx.log,
                        track37,
                        mode == "preview",
                        self.ctx.data.get("prevent", True),
                        allow_cleanup=not automatic
                        or self.ctx.data.get("consent") == self.ctx.profile_controller.signature(),
                    )
                    if mode != "preview" and (not self.ctx.stop.is_set()):
                        self.ctx.events.put({"index23": True})
                        if not errors:
                            for c in enabled:
                                if c.get("direct") and (not c.get("entire30")):
                                    try:
                                        self.ctx.pending_controller.index_recordings(
                                            c, c.get("link41") == access_module.REMOTE
                                        )
                                    except InterruptedError:
                                        raise
                                    except Exception as ex:
                                        errors.append(
                                            message_text(
                                                "synchronization.pending_recordings_index",
                                                after=" ",
                                            )
                                            + str(ex)
                                        )
                                        self.ctx.log(errors[-1])
                except InterruptedError:
                    panel.record(
                        self.ctx.base,
                        dict(
                            **{"inicio": started},
                            **{"fin": str(D.now())[:19]},
                            origin=operation,
                            errors=[message_text("synchronization.stopped_by_user")],
                        ),
                    )
                    raise
                except Exception as ex:
                    errors = [str(ex)]
                    self.ctx.log("ERROR · " + str(ex))
                panel.record(
                    self.ctx.base,
                    dict(
                        **{"inicio": started},
                        **{"fin": str(D.now())[:19]},
                        origin=operation,
                        errors=errors,
                        **{message_text("synchronization.issues_5d92ea"): incidents},
                        **{"cobertura": coverage},
                        detail=self.ctx.profile_controller.summary(),
                    ),
                )
                next_check = time.monotonic() + interval * 60 if mode == "loop" else None
                self.ctx.events.put(
                    {"errors": errors, "next28": next_check, "full37": mode != "preview"}
                )
                if mode != "loop":
                    break

                # Inform of the result of the scheduled reattempt.
                def report_retry(begin, issues):
                    panel.record(
                        self.ctx.base,
                        dict(
                            **{"inicio": begin},
                            **{"fin": str(D.now())[:19]},
                            origin=message_text("synchronization.automatic_retry"),
                            errors=issues,
                            detail=message_text("synchronization.cloud_no_deletions"),
                        ),
                    )
                    self.ctx.events.put({"errors": issues, "next28": next_check, "cloudOnly": True})

                self.ctx.log(
                    message_text(
                        "synchronization.next_general_check_in_min_retries_run", f"{interval}"
                    )
                )
                wait_pending(
                    self.ctx.base,
                    self.ctx.rc,
                    active,
                    self.ctx.stop,
                    self.ctx.log,
                    self.ctx.events.put,
                    self.ctx.data.get("prevent", True),
                    interval * 60,
                    report_retry,
                    watch46=watch46,
                    wake51=self.ctx.wake_event,
                )

        self.ctx.profile_controller.task(
            {
                "preview": message_text("application.estimating_without_uploading"),
                "loop": message_text("connection.automatic_backup_on"),
                "once": message_text("application.syncing"),
            }[mode],
            work,
        )

    # Trying to get the operation up and running.
    def recover(self, a, c, code):
        if self.ctx.busy:
            return msg.showinfo(
                message_text("synchronization.recovery"),
                message_text("synchronization.wait_for_the_current_task_to_finish"),
            )

        # Processes the result of an attempt at recovery.
        def process():
            begin = str(D.now())[:19]
            errors = []
            detail = c["name"] + " · " + a["alias"]
            self.ctx.events.put({"reset": True, "job28": "recover"})
            try:
                with awake(self.ctx.data.get("prevent", True), self.ctx.log):
                    client = CloudAccount(self.ctx.base, a, self.ctx.rc, self.ctx.stop.is_set)
                    client.progress = meter("up", a["alias"], self.ctx.events.put)
                    n, _ = reconcile(
                        self.ctx.base,
                        a,
                        [c],
                        client,
                        self.ctx.log,
                        False,
                        False,
                        self.ctx.stop.is_set,
                        defer=True,
                        only=code,
                    )
                    require(
                        reconcile(
                            self.ctx.base,
                            a,
                            [c],
                            client,
                            self.ctx.log,
                            True,
                            False,
                            self.ctx.stop.is_set,
                            defer=True,
                            only=code,
                        )
                        == (0, 0),
                        message_text("synchronization.review_pending_files"),
                    )
                    detail += message_text(
                        "synchronization.uploads_and_pending_on_the_next_check", f"{n}", before=" "
                    )
                    self.ctx.log(detail)
            except InterruptedError:
                errors.append(message_text("synchronization.recovery_paused"))
                raise
            except Exception as ex:
                errors.append(str(ex))
                raise
            finally:
                panel.record(
                    self.ctx.base,
                    dict(
                        **{"inicio": begin},
                        **{"fin": str(D.now())[:19]},
                        origin=message_text("synchronization.recovery"),
                        errors=errors,
                        detail=detail,
                    ),
                )
                self.ctx.events.put({"errors": errors})

        self.ctx.book.select(self.ctx.main)
        self.ctx.profile_controller.task(message_text("application.verifying_backup"), process)

    # Updates the catalog shown at the library.
    def refresh_index(self):
        if (
            not self.ctx.explorer.home.running
            and (not self.ctx.explorer.playing)
            and (not self.ctx.explorer.busy)
        ):
            self.ctx.explorer.home.update(all_accounts=True)
        else:
            self.ctx.app.after(3000, self.refresh_index)

    # Wants a secure interruption and cancels the next cycle.
    def pause(self):
        if self.ctx.pending_auto:
            self.ctx.app.after_cancel(self.ctx.pending_auto)
            self.ctx.pending_auto = None
        self.ctx.flow.pending = False
        self.ctx.stop.set()
        self.ctx.status.set(
            message_text("synchronization.pausing")
            if self.ctx.busy
            else message_text("activity.sync_paused")
        )

    # Program the following automatic review.
    def schedule(self):
        if self.ctx.windows.closing:
            return
        if self.ctx.pending_auto:
            self.ctx.app.after_cancel(self.ctx.pending_auto)
            self.ctx.pending_auto = None
        if (
            self.ctx.modevar.get() != message_text("application.automatic")
            or not any((not c.get("detached") for c in self.ctx.cams))
            or "--prueba-inicio" in sys.argv
        ):
            return
        if (
            self.ctx.busy
            and self.ctx.status.get() == message_text("connection.automatic_backup_on")
            and (not self.ctx.stop.is_set())
        ):
            return
        if self.ctx.busy or self.ctx.app.grab_current() or self.ctx.explorer.home.running:
            self.ctx.flow.pending = True
            self.ctx.pending_auto = self.ctx.app.after(900, self.schedule)
            return
        self.ctx.flow.pending = False
        self.execute("loop", True)

    # Apply the change between manual and automatic backup.
    def mode_changed(self, e=None):
        self.ctx.data["sync"] = self.ctx.modevar.get()
        if self.ctx.modevar.get() == message_text("connection.manual"):
            self.pause()
            self.ctx.data["consent"] = ""
        self.ctx.saved()
        if self.ctx.modevar.get() == message_text("application.automatic"):
            self.schedule()

    # Save the synchronization mode and interval.
    def apply_mode(self):
        if self.ctx.busy:
            return msg.showinfo(
                message_text("synchronization.options"),
                message_text("synchronization.click_pause_to_edit_and_wait_for"),
            )
        try:
            n = (
                int(self.minutes.get())
                if self.optmode.get() == message_text("application.automatic")
                else int(self.ctx.period.get())
            )
            require(1 <= n <= 1440, message_text("synchronization.enter_to_minutes"))
        except ValueError:
            return msg.showerror(
                message_text("synchronization.frequency"),
                message_text("synchronization.enter_a_whole_number_from_to"),
            )
        self.ctx.period.set(n)
        self.minutes.set(n)
        self.ctx.data["interval"] = n
        self.ctx.modevar.set(self.optmode.get())
        self.mode_changed()
        self.ctx.go_home()

    # Enabling an interval only for automatic programming.
    def enable_interval(self, *_):
        self.interval_entry.config(
            state="normal"
            if self.optmode.get() == message_text("application.automatic")
            else "disabled"
        )

    # Add an action with your explanation to the options panel.
    def choice_key(self, name, desc, fn):
        ttk.Separator(self.ctx.options).pack(fill="x", pady=(14, 6))
        line = self.ctx.row(self.ctx.options)
        self.ctx.button(line, name, fn)
        ttk.Label(line, text=desc, wraplength=580).pack(side="left", padx=8)

    # Begins recovery from the selected segment.
    def recover_recording(self, c, i):
        if self.ctx.busy:
            msg.showinfo(
                message_text("synchronization.issues"),
                message_text("synchronization.click_pause_on_home_and_wait_for"),
            )
            return False
        a = next((x for x in self.ctx.accounts if x["id"] == c.get("account")), None)
        if not a:
            msg.showinfo(
                message_text("synchronization.issues"),
                message_text("synchronization.choose_an_account_in_the_camera_profile"),
            )
            return False

        # Runs the work of synchronization at the background.
        def work():
            issues = []
            notes = []
            start = history_module.now()
            self.ctx.events.put({"reset": True, "job28": "recover"})

            # Registers the incident with the context of the operation.
            def report(s):
                if s.startswith(message_text("cycle.issue", after=" ")):
                    notes.append(c["name"] + " · " + s)
                    self.ctx.events.put(dict(name=c["name"], incident51=s))
                self.ctx.log(s)

            try:
                with (Path(c["dir"]) / "process.lock").open("a+b") as lock:
                    lock.seek(0)
                    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                    j = Backup(c["dir"], c["mins"], report, self.ctx.stop.is_set)
                    with contextlib.closing(j.db):
                        j.stage52 = lambda stage, end, why: self.ctx.events.put(
                            dict(stage52=stage, cid=c["id"], end=str(end), why=why)
                        )
                        j.size31 = c.get("size31", 0)
                        j.cloud51 = lots.spans(self.ctx.base, c)
                        j.rolling = True
                        if not recover_clips_module.recover_pair(j, i):
                            incidents_module.retry(c["dir"], i)
                            j.render(False)
                        result = j.db.execute(
                            "select status,detail from incident51 where id=?", (i,)
                        ).fetchone()
                        if result and result[0] in (
                            message_text("cycle.quarantined"),
                            message_text("incidents.retry"),
                        ):
                            issues.append(
                                message_text("synchronization.check_the_clip", after=" ")
                                + result[1]
                            )
                    client = CloudAccount(self.ctx.base, a, self.ctx.rc, self.ctx.stop.is_set)
                    client.progress = meter("up", a["alias"], self.ctx.events.put)
                    reconcile(
                        self.ctx.base,
                        a,
                        [c],
                        client,
                        report,
                        False,
                        False,
                        self.ctx.stop.is_set,
                        defer=True,
                    )
                    self.ctx.events.put({"index23": True})
            except InterruptedError:
                issues.append(message_text("synchronization.recovery_paused"))
                raise
            except Exception as ex:
                issues.append(str(ex))
                report("ERROR · " + str(ex))
            finally:
                panel.record(
                    self.ctx.base,
                    dict(
                        **{"inicio": start},
                        **{"fin": history_module.now()},
                        origin=message_text("synchronization.sd_card_recovery"),
                        errors=issues,
                        **{message_text("synchronization.issues_5d92ea"): notes},
                        detail=c["name"],
                    ),
                )
                self.ctx.events.put({"errors": issues})

        self.ctx.book.select(self.ctx.main)
        self.ctx.flow.show("home")
        self.ctx.profile_controller.task(message_text("synchronization.checking_original"), work)
        return True
