# Connect navigation actions with recording views.
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

from trisbackup.messages import message_text
from trisbackup.playback import multimedia as multimedia_module
from trisbackup.ui import workspace as desk

DARK = "#0d2234"
MINT = "#71e6cb"


# Creates a button and links the corresponding action.
def button(box, text, fn):
    return tk.Button(
        box,
        text=text,
        command=fn,
        bg="#006d72",
        fg="white",
        activebackground="#085660",
        activeforeground="white",
        font=("Segoe UI Semibold", 10),
        bd=0,
        padx=13,
        pady=7,
        cursor="hand2",
    )


# Connect views with the side menu.
def navigation(app, book, sty, accounts, cams, account, camera, rc, home):
    sty.layout("Side.TNotebook.Tab", [])
    book.configure(style="Side.TNotebook")
    rail = tk.Frame(app, bg=DARK)
    rail.pack(side="left", fill="y", before=app.top49)
    from trisbackup.ui import appearance as appearance_module

    app.rail30 = appearance_module.Rail(app, book, rail)

    # Displays initial configuration actions.
    def wizard():
        from trisbackup.ui import forms as forms_module

        previous = getattr(app, "steps27", None)
        if previous and previous.winfo_exists():
            previous.lift()
            return previous
        w = app.steps27 = desk.Sheet(app)
        w.title(message_text("navigation.get_started"))
        w.transient(app)
        banner = tk.Frame(w, bg=DARK, padx=22, pady=13)
        banner.pack(fill="x")
        tk.Label(
            banner,
            text=message_text("navigation.tris_backup_get_started"),
            bg=DARK,
            fg=MINT,
            font=("Segoe UI Semibold", 15),
        ).pack(anchor="w")
        box = ttk.Frame(w, padding=(20, 12))
        box.pack(fill="both", expand=True)
        marks = []

        # Processes the next step of navigation.
        def step(title, desc, fn=None):
            line = ttk.Frame(box)
            line.pack(fill="x", pady=(9, 2))
            if fn:
                button(line, title, fn).pack(side="left")
            else:
                ttk.Label(line, text=title, font=("Segoe UI Semibold", 11)).pack(side="left")
            mark = tk.Label(line, padx=9, pady=4, font=("Segoe UI Semibold", 9))
            mark.pack(side="right")
            marks.append(mark)
            ttk.Label(box, text=desc, wraplength=515).pack(anchor="w", pady=3)

        ready = Path(multimedia_module.FF).is_file() and rc.is_file()
        step(
            message_text("navigation.video_tools"),
            (
                message_text("navigation.ffmpeg_available")
                if Path(multimedia_module.FF).is_file()
                else message_text("navigation.ffmpeg_not_found_see_the_installation_guide")
            )
            + "   ·   "
            + (
                message_text("navigation.rclone_available")
                if rc.is_file()
                else message_text("navigation.rclone_exe_not_found")
            ),
        )
        step(
            message_text("navigation.link_account"),
            message_text("navigation.choose_google_drive_or_onedrive_and_authorize"),
            account,
        )
        line = ttk.Frame(box)
        line.pack(fill="x", pady=4)
        combo = ttk.Combobox(line, state="readonly", width=44)
        combo.pack(side="left", fill="x", expand=True)

        # Separate the view from the active container.
        def detach():
            if 0 <= combo.current() < len(accounts):
                app.unlink27(accounts[combo.current()], w)
                update()

        remove = ttk.Button(line, text=message_text("profiles.unlink"), command=detach)
        remove.pack(side="right", padx=(8, 0))
        step(
            message_text("navigation.add_camera"),
            message_text("navigation.choose_a_camera_test_access_and_select"),
            camera,
        )

        # Apply the result at the end of the navigation operation.
        def finish():
            app.opened27 = True
            if hasattr(app, "remember27"):
                app.remember27()
            w.destroy()
            app.home28() if hasattr(app, "home28") else book.select(home.page)

        step(
            message_text("navigation.view_my_backup"),
            message_text("navigation.check_whether_the_backup_started_and_when"),
            finish,
        )
        status = ttk.Label(box, wraplength=510)
        status.pack(anchor="w", pady=5)
        labels = []

        # Updating visible navigation data.
        def update():
            values = [forms_module.display(a) for a in accounts]
            if labels != values:
                labels[:] = values
                combo.configure(values=values)
                if values:
                    combo.current(len(values) - 1)
            if not values:
                combo.set(message_text("navigation.no_linked_accounts"))
            remove.config(state="normal" if values else "disabled")
            complete = [
                ready,
                bool(accounts),
                any(c.get("account") for c in cams),
                getattr(app, "opened27", False),
            ]
            for mark, ok in zip(marks, complete):
                mark.config(
                    text=message_text("navigation.ready")
                    if ok
                    else message_text("imports.pending"),
                    bg="#c4f3df" if ok else "#dce7ed",
                    fg="#075a43" if ok else "#385467",
                )
            status.config(
                text=getattr(app, "cloud27", "")
                or (
                    str(len(accounts))
                    + message_text("navigation.linked_accounts", before=" ", after="   ")
                    + str(len(cams))
                    + message_text("navigation.cameras", before=" ")
                )
            )

        # Attends to regular update of navigation.
        def tick():
            update()
            w.after(450, tick)

        w.update27 = update
        tick()
        ttk.Button(box, text=message_text("authorization.close"), command=w.destroy).pack(
            anchor="e"
        )
        return w

    helpbtn = ttk.Button(
        rail, text=message_text("navigation.get_started"), command=wizard, style="Go.TButton"
    )
    helpbtn.pack(side="bottom", pady=(4, 9), padx=10, fill="x")
    ttk.Button(
        rail, text=message_text("navigation.quit_tris_backup"), command=lambda: app.exit30()
    ).pack(side="bottom", padx=10, fill="x", pady=3)
    return wizard


# Show available backups and their filters.
def listing(home):
    v = home.viewer
    w = desk.Sheet(home.page)
    w.title(message_text("navigation.combined_library"))
    w.geometry("940x635")
    w.minsize(700, 460)
    bar = tk.Frame(w, bg=DARK, padx=15, pady=14)
    bar.pack(fill="x")
    tk.Label(
        bar,
        text=message_text("navigation.all_backups"),
        bg=DARK,
        fg="white",
        font=("Segoe UI Semibold", 15),
    ).pack(side="left")
    query = tk.StringVar()
    entry = ttk.Entry(bar, textvariable=query, width=28)
    entry.pack(side="right")
    tk.Label(
        bar, text=message_text("navigation.camera_source_or_date", after="    "), bg=DARK, fg=MINT
    ).pack(side="right")
    foot = ttk.Frame(w, padding=12)
    foot.pack(side="bottom", fill="x")
    info = ttk.Label(foot, wraplength=620)
    info.pack(side="left")

    # Summarize the browsing status to show to the user.
    def explain52(event=None):
        if not tree.selection():
            return
        x = rows[int(tree.selection()[0])]
        why = x.get("why52")
        info.config(
            text=(
                message_text("navigation.expected_duration_of_min", f"{x.get('mins')}", after="   ")
                + why
            )
            if why
            else message_text("navigation.video_duration_within_the_configured_block")
        )

    tree = desk.Paged(
        w,
        height=8,
        columns=(
            message_text("navigation.date"),
            message_text("history.time"),
            message_text("administration.duration"),
            message_text("accounts.camera"),
            message_text("profiles.service_and_account"),
            message_text("engine.source"),
            message_text("profiles.folder"),
            message_text("administration.motion_events"),
        ),
        show="headings",
        selectmode="browse",
    )
    for c, width in zip(tree["columns"], (112, 94, 105, 108, 214, 117, 106, 132)):
        tree.heading(c, text=c, anchor="w")
        tree.column(c, width=width, minwidth=45)
    scroll = ttk.Scrollbar(w, command=tree.yview)
    scroll.pack(side="right", fill="y")
    tree.config(yscrollcommand=scroll.set)
    tree.pack(fill="both", expand=True)
    rows = sorted([x for x in v.library if x["ob"]], key=lambda x: x["b"], reverse=True)
    from trisbackup.playback.thumbnails import Preview

    tree.preview = Preview(w, tree, home, rows)

    # Redraw the control using the current layout and theme.
    def draw(*_):
        tree.preview.select("")
        tree.delete(*tree.get_children())
        for i, x in enumerate(rows):
            row = (
                x["b"].strftime("%d/%m/%Y"),
                x["b"].strftime("%H:%M:%S"),
                str(x["e"] - x["b"]).split(".")[0] if x.get("e") else "—",
                x["name"],
                x["origin"],
                (
                    message_text("clips.alternate_take")
                    if x.get("why52", "").startswith(message_text("clips.alternate_take"))
                    else x.get("source46", message_text("provenance.unknown"))
                ),
                x.get("scope") or message_text("pending.default"),
                x.get("moves", "—"),
            )
            if all(
                word in (" ".join(map(str, row)) + " " + x.get("why52", "")).casefold()
                for word in query.get().casefold().split()
            ):
                tree.insert("", "end", iid=str(i), values=row)
        info.config(
            text=message_text(
                "navigation.backups_one_row_per_copy_even_when", f"{len(tree.get_children())}"
            )
        )

    # Replay select backup.
    def play(e=None):
        if not tree.selection():
            info.config(text=message_text("navigation.select_a_recording_to_play"))
            return
        if tree.selection():
            x = rows[int(tree.selection()[0])]
            w.destroy()
            home.play(x)

    button(foot, message_text("calendar.play"), play).pack(side="right")
    tree.bind("<<TreeviewSelect>>", explain52, add="+")
    tree.bind("<Double-1>", play)
    tree.bind("<Return>", play)
    query.trace_add("write", draw)
    draw()
    entry.focus_set()
    return w, tree, query


# Puts together several videos to compare them.
def mosaic(v):
    w = desk.Sheet(v.page)
    w.title(message_text("navigation.camera_grid"))
    w.transient(v.app)
    w.grab_set()
    box = ttk.Frame(w, padding=20)
    box.pack()
    ttk.Label(
        box,
        text=message_text("navigation.main_view", after="   ") + v.camera.get(),
        font=("Segoe UI Semibold", 13),
    ).pack(anchor="w")
    ttk.Label(
        box, text=v.account.get() + message_text("navigation.main_view_audio", before="    ")
    ).pack(anchor="w", pady=(4, 14))
    choices = []
    for i, key in enumerate([v.second.get()] + v.more):
        ttk.Label(box, text=message_text("navigation.view", after=" ") + str(i + 2)).pack(
            anchor="w"
        )
        c = ttk.Combobox(
            box,
            width=57,
            state="readonly",
            values=[message_text("navigation.no_view")] + list(v.alternatives)[1:],
        )
        c.pack(pady=(2, 10))
        c.set(key if v.alternatives.get(key) else message_text("navigation.no_view"))
        choices.append(c)

    # Apply your chosen options to navigation.
    def apply():
        keys = [x.get() for x in choices if v.alternatives.get(x.get())]
        if len(keys) != len(set(keys)):
            return messagebox.showinfo(
                message_text("player.grid"),
                message_text("navigation.choose_a_different_source_for_each_view"),
                parent=w,
            )
        v.second.set(keys[0] if keys else message_text("player.one_camera"))
        v.more = (keys[1:] + ["", ""])[:2]
        w.destroy()
        v.compare()

    button(box, message_text("navigation.apply_views"), apply).pack(anchor="e")
    return w, choices, apply
