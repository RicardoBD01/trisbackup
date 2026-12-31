# Manage app data, cloud cleanup and local resets.
import queue
import threading
import tkinter as tk
from datetime import datetime
from tkinter import messagebox as msg
from tkinter import ttk
from tkinter.simpledialog import askstring

from trisbackup.cloud.accounts import CloudAccount
from trisbackup.cloud.maintenance import candidates, remove, reset
from trisbackup.cloud.origin import label
from trisbackup.localization import translate
from trisbackup.messages import message_text
from trisbackup.ui import workspace as desk
from trisbackup.ui.navigation import DARK, button


# Requests confirmation before applying the operation.
def confirm(w, word, description):
    word = translate(word)
    return (
        askstring(
            message_text("administration.confirmation"),
            translate(description)
            + translate(message_text("administration.enter", before="\n\n", after=" "))
            + word
            + translate(message_text("administration.to_continue", before=" ")),
            parent=w,
        )
        == word
    )


# Open profile and record management.
def manage(app, base, data, rc, v, available, close, scope=None, resume=None):
    if not available():
        return msg.showinfo(
            message_text("administration.administration"),
            message_text("administration.pause_sync_and_playback_wait_for_current"),
        )
    accounts = data["accounts"]
    if scope:
        accounts = [a for a in accounts if a["id"] == scope.account]
        try:
            if len(accounts) != 1:
                raise ValueError()
            preview = scope.items(base, accounts[0])
        except (KeyError, ValueError, IndexError, TypeError):
            return msg.showwarning(message_text("library.empty"), message_text("library.changed"))
    w = desk.Sheet(app)
    w.title(
        message_text("library.empty") if scope else message_text("administration.data_management")
    )
    w.transient(app)
    if not scope:
        w.grab_set()
    w.geometry("846x600")
    w.minsize(760, 530)
    tk.Label(
        w,
        text=scope.name + "    /    " + label(accounts[0])
        if scope
        else message_text("administration.tris_backup_data_management"),
        bg=DARK,
        fg="white",
        font=("Segoe UI Semibold", 15),
        anchor="w",
        padx=20,
        pady=15,
    ).pack(fill="x")
    tabs = ttk.Notebook(w)
    tabs.pack(fill="both", expand=True)
    pref = ttk.Frame(tabs, padding=20)
    cloud = ttk.Frame(tabs, padding=16)
    tabs.add(pref, text=message_text("administration.reset_application"))
    tabs.add(cloud, text=message_text("administration.delete_cloud_recordings"))

    # Add an explanation with the controls.
    def note(box, text):
        ttk.Label(box, text=text, wraplength=690, justify="left").pack(anchor="w", pady=(4, 14))

    # Build Section Header.
    def title(box, text):
        ttk.Label(box, text=text, font=("Segoe UI Semibold", 13)).pack(anchor="w", pady=(6, 3))

    # Reforms the preserved status of data administration.
    def restore(full):
        word = (
            message_text("administration.reset_everything")
            if full
            else message_text("administration.reset")
        )
        if not confirm(
            w,
            word,
            message_text("administration.the_application_will_close", after=" ")
            + (
                message_text("administration.accounts_camera_profiles_and_their_local_credentials")
                if full
                else message_text("administration.your_cameras_accounts_and_retention_limits_will")
            ),
        ):
            return
        if not available():
            return msg.showwarning(
                message_text("administration.wait"),
                message_text("administration.an_operation_is_in_progress"),
                parent=w,
            )
        try:
            reset(base, data, full)
        except Exception:
            msg.showerror(
                message_text("synchronization.settings"),
                message_text("administration.operation_incomplete_some_preferences_may_have_been"),
                parent=w,
            )
            return
        msg.showinfo(
            message_text("synchronization.settings"),
            message_text("administration.settings_reset_reopen_tris_backup"),
            parent=w,
        )
        w.destroy()
        close()

    title(pref, message_text("administration.reset_preferences"))
    note(
        pref,
        message_text("administration.restore_the_light_theme_and_minute_interval"),
    )
    button(pref, message_text("administration.reset_preferences"), lambda: restore(False)).pack(
        anchor="w"
    )
    ttk.Separator(pref).pack(fill="x", pady=18)
    title(pref, message_text("administration.return_to_initial_setup"))
    note(
        pref,
        message_text("administration.this_also_removes_linked_accounts_camera_profiles"),
    )
    button(pref, message_text("administration.reset_all_settings"), lambda: restore(True)).pack(
        anchor="w"
    )
    note(
        pref,
        message_text("administration.neither_option_deletes_local_videos_sd_recordings"),
    )
    line = ttk.Frame(cloud)
    line.pack(fill="x")
    ttk.Label(line, text=message_text("activity.account", after="    ")).pack(side="left")
    account = ttk.Combobox(line, width=32, state="readonly", values=[label(a) for a in accounts])
    account.pack(side="left")
    ttk.Label(line, text=message_text("administration.search", before="    ", after="    ")).pack(
        side="left"
    )
    query = tk.StringVar()
    entry = ttk.Entry(line, textvariable=query)
    entry.pack(side="left", fill="x", expand=True)
    if scope:
        tabs.hide(pref)
        tabs.select(cloud)
        line.pack_forget()
        account.current(0)
        ttk.Label(
            cloud,
            text=scope.directory.split("/", 1)[1],
            wraplength=675,
            font=("Segoe UI Semibold", 12),
        ).pack(anchor="w", pady=6)
        note(cloud, message_text("library.warning"))
        note(cloud, message_text("library.review_help"))
    else:
        note(cloud, message_text("administration.only_mp_and_csv_pairs_from_the"))
    bar = ttk.Frame(cloud)
    bar.pack(side="bottom", fill="x", pady=8)
    state = tk.StringVar(value=message_text("administration.choose_an_account"))
    ttk.Label(cloud, textvariable=state, wraplength=705).pack(side="bottom", anchor="w", pady=5)
    progress = ttk.Progressbar(cloud, mode="indeterminate")
    if not scope:
        progress.pack(side="bottom", fill="x")
    box = ttk.Frame(cloud)
    box.pack(fill="both", expand=True)
    tree = desk.Paged(
        box,
        columns=(
            message_text("accounts.camera"),
            message_text("library.recording_start"),
            message_text("administration.duration"),
            "MB",
            message_text("administration.motion_events"),
        ),
        show="headings",
        selectmode="none" if scope else "extended",
        height=7,
    )
    for key, width in zip(tree["columns"], [184, 157, 86, 80, 115]):
        tree.heading(key, text=key, anchor="w")
        tree.column(key, width=width)
    sc = ttk.Scrollbar(box, command=tree.yview)
    sc.pack(side="right", fill="y")
    tree.config(yscrollcommand=sc.set)
    tree.pack(fill="both", expand=True)
    rows = []
    running = False
    events = queue.Queue()
    stop = threading.Event()

    # Gets an active selection of data management.
    def selected():
        return list(rows) if scope else [rows[int(i)] for i in tree.selection()]

    # Summarize the relevant data from data management.
    def summary(items):
        return message_text(
            "administration.videos_and_indexes_mb",
            f"{len(items)}",
            f"{len(items)}",
            f"{sum((f['size'] for x in items for f in x['entry']['files'])) / 1000000.0:.2f}",
        )

    # Detects a change in selection and updates its status.
    def change(e=None):
        if not running and account.current() >= 0:
            state.set(message_text("administration.selection", after="    ") + summary(selected()))

    # Redraw the control using the current layout and theme.
    def draw(*_):
        if running:
            return
        tree.delete(*tree.get_children())
        rows.clear()
        if account.current() < 0:
            return
        rows.extend(preview if scope else candidates(base, accounts[account.current()]))
        for i, item in enumerate(rows):
            x = item["entry"]
            vals = (
                scope.name if scope else x["name"] + " " + x.get("scope", ""),
                x["b"],
                str(datetime.fromisoformat(x["e"]) - datetime.fromisoformat(x["b"])).split(".")[0]
                if x.get("e")
                else "—",
                f"{sum(f['size'] for f in x['files']) / 1e6:.2f}",
                x["moves"],
            )
            if all(
                q in " ".join(map(str, vals)).casefold() for q in query.get().casefold().split()
            ):
                tree.insert("", "end", iid=str(i), values=vals)
        change()

    # Processes available results without blocking the interface.
    def poll():
        nonlocal running
        while not events.empty():
            kind, value = events.get()
            if kind == "status":
                state.set(value)
                continue
            running = False
            progress.stop()
            if not scope:
                tabs.tab(pref, state="normal")
            account.config(state="readonly")
            entry.config(state="normal")
            for b in actions:
                b.config(state="normal")
            cancel.config(state="disabled")
            if scope:
                w.destroy()
            else:
                draw()
            v.refresh()
            if kind == "ok":
                msg.showinfo(
                    message_text("administration.trash"),
                    message_text(
                        "administration.videos_and_their_indexes_removed_refresh_the", f"{value}"
                    ),
                    parent=app if scope else w,
                )
            else:
                msg.showwarning(
                    message_text("administration.operation_interrupted"),
                    value
                    + message_text(
                        "administration.some_operations_may_have_finished_refresh_the", before=" "
                    ),
                    parent=app if scope else w,
                )
            return
        w.after(120, poll)

    # Run the chosen operation with your options.
    def execute():
        nonlocal running
        items = selected()
        if not items or running:
            return msg.showinfo(
                message_text("administration.recordings"),
                message_text("administration.select_one_or_more_rows"),
                parent=w,
            )
        a = accounts[account.current()]
        text = (
            label(a)
            + "\n"
            + summary(items)
            + message_text("administration.selected_files_will_move_to_this_account", before="\n")
        )
        if scope:
            text = "\n".join(
                [
                    scope.name,
                    label(a),
                    scope.directory.split("/", 1)[1],
                    translate(summary(items)),
                    translate(message_text("library.warning")),
                ]
            )
        word = message_text("administration.delete", after=" ") + str(len(items))
        if not confirm(w, word, text) or not w.winfo_exists():
            return
        if not available():
            return msg.showwarning(
                message_text("administration.wait"),
                message_text("administration.operations_in_progress_try_again"),
                parent=w,
            )
        # Only the confirmed operation owns the workspace. The preview remains navigable.
        if scope:
            w.grab_set()
            if resume_button:
                resume_button.state(["disabled"])
        running = True
        stop.clear()
        if scope:
            progress.pack(side="bottom", fill="x", before=box)
        progress.start(12)
        state.set(message_text("administration.verifying_account"))
        if not scope:
            tabs.tab(pref, state="disabled")
        if scope:
            cancel.pack(side="right")
        cancel.config(state="normal")
        for b in actions + [account, entry]:
            b.config(state="disabled")

        # Run the task in a background thread.
        def worker():
            try:
                remote = CloudAccount(base, a, rc, stop.is_set)
                n = remove(
                    base,
                    remote,
                    items,
                    data["cams"],
                    lambda text: events.put(("status", text)),
                    scope,
                )
                events.put(("ok", n))
            except (ValueError, InterruptedError) as e:
                events.put(("error", str(e) or message_text("authorization.canceled")))
            except Exception:
                events.put(
                    (
                        "error",
                        message_text(
                            "administration.verification_or_deletion_could_not_be_completed"
                        ),
                    )
                )

        threading.Thread(target=worker, daemon=True).start()
        poll()

    actions = []
    for text, fn in [
        (
            message_text("administration.select_visible_rows"),
            lambda: tree.selection_set(tree.get_children()),
        ),
        (
            message_text("administration.clear_selection"),
            lambda: tree.selection_remove(tree.selection()),
        ),
        (message_text("administration.move_to_trash"), execute),
    ]:
        if scope and fn is not execute:
            continue
        b = (
            ttk.Button(bar, text=text, command=fn, style="Danger.TButton")
            if fn is execute
            else button(bar, text, fn)
        )
        b.pack(side="left", padx=3)
        actions.append(b)
    cancel = ttk.Button(
        bar, text=message_text("administration.stop"), command=stop.set, state="disabled"
    )
    if not scope:
        cancel.pack(side="right")
    w.protocol("WM_DELETE_WINDOW", lambda: stop.set() if running else w.destroy())
    tree.bind("<<TreeviewSelect>>", change)
    query.trace_add("write", draw)
    account.bind("<<ComboboxSelected>>", draw)
    resume_button = None
    if scope:
        # Close a read-only preview if a header shortcut changes the main tab.
        def leave_review(event):
            if not running and v.book.select() != str(v.home.page) and w.winfo_exists():
                w.destroy()

        # Do not leave notebook callbacks referring to an abandoned review.
        def detach(event):
            if event.widget == w and v.book.winfo_exists():
                v.book.unbind("<<NotebookTabChanged>>", binding)

        binding = v.book.bind("<<NotebookTabChanged>>", leave_review, add="+")
        w.bind("<Destroy>", detach, add="+")
        if resume:
            # Discard the unconfirmed selection before resuming the normal backup.
            def resume_backup():
                if not running:
                    w.destroy()
                    resume()

            resume_button = ttk.Button(
                bar, text=message_text("library.resume"), command=resume_backup
            )
            resume_button.pack(side="left", padx=6)
        draw()
    if not accounts:
        state.set(message_text("administration.no_linked_accounts"))
    return w
