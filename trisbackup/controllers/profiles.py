# Manage linked cloud accounts and camera settings.

import json
import math
import queue
import sqlite3
import threading
import tkinter as tk
import uuid
from pathlib import Path
from tkinter import filedialog, ttk
from tkinter import messagebox as msg
from typing import TYPE_CHECKING

import win32cred as cred

from trisbackup.backup import batches as lots
from trisbackup.backup import provenance as provenance_module
from trisbackup.backup.engine import dt, key, require
from trisbackup.cameras import access as access_module
from trisbackup.cameras import connection as connection_module
from trisbackup.cameras import identity as identity_module
from trisbackup.cameras import network
from trisbackup.cameras import sdk_registration as sdk_registration_module
from trisbackup.cloud import authorization as authorization_module
from trisbackup.cloud import destinations as destinations_module
from trisbackup.cloud import folders as folders_module
from trisbackup.cloud import oauth as camera_client
from trisbackup.cloud.accounts import CloudAccount
from trisbackup.messages import message_text
from trisbackup.ui import forms as forms_module
from trisbackup.ui import panel
from trisbackup.ui import wizard as wizard_module
from trisbackup.ui import workspace as desk

if TYPE_CHECKING:
    from .application import Application


# Manages the accounts and their credentials and forms of each camera.
class ProfileController:
    # Initialize this object's state and dependencies.
    def __init__(self, ctx: "Application"):
        self.ctx = ctx

    # Creates account and camera controls and connects its actions.
    def setup_ui(self):
        self.ctx.hintbar(self.ctx.profiles)
        self.ctx.header_row = self.ctx.title(message_text("profiles.accounts"))
        self.ctx.button(
            self.ctx.header_row, message_text("profiles.link_account"), self.account, True
        )
        self.ctx.button(
            self.ctx.header_row, message_text("profiles.edit_limits"), lambda: self.account(True)
        )
        self.ctx.button(self.ctx.header_row, message_text("profiles.check_storage"), self.check)
        self.more = ttk.Button(self.ctx.header_row, text=message_text("profiles.more_options"))
        self.more.configure(command=self.account_menu)
        self.more.pack(side="left")
        self.ctx.instructions(
            self.ctx.profiles, message_text("profiles.choose_a_card_click_the_selected_card")
        )
        self.ctx.account_table = self.ctx.table(
            [
                (message_text("profiles.service"), 130),
                (message_text("profiles.alias"), 130),
                (message_text("activity.account"), 160),
                (message_text("profiles.days"), 78),
                (message_text("profiles.gb_limit"), 86),
                (message_text("profiles.cameras"), 72),
                (message_text("authorization.access"), 145),
            ]
        )
        self.ctx.header_row = self.ctx.title(message_text("profiles.cameras"))
        self.ctx.button(self.ctx.header_row, message_text("profiles.add_camera"), self.camera, True)
        self.ctx.button(
            self.ctx.header_row, message_text("profiles.edit_camera"), lambda: self.camera(True)
        )
        self.ctx.button(self.ctx.header_row, message_text("profiles.local_limits"), self.disk)
        self.ctx.button(
            self.ctx.header_row, message_text("folders.open_folder"), self.show_folder, True
        )
        self.ctx.instructions(
            self.ctx.profiles,
            message_text("profiles.click_the_selected_card_to_edit_it"),
        )
        self.ctx.camera_table = self.ctx.table(
            [
                (message_text("accounts.camera"), 100),
                (message_text("profiles.connection_d70cf0"), 117),
                (message_text("engine.vms"), 110),
                (message_text("engine.source"), 112),
                (message_text("profiles.destination"), 180),
                (message_text("profiles.block"), 72),
                (message_text("folders.cloud_folder"), 135),
            ]
        )
        self.ctx.flow.connection40 = self.ctx.monitor.label
        self.ctx.wake_event = threading.Event()
        self.disconnected_state = set()
        self.ctx.button(
            self.ctx.header_row,
            message_text("profiles.check_connection"),
            lambda: self.check_connection(True),
        )
        self.ctx.account_table.bind("<Double-1>", lambda e: self.account(True))
        self.ctx.camera_table.bind("<Double-1>", lambda e: self.camera(True))

    # Connects account actions and access review.
    def link_account(self):
        self.ctx.app.after(60000, self.tick_access)
        self.ctx.app.remember27 = self.remember
        self.ctx.app.unlink27 = self.unlink_account

    # Initiates monitoring of the camera and the VMS folder.
    def prepare_app(self):
        self.ctx.monitor = connection_module.Monitor()
        self.vms = wizard_module.Monitor()
        self.field = forms_module.field

    # Update the visible data from accounts and cameras.
    def refresh(self):
        chosen = [self.ctx.account_table.selection(), self.ctx.camera_table.selection()]
        for widget in (self.ctx.camera_table, self.ctx.account_table):
            widget.delete(*widget.get_children())
        for a in self.ctx.accounts:
            self.ctx.account_table.insert(
                "",
                "end",
                iid=a["id"],
                values=(
                    self.ctx.providers[a["provider"]]
                    + (
                        message_text("profiles.custom", before=" ")
                        if a.get(message_text("accounts.custom"))
                        else ""
                    ),
                    a["alias"],
                    a.get("email") or a.get("unit") or message_text("profiles.selected_in_browser"),
                    a["days"] or message_text("profiles.no_expiry"),
                    a["gb"] or message_text("profiles.unlimited"),
                    sum((c["account"] == a["id"] for c in self.ctx.cams)),
                    authorization_module.summary(
                        authorization_module.read(authorization_module.path(self.ctx.base, a))
                    ),
                ),
            )
        for c in self.ctx.cams:
            account = next(
                (self.ctx.label(a) for a in self.ctx.accounts if a["id"] == c["account"]),
                message_text("profiles.no_account_paused"),
            )
            addr = c["ip"] if c["direct"] else message_text("profiles.existing_folder")
            if c["direct"]:
                try:
                    addr = dict(
                        panel.query(
                            Path(c["dir"]) / "history.sqlite",
                            "select k,v from state where k='lastip'",
                        )
                    ).get("lastip", addr)
                except sqlite3.Error:
                    pass
            if c.get("link41") == provenance_module.VPN:
                addr = "VPN · " + addr
            elif c.get("link41") == access_module.REMOTE:
                addr = message_text("historical_import.cloudid_via_vms")
            elif c.get("link41") in identity_module.MODES:
                addr = c["link41"]
            elif c.get("link41") == access_module.BOTH:
                addr = "Local + VMS · " + addr
            elif c.get("link41") == access_module.AUTO:
                addr = "Auto · " + addr
            self.ctx.camera_table.insert(
                "",
                "end",
                iid=c["id"],
                values=(
                    c["name"],
                    self.ctx.monitor.label(c),
                    self.vms.label(c),
                    addr,
                    account,
                    "≈ " + str(c["size31"]) + " MB" if c.get("size31") else str(c["mins"]) + " min",
                    c.get("cloud") or message_text("pending.default"),
                ),
            )
        for widget, ids in zip((self.ctx.account_table, self.ctx.camera_table), chosen):
            if ids and widget.exists(ids[0]):
                widget.selection_set(ids[0])
            elif widget.get_children():
                widget.selection_set(widget.get_children()[0])
        if hasattr(self.ctx.app, "profiles50"):
            self.ctx.app.profiles50.draw()
        if hasattr(self.ctx.app, "inc51"):
            self.ctx.app.inc51.refresh()

    # Gets an active selection of accounts and cameras.
    def selected(self, table, entries):
        return next((d for d in entries if d["id"] in table.selection()), None)

    # Performing the homework with the bills and the cameras.
    def task(self, text, func, linking=False):
        if self.ctx.busy:
            return
        import gc

        gc.collect()
        self.ctx.busy = True
        self.ctx.stop.clear()
        self.ctx.status.set(text)

        # Do the account work and report if you have finished properly.
        def run_():
            try:
                func()
            except InterruptedError:
                if linking:
                    self.ctx.events.put({"linkerror": message_text("profiles.linking_canceled")})
                self.ctx.log(message_text("activity.operation_paused_b9d542"))
            except Exception as e:
                if linking:
                    self.ctx.events.put(
                        {
                            "linkerror": message_text(
                                "profiles.could_not_link_account_check_browser_authorization"
                            )
                        }
                    )
                self.ctx.log("ERROR · " + str(e)[:320])
            finally:
                self.ctx.events.put(None)

        threading.Thread(target=run_, daemon=True).start()

    # Creates the appropriate form within the work space.
    def win(self, title):
        w = desk.Sheet(self.ctx.app)
        w.title(title)
        w.configure(bg=self.ctx.bg, padx=18, pady=14)
        w.transient(self.ctx.app)
        w.grab_set()
        w.resizable(False, False)
        return w

    # Add an explanation with the controls.
    def note(self, w, s):
        ttk.Label(w, text=s, wraplength=606, justify="left").pack(anchor="w", pady=4)

    # Create or edit the storage account.
    def account(self, edit=False):
        if self.ctx.busy:
            return msg.showinfo(
                message_text("profiles.sync"),
                message_text("profiles.click_pause_under_backup_and_wait_for"),
            )
        old = self.selected(self.ctx.account_table, self.ctx.accounts) if edit else {}
        if old is None:
            return msg.showinfo(
                message_text("profiles.accounts"),
                message_text("profiles.select_the_account_to_edit"),
            )
        w = self.win(
            message_text("profiles.account_retention")
            if edit
            else message_text("profiles.link_account_e9801b")
        )
        pr = self.field(
            w,
            message_text("profiles.service"),
            self.ctx.providers.get(old.get("provider"), message_text("folders.google_drive")),
            [self.ctx.providers[old["provider"]]] if edit else list(self.ctx.providers.values()),
        )
        alias = self.field(w, message_text("profiles.account_name"), old.get("alias", ""))
        days = self.field(w, message_text("profiles.keep_for_days"), old.get("days", 30))
        gb = self.field(w, message_text("profiles.total_limit_gb"), old.get("gb", 800))
        self.note(
            w,
            message_text("profiles.limits_apply_to_all_cameras_on_this"),
        )
        if not edit:
            self.note(
                w,
                message_text("profiles.give_this_account_a_recognizable_name_such"),
            )
        owned = tk.BooleanVar(w, False)
        if not edit:
            chk = ttk.Checkbutton(
                w,
                text=message_text("profiles.custom_google_drive_oauth_client_choose_json"),
                variable=owned,
            )
            chk.pack(anchor="w", pady=5)

            # Updating options from the chosen provider.
            def service(*_):
                drive = pr.get() == self.ctx.providers["drive"]
                chk.configure(state="normal" if drive else "disabled")
                if not drive:
                    owned.set(False)

            pr.trace_add("write", service)
            service()
            self.note(
                w,
                message_text("profiles.leave_this_unchecked_if_you_do_not"),
            )
        elif old.get(message_text("accounts.custom")):
            self.note(w, message_text("profiles.google_drive_with_custom_oauth_client"))

        # Save your account and camera changes for the next session.
        def save():
            try:
                try:
                    d = int(days.get())
                    g = float(gb.get().replace(",", "."))
                except ValueError:
                    raise ValueError(
                        message_text("profiles.enter_whole_days_and_a_numeric_storage")
                    )
                name = alias.get().strip()
                require(
                    name and 0 <= d <= 36500 and math.isfinite(g) and (0 <= g <= 1000000),
                    message_text("profiles.check_the_name_and_limits"),
                )
                require(
                    not any(
                        (
                            a is not old and a["alias"].casefold() == name.casefold()
                            for a in self.ctx.accounts
                        )
                    ),
                    message_text("profiles.choose_a_unique_name"),
                )
                a = dict(
                    old,
                    id=old.get("id", uuid.uuid4().hex),
                    provider=next((k for k, v in self.ctx.providers.items() if v == pr.get())),
                    alias=name,
                    days=d,
                    gb=g,
                )
                pair = None
                if not edit and owned.get():
                    path = filedialog.askopenfilename(
                        parent=w,
                        title=message_text("profiles.google_desktop_oauth_client"),
                        filetypes=[(message_text("profiles.desktop_client"), "*.json")],
                    )
                    if not path:
                        return
                    pair = camera_client.desktop(path)
                    a[message_text("accounts.custom")] = True
            except Exception as e:
                return msg.showerror(message_text("activity.account"), str(e), parent=w)
            w.destroy()
            if edit:
                old.update(a)
                self.ctx.app.cloud27 = ""
                self.ctx.saved()
                self.refresh()
                return

            # Complete the matching of the selected account.
            def link():
                self.ctx.log(
                    message_text("profiles.authorize", after=" ")
                    + self.ctx.label(a)
                    + message_text("profiles.in_your_browser_keep_the_app_open", before=" ")
                )
                client = CloudAccount(self.ctx.base, a, self.ctx.rc, self.ctx.stop.is_set)

                # Gets an active selection of accounts and cameras.
                def select(names):
                    reply = queue.Queue()
                    self.ctx.events.put((names, reply))
                    while not self.ctx.stop.is_set():
                        try:
                            index = reply.get(timeout=0.4)
                        except queue.Empty:
                            continue
                        if index is None:
                            raise InterruptedError()
                        return index
                    raise InterruptedError()

                if pair:
                    camera_client.store(client.conf, pair)
                email, free = client.link(select)
                authorization_module.status(client, True)
                a["email"] = email
                self.ctx.events.put({"linked": a})

            self.ctx.app.cloud27 = (
                message_text("profiles.waiting_for_authorization_from", after=" ")
                + self.ctx.label(a)
                + "…"
            )
            self.task(message_text("application.waiting_for_authorization"), link, True)
            self.ctx.go_home() if not getattr(
                self.ctx.app, "steps27", None
            ) or not self.ctx.app.steps27.winfo_exists() else None

        self.ctx.button(
            self.ctx.row(w),
            message_text("profiles.save_limits")
            if edit
            else message_text("profiles.authorize_in_browser"),
            save,
            True,
        )

    # Check the necessary conditions for accounts and cameras.
    def check(self):
        a = self.selected(self.ctx.account_table, self.ctx.accounts)
        if not a:
            return msg.showinfo(
                message_text("activity.account"), message_text("profiles.select_an_account")
            )
        self.ctx.flow.show("log")

        # Check your chosen settings before saving them.
        def test():
            c = CloudAccount(self.ctx.base, a, self.ctx.rc, self.ctx.stop.is_set)
            email, free = c.info()
            inv = c.inventory()
            authorization_module.status(c)
            self.ctx.log(
                message_text(
                    "profiles.files_gb_in_folder",
                    f"{self.ctx.label(a)}",
                    f"{len(inv)}",
                    f"{sum((v['Size'] for v in inv.values())) / 1000000000.0:.3f}",
                    after=" ",
                )
                + (
                    message_text("profiles.free_f_gb") % (free / 1000000000.0)
                    if free is not None
                    else message_text("profiles.no_free_space_information")
                )
            )

        self.task(message_text("application.checking_storage"), test)

    # Creates or modifies the profile of a camera.
    def camera(self, edit=False):
        if self.ctx.busy:
            return msg.showinfo(
                message_text("profiles.sync"),
                message_text("profiles.click_pause_under_backup_and_wait_for"),
            )
        old = self.selected(self.ctx.camera_table, self.ctx.cams) if edit else {}
        if old is None:
            return msg.showinfo(
                message_text("profiles.cameras"), message_text("profiles.select_a_camera")
            )
        if not self.ctx.accounts:
            return msg.showinfo(
                message_text("profiles.account_required"),
                message_text("profiles.first_click_link_account_under_backup_and"),
            )
        w = self.win(message_text("profiles.camera_profile"))
        cid = old.get("id", uuid.uuid4().hex)
        tabs = ttk.Notebook(w)
        tabs.pack(fill="both", expand=True)
        first = ttk.Frame(tabs, padding=12)
        second = ttk.Frame(tabs, padding=12)
        tabs.add(first, text=message_text("profiles.connection"))
        tabs.add(second, text=message_text("profiles.backup"))
        remote = ttk.Frame(tabs, padding=14)
        tabs.add(remote, text=message_text("profiles.vpn_cloudid_vms"))
        mode41 = self.field(
            remote,
            message_text("profiles.recording_source"),
            old.get("link41", access_module.LOCAL),
            [
                access_module.LOCAL,
                access_module.REMOTE,
                access_module.AUTO,
                *identity_module.MODES,
                provenance_module.VPN,
                access_module.BOTH,
            ],
        )
        quick48 = self.ctx.row(remote)
        btn48 = ttk.Button(
            quick48,
            text=message_text("profiles.set_up_local_vms"),
            command=lambda: wizard_module.assist(
                w, old, ip, user, mode41, path41, serial41, btn48, status48
            ),
        )
        btn48.pack(side="left")
        status48 = ttk.Label(
            quick48,
            text=message_text("profiles.check_the_camera_and_use_the_saved"),
            wraplength=365,
        )
        status48.pack(side="left", padx=8)
        past48 = tk.BooleanVar(w, value=old.get("past48", False))
        include48 = ttk.Checkbutton(
            remote,
            text=message_text("profiles.also_import_vms_exports_from_before_the"),
            variable=past48,
        )
        include48.pack(anchor="w", pady=4)

        # Update the visible data from accounts and cameras.
        def update48(*args):
            include48.state(
                ["!disabled"]
                if mode41.get() in (access_module.BOTH, access_module.REMOTE, access_module.AUTO)
                else ["disabled"]
            )

        mode41.trace_add("write", update48)
        update48()
        path41 = self.field(
            remote,
            message_text("profiles.vms_or_sdk_folder"),
            old.get("sdk42") or old.get("vms41", str(access_module.folder())),
        )

        # Gets an active selection of accounts and cameras.
        def pick41():
            selected41 = filedialog.askdirectory(parent=w)
            if selected41:
                path41.set(selected41)

        forms_module.side(path41, message_text("profiles.choose"), pick41)
        serial41 = self.field(remote, message_text("profiles.cloudid_characters"), "", secret=True)
        access44 = self.field(
            remote,
            message_text("profiles.xmeye_access"),
            sdk_registration_module.APP if old.get("uuid44") else sdk_registration_module.SERIES,
            [sdk_registration_module.SERIES, sdk_registration_module.APP],
        )
        uuid44 = self.field(remote, message_text("profiles.application_uuid"), "", secret=True)

        # Explains the requirements for setting up the camera.
        def help44():
            msg.showinfo(
                message_text("profiles.xmeye_registration"),
                message_text("profiles.choose_by_serial_number_without_registration_for"),
                parent=w,
            )

        forms_module.side(uuid44, message_text("profiles.help"), help44)

        # Check the necessary conditions for accounts and cameras.
        def verify41():
            if mode41.get() in identity_module.MODES:
                profile = identity_module.bind(old, path41.get(), serial41.get())
                return sdk_registration_module.configure(
                    old, profile, access44.get(), uuid44.get(), identity_module.serial(profile)
                )
            if (
                mode41.get() == access_module.BOTH
                and old
                and (not serial41.get())
                and (ip.get() == old.get("ip"))
            ):
                return wizard_module.binding(old, path41.get())
            _, sn = access_module.binding(path41.get(), ip.get())
            if not serial41.get() and old.get("serial41") == access_module.key(sn):
                serial41.set(sn)
            return access_module.bind(dict(ip=ip.get()), path41.get(), serial41.get())

        # Check the link with the export profile.
        def checklink41():
            if mode41.get() in (provenance_module.VPN, access_module.LOCAL):
                route = provenance_module.route(ip.get())[0]
                return msg.showinfo(
                    message_text("profiles.windows_path"),
                    route
                    + " · "
                    + ip.get()
                    + (
                        message_text("profiles.vpn_only_mode_will_block_the_download", before=" ")
                        if route != "VPN" and mode41.get() == provenance_module.VPN
                        else ""
                    )
                    + message_text("profiles.route_does_not_confirm_camera_access", before="\n"),
                    parent=w,
                )
            try:
                verify41()
                msg.showinfo(
                    message_text("profiles.profile"),
                    identity_module.label(path41.get())
                    + message_text(
                        "profiles.verified_files_connection_will_be_tested_during", before=" "
                    )
                    if mode41.get() in identity_module.MODES
                    else message_text("profiles.profile_matches_check_for_connected_in_vms"),
                    parent=w,
                )
            except Exception as ex:
                msg.showerror(message_text("engine.vms"), str(ex), parent=w)

        forms_module.side(serial41, message_text("profiles.check_profile"), checklink41)
        self.note(
            remote,
            message_text("profiles.direct_cloudid_uses_local_credentials_and_an"),
        )
        self.note(
            remote,
            message_text("profiles.local_vms_combines_sd_recordings_and_exports"),
        )
        self.note(
            remote,
            message_text("profiles.choose_the_downloads_folder_and_export_from"),
        )
        from trisbackup.cameras import sdk_diagnostics as sdk_diagnostics_module

        testing43 = threading.Event()

        # Check your chosen settings before saving them.
        def test43():
            if testing43.is_set():
                return
            try:
                require(
                    mode41.get() in identity_module.MODES,
                    message_text("profiles.choose_direct_cloudid_or_cloudid_local_download"),
                )
                profile = verify41()
                uname = user.get().strip()
                password = pw.get()
                if not password:
                    require(
                        old.get("user") == uname and old.get("ip") == ip.get(),
                        message_text("profiles.enter_your_username_and_password_under_connection"),
                    )
                    password = cred.CredRead("TrisBackup4/" + cid, cred.CRED_TYPE_GENERIC, 0)[
                        "CredentialBlob"
                    ].decode("utf-16le")
                require(
                    uname and password, message_text("profiles.complete_the_connection_details")
                )
            except Exception as ex:
                return msg.showerror(message_text("profiles.cloudid_test"), str(ex), parent=w)
            if not msg.askokcancel(
                message_text("profiles.test_cloudid"),
                message_text("profiles.the_external_sdk_has_an_unverified_signature"),
                parent=w,
            ):
                return
            testing43.set()
            cancel = threading.Event()
            events = queue.Queue()
            testbtn.config(text=message_text("profiles.cancel_test"), command=cancel.set)

            # Check the necessary conditions for accounts and cameras.
            def check():
                if cancel.is_set():
                    raise InterruptedError()

            # Performing the homework with the bills and the cameras.
            def work43():
                try:
                    result = sdk_diagnostics_module.diagnose(
                        profile, uname, password, check, lambda text: events.put((False, text))
                    )
                except InterruptedError:
                    result = message_text("profiles.test_canceled")
                except Exception as ex:
                    result = sdk_diagnostics_module.explain(ex)
                events.put((True, result))

            # Processes available results without blocking the interface.
            def poll43():
                if not w.winfo_exists():
                    cancel.set()
                    return
                while not events.empty():
                    done, text = events.get()
                    status43.config(text=text)
                    if done:
                        testing43.clear()
                        testbtn.config(text=message_text("profiles.test_download"), command=test43)
                        return
                self.ctx.app.after(150, poll43)

            threading.Thread(target=work43, daemon=True).start()
            poll43()

        bar43 = self.ctx.row(remote)
        testbtn = ttk.Button(bar43, text=message_text("profiles.test_download"), command=test43)
        testbtn.pack(side="left")
        status43 = ttk.Label(
            bar43, text=message_text("profiles.temporary_test_without_cloud_upload"), wraplength=405
        )
        status43.pack(side="left", padx=8)
        dest = {self.ctx.label(a): a["id"] for a in self.ctx.accounts}
        name = self.field(
            first,
            message_text("profiles.name"),
            old.get("name", "Entrada" if not self.ctx.cams else ""),
        )
        ip = self.field(first, message_text("profiles.local_ip"), old.get("ip", ""))
        forms_module.discover(first, ip)
        user = self.field(first, message_text("profiles.local_username"), old.get("user", ""))
        pw = self.field(first, message_text("profiles.local_password"), "", secret=True)
        forms_module.access(w, first, ip, user, pw, old)
        self.note(
            first,
            message_text("profiles.if_you_do_not_know_the_password"),
        )
        entire = tk.BooleanVar(w, value=old.get("entire30", False))

        # Adapts the options to the chosen video source.
        def source_mode():
            state = "disabled" if entire.get() else "normal"
            start.input.config(state=state)
            nowbtn.config(state=state)

        ttk.Checkbutton(
            first,
            text=message_text("profiles.entire_sd_card_and_new_recordings"),
            variable=entire,
            command=source_mode,
        ).pack(anchor="w", pady=4)
        start = self.field(
            first,
            message_text("profiles.from_date_and_time"),
            old.get("start") or forms_module.now(),
        )
        nowbtn = forms_module.side(
            start, message_text("profiles.current_time"), lambda: start.set(forms_module.now())
        )
        source_mode()
        self.note(
            first,
            message_text("profiles.enable_this_to_start_with_the_oldest"),
        )
        unit = self.field(
            second,
            message_text("profiles.split_videos_by"),
            message_text("pending.approx_mb")
            if old.get("size31")
            else message_text("pending.minutes"),
            [message_text("pending.minutes"), message_text("pending.approx_mb")],
        )
        mins = self.field(
            second,
            message_text("profiles.value_per_video"),
            old.get("size31") or old.get("mins", 60),
        )
        limit31 = self.field(second, message_text("profiles.mb_per_check"), old.get("batch31", 0))
        self.note(
            second,
            message_text("profiles.choose_minutes_per_video_or_approximate_size"),
        )
        folder = self.field(
            second,
            message_text("profiles.temporary_folder"),
            old.get("dir", str(Path.home() / "Videos" / "TrisBackup" / ("Camera-" + cid[:6]))),
        )

        # Gets an active selection of accounts and cameras.
        def pick():
            f = filedialog.askdirectory(parent=w)
            if f:
                folder.set(f)

        forms_module.side(folder, message_text("profiles.choose_folder"), pick)
        self.note(second, message_text("profiles.use_a_different_staging_folder_for_each"))
        destvar = self.field(
            second,
            message_text("profiles.service_and_account"),
            next(
                (k for k, v in dest.items() if v == old.get("account")),
                "" if old.get("detached") else next(iter(dest)),
            ),
            list(dest),
        )
        cloud = self.field(second, message_text("folders.cloud_folder"), old.get("cloud", ""))
        self.note(
            second,
            message_text("profiles.leave_blank_to_use_the_tris_backup"),
        )
        sync = self.field(
            second,
            message_text("profiles.sync"),
            self.ctx.data.get("sync", message_text("application.automatic")),
            [message_text("application.automatic"), message_text("connection.manual")],
        )
        self.note(
            second,
            message_text("profiles.applies_to_all_cameras_automatic_sync_runs"),
        )
        self.note(
            second,
            message_text("profiles.to_set_up_another_camera_during_a"),
        )

        # Save your account and camera changes for the next session.
        def save():
            try:
                require(
                    not testing43.is_set(), message_text("profiles.wait_for_the_test_to_finish_or")
                )
                n = name.get().strip()
                direct = True
                sub = destinations_module.folder(cloud.get())
                n31 = int(mins.get())
                m = n31 if unit.get() == message_text("pending.minutes") else old.get("mins", 60)
                mb31 = 0 if unit.get() == message_text("pending.minutes") else n31
                cap = int(limit31.get())
                require(
                    (unit.get() == message_text("pending.minutes") or 5 <= mb31 <= 4000)
                    and 0 <= cap <= 1000000,
                    message_text("profiles.enter_to_mb_per_video_and_to"),
                )
                p = Path(folder.get().strip())
                require(
                    n and 1 <= m <= 1440 and p.is_absolute(),
                    message_text("profiles.enter_a_name_duration_and_absolute_path"),
                )
                require(
                    not any(
                        (
                            c is not old
                            and (
                                Path(c["dir"]).resolve() == p.resolve()
                                or c["name"].casefold() == n.casefold()
                            )
                            for c in self.ctx.cams
                        )
                    ),
                    message_text("profiles.each_camera_needs_a_unique_name_and"),
                )
                require(destvar.get() in dest, message_text("profiles.select_an_account"))
                require(
                    not any((c is not old and c.get("ip") == ip.get() for c in self.ctx.cams)),
                    message_text("profiles.a_profile_already_uses_this_ip_address"),
                )
                if entire.get() and (not old.get("entire30")):
                    if not msg.askyesno(
                        message_text("profiles.back_up_entire_sd_card"),
                        message_text("profiles.recordings_will_be_copied_oldest_first_the"),
                        parent=w,
                        default="no",
                    ):
                        return
                if uuid44.get() and (
                    mode41.get() not in identity_module.MODES
                    or access44.get() != sdk_registration_module.APP
                ):
                    raise ValueError(message_text("profiles.to_use_a_uuid_select_direct_or"))
                link41 = (
                    verify41()
                    if mode41.get() not in (access_module.LOCAL, provenance_module.VPN)
                    else {}
                )
                if old and old.get("link41", access_module.LOCAL) != mode41.get():
                    require(
                        not lots.path(self.ctx.base, old, "plan").exists(),
                        message_text("profiles.finish_the_pending_batch_or_change_its"),
                    )
                if mode41.get() == access_module.REMOTE:
                    require(
                        network.local(ip.get()) and dt(start.get()).tzinfo is None,
                        message_text("profiles.check_the_reference_ip_address_and_date"),
                    )
                elif direct:
                    require(
                        user.get().strip()
                        and network.local(ip.get())
                        and (dt(start.get()).tzinfo is None),
                        message_text("profiles.check_the_username_address_and_date"),
                    )
                    if pw.get():
                        cred.CredWrite(
                            dict(
                                Type=cred.CRED_TYPE_GENERIC,
                                TargetName="TrisBackup4/" + cid,
                                UserName=user.get().strip(),
                                CredentialBlob=pw.get(),
                                Persist=cred.CRED_PERSIST_LOCAL_MACHINE,
                            ),
                            0,
                        )
                    else:
                        require(
                            old.get("direct")
                            and old.get("link41") != access_module.REMOTE
                            and (ip.get() == old["ip"])
                            and (user.get().strip() == old["user"]),
                            message_text("profiles.enter_the_device_password"),
                        )
                item = dict(
                    id=cid,
                    name=n,
                    cloud=sub,
                    account=dest[destvar.get()],
                    dir=str(p.resolve()),
                    direct=direct,
                    ip=ip.get(),
                    user=user.get().strip(),
                    start=start.get(),
                    entire30=entire.get(),
                    mins=m,
                    size31=mb31,
                    batch31=cap,
                )
                item.update(
                    link41=mode41.get(),
                    past48=past48.get()
                    and mode41.get()
                    in (access_module.BOTH, access_module.REMOTE, access_module.AUTO),
                    **link41,
                )
                if edit:
                    for field42 in (
                        "uuid44",
                        "sdk42",
                        "protected42",
                        "serial41",
                        "alias41",
                        "vms41",
                        "detached",
                    ):
                        old.pop(field42, None)
                    old.update(item)
                else:
                    self.ctx.cams.append(item)
                self.ctx.data.update(sync=sync.get(), consent="")
                self.ctx.modevar.set(sync.get())
                self.refresh()
                w.destroy()
                self.ctx.sync_controller.mode_changed()
                self.ctx.go_home()
            except Exception as ex:
                msg.showerror(message_text("accounts.camera"), str(ex), parent=w)

        foot = self.ctx.row(w)

        # Activates the requested tab of the form.
        def showtab(*args):
            final = tabs.index("current") != 0
            back.config(state="normal" if final else "disabled")
            go.config(
                text=(
                    message_text("profiles.save_and_start_backup")
                    if sync.get() == message_text("application.automatic")
                    else message_text("profiles.save_and_check")
                )
                if final
                else message_text("profiles.next"),
                command=save if final else lambda: tabs.select(second),
            )

        back = ttk.Button(
            foot, text=message_text("profiles.back"), command=lambda: tabs.select(first)
        )
        back.pack(side="left")
        go = ttk.Button(foot, style="Go.TButton")
        go.pack(side="right")
        sync.trace_add("write", showtab)
        tabs.bind("<<NotebookTabChanged>>", showtab)
        showtab()
        return w

    # Configure local storage boundaries.
    def disk(self):
        if self.ctx.busy:
            return
        c = self.selected(self.ctx.camera_table, self.ctx.cams)
        if not c or not c["direct"] or (not c["account"]):
            return msg.showinfo(
                message_text("profiles.disk"),
                message_text("profiles.select_a_directly_connected_camera_with_a"),
            )
        w = self.win(message_text("profiles.local_retention", after=" ") + c["name"])
        days = self.field(w, message_text("profiles.days_on_disk"), c.get("localdays", 0))
        gb = self.field(w, message_text("profiles.gb_on_disk"), c.get("localgb", 0))
        self.note(
            w,
            message_text("profiles.disables_each_limit_originals_mp_s_and"),
        )

        # Confirm selection of form.
        def accept():
            try:
                d = int(days.get())
                g = float(gb.get().replace(",", "."))
                require(
                    0 <= d <= 36500 and 0 <= g <= 1000000, message_text("profiles.invalid_limits")
                )
                c.update(localdays=d, localgb=g)
                self.ctx.saved()
                w.destroy()
            except Exception as e:
                msg.showerror(message_text("profiles.disk"), str(e), parent=w)

        self.ctx.button(self.ctx.row(w), message_text("profiles.save_local_policy"), accept, True)

    # Identifies the configuration with which the backup was authorized.
    def signature(self):
        return key(json.dumps([self.ctx.cams, self.ctx.accounts], sort_keys=True))

    # Summarize the relevant account and camera information.
    def summary(self):
        lines = []
        for c in self.ctx.cams:
            a = next((a for a in self.ctx.accounts if a["id"] == c["account"]), None)
            target = (
                self.ctx.label(a)
                + message_text("profiles.days_gb", f"{a['days']}", f"{a['gb']}", before=" ")
                if a
                else message_text("profiles.no_account_paused")
            )
            lines.append(
                c["name"]
                + " → "
                + target
                + message_text(
                    "profiles.disk_days_gb",
                    f"{c.get('localdays', 0)}",
                    f"{c.get('localgb', 0)}",
                    before=" ",
                )
            )
        return "\n".join(lines)

    # Check how far the accounts are valid.
    def open_access(self):
        a = self.selected(self.ctx.account_table, self.ctx.accounts)
        if not a:
            return msg.showinfo(
                message_text("profiles.oauth_access"), message_text("profiles.select_an_account")
            )
        authorization_module.dialog(
            self.ctx.app,
            self.ctx.base,
            a,
            self.ctx.rc,
            self.ctx.stop,
            lambda: (
                self.ctx.busy
                or self.ctx.explorer.busy
                or self.ctx.explorer.playing
                or self.ctx.explorer.home.running
                or self.ctx.explorer.exporting
                or self.ctx.explorer.pending
                or self.ctx.explorer.warming
            ),
            self.refresh,
        )

    # Check how far the accounts are valid.
    def tick_access(self):
        for a in self.ctx.accounts:
            if self.ctx.account_table.exists(a["id"]):
                self.ctx.account_table.set(
                    a["id"],
                    message_text("authorization.access"),
                    authorization_module.summary(
                        authorization_module.read(authorization_module.path(self.ctx.base, a))
                    ),
                )
        self.ctx.app.after(60000, self.tick_access)

    # Unlink the account after confirming the range.
    def unlink_account(self, a=None, parent=None):
        parent = parent or self.ctx.app
        if a is None:
            a = self.selected(self.ctx.account_table, self.ctx.accounts)
        if not a:
            return msg.showinfo(
                message_text("profiles.unlink"),
                message_text("profiles.select_the_account_to_remove"),
                parent=parent,
            )
        h = self.ctx.explorer.home
        if (
            self.ctx.busy
            or self.ctx.explorer.busy
            or self.ctx.explorer.playing
            or self.ctx.explorer.exporting
            or self.ctx.explorer.pending
            or self.ctx.explorer.warming
            or h.running
            or h.cleaning
            or h.shots
            or self.ctx.view.active()
        ):
            return msg.showinfo(
                message_text("profiles.unlink"),
                message_text("profiles.pause_sync_and_playback_and_wait_for"),
                parent=parent,
            )
        affected = [c["name"] for c in self.ctx.cams if c["account"] == a["id"]]
        notice = (
            message_text("profiles.these_cameras_will_pause_until_you_choose", after=" ")
            + ", ".join(affected)
            if affected
            else message_text("profiles.no_cameras_use_this_account")
        )
        if not msg.askyesno(
            message_text("profiles.unlink_account"),
            message_text("profiles.remove", after=" ")
            + forms_module.display(a)
            + message_text("profiles.on_this_computer", before=" ", after="\n\n")
            + notice
            + message_text("profiles.saved_access_will_be_removed_local_and", before="\n\n"),
            parent=parent,
            default="no",
        ):
            return
        try:
            forms_module.unlink(self.ctx.base, self.ctx.data, a)
        except Exception as e:
            return msg.showerror(message_text("profiles.unlink"), str(e), parent=parent)
        self.ctx.app.cloud27 = message_text(
            "profiles.account_unlinked", after=" "
        ) + self.ctx.label(a)
        self.ctx.alert.config(text=self.ctx.app.cloud27, foreground=self.ctx.teal)
        self.ctx.log(self.ctx.app.cloud27)
        self.refresh()
        self.ctx.view.update()
        self.ctx.recovery.reload()
        self.ctx.explorer.load_library(
            (
                [],
                getattr(self.ctx.explorer, "gaps", []),
                getattr(self.ctx.explorer, "devices", []),
                [x for x in getattr(self.ctx.explorer, "library", []) if x.get("aid") != a["id"]],
            )
        )

    # Keep the configuration at close of form.
    def remember(self):
        self.ctx.data["opened27"] = True
        self.ctx.saved()

    # Sample actions available for account.
    def account_menu(self):
        menu = tk.Menu(self.more, tearoff=False)
        menu.add_command(label=message_text("authorization.check_access"), command=self.open_access)
        menu.add_separator()
        menu.add_command(
            label=message_text("profiles.unlink_account_2d42ea"), command=self.unlink_account
        )
        try:
            menu.tk_popup(
                self.more.winfo_rootx(),
                self.more.winfo_rooty() + self.more.winfo_height(),
            )
        finally:
            menu.grab_release()
            menu.destroy()

    # Open data management with safety checks.
    def administration(self, scope=None):
        from trisbackup.ui.administration import manage

        # Reinstates controls at the end of operation.
        def idle():
            h = self.ctx.explorer.home
            return not (
                self.ctx.busy
                or self.ctx.explorer.busy
                or self.ctx.explorer.playing
                or self.ctx.explorer.exporting
                or self.ctx.explorer.pending
                or self.ctx.explorer.warming
                or h.shots
                or h.running
                or h.cleaning
                or (self.ctx.explorer.live and self.ctx.explorer.live.winfo_exists())
            )

        # Resume only by an explicit action, leaving a dismissed preview paused.
        def resume():
            self.ctx.go_home()
            self.ctx.start_backup()

        return manage(
            self.ctx.app,
            self.ctx.base,
            self.ctx.data,
            self.ctx.rc,
            self.ctx.explorer,
            idle,
            self.ctx.close,
            scope,
            resume
            if scope and self.ctx.modevar.get() == message_text("application.automatic")
            else None,
        )

    # Check the back up folder of the camera.
    def show_folder(self):
        c = self.selected(self.ctx.camera_table, self.ctx.cams)
        a = next((a for a in self.ctx.accounts if c and c.get("account") == a["id"]), None)
        if not a:
            return msg.showinfo(
                message_text("profiles.folder"),
                message_text("profiles.select_a_camera_with_an_assigned_account"),
            )
        folders_module.choose(self.win, self.ctx.base, self.ctx.rc, [c], self.ctx.accounts)

    # Updating the communication status of profiles.
    def check_connection(self, force=False):
        self.vms.tick(self.ctx.cams, force)
        self.ctx.monitor.tick(self.ctx.cams, force)
        for c in self.ctx.cams:
            state51 = self.ctx.monitor.label(c)
            if state51.endswith(message_text("connection.offline")):
                self.disconnected_state.add(c["id"])
            elif (
                state51.endswith(message_text("connection.connected"))
                and c["id"] in self.disconnected_state
            ):
                self.disconnected_state.discard(c["id"])
                if (
                    self.ctx.busy
                    and self.ctx.flow.job == "loop"
                    and (not c.get("detached"))
                    and (not self.ctx.stop.is_set())
                ):
                    self.ctx.wake_event.set()
            if self.ctx.camera_table.exists(c["id"]) and self.ctx.camera_table.set(
                c["id"], message_text("engine.vms")
            ) != self.vms.label(c):
                self.ctx.camera_table.set(c["id"], message_text("engine.vms"), self.vms.label(c))
            if self.ctx.camera_table.exists(c["id"]) and self.ctx.camera_table.set(
                c["id"], message_text("profiles.connection_d70cf0")
            ) != self.ctx.monitor.label(c):
                self.ctx.camera_table.set(
                    c["id"], message_text("profiles.connection_d70cf0"), self.ctx.monitor.label(c)
                )
        if hasattr(self.ctx.app, "profiles50"):
            self.ctx.app.profiles50.update()
        if not force:
            self.ctx.app.after(800, self.check_connection)

    # Requests destination when an account offers several units.
    def askdrive(self, names, reply):
        self.ctx.app.deiconify()
        self.ctx.app.lift()
        w = self.win(message_text("profiles.select_a_onedrive_drive"))
        w.attributes("-topmost", True)
        w.after(1500, lambda: w.attributes("-topmost", False))
        options = [f"{i + 1}. {s}" for i, s in enumerate(names)]
        v = self.field(w, message_text("profiles.destination_drive"), options[0], options)

        # Apply the result at the end of the operation of the accounts and cameras.
        def finish(result):
            reply.put(result)
            w.destroy()

        w.protocol("WM_DELETE_WINDOW", lambda: finish(None))
        self.ctx.button(
            self.ctx.row(w),
            message_text("profiles.confirm_drive"),
            lambda: finish(options.index(v.get())),
            True,
        )

    # Upgrade the form after linking the account.
    def linked_account(self, a):
        try:
            authorization_module.atomic(
                self.ctx.config, dict(self.ctx.data, accounts=self.ctx.accounts + [a])
            )
        except OSError:
            self.ctx.events.put(
                {"linkerror": message_text("profiles.could_not_save_the_profile_in_windows")}
            )
            return
        self.ctx.accounts.append(a)
        self.refresh()
        self.ctx.log(message_text("profiles.account_linked_e00ac6", after=" ") + self.ctx.label(a))
        self.ctx.app.cloud27 = message_text(
            "profiles.account_linked", after=" "
        ) + forms_module.display(a)
        self.ctx.alert.config(text=self.ctx.app.cloud27, foreground=self.ctx.teal)
        self.ctx.center.add(
            message_text("activity.account"),
            message_text("profiles.linked", after=" ") + self.ctx.label(a),
        )

        # Displays an account and camera view with available information.
        def show():
            steps = getattr(self.ctx.app, "steps27", None)
            if steps and steps.winfo_exists():
                steps.update27()
                steps.lift()
            else:
                self.ctx.book.select(self.ctx.main)
            if self.ctx.account_table.exists(a["id"]):
                self.ctx.account_table.selection_set(a["id"])
                self.ctx.account_table.see(a["id"])

        forms_module.linked(self.ctx.app, a, show)
