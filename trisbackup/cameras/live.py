# Display camera streams independently of the backup library.
from trisbackup.messages import message_text
from trisbackup.ui import workspace as desk

"""Solo vídeo en vivo. No abre grabaciones, no consulta la SD."""
import contextlib
import os
import queue
import shutil
import sqlite3
import subprocess
import threading
import time
from pathlib import Path

from trisbackup.cameras import network
from trisbackup.cameras.dvr_client import DVRIPCam
from trisbackup.ui.activity import spin

FF = shutil.which("ffmpeg") or str(
    Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "VMS/ffmpeg.exe"
)


# Creates the live video flow.
def video(ip, user, password, identity, stop, receive):
    address, tag = network.resolve(ip, identity, stop=stop.is_set)
    if identity and identity != tag:
        raise ValueError(message_text("live.identity_mismatch"))
    cam = DVRIPCam(address, user=user, password=password)
    process = None
    done = threading.Event()

    # Extracting photographs from the received flow.
    def readframes(proc):
        try:
            while not stop.is_set():
                buf = proc.stdout.read(640 * 360 * 3)
                if len(buf) != 640 * 360 * 3:
                    break
                receive(buf)
        finally:
            done.set()

    # Deliver the frame to the video panel.
    def onframe(frame, meta, _):
        nonlocal process
        if done.is_set() or stop.is_set():
            cam.stop_monitor()
            return
        if not meta.get("frame"):
            return
        if not process:
            if meta.get("frame") != "I":
                return
            fmt = {"h265": "hevc", "h264": "h264"}.get(meta.get("type"))
            if not fmt:
                raise ValueError(message_text("live.unsupported_encoding"))
            process = subprocess.Popen(
                [
                    FF,
                    "-loglevel",
                    "error",
                    "-probesize",
                    "32768",
                    "-analyzeduration",
                    "0",
                    "-flags",
                    "low_delay",
                    "-f",
                    fmt,
                    "-i",
                    "pipe:0",
                    "-an",
                    "-vf",
                    "scale=640:360",
                    "-pix_fmt",
                    "rgb24",
                    "-f",
                    "rawvideo",
                    "pipe:1",
                ],
                creationflags=0x08000000,
                stdout=subprocess.PIPE,
                stdin=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
            threading.Thread(target=readframes, args=(process,), daemon=True).start()
        process.stdin.write(frame)
        process.stdin.flush()

    # Check the access conditions before continuing.
    def guard():
        while not done.wait(0.15):
            if stop.is_set():
                cam.stop_monitor()
                with contextlib.suppress(Exception):
                    cam.socket.close()
                if process and process.poll() is None:
                    process.kill()
                return

    try:
        cam.connect(timeout=8)
        if not cam.login():
            raise ValueError(message_text("live.access_denied"))
        threading.Thread(target=guard, daemon=True).start()
        cam.start_monitor(onframe)
        if not stop.is_set():
            raise ConnectionError(message_text("live.camera_ended_the_live_stream"))
    except Exception:
        if not stop.is_set():
            raise
    finally:
        done.set()
        cam.close()
        with contextlib.suppress(Exception):
            cam.socket.close()
        if process:
            if process.poll() is None:
                process.kill()
            process.wait()
            with contextlib.suppress(Exception):
                process.stdin.close()
            process.stdout.close()


# Ride up the live camera view.
def window(app, view):
    import tkinter as tk
    from tkinter import ttk

    import win32cred

    top = desk.Sheet(app)
    top.title(message_text("live.tris_backup_live"))
    top.geometry("940x630")
    top.minsize(780, 480)
    cams = [c for c in view.cams if c.get("direct")]
    choices = {c["name"]: c for c in cams}
    choices[message_text("live.temporary_connection")] = None
    ttk.Label(
        top, text=message_text("live.live_local_network"), font=("Segoe UI Semibold", 15)
    ).pack(anchor="w", padx=18, pady=8)
    ttk.Label(
        top,
        text=message_text("live.choose_a_camera_and_click_connect_manual"),
    ).pack(anchor="w", padx=18)
    container = ttk.Frame(top)
    container.pack(fill="both", expand=True, padx=12, pady=10)
    slots = []

    # Keeps the connection and image of a live camera.
    class Slot:
        # Initialize this object's state and dependencies.
        def __init__(self, idx):
            self.stop = threading.Event()
            self.q = queue.Queue(2)
            self.active = False
            f = self.frame = ttk.Frame(container)
            f.pack(side="left", fill="both", expand=True, padx=5)
            self.option = ttk.Combobox(f, values=list(choices), state="readonly")
            self.option.pack(fill="x", pady=5)
            self.option.current(min(idx, len(cams)))
            self.option.bind("<<ComboboxSelected>>", self.change)
            self.saved = tk.BooleanVar(value=True)
            self.check = ttk.Checkbutton(
                f,
                text=message_text("live.use_saved_credentials"),
                variable=self.saved,
                command=self.mode,
            )
            self.check.pack(anchor="w", pady=4)
            self.summary = ttk.Label(f)
            form = self.form = ttk.Frame(f)
            self.fields = []
            for name, w in [
                ("IP", 14),
                (message_text("live.user"), 10),
                (message_text("live.password"), 10),
            ]:
                cell = ttk.Frame(form)
                cell.pack(side="left", expand=True, fill="x")
                ttk.Label(cell, text=name).pack(anchor="w")
                ent = ttk.Entry(
                    cell, width=w, show="*" if name == message_text("live.password") else ""
                )
                ent.pack(fill="x")
                self.fields.append(ent)

            self.note = ttk.Label(f, text=message_text("connection.offline"))
            self.note.pack(pady=5)
            self.button = ttk.Button(
                f, text=message_text("live.connect"), style="Go.TButton", command=self.toggle
            )
            self.button.pack(pady=4)
            self.canvas = tk.Canvas(f, bg="#10212f", width=320, height=180, highlightthickness=0)
            self.canvas.pack(fill="both", expand=True)
            self.canvas.bind("<Double-1>", self.expand)
            self.change()
            self.poll()

        # Expand the chosen view.
        def expand(self, e):
            if top.attributes("-fullscreen"):
                normal()
                return
            for s in slots:
                if s != self:
                    s.frame.pack_forget()
            compare.pack_forget()
            top.attributes("-fullscreen", True)

        # Detects a change in selection and updates its status.
        def change(self, *_):
            c = choices[self.option.get()]
            self.saved.set(bool(c))
            self.check.config(state="normal" if c else "disabled")
            self.mode()

        # Determines the selected operation mode.
        def mode(self):
            self.close()
            c = choices[self.option.get()]
            self.form.pack_forget()
            self.summary.pack_forget()
            for ent in self.fields:
                ent.delete(0, "end")
            if c and self.saved.get():
                self.summary.config(
                    text=c["ip"] + message_text("live.password_protected_by_windows", before="   ")
                )
                self.summary.pack(anchor="w", before=self.note, pady=5)
            else:
                if c:
                    self.fields[0].insert(0, c["ip"])
                    self.fields[1].insert(0, c["user"])
                self.form.pack(fill="x", before=self.note)

        # Unleapt the live camera's active resources.
        def close(self):
            self.stop.set()
            self.active = False
            self.canvas.delete("all")
            self.note.config(text=message_text("connection.offline"))
            self.button.config(text=message_text("live.connect"))

        # Alterates the select option of the live camera.
        def toggle(self):
            if self.active:
                self.close()
                return
            c = choices[self.option.get()] if self.saved.get() else None
            try:
                if c:
                    ip = c["ip"]
                    user = c["user"]
                    pw = win32cred.CredRead(
                        "TrisBackup4/" + c["id"], win32cred.CRED_TYPE_GENERIC, 0
                    )["CredentialBlob"].decode("utf-16le")
                    db = Path(c["dir"]) / "history.sqlite"
                    known = None
                    if db.exists():
                        with contextlib.closing(
                            sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)
                        ) as cx:
                            state = dict(
                                cx.execute("SELECT k,v FROM state WHERE k IN ('device','lastip')")
                            )
                            known = state.get("device")
                            ip = state.get("lastip", ip)
                else:
                    ip, user, pw = [x.get() for x in self.fields]
                    known = None
                    if not network.local(ip) or not user:
                        raise ValueError()
            except Exception:
                self.note.config(text=message_text("live.check_the_profile_or_clear_the_checkbox"))
                return
            self.last = 0
            self.active = True
            stop = self.stop = threading.Event()
            q = self.q = queue.Queue(2)
            self.note.config(text=message_text("live.connecting"))
            self.button.config(text=message_text("live.disconnect"))

            # Sends the camera's request live and controls the response.
            def send(data):
                if not q.full():
                    q.put_nowait(data)

            # Open the connection with the set up resource.
            def connect():
                try:
                    video(ip, user, pw, known, stop, send)
                except Exception:
                    if not stop.is_set():
                        q.put(None, timeout=2)

            threading.Thread(target=connect, daemon=True).start()

        # Processes available results without blocking the interface.
        def poll(self):
            if self.active and not self.q.empty():
                data = self.q.get()
                if data is None:
                    self.close()
                    self.note.config(text=message_text("live.no_signal_check_network_and_access"))
                else:
                    self.last = time.monotonic()
                    c = self.canvas
                    cw = c.winfo_width()
                    ch = c.winfo_height()
                    pic = tk.PhotoImage(data=b"P6\n640 360\n255\n" + data, format="PPM")
                    if cw < 630:
                        pic = pic.subsample(2)
                    elif cw >= 1280 and ch >= 720:
                        pic = pic.zoom(2)
                    self.img = pic
                    c.delete("all")
                    c.create_image(cw / 2, ch / 2, image=pic)
                    self.note.config(
                        text=message_text("live.live", after="   ") + time.strftime("%H:%M:%S")
                    )
            if self.active and time.monotonic() - self.last > 0.8:
                spin(
                    self.canvas,
                    self.canvas.winfo_width() / 2,
                    self.canvas.winfo_height() / 2,
                    20,
                    int(time.monotonic() * 12),
                )
            top.after(40, self.poll)

    for i in range(2):
        slots.append(Slot(i))
    dual = tk.BooleanVar(value=len(cams) > 1)

    # Redistribute controls according to available space.
    def layout():
        if dual.get():
            slots[1].frame.pack(side="left", fill="both", expand=True, padx=5)
        else:
            slots[1].close()
            slots[1].frame.pack_forget()

    top.slots = slots
    compare = ttk.Checkbutton(
        top, text=message_text("live.show_a_second_camera"), variable=dual, command=layout
    )
    compare.pack(anchor="w", before=container, padx=16)
    layout()

    # Relays the distribution of cameras.
    def normal(*_):
        top.attributes("-fullscreen", False)
        for s in slots:
            s.frame.pack_forget()
        slots[0].frame.pack(side="left", fill="both", expand=True, padx=5)
        compare.pack(anchor="w", before=container, padx=16)
        layout()

    # Unleapt the live camera's active resources.
    def shutdown(*_):
        for s in slots:
            s.close()
        top.destroy()

    top.bind("<Escape>", normal)
    top.protocol("WM_DELETE_WINDOW", shutdown)
    top.shutdown = shutdown
    return top
