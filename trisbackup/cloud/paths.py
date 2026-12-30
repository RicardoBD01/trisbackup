# Build and validate backup object paths.
import queue
import re
import threading
import webbrowser
from tkinter import ttk
from urllib.parse import quote, urlsplit

from trisbackup.cloud.accounts import CloudAccount
from trisbackup.cloud.destinations import folder
from trisbackup.cloud.sessions import Upload
from trisbackup.messages import message_text


# Build a path into the account folder.
def relative(c):
    label = re.sub("[^a-zA-Z0-9_-]+", "_", c["name"])[:36]
    return "/".join(filter(None, [folder(c.get("cloud", "")), label + "_" + c["id"][:8]]))


# Solve the folder that corresponds to the profile.
def lookup(remote, c, path=None):
    path = relative(c) if path is None else path
    if remote.ac["provider"] == "drive":
        result = remote.stat(path)
        if not result.get("IsDir") or not re.fullmatch("[a-zA-Z0-9_-]+", result.get("ID", "")):
            raise ValueError()
        return "https://drive.google.com/drive/folders/" + result["ID"]
    api = Upload(remote, dict(path=path, local="", size=0), None, lambda *_: None)
    api.authorize()
    resource = (
        "https://graph.microsoft.com/v1.0/drives/"
        + quote(api.drive, safe="!")
        + "/root:/"
        + quote(api.full, safe="/")
        + "?$select=webUrl,folder"
    )
    status, _, data = api.request(resource, "GET", api=True)
    url = data.get("webUrl", "")
    u = urlsplit(url)
    h = u.hostname or ""
    if (
        status != 200
        or "folder" not in data
        or u.scheme != "https"
        or u.port not in (443, None)
        or u.username
        or u.password
        or not (h == "onedrive.live.com" or h.endswith((".sharepoint.com", ".onedrive.com")))
    ):
        raise ValueError()
    return url


# Creates the appropriate form within the work space.
def dialog(w, c, a, base, rc):
    path = "TrisBackup/" + a["id"] + "/" + relative(c)
    ttk.Label(w, text=c["name"] + "    /    " + a["alias"], font=("Segoe UI Semibold", 14)).pack(
        anchor="w"
    )
    ttk.Label(w, text=message_text("paths.recordings_are_grouped_into_dated_subfolders")).pack(
        anchor="w", pady=8
    )
    entry = ttk.Entry(w, width=64)
    entry.insert(0, path)
    entry.config(state="readonly")
    entry.pack(fill="x")
    status = ttk.Label(w, text=message_text("paths.checking_cloud_folder"), wraplength=475)
    status.pack(anchor="w", pady=10)
    progress = ttk.Progressbar(w, mode="indeterminate")
    progress.pack(fill="x")
    progress.start(15)
    bar = ttk.Frame(w)
    bar.pack(fill="x", pady=12)

    # Copy the selected content to the requested destination.
    def copy():
        w.clipboard_clear()
        w.clipboard_append(path)
        status.config(text=message_text("folders.path_copied"))

    ttk.Button(bar, text=message_text("folders.copy_path"), command=copy).pack(side="left")
    launch = ttk.Button(
        bar, text=message_text("paths.open_in_browser"), state="disabled", style="Go.TButton"
    )
    launch.pack(side="right")
    q = queue.Queue()

    # Solve the folder that corresponds to the profile.
    def lookup_job():
        try:
            q.put(lookup(CloudAccount(base, a, rc), c))
        except Exception:
            q.put(None)

    # Upgrade the visible data from the account folder.
    def update():
        if q.empty():
            w.after(180, update)
            return
        progress.stop()
        progress.pack_forget()
        url = q.get()
        if url:
            launch.config(command=lambda: webbrowser.open(url), state="normal")
            status.config(text=message_text("paths.folder_found_use_the_linked_account_in"))
        else:
            status.config(text=message_text("paths.folder_not_found_check_the_connection_and"))

    threading.Thread(target=lookup_job, daemon=True).start()
    w.after(200, update)
