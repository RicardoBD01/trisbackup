# Display a compact summary of the active backup.


from tkinter import ttk

from trisbackup.backup.summary import describe
from trisbackup.messages import message_text
from trisbackup.ui import appearance as appearance_module


# Creates the controls of the startup panel and connects its actions.
def mount(flow, page, button):
    actions = flow.actions
    rail = ttk.Frame(page)
    rail.pack(fill="x", pady=(14, 12))
    flow.primary = button(rail, "", flow.primary_click, True)
    flow.primary.pack(side="left", padx=(0, 8))
    flow.lib = button(rail, message_text("appearance.library"), actions["library"])
    flow.lib.pack(side="left")
    if "folder" in actions:
        button(rail, message_text("folders.cloud_folder"), actions["folder"]).pack(
            side="left", padx=6
        )
    button(rail, message_text("pending.view_uploads"), actions["uploads"]).pack(side="right")
    card = ttk.Frame(page, style="Card49.TFrame", padding=(18, 14))
    card.pack(fill="x")
    flow.route53 = ttk.Label(card, style="Title49.TLabel")
    flow.route53.pack(anchor="w")
    flow.recent53 = ttk.Label(card, style="Sub49.TLabel", justify="left")
    flow.recent53.pack(anchor="w", pady=(5, 0))
    flow.next53 = ttk.Label(card, style="Sub49.TLabel", justify="left")

    # Adapts distribution to available space.
    def resize(e):
        for label in (flow.route53, flow.recent53, flow.next53):
            label.configure(wraplength=max(240, e.width - 45))

    card.bind("<Configure>", resize)
    flow.notice55 = ttk.Frame(page)
    flow.warning55 = ttk.Label(flow.notice55, justify="left")
    flow.warning55.pack(side="left", expand=True, fill="x")
    flow.notice55.bind(
        "<Configure>", lambda e: flow.warning55.configure(wraplength=max(180, e.width - 156))
    )
    flow.review53 = ttk.Frame(page)
    flow.review53.pack(fill="x")

    # Alterates the select option from the start panel.
    def toggle():
        if flow.more53.winfo_manager():
            flow.more53.pack_forget()
            flow.disclosure53.config(text=message_text("home.show_details"))
        else:
            flow.more53.pack(fill="x")
            flow.disclosure53.config(text=message_text("home.hide_details"))

    flow.disclosure53 = button(page, message_text("home.show_details"), toggle)
    flow.disclosure53.pack(anchor="w", pady=(12, 2))
    flow.more53 = ttk.Frame(page)
    appearance_module.cards(flow, flow.more53, button)
    flow.evidence = ttk.Label(flow.more53, font=("Segoe UI Semibold", 10))
    flow.evidence.pack(anchor="w", pady=(4, 3))
    flow.block = ttk.Label(flow.more53, font=("Segoe UI Semibold", 10))
    flow.fill = ttk.Progressbar(flow.more53, maximum=100, style="Space.Horizontal.TProgressbar")
    flow.tracks = ttk.Frame(flow.more53)
    flow.tracks.pack(fill="x")


# Open the details that require review.
def review(flow, health):
    host = flow.review53
    for child in host.winfo_children():
        child.destroy()
    for cam in health.cams:
        entry = health.cache.get(cam["id"])
        if not entry:
            label = message_text("home.could_not_read_history")
        else:
            count = sum(
                row[4] in (message_text("cycle.quarantined"), message_text("incidents.retry"))
                for row in entry[1]
            )
            if not count:
                continue
            label = (
                message_text("home.recording_to_review")
                if count == 1
                else message_text("home.recordings_to_review", f"{count}")
            )
        ttk.Button(
            host,
            text=cam["name"] + "   ·   " + label + "    ›",
            command=lambda c=cam: health.open(c),
        ).pack(anchor="w", pady=(9, 0))


# Summarize the relevant data from the startup panel.
def summary(f, ready, blocks):
    if len(ready) == 1:
        c = ready[0]
        a = next(ac for ac in f.accounts if ac["id"] == c["account"])
        provider = (
            message_text("folders.onedrive")
            if a["provider"] == "onedrive"
            else message_text("folders.google_drive")
        )
        state = f.connection40(c) if hasattr(f, "connection40") else ""
        title = (
            "   ·   ".join(x for x in (c["name"], state) if x)
            + "    →    "
            + provider
            + "   ·   "
            + a["alias"]
        )
    elif ready:
        connected = (
            sum(f.connection40(c) == message_text("connection.connected") for c in ready)
            if hasattr(f, "connection40")
            else None
        )
        title = (
            message_text("home.of_connected_cameras", f"{connected}", f"{len(ready)}")
            if connected is not None
            else message_text("home.configured_cameras", f"{len(ready)}")
        )
    else:
        title = message_text("home.backup_settings")
    f.route53.config(text=title)
    last = f.last.rsplit("  ·  ", 1)
    if not ready:
        recent = (
            message_text("home.account_linked_set_up_the_camera_next")
            if f.accounts
            else message_text("home.link_an_account_and_a_camera_to")
        )
    elif not f.last:
        recent = message_text("home.no_verified_cloud_backup_yet")
    elif len(last) != 2:
        recent = message_text("home.last_backup", after="   ") + f.last
    else:
        recent = (
            message_text("home.last_video_saved_through", after=" ") + last[1][14:]
            if last[1].startswith(message_text("home.end_of_video", after=" "))
            else message_text("home.last_verified_backup", after="   ") + last[1]
        )
        if len(ready) > 1:
            recent += "   ·   " + last[0].split("→")[0].strip()
    f.recent53.configure(text=recent)
    if blocks and not (f.job == "batch" and f.state == "working"):
        name, done, total = min(blocks, key=lambda b: b[2] - b[1])
        if done >= total:
            hint = message_text("home.next_video_finishing_recording")
        elif done < 60:
            hint = message_text("home.next_video_less_than_one_minute_saved")
        else:
            hint = message_text(
                "home.next_video_of_minutes_saved_locally", f"{done // 60}", f"{total // 60}"
            )
        if len(ready) > 1:
            hint = name + "   ·   " + hint
        f.next53.configure(text=hint)
        if not f.next53.winfo_manager():
            f.next53.pack(anchor="w", pady=(4, 0))
    else:
        f.next53.pack_forget()


# Gets the current status of the startup panel.
def status(f, ready, blocks, tag, title, desc, nexttime, running):
    rows = getattr(getattr(f, "transfers35", None), "rows", {}) if running else {}
    if rows:
        title = (
            message_text("home.downloading_and_uploading_videos")
            if len(rows) > 1
            else message_text("home.saving_to_cloud")
            if "up" in rows
            else message_text("home.downloading_from_camera")
        )
        desc = describe(rows)
    elif f.state == "working" and running and f.job not in ("recover", "preview"):
        if title.startswith(message_text("cycle.checking")):
            title = message_text("home.searching_for_recordings")
        desc = (
            message_text("home.you_can_close_the_window_backup_will")
            if getattr(f.app, "tray53", lambda: False)()
            else message_text("home.keep_the_app_open")
        )
    elif (
        f.state == "waiting"
        and not f.issue
        and tag.endswith(message_text("home.active"))
        and title
        in (
            message_text("backup.waiting_for_more_recordings"),
            message_text("backup.next_scheduled_check"),
            message_text("backup.waiting_for_new_recordings"),
        )
    ):
        title = (
            message_text("backup.waiting_for_more_recordings")
            if blocks
            else message_text("home.check_complete")
        )
        desc = (
            message_text("home.the_next_video_will_be_saved_when")
            if blocks
            else (
                message_text("home.new_backups_are_in_the_cloud")
                if f.confirmed
                else message_text("home.no_new_videos_in_this_check")
            )
        )

    elif f.issue and title == message_text("activity.check_your_backup"):
        desc = message_text("home.open_notifications_to_see_what_happened_and")
    if not running and f.state == "done" and f.confirmed and not f.issue:
        desc = message_text("home.backup_saved_to_the_cloud")
    if nexttime.startswith(message_text("home.next_check")) and not f.retry:
        nexttime = nexttime.split("   ·")[0]
    f.tag.config(
        text=tag.replace(message_text("backup.in_progress", before="   "), "")
        .replace("   /   ACTIVO", message_text("home.active_2743ee", before="  "))
        .replace("   /   DETENIDO", "")
        .replace(message_text("backup.no_active_tasks", before="   "), "")
    )
    f.title.config(text=title)
    f.detail.config(text=desc)
    if nexttime.strip():
        f.timer.config(text=nexttime.strip())
        if not f.timer.winfo_manager():
            f.timer.pack(fill="x", pady=(5, 0))
    else:
        f.timer.pack_forget()
    # Do not mean percentages of independent operations.
    if len(rows) == 1:
        if f.spinning:
            f.busybar.stop()
            f.spinning = False
        f.busybar.config(mode="determinate", value=min(99.9, next(iter(rows.values()))["pct"]))
        if not f.busybar.winfo_manager():
            f.busybar.pack(fill="x", pady=(9, 0))
    elif running and not rows:
        if not f.spinning:
            f.busybar.config(mode="indeterminate", value=0)
            f.busybar.pack(fill="x", pady=(9, 0))
            f.busybar.start(20)
            f.spinning = True
    else:
        if f.spinning:
            f.busybar.stop()
            f.spinning = False
        f.busybar.pack_forget()
    summary(f, ready, blocks)
