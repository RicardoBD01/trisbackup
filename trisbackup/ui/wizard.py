# Unrewrote link and status of VMS folder.

import os
import queue
import sqlite3
import threading
import time
from contextlib import closing
from pathlib import Path

import win32cred

from trisbackup.backup.engine import require
from trisbackup.cameras import access as v
from trisbackup.cameras import diagnostics as diagnostics_module
from trisbackup.messages import message_text


# Identifies the links already set up.
def known(c):
    p = Path(c["dir"]) / "history.sqlite"
    if not p.is_file():
        return ""
    with closing(sqlite3.connect(p.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)) as cx:
        r = cx.execute("select v from state where k='device'").fetchone()
    return r[0] if r else ""


# Check that the file corresponds to the set up camera.
def binding(c, path):
    name, sn = v.binding(path, c["ip"])
    expected = known(c) or c.get("serial41")
    require(
        expected and expected == v.key(sn),
        message_text("wizard.check_the_camera_by_ip_before_using"),
    )
    return v.bind(c, path, sn)


# Valids entry before using them with VMS.
def validate(c, path):
    require(
        c.get("direct") and c.get("user"), message_text("wizard.save_a_local_camera_profile_first")
    )
    link = binding(c, path)
    try:
        win32cred.CredRead("TrisBackup4/" + c["id"], win32cred.CRED_TYPE_GENERIC, 0)
    except Exception:
        raise ValueError(
            message_text("wizard.save_the_local_password_under_connection_before")
        ) from None
    result = diagnostics_module.probe(c["ip"], link["serial41"])
    require(result.get("identity"), message_text("wizard.responding_camera_does_not_match_vms"))
    return link, result


# Guides the association of the camera to its export profile.
def assist(parent, old, ip, user, mode, path, serial, button, status):
    if not old or old.get("ip") != ip.get() or old.get("user") != user.get().strip():
        status.config(text=message_text("wizard.save_and_verify_the_local_profile_under"))
        return
    chosen = path.get()
    button.state(["disabled"])
    status.config(text=message_text("wizard.verifying_saved_profile_and_camera"))
    q = queue.Queue()

    # Implements and communicates its result with the VMS link operation.
    def run():
        try:
            q.put(validate(old, chosen))
        except Exception as ex:
            q.put(str(ex))

    # Apply the result at the end of the operation of the VMS link.
    def finish():
        try:
            result = q.get_nowait()
        except queue.Empty:
            parent.after(120, finish)
            return
        button.state(["!disabled"])
        if isinstance(result, str):
            status.config(text=result)
            return
        if chosen != path.get() or old["ip"] != ip.get() or old["user"] != user.get().strip():
            status.config(text=message_text("wizard.data_changed_run_the_check_again"))
            return
        mode.set(v.BOTH)
        serial.set("")
        status.config(text=message_text("wizard.camera_and_vms_verified_click_save_to"))

    threading.Thread(target=run, daemon=True).start()
    parent.after(120, finish)


# Calculates the status of the download folder.
def availability(c):
    if not c.get("direct"):
        return "—"
    path = Path(c.get("vms41") or v.folder())
    if not path.is_dir():
        return message_text("wizard.no_folder")
    try:
        link = binding(c, path)
        if c.get("alias41") and c["alias41"] != link["alias41"]:
            return message_text("wizard.check_profile")
        with os.scandir(path) as listing:
            next(listing, None)
        return message_text("authorization.available")
    except (OSError, sqlite3.Error):
        return message_text("wizard.no_access")
    except ValueError:
        return message_text("wizard.unlinked")


# Check availability without blocking the interface.
class Monitor:
    # Initialize this object's state and dependencies.
    def __init__(self):
        self.data = {}
        self.active = set()
        self.q = queue.Queue()

    # Generates a stable key to identify the element.
    def key(self, c):
        return tuple(
            c.get(k) for k in ("id", "ip", "dir", "link41", "vms41", "alias41", "serial41")
        )

    # Prepare the label that identifies the selection.
    def label(self, c):
        return self.data.get(self.key(c), (message_text("connection.checking"), 0))[0]

    # Attends to the regular update of the link with VMS.
    def tick(self, cams, force=False):
        while not self.q.empty():
            key, state = self.q.get()
            self.active.discard(key)
            self.data[key] = (state, time.monotonic())

        # Implements and communicates its result with the VMS link operation.
        def run(k, copy):
            try:
                status = availability(copy)
            except Exception:
                status = message_text("connection.to_verify")
            self.q.put((k, status))

        for c in cams:
            k = self.key(c)
            if k in self.active or len(self.active) >= 4:
                continue
            if not force and k in self.data and time.monotonic() - self.data[k][1] < 45:
                continue
            self.active.add(k)
            threading.Thread(target=run, args=(k, dict(c)), daemon=True).start()
