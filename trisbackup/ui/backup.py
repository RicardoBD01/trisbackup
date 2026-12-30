# Present backup progress and the next available action.


import time
import tkinter as tk
from datetime import datetime
from tkinter import ttk

from trisbackup.localization import translate
from trisbackup.messages import message_text
from trisbackup.ui import home as home_module
from trisbackup.ui import state as state_module

INK = "#152854"
MINT = "#84f2d9"
LIGHT = "#d4e7f1"
AMBER = "#ffd093"


# Summarize the status of the backup panel to show to the user.
def explain(issue):
    s = str(issue)
    if "win32timezone" in s:
        return message_text("backup.windows_could_not_read_the_camera_password")
    if message_text("engine.no_complete_recordings_found") in s:
        return message_text("backup.no_complete_clips_for_this_time_yet")
    if "credread" in s.lower() or "1168" in s:
        return message_text("backup.saved_password_missing_pause_and_re_enter")
    if message_text("backup.rejected") in s or message_text("backup.password") in s:
        return message_text("backup.access_denied_pause_and_use_test_access")
    if message_text("backup.connection") in s.lower() or "onvif" in s.lower():
        return message_text("backup.make_sure_the_camera_is_on_and")
    return s.replace("ERROR · ", "")[:150]


# Creates a button and links the corresponding action.
def button(parent, title, cmd, primary=False):
    return ttk.Button(parent, text=title, command=cmd, style="Go.TButton" if primary else "TButton")


# Displays the actions and phases of the currently under-supported.
class Flow:
    # Initialize this object's state and dependencies.
    def __init__(self, app, main, accounts, cams, mode, interval, actions):
        self.app = app
        self.accounts = accounts
        self.cams = cams
        self.mode = mode
        self.interval = interval
        self.actions = actions
        self.state = "idle"
        self.job = ""
        self.deadline = None
        self.result = ""
        self.issue = ""
        self.confirmed = 0
        self.last = ""
        self.stage = ""
        self.retry = ""
        self.pending = False
        self.blocks = {}
        self.routes = None
        self.pages = {}
        self.nav = {}
        strip = ttk.Frame(main)
        strip.pack(fill="x", pady=(10, 8))
        area = ttk.Frame(main)
        area.pack(fill="both", expand=True)
        area.columnconfigure(0, weight=1)
        area.rowconfigure(0, weight=1)
        for key, title in [
            ("home", message_text("backup.my_backup")),
            ("pending", message_text("activity.pending_eaf186")),
            ("profiles", message_text("backup.accounts_and_cameras")),
            ("options", message_text("synchronization.options")),
            ("log", message_text("backup.log")),
        ]:
            tab = button(strip, title, lambda k=key: self.show(k))
            tab.pack(side="left", padx=(0, 5))
            self.nav[key] = tab
            page = ttk.Frame(area)
            page.grid(row=0, column=0, sticky="nsew")
            from trisbackup.ui import workspace as workspace_module

            self.pages[key] = workspace_module.scroller(page, fluid=key == "pending")
            self.pages[key].outer50 = page
        self.strip49 = strip
        page = self.pages["home"]
        hero = tk.Frame(page, bg=INK, padx=19, pady=13)
        hero.pack(fill="x")
        from trisbackup.ui import appearance as appearance_module

        appearance_module.visual(self, hero)

        # Builds an information row from the backup panel.
        def line(text, size, fg, pad=0):
            w = tk.Label(
                hero,
                bg=INK,
                fg=fg,
                text=text,
                font=("Segoe UI Semibold", size),
                anchor="w",
                justify="left",
            )
            w.pack(fill="x", pady=(pad, 0))
            return w

        self.tag = line("", 9, MINT)
        self.title = line("", 17, "white", 2)
        self.detail = line("", 10, LIGHT, 3)
        self.title.configure(wraplength=650)
        self.timer = line("", 10, MINT, 5)
        self.busybar = ttk.Progressbar(
            hero, mode="indeterminate", style="Space.Horizontal.TProgressbar"
        )
        self.spinning = False
        self.rows = []
        home_module.mount(self, page, button)
        self.show("home")
        self.tick()

    # The backup panel with available data can be seen.
    def show(self, key):
        self.pages[key].outer50.tkraise()
        for k, b in self.nav.items():
            b.config(style="Go.TButton" if k == key else "TButton")

    # Executs the main backup action.
    def primary_click(self):
        self.callback()

    # Filter profiles with an available account.
    def valid(self):
        aids = {a["id"] for a in self.accounts}
        return [c for c in self.cams if c.get("account") in aids and not c.get("detached")]

    # Start the backup panel operation.
    def begin(self, job, bring=True):
        self.job = job
        self.state = "working"
        self.stage = message_text("backup.checking_camera_and_cloud")
        self.issue = ""
        self.result = ""
        self.confirmed = 0
        self.deadline = None
        self.retry = ""
        self.pending = False
        self.start = datetime.now().strftime("%H:%M:%S")
        if bring:
            self.show("home")
        self.paint()

    # Integrates an event into progress metrics.
    def observe(self, item):
        if item.get("kind") == "block29":
            self.blocks[item["cid"]] = item["block"]
            return
        if item.get("retry28"):
            self.state = "working"
            self.stage = message_text("backup.retrying_pending_upload")
            self.retry = ""
            self.start = datetime.now().strftime("%H:%M:%S")
            self.confirmed = 0
            return
        if "pair28" in item:
            self.confirmed += 1
            self.last = item["pair28"] + "  ·  " + datetime.now().strftime("%d/%m/%Y %H:%M:%S")
        if "stage28" in item:
            self.stage = item["stage28"]
        if item.get("kind") == "down" and item.get("total"):
            self.stage = message_text("backup.downloading_from_the_sd_card")
        if item.get("kind") == "up" and item.get("total"):
            self.stage = (
                message_text("backup.uploading_files_to_the_cloud")
                if item["pct"] < 100
                else message_text("backup.checking_the_result")
            )
        if item.get("checking"):
            self.stage = message_text("backup.checking_files_in_the_cloud")
        if "errors" not in item:
            return
        self.deadline = item.get("next28")
        self.state = "waiting" if self.deadline else "done"
        issues = item["errors"]
        if not item.get("cloudOnly") or issues:
            self.issue = explain(issues[0]) if issues else ""
        self.result = (
            message_text("backup.preview_finished_check_the_log_no_videos")
            if self.job == "preview"
            else message_text("backup.video_and_motion_index_verified_in_the")
            if self.confirmed == 1
            else message_text(
                "backup.verified_videos_and_their_cloud_motion_indexes", f"{self.confirmed}"
            )
            if self.confirmed
            else message_text("backup.no_new_videos_were_verified_during_this")
        )

    # Adjust regular update of backup panel.
    def tick(self):
        self.paint()
        self.app.after(500, self.tick)

    # Refreshes the current data from the on-screen backup panel.
    def paint(self):
        ready = self.valid()
        a = self.accounts
        auto = self.mode.get() == message_text("application.automatic")
        routes = (
            [(c["id"], c["account"], c["mins"], c["name"], c.get("start")) for c in ready],
            [(x["id"], x["alias"]) for x in a],
        )
        if routes != self.routes:
            self.routes = routes
            self.blocks.clear()
            self.last = state_module.latest(self.actions["base"], a, ready)
        blocks = [self.blocks[c["id"]] for c in ready if self.blocks.get(c["id"])]
        if blocks:
            info = min(blocks, key=lambda b: b[2] - b[1])
            self.block.config(
                text=state_module.description(info)
                + (
                    message_text("backup.cameras", f"{len(blocks) - 1}", before="   ")
                    if len(blocks) > 1
                    else ""
                )
            )
            self.fill.config(value=min(100, 100 * info[1] / info[2]))
            if not self.block.winfo_manager():
                self.block.pack(anchor="w", before=self.tracks, pady=(2, 1))
                self.fill.pack(fill="x", before=self.tracks, pady=(2, 5))
        elif self.block.winfo_manager():
            self.block.pack_forget()
            self.fill.pack_forget()
        now = time.monotonic()
        nexttime = ""
        tag = message_text("backup.automatic") if auto else message_text("backup.manual")
        title = message_text("connection.backup_paused")
        desc = message_text("backup.click_start_to_check_available_recordings")
        color = MINT
        action = (
            message_text("backup.start_automatic_backup")
            if auto
            else message_text("backup.back_up_now")
        )
        fn = self.actions["start"]
        if not a:
            title = message_text("backup.link_your_first_account")
            desc = message_text("backup.choose_google_drive_or_onedrive_then_add")
            action = message_text("profiles.link_account_e9801b")
            fn = self.actions["account"]
            tag = message_text("backup.step_of")
        elif not ready:
            edit = bool(self.cams)
            title = (
                message_text("backup.choose_an_account_for_your_camera")
                if edit
                else message_text("backup.add_your_first_camera")
            )
            desc = (
                message_text("backup.select_the_camera_and_click_edit_camera")
                if edit
                else message_text("backup.connect_your_camera_verify_access_and_choose")
            )
            action = (
                message_text("backup.choose_destination")
                if edit
                else message_text("backup.add_camera")
            )
            fn = (lambda: self.show("profiles")) if edit else self.actions["camera"]
            tag = message_text("backup.step_of_04b6db")
        elif self.state == "working":
            title = self.stage
            desc = (
                message_text("backup.check_started_at", after=" ")
                + self.start
                + message_text("backup.track_progress_below_or_click_view_uploads")
            )
            if self.job == "preview":
                title = message_text("backup.calculating_preview")
                desc = message_text("backup.checks_the_local_catalog_and_cloud_storage")
            if self.job == "recover":
                title = message_text("backup.recovering_a_pending_backup")
        elif self.state == "waiting":
            title = message_text("backup.next_scheduled_check")
            desc = self.result
            if blocks:
                title = message_text("backup.waiting_for_more_recordings")
                if not self.confirmed:
                    desc = message_text("backup.sync_is_active_the_video_will_upload")
            left = max(0, int(self.deadline - now + 0.99))
            when = datetime.fromtimestamp(time.time() + self.deadline - now).strftime("%H:%M:%S")
            nexttime = message_text(
                "backup.next_check_at_remaining", f"{when}", f"{left // 60:02}", f"{left % 60:02}"
            )
            if left == 0:
                nexttime = message_text("backup.preparing_the_next_check")
        elif self.state == "done":
            if self.job == "batch":
                tag = message_text("backup.manual_batch")
            title = (
                message_text("backup.preview_finished")
                if self.job == "preview"
                else message_text("backup.check_finished")
            )
            desc = self.result
        elif self.pending:
            title = message_text("backup.preparing_automatic_backup")
            desc = message_text("backup.will_start_when_current_tasks_finish")
            action = message_text("activity.pause")
            fn = self.actions["pause"]
        elif not auto:
            title = message_text("backup.ready_to_back_up")
            desc = message_text("backup.click_back_up_now_to_run_a")
        if self.retry:
            nexttime += "    " + self.retry
        if self.state == "waiting" and not blocks and not self.confirmed and not self.issue:
            title = message_text("backup.waiting_for_new_recordings")
        if self.issue and ready and self.state != "working":
            title = message_text("activity.check_your_backup")
            desc = self.issue
            color = AMBER
        busy, stopping, task = self.actions["busy"]()
        if busy:
            action = message_text("activity.pause")
            fn = self.actions["pause"]
            if (
                task != message_text("connection.automatic_backup_on")
                and not self.state == "working"
            ):
                title = task
                desc = message_text("backup.wait_for_the_current_task_to_finish")
                action = message_text("folders.cancel")
            if stopping:
                title = message_text("synchronization.pausing")
                desc = message_text("backup.wait_for_the_current_operation_to_finish")
                nexttime = ""
        if self.state == "working" and busy:
            tag = {
                "batch": message_text("backup.manual_batch_pending"),
                "once": message_text("backup.manual_backup"),
                "loop": message_text("backup.automatic"),
                "recover": message_text("backup.recovery"),
                "preview": message_text("backup.preview"),
            }.get(self.job, tag)
            if self.job in ("batch", "once"):
                color = "#ffcf8a"
        if self.state == "working" and busy:
            tag += message_text("backup.in_progress", before="   ")
        elif self.state == "waiting" and busy:
            tag += "   /   ACTIVO"
        elif (
            ready
            and not busy
            and not self.pending
            and not (self.job == "batch" and self.state == "done")
        ):
            tag += (
                "   /   DETENIDO" if auto else message_text("backup.no_active_tasks", before="   ")
            )
        if busy and not stopping and getattr(self, "transfers35", None) and self.transfers35.rows:
            title = self.transfers35.headline()
            desc = message_text("backup.click_download_to_check_the_sd_card")
        badge = title
        if self.state == "waiting" and busy and not stopping and ready:
            badge = (
                (
                    message_text("backup.needs_attention")
                    if self.issue
                    else message_text("connection.next_check")
                )
                + "  ·  "
                + when
            )
        elif not busy and ready and not self.pending:
            badge = (
                message_text("backup.automatic_backup_paused")
                if auto
                else message_text("connection.manual_mode")
            )
        if self.app.winfo_width() < 1260 * getattr(self.app, "factor30", 1):
            if self.state == "waiting" and busy and not stopping and ready:
                badge = (
                    message_text("backup.needs_attention")
                    if self.issue
                    else message_text("backup.next", after=" ") + when[:5]
                )
            elif len(badge) > 12:
                badge = (
                    message_text("backup.in_progress_f9ade3")
                    if busy
                    else message_text("activity.paused")
                    if ready
                    else message_text("backup.set_up")
                )
        # Shorten the localized label, keeping the source phrase intact for matching.
        badge = translate(badge)
        self.actions["badge"].set(badge if len(badge) < 35 else badge[:32] + "…")
        self.tag.config(fg=color)
        home_module.status(
            self,
            ready,
            blocks,
            tag,
            title,
            desc,
            nexttime,
            busy and self.state != "waiting" and not stopping,
        )
        self.callback = fn
        self.primary.config(text=action, state="disabled" if busy and stopping else "normal")
        self.evidence.config(
            text=message_text("backup.last_verified_backup", after="   ") + self.last
            if self.last
            else message_text("backup.no_verified_backups_yet_for_these_profiles")
        )
        cam = ready[0] if ready else {}
        account = next((x for x in a if x["id"] == cam.get("account")), a[0] if a else None)
        cloud = (
            (
                (
                    message_text("folders.onedrive")
                    if account["provider"] == "onedrive"
                    else message_text("folders.google_drive")
                )
                + "   /   "
                + account["alias"]
            )
            if account
            else message_text("backup.choose_where_to_save_videos")
        )
        camera = (
            (
                cam["name"]
                + "   →   "
                + (cam.get("cloud") or message_text("backup.default_folder"))
                + message_text("backup.videos_of", before="   ", after=" ")
                + (
                    "≈ " + str(cam["size31"]) + " MB"
                    if cam.get("size31")
                    else str(cam["mins"]) + " min"
                )
            )
            if ready
            else message_text("backup.connect_a_camera_to_its_destination")
        )
        if len(ready) == 1 and hasattr(self, "connection40"):
            camera = (
                cam["name"]
                + " · "
                + self.connection40(cam)
                + "   →   "
                + camera.split("   →   ", 1)[-1]
            )
        if len(a) > 1:
            cloud += message_text("backup.linked_accounts", f"{len(a)}", before="   ")
        if len(ready) > 1:
            camera = message_text(
                "backup.cameras_with_a_destination_see_accounts_and", f"{len(ready)}"
            )
        if len(ready) > 1 and hasattr(self, "connection40"):
            camera = message_text(
                "backup.of_connected_see_cameras_for_details",
                f"{sum((self.connection40(c) == 'Conectada' for c in ready))}",
                f"{len(ready)}",
            )
        if len(ready) < len(self.cams):
            camera += message_text(
                "backup.no_account", f"{len(self.cams) - len(ready)}", before="   "
            )
        freq = (
            message_text(
                "backup.automatically_every_min_even_in_the_background", f"{self.interval.get()}"
            )
            if auto
            else message_text("backup.manual_click_back_up_now_to_copy")
        )
        for i, (ok, s, label) in enumerate(
            [
                (
                    bool(a),
                    cloud,
                    message_text("backup.view_accounts") if a else message_text("backup.link"),
                ),
                (
                    bool(ready),
                    camera,
                    message_text("backup.view_cameras")
                    if self.cams
                    else message_text("backup.add_camera"),
                ),
                (bool(ready), freq, message_text("backup.change_mode")),
            ]
        ):
            mark, sub, b = self.rows[i]
            mark.config(
                text="✓" if ok else str(i + 1),
                bg="#c2f3e5" if ok else "#d8e6ef",
                fg="#005952" if ok else "#325568",
            )
            if i == 1 and len(ready) == 1 and cam.get("entire30"):
                s = message_text("backup.entire_sd_card", after="   ") + s
            sub.config(text=s if len(s) <= 72 else s[:69] + "…")
            fn = (
                self.actions["account"]
                if i == 0 and not a
                else self.actions["camera"]
                if i == 1 and not self.cams
                else None
            )
            if b.cget("text") != label:
                b.config(
                    text=label,
                    command=fn or (lambda k="options" if i == 2 else "profiles": self.show(k)),
                )
            b.config(state="disabled" if fn and (busy or i == 1 and not a) else "normal")
