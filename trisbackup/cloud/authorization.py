# Guide account linking and authorization.
from trisbackup.messages import message_text
from trisbackup.ui import workspace as desk

"""Estado por cuenta. Solo conserva fechas, modo declarado y resultado."""
import json
import os
import re
import shutil
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from trisbackup.backup.engine import require, sha
from trisbackup.cloud.accounts import CloudAccount
from trisbackup.cloud.catalog import atomic, folder, read

UTC = timezone.utc


# Gets the current time for record.
def now():
    return datetime.now(UTC)


# Determines the OAuth authorisation storage path.
def path(base, a):
    require(re.fullmatch("[0-9a-f]{32}", a["id"]), message_text("authorization.invalid_profile"))
    return Path(base) / (a["id"] + ".access.json")


# Reacts the date registered at the source.
def date(s):
    try:
        value = datetime.fromisoformat(s)
        if value.tzinfo and value.year > 2000:
            return value
    except (TypeError, ValueError):
        pass


# Formulates the value for your presentation.
def fmt(d):
    return (
        d.astimezone().strftime("%d/%m/%Y %H:%M")
        if d
        else message_text("authorization.no_date_available")
    )


# Summarize the relevant information from the OAuth authorisation.
def summary(info, clock=None):
    clock = clock or now()
    if info.get("state") == "auth":
        return message_text("authorization.reauthorize")
    if info.get("state") == "error":
        return message_text("authorization.unconfirmed")
    checked = date(info.get("checked"))
    if not checked:
        return message_text("authorization.unchecked")
    linked = date(info.get("linked"))
    if (
        info.get("mode") == message_text("authorization.test")
        and linked
        and clock - linked >= timedelta(days=6)
    ):
        return message_text("authorization.review_test")
    end = date(info.get("expiry"))
    if end and end <= clock:
        return (
            message_text("authorization.renewal_needed")
            if info.get("renew")
            else message_text("authorization.check_access")
        )
    if clock - checked > timedelta(hours=1):
        return message_text("authorization.check_access")
    if not info.get("renew"):
        return message_text("authorization.temporary")
    return message_text("authorization.verified")


# Summarize the status of the OAuth authorization to show to the user.
def describe(a, info):
    expiry = date(info.get("expiry"))
    linked = date(info.get("linked"))
    lines = [
        message_text("authorization.last_check", after="    ") + fmt(date(info.get("checked"))),
        message_text("authorization.temporary_access_until", after="    ") + fmt(expiry),
    ]
    if info.get("checked"):
        lines.append(
            message_text("authorization.refresh_token", after="    ")
            + (
                message_text("authorization.available")
                if info.get("renew")
                else message_text("authorization.unconfirmed")
            )
        )
    if info.get("state") == "error":
        lines.append(message_text("authorization.service_unavailable_check_the_connection_and_try"))
    if info.get("state") == "auth":
        lines.append(message_text("authorization.authorization_rejected_renew_access"))
    lines.append(message_text("authorization.temporary_access_expiry_changes_on_renewal_the"))
    if a.get(message_text("accounts.custom")):
        lines.append(message_text("authorization.google_drive_custom_client_drive_file"))
        if info.get("mode") == message_text("authorization.test"):
            lines.append(
                message_text("authorization.estimated_test_end", after="    ")
                + fmt(linked + timedelta(days=7) if linked else None)
            )
        else:
            lines.append(
                message_text("authorization.locally_configured_project_mode_confirm_it_in")
            )
        lines.append(message_text("authorization.google_limits_refresh_tokens_to_seven_days"))
    return "\n".join(lines)


# Read the account clearance settings.
def config(r):
    return json.loads(r.call("config", "dump"))["cuenta"]


# Gets the current status of the OAuth authorisation.
def status(r, linked=False):
    file = path(r.conf.parent, r.ac)
    state = read(file)
    try:
        result = r.call("about", "cuenta:", "--json")
        require(
            isinstance(json.loads(result), dict),
            message_text("authorization.invalid_storage_quota_response"),
        )
        cfg = config(r)
        token = json.loads(cfg["token"])
        require(
            cfg["type"] == r.ac["provider"] and token.get("access_token"),
            message_text("authorization.access_unconfirmed"),
        )
        end = date(token.get("expiry"))
        state.update(
            state="ok",
            checked=now().isoformat(),
            expiry=end.isoformat() if end else None,
            renew=bool(token.get("refresh_token")),
        )
        if linked:
            state.update(linked=state["checked"])
    except InterruptedError:
        raise
    except Exception as e:
        state.update(
            state="auth" if isinstance(e, PermissionError) else "error",
            checked=now().isoformat(),
            expiry=None,
            renew=False,
        )
    atomic(file, state)
    return state


# Renews the supplier's access.
def renew(r):
    # The original profile is replaced only after validation of the Unit or an Object already known.
    base = r.conf.parent
    a = r.ac
    original = config(r)
    snapshot = sha(r.conf)
    with tempfile.TemporaryDirectory(dir=base) as tmp:
        temp = Path(tmp)
        for ext in [".dpapi", ".conf"] + (
            [".oauth"] if a.get(message_text("accounts.custom")) else []
        ):
            f = r.conf.with_suffix(ext)
            shutil.copyfile(f, temp / f.name)
        new = CloudAccount(temp, dict(a), r.rc, r.stop)
        if a["provider"] == "drive":
            require(
                original.get("scope") == "drive.file",
                message_text("authorization.unknown_source_permission"),
            )
        new.call("config", "delete", "cuenta")
        new.link()
        state = status(new, True)
        require(
            state["state"] == "ok" and state["renew"],
            message_text("authorization.renewal_was_not_confirmed_keeping_the_previous"),
        )
        updated = config(new)
        require(
            json.loads(updated["token"])["refresh_token"]
            != json.loads(original["token"]).get("refresh_token"),
            message_text("authorization.no_new_authorization_received"),
        )
        if a["provider"] == "onedrive":
            require(
                original.get("drive_id") and updated.get("drive_id") == original["drive_id"],
                message_text("authorization.drive_mismatch"),
            )
        else:
            require(
                updated.get("scope") == "drive.file",
                message_text("authorization.drive_permission_changed"),
            )
            known = read(folder(base, a) / "index.json").get("entries", [])
            known = [
                x["files"][0] for x in known if x["files"][0]["path"].startswith(a["id"] + "/")
            ]
            if known:
                new.remote = message_text("authorization.account_trisbackup")
                obj = known[-1]
                require(
                    obj.get("rid") and new.stat(obj["path"]).get("ID") == obj["rid"],
                    message_text("authorization.reference_backup_mismatch"),
                )
            else:
                email, _ = new.info()
                require(
                    email and email.casefold() == (a.get("email") or "").casefold(),
                    message_text("authorization.could_not_confirm_identity_refresh_the_library"),
                )
        require(
            not r.stop() and snapshot == sha(r.conf),
            message_text("authorization.operation_canceled_or_profile_changed"),
        )
        os.replace(new.conf, r.conf)
        state["mode"] = read(path(base, a)).get("mode", message_text("authorization.unspecified"))
        atomic(path(base, a), state)
        return state


# Creates the appropriate form within the work space.
def dialog(app, base, a, rc, stop, busy, refresh):
    import queue
    import threading
    from tkinter import messagebox, ttk

    w = desk.Sheet(app)
    w.title(message_text("authorization.account_authorization"))
    w.transient(app)
    w.grab_set()
    frame = ttk.Frame(w, padding=22)
    frame.pack(fill="both", expand=True)
    file = path(base, a)
    ttk.Label(frame, text=a["alias"], font=("Segoe UI Semibold", 16)).pack(anchor="w")
    label = ttk.Label(frame, font=("Segoe UI Semibold", 12))
    label.pack(anchor="w", pady=8)
    detail = ttk.Label(frame, wraplength=505, justify="left")
    detail.pack(anchor="w")

    # Redraw the control using the current layout and theme.
    def draw():
        info = read(file)
        s = summary(info)
        label.config(
            text="●   " + s,
            foreground="#007b65" if s == message_text("authorization.verified") else "#b35b16",
        )
        detail.config(text=describe(a, info))
        refresh()

    if a.get(message_text("accounts.custom")):
        mode = ttk.Combobox(
            frame,
            values=[
                message_text("authorization.unspecified"),
                message_text("authorization.test"),
                message_text("authorization.production"),
            ],
            state="readonly",
        )
        mode.set(read(file).get("mode", message_text("authorization.unspecified")))
        mode.pack(anchor="w", pady=(10, 3))
        ttk.Label(
            frame, text=message_text("authorization.this_selector_records_the_mode_publish_the")
        ).pack(anchor="w")

        # Save the mark associated with the item.
        def mark(e):
            s = read(file)
            s["mode"] = mode.get()
            atomic(file, s)
            draw()

        mode.bind("<<ComboboxSelected>>", mark)
    msg = ttk.Label(frame, text="", wraplength=500)
    msg.pack(anchor="w", pady=8)
    spin = ttk.Progressbar(frame, mode="indeterminate", length=490)
    spin.pack(fill="x")
    bar = ttk.Frame(frame)
    bar.pack(anchor="w", pady=(14, 0))

    # Implements the operation of the OAuth authorisation and communicates its result.
    def run(change=False):
        if busy():
            return messagebox.showinfo(
                message_text("authorization.access"),
                message_text("authorization.pause_sync_and_playback_before_checking_this"),
                parent=w,
            )
        if change and not messagebox.askyesno(
            message_text("authorization.renew_access"),
            message_text("authorization.open_the_browser_to_reauthorize_the_same"),
            parent=w,
        ):
            return
        q = queue.Queue()
        cancel = threading.Event()
        for x in bar.winfo_children():
            x.config(state="disabled")
        if a.get(message_text("accounts.custom")):
            mode.config(state="disabled")
        w.protocol("WM_DELETE_WINDOW", cancel.set)
        spin.start(12)
        msg.config(
            text=message_text("authorization.complete_authorization_in_the_browser")
            if change
            else message_text("authorization.contacting_provider")
        )

        # Performing the OAuth clearance task at the background.
        def job():
            try:
                r = CloudAccount(base, a, rc, lambda: cancel.is_set())
                if change:
                    renew(r)
                else:
                    status(r)
                q.put(
                    message_text("authorization.authorization_renewed")
                    if change
                    else message_text("authorization.check_complete")
                )
            except InterruptedError:
                q.put(message_text("authorization.canceled"))
            except Exception as ex:
                q.put(
                    str(ex)
                    if isinstance(ex, ValueError) and not isinstance(ex, json.JSONDecodeError)
                    else message_text("authorization.could_not_verify_access_check_the_account")
                )

        # Processes available results without blocking the interface.
        def poll():
            if q.empty():
                w.after(150, poll)
                return
            spin.stop()
            msg.config(text=q.get())
            w.protocol("WM_DELETE_WINDOW", w.destroy)
            for x in bar.winfo_children():
                x.config(state="normal")
            if a.get(message_text("accounts.custom")):
                mode.config(state="readonly")
            draw()

        threading.Thread(target=job, daemon=True).start()
        poll()

    for key, fn in [
        (message_text("authorization.check_now"), run),
        (message_text("authorization.renew_access"), lambda: run(True)),
        (message_text("authorization.close"), w.destroy),
    ]:
        ttk.Button(bar, text=key, command=fn).pack(side="left", padx=(0, 5))
    draw()
    return w
