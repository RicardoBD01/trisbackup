# Validate input in camera and account setup forms.
from trisbackup.messages import message_text
from trisbackup.ui import workspace as desk

"""Componentes compartidos para el asistente, cuentas y cámaras."""
import os
import queue
import re
import tempfile
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import messagebox, ttk

import win32api

from trisbackup.cameras import network
from trisbackup.cloud.catalog import atomic


# Gets the current time for record.
def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# Formatting device data for presentation.
def display(a):
    return (
        (
            message_text("folders.onedrive")
            if a["provider"] == "onedrive"
            else message_text("folders.google_drive")
        )
        + "  /  "
        + a["alias"]
        + ("  ·  " + a["email"] if a.get("email") else "")
    )


# Focus the form with respect to the application.
def center(app, w):
    if not w.winfo_exists() or w.attributes("-fullscreen") or w.overrideredirect():
        return
    w.update_idletasks()
    if not w.winfo_exists():
        return
    left, top, right, bottom = win32api.GetMonitorInfo(
        win32api.MonitorFromWindow(app.winfo_id(), 2)
    )["Work"]
    x, y = app.winfo_rootx(), app.winfo_rooty()
    width, height = w.winfo_width(), w.winfo_height()
    dx = max(left + 6, min(right - width - 6, x + (app.winfo_width() - width) // 2))
    dy = max(top + 36, min(bottom - height - 8, y + (app.winfo_height() - height) // 2))
    # Tk positions the outside frame but content coordinates exclude the title.
    dx -= w.winfo_rootx() - w.winfo_x()
    dy -= w.winfo_rooty() - w.winfo_y()
    w.geometry("+" + str(dx) + "+" + str(dy))


# Connect controls with the rest of the interface.
def install(app):
    # Adjust your vision as you display them on screen.
    def mapped(e):
        w = e.widget
        if isinstance(w, tk.Toplevel) and not getattr(w, "placed27", False):
            w.placed27 = True
            w.after_idle(lambda: center(app, w))

    # Clean up information from forms that no longer have been referred to.
    def clear(e):
        if isinstance(e.widget, ttk.Combobox):
            e.widget.selection_clear()

    app.bind_all("<Map>", mapped, add="+")
    for ev in ("<FocusOut>", "<<ComboboxSelected>>", "<ButtonRelease-1>"):
        app.bind_class("TCombobox", ev, clear, add="+")
    app.option_add("*TCombobox*Listbox.selectBackground", "#006d72")
    app.option_add("*TCombobox*Listbox.selectForeground", "white")


# Apply the colors of the selected theme.
def colors(sty, card, fg):
    sty.configure(
        "TCombobox",
        arrowcolor=fg,
        foreground=fg,
        fieldbackground=card,
        selectforeground="white",
        selectbackground="#006d72",
    )
    sty.map(
        "TCombobox",
        foreground=[("disabled", "#718697"), ("!disabled", fg)],
        fieldbackground=[("readonly", card)],
        selectbackground=[("!disabled", "#006d72")],
        selectforeground=[("!disabled", "white")],
    )


# Updates the presentation of the link with the account.
def unlink(base, data, a):
    aid = a["id"]
    if not re.fullmatch("[a-f0-9]{32}", aid) or a not in data["accounts"]:
        raise ValueError(message_text("forms.account_no_longer_available"))
    keep = [x for x in data["accounts"] if x["id"] != aid]
    cams = [
        dict(c, account="", detached=True) if c.get("account") == aid else c for c in data["cams"]
    ]
    # Remove only the keys to the select profile. Do not touch videos or the supplier.
    with tempfile.TemporaryDirectory(dir=base) as tmp:
        moved = []
        try:
            for suffix in (".conf", ".dpapi", ".oauth", ".access.json"):
                src = base / (aid + suffix)
                if src.is_symlink():
                    raise ValueError(message_text("forms.invalid_profile_path"))
                if src.is_file():
                    dst = Path(tmp) / src.name
                    src.replace(dst)
                    moved.append((src, dst))
            atomic(base / "profiles.json", dict(data, accounts=keep, cams=cams, consent=""))
        except Exception:
            for src, dst in reversed(moved):
                dst.replace(src)
            raise
        data["accounts"][:] = keep
        data["cams"][:] = cams
        data["consent"] = ""


# Updates the presentation of the link with the account.
def linked(app, a, go):
    if app.state() == "iconic":
        app.deiconify()
    app.lift()
    w = desk.Sheet(app)
    w.transient(app)
    w.title(message_text("forms.account_linked"))
    w.grab_set()
    box = ttk.Frame(w, padding=24)
    box.pack()
    tk.Label(
        box,
        text=message_text("forms.account_linked_a3a6af"),
        fg="#84f2cc",
        bg="#0d3544",
        padx=16,
        pady=12,
        font=("Segoe UI Semibold", 15),
    ).pack(fill="x")
    ttk.Label(box, text=display(a), wraplength=420, font=("Segoe UI Semibold", 11)).pack(
        anchor="w", pady=14
    )
    ttk.Label(
        box,
        text=message_text("forms.you_can_now_close_the_browser_tab"),
        wraplength=395,
    ).pack(anchor="w")

    # Free up the active resources of forms.
    def close():
        w.destroy()
        app.lift()
        go()

    btn = ttk.Button(
        box, text=message_text("forms.return_to_tris_backup"), command=close, style="Go.TButton"
    )
    btn.pack(anchor="e", pady=(18, 0))
    w.protocol("WM_DELETE_WINDOW", close)
    w.bind("<Return>", lambda e: close())
    w.attributes("-topmost", True)
    w.after(1200, lambda: w.attributes("-topmost", False))
    btn.focus_set()
    return w


# Build an information line from forms.
def line(parent, name):
    f = ttk.Frame(parent)
    f.pack(fill="x", pady=4)
    f.columnconfigure(0, minsize=185)
    f.columnconfigure(1, minsize=300, weight=1)
    f.columnconfigure(2, minsize=148)
    ttk.Label(f, text=name).grid(row=0, column=0, sticky="w", padx=(0, 6))
    return f


# Creates a labeled input field.
def field(parent, name, value="", choices=None, secret=False):
    f = line(parent, name)
    v = tk.StringVar(parent, value=value)
    ent = (
        ttk.Combobox(f, textvariable=v, values=choices, state="readonly", width=25)
        if choices
        else ttk.Entry(f, textvariable=v, width=25, show="*" if secret else "")
    )
    ent.grid(row=0, column=1, sticky="ew")
    v.row = f
    v.input = ent
    return v


# Add a lateral check to the form.
def side(v, title, cmd):
    b = ttk.Button(v.row, text=title, command=cmd)
    b.grid(row=0, column=2, sticky="ew", padx=(10, 0))
    return b


# Identifies accessible cameras on local network.
def discover(parent, ip):
    v = field(
        parent,
        message_text("forms.detected_on_network"),
        message_text("forms.searching"),
        (message_text("forms.searching"),),
    )
    combo = v.input
    combo.bind("<<ComboboxSelected>>", lambda e: ip.set(combo.get()))

    # Executs the operation of forms and communicates their result.
    def run():
        btn.config(state="disabled")
        v.set(message_text("forms.searching"))
        combo.config(state="disabled")
        q = queue.Queue()

        # A background man with the forms.
        def worker():
            try:
                q.put(list(network.discover()))
            except Exception:
                q.put([])

        # Apply the result at the end of the operation of forms.
        def finish():
            if q.empty():
                parent.after(100, finish)
                return
            found = q.get()
            btn.config(state="normal")
            combo.config(values=found, state="readonly" if found else "disabled")
            if ip.get() in found:
                v.set(ip.get())
            elif len(found) == 1 and not ip.get():
                v.set(found[0])
                ip.set(found[0])
            else:
                v.set(
                    message_text("forms.select_an_ip_address")
                    if found
                    else message_text("forms.enter_the_ip_address_above")
                )

        threading.Thread(target=worker, daemon=True).start()
        parent.after(100, finish)

    btn = side(v, message_text("forms.search_again"), run)
    run()
    return v


# Check the necessary conditions for forms.
def verify(ip, user, password):
    from trisbackup.cameras.dvr_client import DVRIPCam

    if not network.local(ip) or not user or not password:
        raise ValueError()
    cam = DVRIPCam(ip, user=user, password=password)
    try:
        cam.connect(timeout=8)
        return bool(cam.login())
    finally:
        if getattr(cam, "alive", None):
            cam.alive.cancel()
        cam.close()
        if getattr(cam, "socket", None):
            cam.socket.close()


# Displays local access options.
def access(w, parent, ip, user, pw, old):
    info = ttk.Label(
        parent,
        text=message_text("forms.leave_the_password_blank_to_keep_it")
        if old
        else message_text("forms.enter_this_camera_s_local_username_and"),
        wraplength=615,
    )
    info.pack(anchor="w", pady=(6, 4))

    # Explain where to find the camera's credentials.
    def helpme():
        messagebox.showinfo(
            message_text("forms.where_to_find_camera_credentials"),
            message_text("forms.check_the_camera_label_and_manual_for"),
            parent=w,
        )

    side(user, message_text("forms.where_can_i_find_them"), helpme)
    vms = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "VMS/VMS.exe"
    if vms.is_file():
        # Open the configured VMS client.
        def openvms():
            try:
                os.startfile(str(vms))
            except OSError:
                messagebox.showerror(
                    message_text("engine.vms"),
                    message_text("forms.could_not_launch_vms_open_it_from"),
                    parent=w,
                )

        side(ip, message_text("forms.open_vms"), openvms)

    # Check the necessary conditions for forms.
    def check():
        addr = ip.get().strip()
        usr = user.get().strip()
        key = pw.get()
        if not key and old.get("direct") and addr == old["ip"] and usr == old["user"]:
            import win32cred

            try:
                key = win32cred.CredRead(
                    "TrisBackup4/" + old["id"], win32cred.CRED_TYPE_GENERIC, 0
                )["CredentialBlob"].decode("utf-16le")
            except Exception:
                pass
        try:
            valid = network.local(addr) and usr and key
        except ValueError:
            valid = False
        if not valid:
            return helpme()
        q = queue.Queue()
        btn.config(state="disabled")
        info.config(text=message_text("forms.checking_camera_access"))

        # A background man with the forms.
        def job():
            try:
                q.put(
                    message_text("forms.camera_accepted_the_credentials")
                    if verify(addr, usr, key)
                    else message_text("forms.access_denied_check_the_username_and_password")
                )
            except Exception:
                q.put(message_text("forms.could_not_confirm_the_connection_check_the"))

        # Apply the result at the end of the operation of forms.
        def finish():
            if q.empty():
                parent.after(100, finish)
                return
            btn.config(state="normal")
            info.config(
                text=q.get()
                if (addr, usr, typed) == (ip.get().strip(), user.get().strip(), pw.get())
                else message_text("forms.data_changed_test_again")
            )

        typed = pw.get()
        threading.Thread(target=job, daemon=True).start()
        finish()

    btn = side(pw, message_text("forms.test_access"), check)

    # Detects a change in selection and updates its status.
    def changed(*args):
        info.config(
            text=message_text("forms.click_test_access_to_check_these_details")
            if usr_ready()
            else message_text("forms.enter_this_camera_s_local_username_and")
        )

    # Check that the connection data are available.
    def usr_ready():
        return user.get().strip() and (pw.get() or old.get("direct"))

    for v in (ip, user, pw):
        v.trace_add("write", changed)
