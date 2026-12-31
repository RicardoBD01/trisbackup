# Initialize the desktop session and coordinate its controllers.

import json
import msvcrt
import os
import queue
import sqlite3
import sys
import threading
import tkinter as tk
import uuid
from pathlib import Path
from tkinter import messagebox as msg
from tkinter import ttk

import win32cred as cred
import win32timezone  # noqa: F401

from trisbackup import localization
from trisbackup.backup.cycle import startup
from trisbackup.backup.engine import require
from trisbackup.cloud import folders as folders_module
from trisbackup.cloud.accounts import CloudAccount
from trisbackup.controllers.activity import ActivityController
from trisbackup.controllers.pending import PendingController
from trisbackup.controllers.profiles import ProfileController
from trisbackup.controllers.synchronization import SyncController
from trisbackup.messages import message_text
from trisbackup.notifications import delivery as delivery_module
from trisbackup.notifications import windows as windows_module
from trisbackup.notifications import windows_mode as windows_mode_module
from trisbackup.system import layout
from trisbackup.system import tray as tray_module
from trisbackup.system import windows as system_windows
from trisbackup.system.resources import rclone_path
from trisbackup.ui import components as components_module
from trisbackup.ui import forms as forms_module
from trisbackup.ui import imports as imports_module
from trisbackup.ui import incidents as incident_panel
from trisbackup.ui import panel
from trisbackup.ui import settings as settings_module
from trisbackup.ui import tables as tables_module
from trisbackup.ui import workspace as desk
from trisbackup.ui.activity import Activity
from trisbackup.ui.backup import Flow
from trisbackup.ui.navigation import listing, navigation
from trisbackup.ui.styles import decorate
from trisbackup.version import RELEASE, VERSION


# Coordinates the start, the panels and the output of Tris Backup.
class Application:
    # Initialize this object's state and dependencies.
    def __init__(self):
        self.profile_controller = ProfileController(self)
        self.sync_controller = SyncController(self)
        self.pending_controller = PendingController(self)
        self.activity_controller = ActivityController(self)

    # Connect the controllers in order and start the interface loop.
    def launch(self):
        self.prepare_app()
        self.profile_controller.prepare_app()
        self.sync_controller.prepare_app()
        self.profile_controller.link_account()
        self.setup_home()
        self.profile_controller.setup_ui()
        self.sync_controller.setup_ui()
        self.activity_controller.setup_log()
        self.pending_controller.setup_ui()
        self.activity_controller.prepare_app()
        self.activity_controller.setup_transfers()
        self.setup_navigation()
        self.setup_notifications()
        self.activate()
        self.test_startup()
        self.start_cycles()

    # Apply the chosen program and attend to the events of the window.
    def start_cycles(self):
        if (
            "--prueba-inicio" not in sys.argv
            and self.cams
            and (self.modevar.get() == message_text("application.automatic"))
        ):
            if (
                self.data.get("sync") == message_text("application.automatic")
                or self.data.get("consent") == self.profile_controller.signature()
            ):
                self.flow.pending = True
                self.pending_auto = self.app.after(1500, self.sync_controller.schedule)
            else:
                self.book.select(self.main)

                # Confirm the program by finding an inherited configuration.
                def migrated():
                    if msg.askyesno(
                        message_text("application.first_run_of_version", f"{VERSION}"),
                        message_text(
                            "application.start_automatic_sync_with_the_saved_profiles", after="\n"
                        )
                        + self.profile_controller.summary()
                        + message_text("application.choose_no_to_use_manual_mode", before="\n"),
                    ):
                        self.data["sync"] = message_text("application.automatic")
                        self.saved()
                        self.sync_controller.schedule()
                    else:
                        self.modevar.set(message_text("connection.manual"))
                        self.sync_controller.mode_changed()

                self.app.after(800, migrated)
        self.app.mainloop()

    # Exercise the interface only by applying for a test start.
    def test_startup(self):
        if "--prueba-inicio" in sys.argv:
            # Check start with temporary data and with no actual accounts.
            def smoke():
                try:
                    selftest()
                except Exception:
                    import traceback

                    (self.base / "startup_error.txt").write_text(
                        traceback.format_exc(), encoding="utf8"
                    )
                    self.app.destroy()

            # Check start with temporary data and with no actual accounts.
            def selftest():
                from winrt.windows.data.xml.dom import XmlDocument
                from winrt.windows.ui.notifications import (
                    ToastNotification,
                    ToastNotificationManager,
                )

                doc = XmlDocument()
                doc.load_xml(
                    windows_module.content(
                        message_text("authorization.test"), message_text("identity.tris_backup")
                    )
                )
                assert ToastNotification(doc).content and ToastNotificationManager.history
                target = "TrisBackupTest/" + uuid.uuid4().hex
                cred.CredWrite(
                    dict(
                        Type=cred.CRED_TYPE_GENERIC,
                        TargetName=target,
                        UserName=message_text("authorization.test"),
                        CredentialBlob="temporal",
                        Persist=cred.CRED_PERSIST_SESSION,
                    ),
                    0,
                )
                try:
                    assert (
                        cred.CredRead(target, cred.CRED_TYPE_GENERIC, 0)["CredentialBlob"].decode(
                            "utf-16le"
                        )
                        == "temporal"
                    )
                finally:
                    cred.CredDelete(target, cred.CRED_TYPE_GENERIC, 0)
                test = CloudAccount(self.base, dict(id="smoke"), self.rc)
                require(
                    "inicio:" in test.call("listremotes"),
                    message_text("application.could_not_open_settings"),
                )
                from trisbackup.ui.administration import manage

                manage(
                    self.app, self.base, self.data, self.rc, self.explorer, lambda: True, self.close
                ).destroy()
                self.center.open().destroy()
                self.book.select(self.prefs.page)
                self.wizard().destroy()
                listing(self.explorer.home)[0].destroy()
                self.profile_controller.account()
                self.app.update_idletasks()
                for child in self.app.winfo_children():
                    if isinstance(child, tk.Toplevel):
                        child.destroy()
                for sheet in list(reversed(self.app.sheets50)):
                    sheet.destroy()
                self.prefs.reload()
                self.app.update_idletasks()
                for child in self.app.winfo_children():
                    if isinstance(child, tk.Toplevel):
                        child.destroy()
                for sheet in list(reversed(self.app.sheets50)):
                    sheet.destroy()
                self.events.put({"reset": True})
                self.events.put({"errors": []})
                self.activity_controller.pump()
                for tab in self.book.tabs():
                    self.book.select(tab)
                    self.app.update_idletasks()
                self.book.select(self.main)
                self.flow.show("pending")
                self.app.state("normal")
                self.app.minsize(900, 620)
                for width in (1024, 1350, 1640, 1080):
                    self.app.geometry(f"{width}x700")
                    self.app.update_idletasks()
                    canvas = self.pending.scroll50
                    assert canvas.xview() == (0.0, 1.0), canvas.xview()
                    for w in (
                        self.left,
                        self.batch_card,
                        self.sync_button,
                        self.batch_row,
                        self.tip,
                        self.quick,
                    ):
                        x = w.winfo_rootx() - canvas.winfo_rootx()
                        assert 0 <= x and x + w.winfo_width() <= canvas.winfo_width() + 1, (
                            width,
                            str(w),
                            x,
                            w.winfo_width(),
                            canvas.winfo_width(),
                        )
                self.explorer.close()
                (self.base / "startup.ok").write_text(
                    str((len(self.book.tabs()), len(self.explorer.library), self.modevar.get())),
                    encoding="utf8",
                )
                self.app.destroy()

            self.app.after(1800, smoke)

    # Connects notifications and Windows plate.
    def activate(self):
        if "--prueba-inicio" not in sys.argv:
            self.notifier = windows_module.Toast(
                self.app, self.windows.restore, self.log, self.notification_delivery.fallback
            )
            self.notifier.diagnosis55 = self.diagnose_delivery
            self.notifier.status = self.prefs.delivery_status.set
            self.app.permissions55 = self.notifier.permissions55
            self.app.after(800, self.app.permissions55)
            try:
                self.tray = tray_module.Tray(self.app, self.windows.restore, self.close)
                self.app.refresh_tray_language = self.tray.refresh_language
                self.tray.routes = self.transfers.actions
                self.tray.report38 = self.log
                self.tray.fallback38 = self.notification_delivery.fallback
            except Exception as exc:
                self.log(
                    message_text("application.tray_icon_unavailable", after=" ") + str(exc)[:90]
                )
        if "--prueba-inicio" not in sys.argv:
            self.profile_controller.check_connection()
            if (
                self.cams
                and self.modevar.get() == message_text("application.automatic")
                and (
                    self.data.get("sync") == message_text("application.automatic")
                    or self.data.get("consent") == self.profile_controller.signature()
                )
            ):
                self.flow.pending = True
        self.profile_controller.refresh()
        self.activity_controller.pump()
        self.app.protocol("WM_DELETE_WINDOW", self.hide_window)
        if "--automatico" in sys.argv and self.tray and self.tray.live:
            self.app.withdraw()
        self.log(
            message_text("application.closing_the_window_keeps_the_app_running")
            if self.tray and self.tray.live
            else message_text("application.window_will_close_when_you_quit")
        )

    # Prepare the information centre and Windows status.
    def setup_notifications(self):
        self.app.inc51 = incident_panel.Health(
            self.app,
            self.base,
            self.cams,
            self.flow,
            self.recovery,
            self.view,
            self.sync_controller.recover_recording,
        )
        self.account_table.bind("<<Edit50>>", lambda e: self.profile_controller.account(True))
        self.camera_table.bind("<<Edit50>>", lambda e: self.profile_controller.camera(True))
        self.tray = None
        self.notification_delivery = delivery_module.Delivery(
            self.app, self.center, self.data, self.log
        )
        self.windows_mode = windows_mode_module.Indicator(
            self.app, self.flow, self.prefs, self.book, self.notification_delivery
        )
        self.diagnose_delivery = self.windows_mode.diagnose
        self.center.notify55 = self.pending_controller.send_notification
        self.hidden_windows = []
        self.app.bind("<Map>", self.register_windows, add="+")
        self.app.exit30 = self.close

    # Connects navigation, profiles and preferences.
    def setup_navigation(self):
        self.app.activity35 = self.current_activity = Activity(
            self.top, self.explorer, self.activity_in_progress
        )
        self.app.test54 = lambda cb: windows_module.test54(
            self.notifier, lambda: self.book.select(self.prefs.page), cb
        )
        self.prefs = settings_module.Preferences(
            self.book,
            self.center,
            self.data,
            self.saved,
            startup,
            self.profile_controller.signature,
            self.profile_controller.summary,
            self.profile_controller.administration,
            self.log,
        )
        self.book.select(self.main)
        self.wizard = navigation(
            self.app,
            self.book,
            self.sty,
            self.accounts,
            self.cams,
            self.profile_controller.account,
            self.profile_controller.camera,
            self.rc,
            self.explorer.home,
        )
        self.explorer.home.manage_folder = self.profile_controller.administration
        self.explorer.home.folder_window = self.profile_controller.win
        self.app.section49 = self.go_to_section
        self.app.imports49 = lambda: imports_module.show(self.app, self.base, self.cams)
        self.app.steps49 = self.wizard
        self.app.ui50 = desk.Workspace(self.app, self.book, self.app.rail30)
        self.app.profiles50 = desk.Profiles(
            self.app,
            self.book,
            self.monitor,
            self.cams,
            self.accounts,
            self.camera_table,
            self.account_table,
            self.profile_controller.check_connection,
        )

    # Rig up the back panel sections.
    def setup_home(self):
        self.modevar = tk.StringVar(
            value=self.data.get("sync", message_text("application.automatic"))
        )
        self.period = tk.StringVar(value=self.data["interval"])
        self.flow = Flow(
            self.app,
            self.main,
            self.accounts,
            self.cams,
            self.modevar,
            self.period,
            dict(
                folder=lambda: folders_module.choose(
                    self.profile_controller.win, self.base, self.rc, self.cams, self.accounts
                ),
                base=self.base,
                badge=self.badge,
                account=self.profile_controller.account,
                camera=self.profile_controller.camera,
                start=self.start_backup,
                pause=lambda: self.sync_controller.pause(),
                busy=self.estado_actual,
                uploads=lambda: self.book.select(self.uploads.page),
                library=self.open_library,
            ),
        )
        self.app.home28 = self.go_home
        self.app.tray53 = lambda: bool(self.tray and self.tray.live)
        self.profiles = self.flow.pages["profiles"]
        self.options = self.flow.pages["options"]
        self.journal = self.flow.pages["log"]

    # Loads local profile and prepares window, session and event tail.
    def prepare_app(self):
        components_module.dpi()
        self.home = (
            Path(sys.executable).parent
            if getattr(sys, "frozen", False)
            else Path(__file__).resolve().parents[2]
        )
        self.rc = rclone_path()
        self.base = Path(os.environ["LOCALAPPDATA"]) / "TrisBackup" / "Cloud"
        if "--prueba-inicio" in sys.argv:
            self.base = Path.cwd() / "test_profile"
        (self.base if "--prueba-inicio" in sys.argv else self.base.parent).mkdir(
            exist_ok=True, parents=True
        )
        self.app = tk.Tk()
        self.app.sheets50 = []
        self.app.sortfile39 = self.base / "sorting.json"
        self.app.title(message_text("application.tris_backup_cameras_and_cloud", f"{VERSION}"))
        self.app.geometry("1320x835")
        self.app.minsize(1080, 720)
        components_module.layout(self.app)
        self.guard = open(
            (self.base if "--prueba-inicio" in sys.argv else self.base.parent) / "session.lock",
            "a+b",
        )
        try:
            msvcrt.locking(self.guard.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            self.app.withdraw()
            if "--automatico" not in sys.argv and (not system_windows.notify(self.base)):
                msg.showinfo(
                    message_text("identity.tris_backup"),
                    message_text("application.a_session_is_already_open_wait_for"),
                )
            self.app.destroy()
            sys.exit()
        if "--prueba-inicio" not in sys.argv:
            try:
                layout.prepare(self.base.parent)
            except (OSError, ValueError, sqlite3.Error) as error:
                self.guard.close()
                self.app.withdraw()
                msg.showerror(
                    message_text("identity.tris_backup"),
                    message_text("application.could_not_prepare_local_data_close_other", after="\n")
                    + str(error),
                )
                self.app.destroy()
                sys.exit(1)
        self.windows = system_windows.Windows(self.app, self.base)
        self.config = self.base / "profiles.json"
        self.data = (
            json.loads(self.config.read_text(encoding="utf8"))
            if self.config.exists()
            else dict(cams=[], accounts=[], interval=10)
        )
        # A one-session language override leaves the saved profile unchanged.
        setup = None
        if getattr(sys, "frozen", False) and "--prueba-inicio" not in sys.argv:
            setup = localization.setup_choice(RELEASE)
        old_selection = self.data.get("setup_language")
        language = localization.profile_language(self.data, setup)
        if setup and old_selection != setup:
            self.write_profile()
        if "--language" in sys.argv:
            pos = sys.argv.index("--language") + 1
            if pos < len(sys.argv) and sys.argv[pos] in localization.LANGUAGES.values():
                language = sys.argv[pos]
        localization.install(self.app, language, self.data)
        self.app.title(message_text("application.tris_backup_cameras_and_cloud", f"{VERSION}"))
        self.cams = self.data["cams"]
        self.accounts = self.data["accounts"]
        self.providers = {
            "drive": message_text("folders.google_drive"),
            "onedrive": message_text("folders.onedrive"),
        }
        self.navy = "#0d2234"
        self.teal = "#006e76"
        self.bg = "#edf3f6"
        self.ink = "#153249"
        self.app.configure(bg=self.bg)
        forms_module.install(self.app)
        self.app.opened27 = self.data.get("opened27", False)
        self.app.cloud27 = ""
        self.sty = ttk.Style()
        self.sty.theme_use("clam")
        self.sty.configure(".", font=("Segoe UI", 10), background=self.bg, foreground=self.ink)
        self.sty.configure("TButton", padding=(10, 6), borderwidth=0, background="#dce7ed")
        self.sty.configure("Go.TButton", background=self.teal, foreground="white")
        self.sty.map("Go.TButton", background=[("active", "#005e93")])
        self.sty.configure(
            "Treeview", rowheight=28, fieldbackground="white", background="white", borderwidth=0
        )
        self.sty.configure(
            "Treeview.Heading", background="#dce7ed", font=("Segoe UI Semibold", 10), padding=5
        )
        self.sty.map(
            "Treeview", background=[("selected", self.teal)], foreground=[("selected", "white")]
        )
        self.sty.configure("TEntry", padding=5, fieldbackground="white")
        self.top = tk.Frame(self.app, bg=self.navy)
        self.top.pack(fill="x")
        self.app.top49 = self.top
        self.top.config(bg="#10182e")
        self.status = tk.StringVar(value=message_text("activity.sync_paused"))
        self.badge = tk.StringVar()
        self.badgeLabel = tk.Label(
            self.top,
            textvariable=self.badge,
            bg="#10182e",
            fg="#bfe6e8",
            padx=6,
            font=("Segoe UI Semibold", 10),
        )
        self.badgeLabel.pack(side="right")
        self.sty.configure("TNotebook", background=self.bg, borderwidth=0)
        self.sty.configure(
            "TNotebook.Tab", font=("Segoe UI Semibold", 10), padding=(6, 9), background="#dce7ed"
        )
        self.sty.configure(
            "Space.Horizontal.TProgressbar",
            background="#0499bd",
            troughcolor="#e0edf4",
            thickness=6,
        )
        self.sty.map(
            "TNotebook.Tab",
            foreground=[("selected", "white")],
            background=[("selected", self.teal)],
        )
        decorate(self.sty)
        self.book = self.app.workspace50 = ttk.Notebook(self.app)
        self.book.pack(fill="both", expand=True)
        self.view = panel.Panel(
            self.app, self.book, self.base, self.home, self.cams, self.accounts, self.rc
        )
        self.main = ttk.Frame(self.book, padding=(18, 3))
        self.book.insert(1, self.main, text=message_text("activity.backup"))
        self.book.select(self.view.dash)
        if self.app.winfo_screenheight() < 855 * self.app.factor30:
            self.app.state("zoomed")
        self.in_cycle = False
        self.busy = False
        self.stop = threading.Event()
        self.events = queue.Queue()

    # Sends the jobs messages to the interface.
    def log(self, s):
        if str(s).startswith(
            (
                message_text("cycle.checking", after=" "),
                message_text("application.creating", after=" "),
                message_text("application.camera_offline"),
                message_text("application.connection_interrupted"),
            )
        ):
            self.events.put(
                {
                    "stage28": message_text("application.preparing_video")
                    if s.startswith(message_text("application.creating", after=" "))
                    else str(s)[:68]
                }
            )
        self.events.put(str(s))

    # Creates a button and links the corresponding action.
    def button(self, parent, text, cmd, go=False):
        ttk.Button(parent, text=text, command=cmd, style="Go.TButton" if go else "TButton").pack(
            side="left", padx=(0, 5)
        )

    # Build an information row from the application.
    def row(self, parent):
        w = ttk.Frame(parent)
        w.pack(fill="x", pady=(8, 4))
        return w

    # Creates a profile selection table.
    def table(self, cols):
        panel = ttk.Frame(self.profiles)
        panel.pack(fill="x")
        t = tables_module.Table(
            panel, columns=[s for s, w in cols], show="headings", height=2, selectmode="browse"
        )
        for s, w in cols:
            t.column(s, width=w, minwidth=45)
            t.heading(s, text=s, anchor="w")
        scroll = ttk.Scrollbar(panel, orient="vertical", command=t.yview)
        scroll.pack(side="right", fill="y")
        t.config(yscrollcommand=scroll.set)
        t.pack(fill="x", expand=True)
        return t

    # Build Section Header.
    def title(self, t):
        bar = self.row(self.profiles)
        ttk.Label(bar, text=t, font=("Segoe UI Semibold", 12)).pack(side="left", padx=(0, 24))
        return bar

    # Save your application changes for the next session.
    def saved(self):
        self.app.after(150, self.view.update)

        self.write_profile()

    # Atomically persist settings without depending on the UI during initialization.
    def write_profile(self):
        tmp = self.config.with_suffix(".new")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf8")
        tmp.replace(self.config)

    # Prepare the label that identifies the selection.
    def label(self, a):
        return self.providers[a["provider"]] + " / " + a["alias"]

    # Back to the general backup status.
    def go_home(self):
        steps = getattr(self.app, "steps27", None)
        if steps and steps.winfo_exists():
            steps.destroy()
        self.book.select(self.main)
        self.flow.show("home")
        self.flow.paint()

    # Begins the type of backup selected.
    def start_backup(self):
        if self.busy:
            return
        if self.modevar.get() == message_text("application.automatic"):
            self.sync_controller.schedule()
        else:
            self.sync_controller.execute("once")

    # Select the backup and backup view.
    def open_library(self):
        self.book.select(self.explorer.home.page)
        if self.accounts and (not self.explorer.home.running):
            self.explorer.home.update()

    # Inform of active work and pause requests.
    def estado_actual(self):
        return (self.busy, self.stop.is_set(), self.status.get())

    # Add an explanation with the controls.
    def instructions(self, parent, text):
        ttk.Label(parent, text=text, wraplength=830, justify="left").pack(anchor="w", pady=(4, 7))

    # Build Section Header.
    def heading(self, parent, text):
        ttk.Label(parent, text=text, font=("Segoe UI Semibold", 13)).pack(anchor="w", pady=(10, 1))

    # Requests pause before editing profiles.
    def pause_edit(self):
        self.sync_controller.pause()
        self.flow.paint()

    # Display the sign to pause or back to back up.
    def hintbar(self, parent):
        box = self.row(parent)
        self.button(box, message_text("activity.back_to_backup"), self.go_home)
        self.button(box, message_text("application.pause_to_edit"), self.pause_edit)
        ttk.Label(box, text=message_text("application.pause_backups_before_making_changes")).pack(
            side="left", padx=7
        )

    # Determines the sum and destination of the visible activity.
    def activity_in_progress(self):
        if self.transfers.rows:
            return
        state = self.status.get()
        if not self.busy or (
            state == message_text("connection.automatic_backup_on") and (not self.in_cycle)
        ):
            return
        if self.uploads.active or self.uploads.row:
            camera = (
                self.uploads.tree.set(self.uploads.row, message_text("accounts.camera"))
                if self.uploads.row
                else ""
            )
            return (
                message_text("application.task_in_progress"),
                self.uploads.page,
                message_text("application.uploading_to_the_cloud", after="  ")
                + camera
                + "\n"
                + self.uploads.detail.cget("text"),
            )
        if state == message_text("application.verifying_backup"):
            return (message_text("application.task_in_progress"), self.recovery.info.master, state)
        target = {
            message_text("application.waiting_for_authorization"): "profiles",
            message_text("application.checking_storage"): "profiles",
            message_text("application.reading_sd_card_index"): "pending",
            message_text("application.estimating_without_uploading"): "log",
        }.get(state, "home")
        detail = state
        if target == "pending":
            detail += "  ·  " + self.camera_selector.get()
        if state in (
            message_text("application.syncing"),
            message_text("connection.automatic_backup_on"),
            message_text("application.syncing_a_batch"),
        ):
            detail += "\n" + self.flow.stage
            if self.flow.stage.startswith(message_text("application.downloading")):
                detail += "\n" + self.bars["down"][1].cget("text")
        if state == message_text("application.syncing_a_batch") and (
            not self.flow.stage.startswith(message_text("application.downloading"))
        ):
            target = "pending"
        return (
            message_text("application.task_in_progress"),
            self.main,
            detail,
            lambda: self.flow.show(target),
        )

    # Select the requested section of the desktop.
    def go_to_section(self, key):
        self.book.select(self.main)
        self.flow.nav[key].invoke()

    # Record the windows to be hidden with the application.
    def register_windows(self, e):
        if e.widget == self.app and self.app.state() not in ("withdrawn", "iconic"):
            while self.hidden_windows:
                child = self.hidden_windows.pop()
                if child.winfo_exists():
                    child.deiconify()

    # Hide the interface and keep the application on the system tray.
    def hide_window(self):
        if not self.tray or not self.tray.live:
            return self.close()
        if self.explorer.full:
            self.explorer.fullscreen()
        self.explorer.halt()
        self.explorer.pending = None
        if self.explorer.live and self.explorer.live.winfo_exists():
            self.explorer.live.shutdown()
        for w in self.app.winfo_children():
            if isinstance(w, tk.Toplevel) and w.winfo_viewable() and (not w.transient()):
                self.hidden_windows.append(w)
                w.withdraw()
        self.app.withdraw()
        self.log(message_text("application.window_closed_tris_backup_is_running_in"))

    # Frees the active resources of implementation.
    def close(self):
        if not self.windows.confirm(msg.askyesno):
            return
        self.sync_controller.pause()
        if self.explorer.exporting:
            self.status.set(message_text("application.finishing_export"))
            self.app.after(800, self.close)
            return
        if self.busy:
            self.stop.set()
            self.status.set(message_text("application.closing"))
            self.app.after(800, self.close)
        else:
            if self.notifier:
                self.notifier.close()
            if self.tray:
                self.tray.remove()
            self.explorer.close()
            self.app.destroy()
