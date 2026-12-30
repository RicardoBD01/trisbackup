# Resolve cloud folder links for the selected account.

import queue
import re
import threading
import webbrowser
from tkinter import messagebox, ttk

from trisbackup.cloud.accounts import CloudAccount
from trisbackup.cloud.paths import lookup, relative
from trisbackup.messages import message_text


# Calculates the account and camera routes.
def routes(cams, accounts):
    result = []
    for c in cams:
        linked = [a for a in accounts if c.get("account") == a["id"]]
        if not c.get("detached") and len(linked) == 1:
            result.append((dict(c), dict(linked[0]), relative(c)))
    return result


# Gets the folder that was used for an earlier copy.
def historical(alias, path, accounts):
    linked = [a for a in accounts if a["alias"] == alias]
    if len(linked) != 1:
        raise ValueError(message_text("folders.upload_account_is_no_longer_linked_or"))
    if not re.fullmatch(
        r"(?:[\w -]{1,64}/){0,6}[a-zA-Z0-9_-]{1,36}_[a-zA-Z0-9]{8}/\d{4}-\d\d-\d\d/[\w-]+\.(?:mp4|csv)",
        path,
    ):
        raise ValueError(message_text("folders.unrecognized_history_path"))
    return dict(linked[0]), path.rsplit("/", 1)[0]


# Begins operation of the cloud folder.
def launch(win, base, rc, account, path, title):
    a = dict(account)
    caption = (
        message_text("folders.google_drive")
        if a["provider"] == "drive"
        else message_text("folders.onedrive")
    )
    w = win(message_text("folders.open_cloud_folder"))
    ttk.Label(
        w,
        text=title + "   ·   " + caption + " / " + a["alias"],
        font=("Segoe UI Semibold", 12),
        wraplength=500,
    ).pack(anchor="w")
    full = "TrisBackup/" + a["id"] + "/" + path
    entry = ttk.Entry(w, width=62)
    entry.insert(0, full)
    entry.config(state="readonly")
    entry.pack(fill="x", pady=10)
    info = ttk.Label(w, text=message_text("folders.looking_for_the_private_folder"), wraplength=480)
    info.pack(anchor="w")
    bar = ttk.Progressbar(w, mode="indeterminate")
    bar.pack(fill="x", pady=10)
    bar.start(15)
    row = ttk.Frame(w)
    row.pack(fill="x", pady=6)

    # Copy the selected content to the requested destination.
    def copy():
        w.clipboard_clear()
        w.clipboard_append(full)
        info.config(text=message_text("folders.path_copied"))

    ttk.Button(row, text=message_text("folders.copy_path"), command=copy).pack(side="left")
    ttk.Button(row, text=message_text("folders.cancel"), command=w.destroy).pack(side="right")
    q = queue.Queue()

    # Runs the cloud folder's homework at the background.
    def work():
        try:
            q.put(lookup(CloudAccount(base, a, rc), None, path))
        except Exception:
            q.put(None)

    # Processes available results without blocking the interface.
    def poll():
        if q.empty():
            w.after(120, poll)
            return
        bar.stop()
        bar.pack_forget()
        url = q.get()
        if url:
            try:
                if webbrowser.open(url, new=2):
                    w.destroy()
                    return
            except Exception:
                pass
            info.config(text=message_text("folders.could_not_open_the_browser_copy_the"))
        else:
            info.config(
                text=message_text("folders.folder_unavailable_check_your_connection_and_account")
            )
        for child in row.winfo_children():
            if child.cget("text") == message_text("folders.cancel"):
                child.config(text=message_text("authorization.close"))

    threading.Thread(target=work, daemon=True).start()
    w.after(120, poll)


# Obtains an active selection of the cloud folder.
def choose(win, base, rc, cams, accounts):
    options = routes(cams, accounts)
    if not options:
        return messagebox.showinfo(
            message_text("folders.cloud_folder"),
            message_text("folders.select_a_camera_linked_to_a_backup"),
        )

    # Moves the view to the select destination.
    def go(c, a, path):
        launch(win, base, rc, a, path, c["name"])

    if len(options) == 1:
        return go(*options[0])
    w = win(message_text("folders.choose_a_camera"))
    ttk.Label(
        w, text=message_text("folders.open_cloud_folder"), font=("Segoe UI Semibold", 14)
    ).pack(anchor="w", pady=6)
    labels = [
        c["name"]
        + "  ·  "
        + (
            message_text("folders.google_drive")
            if a["provider"] == "drive"
            else message_text("folders.onedrive")
        )
        + " / "
        + a["alias"]
        for c, a, _ in options
    ]
    select = ttk.Combobox(w, width=52, state="readonly", values=labels)
    select.current(0)
    select.pack(fill="x", pady=8)

    # Open the select cloud destination.
    def open_selected():
        option = options[select.current()]
        w.destroy()
        go(*option)

    ttk.Button(
        w, text=message_text("folders.open_folder"), style="Go.TButton", command=open_selected
    ).pack(anchor="e")
