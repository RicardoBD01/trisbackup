# Show the VMS export inventory and import results.
from trisbackup.messages import message_text
from trisbackup.ui import workspace as desk

"""Estado de exportaciones de la cámara seleccionada. Lectura sin cambiar el perfil."""
import queue
import re
import sqlite3
import threading
import time
from collections import Counter
from contextlib import closing
from pathlib import Path
from tkinter import ttk

from trisbackup.backup import batches as batches_module
from trisbackup.backup.engine import dt, require
from trisbackup.cameras import access as v
from trisbackup.ui import forms as forms_module


# Check if range coverage already exists.
def covered(spans, b, e):
    for l, r in spans:
        if l > b:
            break
        if r > b:
            b = r
        if b >= e:
            return True
    return False


# Uncover available files and their metadata.
def inventory(base, cam, check=lambda: None):
    c = dict(cam)
    history = Path(c["dir"]) / "history.sqlite"
    existing = []
    device = None
    if history.exists():
        with closing(sqlite3.connect(history.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            device = db.execute("select v from state where k='device'").fetchone()
            existing = [(dt(b), dt(e)) for b, e in db.execute("select b,e from source")]
    if not c.get("vms41"):
        _, sn = v.binding(v.folder(), c["ip"])
        require(
            device and device[0] == v.key(sn),
            message_text("imports.link_the_camera_first_under_edit_camera"),
        )
        c.update(v.bind(c, v.folder(), sn))
    require(
        not device or device[0] == c["serial41"],
        message_text("imports.vms_profile_does_not_match_this_camera"),
    )
    spans = batches_module.spans(base, c)
    found = {}
    seen = set()
    result = []
    pattern = re.compile(re.escape(c["alias41"]) + r"_(?:1_\d{14}|0_\d{8}_\d{6})\.h265", re.I)
    for f in Path(c["vms41"]).iterdir():
        if f.is_file() and not f.is_symlink() and pattern.fullmatch(f.name):
            stat = f.stat()
            found[f] = (
                message_text("imports.downloading")
                if not stat.st_size or time.time() - stat.st_mtime < 15
                else message_text("imports.review"),
                stat.st_size,
            )
    count = len(found)
    for f, b, e, off, n, stamp in v.files(c, check, lambda *_: None):
        found.pop(f, None)
        if (b, e, n) in seen:
            status = message_text("imports.duplicate")
        elif covered(spans, b, e):
            status = message_text("imports.backed_up")
        elif any(l < e and r > b for l, r in spans):
            status = message_text("imports.overlapping")
        elif any(l < e and r > b for l, r in existing):
            status = message_text("imports.imported")
        elif not c.get("entire30") and b < dt(c["start"]):
            from trisbackup.backup import historical_import as historical_import_module

            status = (
                message_text("imports.older_recordings_pending")
                if historical_import_module.enabled(c) and e <= dt(c["start"])
                else message_text("imports.before_start_date")
            )
        else:
            status = message_text("imports.pending")
        seen.add((b, e, n))
        result.append((str(b), str(e)[11:], status, round(n / 1e6, 2), f.name))
    for f, (state, n) in found.items():
        result.append(("—", "—", state, round(n / 1e6, 2), f.name))
    return count, sorted(result, reverse=True)


# Displays an overview of VMS downloads with available data.
def show(app, base, cams):
    if getattr(app, "panel47", None) and app.panel47.winfo_exists():
        app.panel47.lift()
        return app.panel47
    w = app.panel47 = desk.Sheet(app)
    w.title(message_text("activity.vms_imports"))
    w.transient(app)
    root = ttk.Frame(w, padding=18)
    root.pack(fill="both", expand=True)
    ttk.Label(root, text=message_text("activity.vms_imports"), font=("Segoe UI Semibold", 16)).pack(
        anchor="w"
    )
    line = ttk.Frame(root)
    line.pack(fill="x", pady=10)
    pick = ttk.Combobox(line, state="readonly", values=[c["name"] for c in cams])
    pick.pack(side="left")
    if cams:
        pick.current(0)
    hint = ttk.Label(root, wraplength=770)
    hint.pack(anchor="w")
    summary = ttk.Label(root, font=("Segoe UI Semibold", 11))
    summary.pack(anchor="w", pady=10)
    frame = ttk.Frame(root)
    frame.pack(fill="both", expand=True)
    tree = desk.Paged(
        frame,
        columns=(
            message_text("player.home"),
            message_text("player.end"),
            message_text("history.status"),
            "MB",
            message_text("player.file"),
        ),
        show="headings",
        height=10,
    )
    for col, width in zip(tree["columns"], (163, 80, 150, 75, 290)):
        tree.heading(col, text=col, anchor="w")
        tree.column(col, width=width, anchor="w")
    scroll = ttk.Scrollbar(frame, command=tree.yview)
    scroll.pack(side="right", fill="y")
    tree.configure(yscrollcommand=scroll.set)
    tree.pack(fill="both", expand=True)
    ttk.Label(
        root,
        text=message_text("imports.an_export_may_contain_several_clips_imported"),
        wraplength=770,
    ).pack(anchor="w", pady=10)
    q = queue.Queue()
    cancel = threading.Event()

    # Check the conditions for VMS downloads.
    def check():
        if cancel.is_set():
            raise InterruptedError()

    # Upgrade the visible data from VMS downloads.
    def refresh():
        if not cams or pick.current() < 0:
            summary.config(text=message_text("imports.add_a_camera_to_view_its_exports"))
            return
        c = dict(cams[pick.current()])
        hint.config(
            text=message_text("imports.current_source", after=" ")
            + c.get("link41", v.LOCAL)
            + message_text("imports.to_import_alongside_sd_recordings_select_local", before="   ")
        )
        summary.config(text=message_text("imports.checking_exports"))
        btn.state(["disabled"])
        pick.state(["disabled"])
        tree.delete(*tree.get_children())

        # Runs the task of vms downloads at the background.
        def task():
            try:
                q.put(inventory(base, c, check))
            except Exception as ex:
                q.put(str(ex))

        threading.Thread(target=task, daemon=True).start()
        w.after(100, finish)

    # Apply the result at the end of the operation of VMS downloads.
    def finish():
        try:
            data = q.get_nowait()
        except queue.Empty:
            w.after(100, finish)
            return
        btn.state(["!disabled"])
        pick.state(["!disabled"])
        if isinstance(data, str):
            summary.config(text=data, wraplength=760)
            return
        n, rows = data
        counts = Counter(r[2] for r in rows)
        summary.config(
            text=message_text(
                "imports.files_pending_processed_duplicates",
                f"{n}",
                f"{counts['Pendiente'] + counts['Histórico pendiente']}",
                f"{counts['Importado'] + counts['Respaldado']}",
                f"{counts['Duplicado']}",
            )
        )
        for row in rows:
            tree.insert("", "end", values=row)

    btn = ttk.Button(line, text=message_text("calendar.refresh"), command=refresh)
    btn.pack(side="left", padx=10)
    pick.bind("<<ComboboxSelected>>", lambda e: refresh())
    w.bind("<Destroy>", lambda e: cancel.set() if e.widget == w else None, add="+")
    refresh()
    forms_module.center(app, w)
    return w
