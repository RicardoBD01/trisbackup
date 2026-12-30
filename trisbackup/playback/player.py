# Play backed-up recordings from the selected account.
import queue
import threading
import time
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime as D
from datetime import timedelta as T
from pathlib import Path
from tkinter import filedialog, ttk
from tkinter import messagebox as msg

from trisbackup.cameras import live
from trisbackup.cloud import origin as source_labels
from trisbackup.messages import message_text
from trisbackup.playback import controls as controls_module
from trisbackup.playback import mosaic as mosaic_module
from trisbackup.playback import multimedia as multimedia_module
from trisbackup.playback import timeline
from trisbackup.playback.buffer import Buffer
from trisbackup.playback.calendar import INK, Explorer, camera_time, clock, index, offset
from trisbackup.playback.clock import Sync
from trisbackup.playback.preview import Preview
from trisbackup.playback.progressive import Player
from trisbackup.ui import navigation as navigation_module
from trisbackup.ui import workspace as desk
from trisbackup.ui.library import Home
from trisbackup.ui.panel import size, strip


# Manages the playback and export of backups.
class Viewer(Explorer):
    # Initialize this object's state and dependencies.
    def __init__(self, view):
        self.waiting = False
        self.last_frame = 0
        self.preview = None
        self.images = set()
        self.staging = False
        self.only = tk.BooleanVar(master=view.app, value=False)
        self.show_gallery = tk.BooleanVar(master=view.app, value=False)
        self.by_user = False
        self.last_request = None
        self.delayed_warm = None
        self.warming = False
        self.motion_end = None
        self.standby = None
        self.next_pipe = None
        self.scheduled = False
        self.keep = False
        self.av = None
        self.full = None
        self.live = None
        self.extra = None
        self.rate = 1.0
        self.mute = True
        self.tasks = queue.Queue()
        self.more = ["", ""]
        self.others = []
        self.tiles = {}
        self.mini = 0
        self.thumbjobs = ThreadPoolExecutor(2)
        self.exporting = False
        self.pair = None
        self.pending = None
        super().__init__(view)
        self.skip_tab = False
        self.preparing = set()
        self.player = Player(view, notice=lambda s: self.tasks.put(("notice", s)))
        self.home = Home(self)
        top = self.camera.master
        self.account = ttk.Combobox(top, state="readonly", width=26)
        self.account.pack(side="left", padx=5, before=self.camera)
        self.account.bind("<<ComboboxSelected>>", lambda e: self.select_source())
        ttk.Button(
            top, text=message_text("player.live"), style="Go.TButton", command=self.direct
        ).pack(side="left", padx=3)
        self.info.config(font=("Segoe UI", 9))
        self.summary.config(cursor="hand2")
        self.summary.bind("<Button-1>", lambda e: navigation_module.listing(self.home))
        b = self.playbtn.master
        self.right = b.master
        for w in b.winfo_children():
            if w is not self.playbtn:
                w.destroy()
        self.playbtn.pack_forget()

        # Incorporates an item into the backup player's registry.
        def add(line, text, fn, width):
            w = ttk.Button(line, text=text, command=fn, width=width)
            w.pack(side="left", padx=2)
            return w

        add(b, "−10 s", lambda: self.seek(self.pos - 10, self.playing), 6)
        self.playbtn.config(width=14)
        self.playbtn.pack(side="left", padx=2)
        add(b, "+10 s", lambda: self.seek(self.pos + 10, self.playing), 6)
        self.sound = add(b, message_text("controls.unmute"), self.sound_toggle, 13)
        self.speeds = ttk.Combobox(
            b, width=5, state="readonly", values=["0,5×", "1×", "2×", "4×", "8×"]
        )
        self.speeds.current(1)
        self.speeds.pack(side="left", padx=3)
        self.speeds.bind("<<ComboboxSelected>>", self.speed)
        add(b, message_text("calendar.motion"), self.next_event, 12)
        add(b, message_text("player.full_screen_f"), self.fullscreen, 11)
        tools = ttk.Frame(self.right)
        tools.pack(side="top", fill="x", before=self.screen, pady=(0, 5))
        self.second = ttk.Combobox(tools, state="readonly", width=21)
        self.second.pack(side="left", padx=2)
        self.second.bind("<<ComboboxSelected>>", self.compare)
        add(tools, message_text("player.grid"), lambda: navigation_module.mosaic(self), 8)
        add(tools, message_text("player.take_snapshot"), self.capture, 9)
        add(tools, message_text("player.export_segment"), self.cut, 14)
        add(tools, message_text("player.complete_mp"), self.open, 13)
        self.badge = ttk.Label(tools, text="", foreground="#116756", font=("Segoe UI Semibold", 9))
        self.badge.pack(side="right")
        self.gallery = ttk.Frame(self.right)
        self.gallery.pack(side="bottom", fill="x", before=self.screen, pady=(4, 0))
        self.thumbbuttons = []
        add(self.gallery, "‹", lambda: self.page_thumbs(-1), 2)
        for i in range(4):
            w = tk.Button(
                self.gallery,
                bg="#e3edf5",
                fg=INK,
                bd=0,
                compound="top",
                font=("Segoe UI", 9),
                relief="flat",
                cursor="hand2",
                command=lambda i=i: self.jump_thumb(i),
            )
            w.pack(side="left", fill="x", expand=True, padx=2)
            self.thumbbuttons.append(w)
        self.arrow = add(self.gallery, "›", lambda: self.page_thumbs(1), 2)
        self.emptythumb = tk.PhotoImage(width=128, height=54)
        self.emptythumb.put("#e3edf5", to=(0, 0, 128, 54))
        self.screen.bind("<Double-1>", lambda e: self.fullscreen())
        self.app.bind(
            "<F11>", lambda e: self.fullscreen() if self.book.select() == str(self.page) else None
        )
        self.meter = Buffer(self)
        self.preview = Preview(self)
        leg = self.timeline.master.winfo_children()[-1]
        for widget in leg.winfo_children():
            if widget.cget("text").startswith(message_text("player.drag")):
                widget.destroy()
        self.mode = ttk.Checkbutton(
            leg,
            text=message_text("player.motion_only"),
            variable=self.only,
            command=self.switch_motion,
        )
        self.mode.pack(side="right", padx=10)

        # The gallery will be chosen.
        def gallery_choice():
            self.by_user = True
            self.thumbnails()

        ttk.Checkbutton(
            leg,
            text=message_text("player.thumbnails"),
            variable=self.show_gallery,
            command=gallery_choice,
        ).pack(side="right", padx=4)

        # Adapts distribution to available space.
        def resize(e):
            if self.by_user or not hasattr(self, "picks") or e.height < 100:
                return
            visible = e.height >= 960
            if visible != self.show_gallery.get():
                self.show_gallery.set(visible)
                self.thumbnails()

        self.page.bind("<Configure>", resize, add="+")
        controls_module.install(self)
        self.app.after(100, self.background)

    # Open your face live.
    def direct(self):
        self.halt()
        if self.live and self.live.winfo_exists():
            self.live.lift()
        else:
            self.live = live.window(self.app, self.view)

    # Choose account and backup for playback.
    def select_source(self, preferred=None):
        self.halt()
        self.pending = None
        choice = self.account.get()
        self.preferred32 = preferred
        self.items = timeline.timeline(
            [v for v in self.library if v["origin"] == choice], preferred
        )
        names = list(dict.fromkeys(v["name"] for v in self.items))
        self.camera["values"] = names
        if self.camera.get() not in names:
            self.camera.set(names[0] if names else "")
        self.latest()

    # Identifies the authorized origin of the data.
    def source(self, v):
        if not v["ob"]:
            return message_text("player.local_disk")
        return next(
            (source_labels.label(a) for a in self.view.accounts if a["id"] == v["aid"]),
            message_text("player.profile_unavailable"),
        )

    # Loads the copies checked onto the player.
    def load_library(self, values):
        items, self.gaps, self.devices, self.library = values
        self.preview.buf.clear()
        self.library = [x for x in self.library if x.get("ob")]
        for v in self.library:
            v["p"] = self.cache.get(source_labels.cachekey(v))
        self.library.sort(key=lambda v: (not bool(v["ob"]), v["origin"], v["name"]))
        sources = list(dict.fromkeys(v["origin"] for v in self.library))
        self.account["values"] = sources
        if self.account.get() not in sources:
            self.account.set(sources[0] if sources else "")
        self.select_source()
        self.home.draw()

    # Seize the event tail without blocking the interface thread.
    def pump(self):
        while not self.queue.empty():
            kind, val = self.queue.get()
            self.busy = False
            if kind == "catalog":
                self.load_library(val)
            elif kind == "error":
                self.msg.config(text=val)
                self.pending = None
                self.playbtn.config(text=message_text("calendar.play"))
                self.draw_frame()
            elif kind == "failed":
                if self.pending is val:
                    if hasattr(self, "center"):
                        self.center.add(
                            message_text("accounts.error"),
                            message_text("player.could_not_verify_backup_of", after=" ")
                            + val["origin"],
                        )
                    self.msg.config(
                        text=message_text("player.could_not_verify_backup_of", after=" ")
                        + val["origin"]
                        + message_text("player.check_the_account_and_connection")
                    )
                    self.pending = None
                    self.playbtn.config(text=message_text("calendar.play"))
                    self.draw_frame()
            elif kind == "restored":
                v, p = val
                v["p"] = p
                self.cache[source_labels.cachekey(v)] = p
                if self.pending is v and self.book.select() == str(self.page):
                    self.pending = None
                    self.seek(self.pos, True)
                    self.thumbnails()
            if self.last_request:
                req = self.last_request
                self.last_request = None
                if self.pending is req and self.book.select() == str(self.page):
                    self.download(req)
        self.app.after(100, self.pump)

    # Gets an active selection of backup player.
    def choose(self, day, at=None, play=False):
        self.preview.hide()
        self.pending = None
        self.alternatives = {message_text("player.one_camera"): None}
        for v in timeline.timeline(getattr(self, "library", [])):
            if v["origin"] == self.account.get() and v["name"] == self.camera.get():
                continue
            key = v["name"] + "  /  " + v["origin"]
            self.alternatives.setdefault(key, []).append(v)
        self.second["values"] = list(self.alternatives)
        if self.second.get() not in self.alternatives:
            self.second.current(0)
        self.more = [k if k in self.alternatives else "" for k in self.more]
        self.picks = []
        super().choose(day, at, play)
        self.thumbnails()
        total = sum(
            v["origin"] == self.account.get()
            and v["name"] == self.camera.get()
            and v["b"].date() <= day <= (v["e"] - T(microseconds=1)).date()
            for v in getattr(self, "library", [])
        )
        if total > len(self.clips):
            self.summary.config(
                text=message_text("player.segments_view_copies", f"{len(self.clips)}", f"{total}")
            )

    # Compare select recordings.
    def compare(self, e=None):
        self.seek(self.pos, self.playing)

    # Updating the visible miniatures of the gallery.
    def thumbnails(self):
        self.mini += 1
        self.picks = []
        entries = [
            (t, v) for v in self.clips if v["p"] for t, e in self.eventlist if v["l"] <= t < v["r"]
        ]
        self.entries_thumbs = entries if self.show_gallery.get() else []
        self.page_index = 0
        self.page_thumbs(0)

    # Updating the visible miniatures of the gallery.
    def page_thumbs(self, delta):
        self.mini += 1
        self.page_index = max(0, min((len(self.entries_thumbs) - 1) // 4, self.page_index + delta))
        n = self.page_index * 4
        self.picks = self.entries_thumbs[n : n + 4]
        if not self.picks:
            self.gallery.pack_forget()
            return
        if not self.gallery.winfo_manager():
            self.gallery.pack(side="bottom", fill="x", before=self.screen, pady=(4, 0))
        self.fill_thumbs(self.mini)

    # Updating the visible miniatures of the gallery.
    def fill_thumbs(self, gen):
        for i, w in enumerate(self.thumbbuttons):
            w.image = None
            if i >= len(self.picks):
                w.pack_forget()
                continue
            if not w.winfo_manager():
                w.pack(side="left", fill="x", expand=True, padx=2, before=self.arrow)
            t, v = self.picks[i]
            w.config(image=self.emptythumb, text="●  " + clock(t))
            self.images.add((gen, i))

            # Runs the backup player's homework at the background.
            def job(i, v, t, zero):
                buf = None
                try:
                    if gen == self.mini:
                        buf = multimedia_module.thumbnail(v["p"], offset(v, zero + T(seconds=t)))
                except Exception:
                    pass
                finally:
                    self.tasks.put(("thumb", (gen, i, buf)))

            self.thumbjobs.submit(job, i, v, t, self.zero)

    # Jump at once from the chosen miniature.
    def jump_thumb(self, i):
        if i < len(self.picks):
            self.seek(self.picks[i][0], True)

    # Runs an operation without blocking controls.
    def background(self):
        while not self.tasks.empty():
            k, data = self.tasks.get()
            if k == "thumb":
                gen, i, buf = data
                self.images.discard((gen, i))
                if self.mini == gen and buf and len(buf) == 27648:
                    w = self.thumbbuttons[i]
                    w.image = tk.PhotoImage(data=b"P6\n128 72\n255\n" + buf, format="PPM")
                    w.config(image=w.image)
            elif k == "primed":
                self.warming = False
                v, p, gen = data
                if p:
                    v["p"] = self.cache[source_labels.cachekey(v)] = p
                    if (
                        self.generation == gen
                        and v is self.current
                        and not self.playing
                        and not self.pending
                        and self.book.select() == str(self.page)
                    ):
                        self.seek(self.pos, False)
                        self.thumbnails()
                elif self.generation == gen and v is self.current and not self.pending:
                    self.msg.config(
                        text=message_text("player.preview_unavailable_click_play_to_try_again")
                    )
            elif k == "notice":
                self.msg.config(text=data)
                if hasattr(self, "center"):
                    self.center.add(message_text("calendar.playback"), data)
            elif k == "preload":
                v, p = data
                k = source_labels.cachekey(v)
                self.preparing.discard(k)
                if p:
                    v["p"] = self.cache[k] = p
                    if (
                        self.current
                        and self.current["e"] == v["b"]
                        and self.current.get("group") == v["group"]
                        and self.current.get("aid") == v.get("aid")
                    ):
                        self.badge.config(text=message_text("player.preloaded"))
            elif k == "audio":
                gen, msg_ = data
                if gen == self.generation:
                    self.badge.config(text=msg_)
            else:
                self.exporting = False
                self.msg.config(text=data)
        if self.standby and self.staging and not self.standby[2].empty():
            self.staging = False
            self.badge.config(text=message_text("player.next_video_ready"))
        self.app.after(80, self.background)

    # Download the select recording to the requested destination.
    def download(self, v=None):
        v = v or self.current
        if not v or not v["ob"]:
            return
        if self.busy:
            self.last_request = v
            self.pending = v
            self.playbtn.config(text=message_text("folders.cancel"))
            self.draw_frame()
            return
        self.busy = True
        self.pending = v
        self.playbtn.config(text=message_text("folders.cancel"))
        self.draw_frame()
        self.msg.config(
            text=message_text("player.preparing_playback", after=" ")
            + v["origin"]
            + " · "
            + size(v["ob"]["size"])
        )

        # Executs backup player operation and communicates its result.
        def run():
            try:
                p = self.player.prepare(v).url
                self.queue.put(("restored", (v, p)))
            except Exception:
                self.queue.put(("failed", v))

        threading.Thread(target=run, daemon=True).start()

    # Prepare the video's start buffer.
    def prime(self, v, gen):
        # When choosing an hour, prepare the header without starting playback or audio.
        self.delayed_warm = None
        if gen != self.generation or self.stop.is_set() or self.book.select() != str(self.page):
            return
        if self.warming or self.busy:
            self.delayed_warm = self.app.after(400, lambda: self.prime(v, gen))
            return
        if self.playing or v["p"] or not v["ob"]:
            return
        self.warming = True

        # Runs the backup player's homework at the background.
        def job():
            try:
                p = self.player.prepare(v).url
                multimedia_module.metadata(p)
            except Exception:
                p = None
            self.tasks.put(("primed", (v, p, gen)))

        threading.Thread(target=job, daemon=True).start()

    # Activates or deactivates the movement path.
    def switch_motion(self):
        if not self.only.get():
            self.seek(self.pos, self.playing or self.pending is not None)
            return
        if not self.eventlist:
            self.halt()
            self.pending = None
            self.msg.config(text=message_text("player.no_motion_on_this_date_choose_another"))
            return
        self.seek(
            next(
                (max(b, self.pos) for b, e in self.eventlist if self.pos < e), self.eventlist[0][0]
            ),
            True,
        )

    # Stops playback and releases the decoder.
    def halt(self):
        if getattr(self, "mosaic_audio", None):
            self.mosaic_audio.stop.set()
            self.mosaic_audio = None
        self.lanes = []
        if self.delayed_warm:
            self.app.after_cancel(self.delayed_warm)
            self.delayed_warm = None
        if self.standby:
            self.standby[1].set()
            self.standby = None
        self.scheduled = self.staging = False
        super().halt()
        self.av = None

    # Prepare the following video from the sequence.
    def following(self, v):
        if self.only.get() and self.motion_end:
            found = timeline.next_motion(self.items, v, self.motion_end, index)
            if found:
                return found[2], found[0]
            return None, None
        x = timeline.adjacent(self.items, v)
        return (x, x["b"]) if x else (None, None)

    # Moves the view to the select destination.
    def jump(self, x, when):
        self.keep = True
        if when.date() != self.day:
            self.choose(when.date(), timeline.portion(when), True)
        else:
            self.seek(timeline.portion(when), True)

    # Advance to the next available range.
    def advance(self, v):
        x, when = self.following(v)
        if not x:
            self.halt()
            self.msg.config(
                text=message_text("player.end_of_motion_events")
                if self.only.get()
                else message_text("calendar.end_of_continuous_segment")
            )
            return
        if self.standby and self.standby[0] == (id(x), when):
            self.next_pipe = self.standby
            self.standby = None
        self.jump(x, when)

    # Updating the visible stage of playback.
    def stage(self, v, w, h):
        if self.scheduled or self.pair or not self.playing:
            return
        end = self.motion_end if self.only.get() else v["e"]
        if not end or (end - self.zero).total_seconds() - self.pos > 10 * self.rate:
            return
        x, when = self.following(v)
        if not x or not x["p"]:
            return
        if "rows" not in x:
            x["rows"] = index(x.get("csv") or x["p"])
        self.scheduled = True
        self.staging = True
        q = queue.Queue(3)
        stop = threading.Event()
        self.standby = ((id(x), when), stop, q, w, h, self.rate)
        threading.Thread(
            target=multimedia_module.stream,
            args=(x["p"], offset(x, when), self.rate, w, h, stop, q, True, False),
            daemon=True,
        ).start()

    # Advance the data from the following position.
    def preload(self, v):
        if not v["ob"]:
            return
        x, when = self.following(v)
        if not x or x["p"]:
            return
        self.prepare_next(x, True)

    # Prepare the following video from the sequence.
    def prepare_next(self, x, probe):
        k = source_labels.cachekey(x)
        if k in self.preparing or len(self.preparing) >= 4:
            return
        self.preparing.add(k)

        # Runs the backup player's homework at the background.
        def work():
            try:
                p = self.player.prepare(x).url
                if probe:
                    multimedia_module.metadata(p)
            except Exception:
                p = None
            self.tasks.put(("preload", (x, p)))

        threading.Thread(target=work, daemon=True).start()

    # Open the backup player's view with the current selection.
    def open(self):
        v = self.current
        if not v or self.exporting:
            return
        if not v.get("ob"):
            return
        self.halt()
        target = filedialog.asksaveasfilename(
            parent=self.app,
            title=message_text("player.save_full_video"),
            initialfile=v["b"].strftime("Tris_%Y%m%d_%H%M%S.mp4"),
            defaultextension=".mp4",
        )
        if not target:
            return
        dest = Path(target)
        if dest.exists() or dest.suffix.lower() != ".mp4":
            return msg.showerror(
                message_text("summary.video"), message_text("player.choose_a_new_mp_file")
            )
        self.exporting = True
        self.msg.config(text=message_text("player.downloading_and_verifying_the_entire_file"))

        # Runs the backup player's homework at the background.
        def job():
            try:
                from trisbackup.cloud.destinations import export

                export(self.view, v, dest, self.stop.is_set)
                text = message_text("player.saved_and_verified", after=" ") + dest.name
            except Exception:
                text = message_text("player.could_not_save_and_verify_the_mp")
            self.tasks.put(("saved", text))

        threading.Thread(target=job, daemon=True).start()

    # Apply the chosen playback preference.
    def speed(self, e=None):
        self.rate = (0.5, 1.0, 2.0, 4.0, 8.0)[self.speeds.current()]
        if self.playing:
            self.seek(self.pos, True)

    # Apply the chosen playback preference.
    def sound_toggle(self):
        self.mute = not self.mute
        self.sound.config(
            text=message_text("controls.unmute") if self.mute else message_text("controls.mute")
        )
        self.badge.config(
            text=message_text("player.no_audio")
            if self.mute
            else message_text("player.audio_ready")
        )
        if self.playing:
            self.seek(self.pos, True)

    # Apply the chosen playback preference.
    def fullscreen(self):
        if self.full:
            self.full.destroy()
            self.full = None
        else:
            self.full = tk.Toplevel(self.app)
            self.full.attributes("-fullscreen", True)
            self.full.configure(bg="#071826")
            self.full_deck = controls_module.Deck(self, self.full, True)
            self.full_deck.box.pack(side="bottom", fill="x")
            self.fullscreen_canvas = tk.Canvas(self.full, bg="#071826", highlightthickness=0)
            self.fullscreen_canvas.pack(fill="both", expand=True)
            self.full.bind("<Escape>", lambda e: self.fullscreen())
            self.full.bind("<F11>", lambda e: self.fullscreen())
            self.full.bind("<space>", lambda e: self.toggle())
            self.fullscreen_canvas.bind("<Double-1>", lambda e: self.fullscreen())
            self.full.bind("<Left>", lambda e: self.full_deck.jump(-10))
            self.full.bind("<Right>", lambda e: self.full_deck.jump(10))
            self.full.bind("<m>", lambda e: self.sound_toggle())
            self.full.protocol("WM_DELETE_WINDOW", self.fullscreen)
            self.full.focus_set()
            self.full.update_idletasks()
        self.seek(self.pos, self.playing)

    # Draw the frame while keeping its proportions.
    def draw_frame(self):
        c = self.fullscreen_canvas if self.full else self.screen
        c.delete("all")
        w = c.winfo_width()
        h = c.winfo_height()
        if self.pic or self.tiles:
            mosaic_module.draw(self, c, w, h)
            if self.full:
                self.meter.overlay(c, w, h)
        else:
            if self.current and not self.pending and not self.playing and not self.current["p"]:
                c.create_oval(
                    w / 2 - 40, h / 2 - 56, w / 2 + 40, h / 2 + 24, fill="#162548", outline=""
                )
                c.create_oval(
                    w / 2 - 26, h / 2 - 42, w / 2 + 26, h / 2 + 10, fill="#8babff", outline=""
                )
                c.create_polygon(
                    w / 2 - 6,
                    h / 2 - 28,
                    w / 2 + 12,
                    h / 2 - 16,
                    w / 2 - 6,
                    h / 2 - 4,
                    fill="#0e1c3c",
                )
                c.create_text(
                    w / 2,
                    h / 2 + 49,
                    text=message_text("player.play_from", after=" ") + self.current["origin"],
                    fill="white",
                    font=("Segoe UI Semibold", 11),
                )
            else:
                c.create_text(
                    w / 2,
                    h / 2,
                    text=message_text("player.loading")
                    if self.pending or self.playing
                    else getattr(self, "empty", message_text("player.choose_camera_and_date")),
                    fill="white",
                    font=("Segoe UI", 13),
                )

    # Reposition playback at the chosen moment.
    def seek(self, t, play=False):
        if getattr(self, "click29", None):
            self.screen.after_cancel(self.click29)
            self.click29 = None
        self.halt()
        self.others = []
        self.tiles = {}
        self.extra = None
        self.pair = None
        self.pending = None
        pipe = self.next_pipe
        self.next_pipe = None
        keep = self.keep
        self.keep = False
        self.motion_end = None
        if self.only.get() and play:
            event = next(((b, e) for b, e in self.eventlist if t < e), None)
            if not event:
                if pipe:
                    pipe[1].set()
                self.msg.config(text=message_text("player.no_more_motion_events_on_this_date"))
                return
            t = max(t, event[0])
            self.motion_end = self.zero + T(seconds=event[1])
        self.offset33 = None
        self.pos = min(86399.99, max(0, t))
        self.time.set(clock(self.pos))
        self.paint()
        preferred = getattr(self, "preferred32", None)
        self.current = v = next(
            (v for v in self.clips if v is preferred and v["l"] <= self.pos < v["r"]), None
        ) or next((v for v in self.clips if v["l"] <= self.pos < v["r"]), None)
        self.deck.draw()
        if self.full:
            self.full_deck.draw()
        if not keep:
            self.pic = None
        if pipe and (not v or pipe[0][0] != id(v) or not v["p"]):
            pipe[1].set()
            pipe = None
        self.empty = (
            message_text("player.no_backup_at_this_time")
            if not v
            else message_text("player.loading")
            if v["p"]
            else message_text("player.cloud_click_play")
        )
        self.draw_frame()
        if not v or not v.get("ob"):
            self.msg.config(text=message_text("player.no_backup_for_this_time_refresh_the"))
            return
        if play:
            when = self.zero + T(seconds=self.pos)
            active = {v.get("aid")}
            for key in [self.second.get()] + self.more:
                group = self.alternatives.get(key) or []
                x = next((x for x in group if x["b"] <= when < x["e"]), None)
                if x and x["ob"] and not x["p"] and x["aid"] not in active:
                    active.add(x["aid"])
                    self.prepare_next(x, False)
        if not v["p"]:
            self.playbtn.config(text=message_text("calendar.play"))
            self.msg.config(
                text=v["origin"]
                + "   ·   "
                + size(v["ob"]["size"])
                + message_text("player.from_the_cloud", before="   ")
                + ("   ·   " + v["why52"] if v.get("why52") else "")
            )
            if play:
                self.download(v)
            elif self.book.select() == str(self.page):
                gen = self.generation
                self.delayed_warm = self.app.after(550, lambda: self.prime(v, gen))
            return
        when = self.zero + T(seconds=self.pos)
        info = (
            v["origin"]
            + (message_text("player.by_block", before="  ") if v["ob"] else "")
            + "    "
            + clock(v["l"])
            + " – "
            + clock(v["r"])
        )
        missing = []
        for key in dict.fromkeys([self.second.get()] + self.more):
            secondary = self.alternatives.get(key)
            if not secondary:
                continue
            x = next((x for x in secondary if x["b"] <= when < x["e"]), None)
            if not x:
                missing.append(key)
                continue
            if not x["p"]:
                if play:
                    if pipe:
                        pipe[1].set()
                    self.download(x)
                    return
                info = message_text("player.click_play_to_load_the_grid")
                continue
            x["rows"] = index(x["p"])
            self.others.append(x)
        if self.others:
            self.pair = self.others[0]
            info = message_text("player.views_audio_from_first_view", f"{1 + len(self.others)}")
        if missing:
            info += message_text(
                "player.no_backup_at_this_time_in_view", f"{len(missing)}", before="    "
            )
        if (
            play
            and self.show_gallery.get()
            and v["ob"]
            and not self.picks
            and self.eventlist
            and any(v["l"] <= t < v["r"] for t, e in self.eventlist)
        ):
            self.thumbnails()
        self.playing = play
        self.playbtn.config(
            text=message_text("activity.pause") if play else message_text("calendar.play")
        )
        self.msg.config(text=info)
        self.badge.config(
            text=message_text("player.muted") if self.mute else message_text("player.audio_ready")
        )
        self.waiting = True
        self.last_frame = time.monotonic()
        gen = self.generation
        stop = self.cancel = threading.Event()
        canvas = self.fullscreen_canvas if self.full else self.screen
        panes = [v] + self.others
        scale = max(
            8,
            min(
                120,
                canvas.winfo_width() // (16 * min(2, len(panes))),
                canvas.winfo_height() // (18 if len(panes) > 2 else 9),
            ),
        )
        w, h = scale * 16, scale * 9
        queues = []
        frames = [None] * len(panes)
        if pipe and (len(panes) > 1 or pipe[3:] != (w, h, self.rate)):
            pipe[1].set()
            pipe = None
        if play and len(panes) > 1:
            from trisbackup.playback import simultaneous as simultaneous_module

            simultaneous_module.start(self, panes, when, w, h, stop, Sync)
            return
        for x in panes:
            if pipe:
                stop = self.cancel = pipe[1]
                queues.append(pipe[2])
                pipe = None
                continue
            q = queue.Queue(3)
            queues.append(q)
            threading.Thread(
                target=multimedia_module.stream,
                args=(x["p"], offset(x, when), self.rate, w, h, stop, q, play, len(panes) > 1),
                daemon=True,
            ).start()
        start = None
        av = None
        if play and not self.mute:
            av = self.av = Sync(stop, lambda s: self.tasks.put(("audio", (gen, s))))
            av.start(v["p"], offset(v, when), self.rate)

        # Displays the backup player's view with available data.
        def show():
            nonlocal start
            if gen != self.generation:
                return
            for i, q in enumerate(queues):
                if frames[i] is None:
                    try:
                        frames[i] = q.get_nowait()
                    except queue.Empty:
                        self.app.after(12, show)
                        return
                if isinstance(frames[i], str):
                    if frames[i] == "end" and i == 0 and play and self.pos >= v["r"] - 1:
                        self.advance(v)
                    elif (
                        i
                        and frames[i] == "end"
                        and play
                        and (panes[i]["e"] - self.zero).total_seconds() <= self.pos + 1
                    ):
                        self.seek(max(self.pos, (panes[i]["e"] - self.zero).total_seconds()), True)
                    else:
                        self.halt()
                        self.msg.config(
                            text=message_text(
                                "player.read_interrupted_in_view_click_play_to", f"{i + 1}"
                            )
                        )
                    return
            target = frames[0][0]
            if av and not av.due(target):
                self.app.after(5, show)
                return
            if start is None:
                start = time.monotonic()
                if play:
                    self.preload(v)
            if av and not av.finished:
                start = time.monotonic() - target
                elapsed = target
            else:
                elapsed = time.monotonic() - start
                if elapsed - target > 0.65:
                    start += elapsed - target
                    elapsed = target
                if target > elapsed + 0.005:
                    self.app.after(max(1, int(1000 * (target - elapsed))), show)
                    return
            for i, q in enumerate(queues):
                while len(queues) == 1 and frames[i][0] < elapsed - 0.055 and not q.empty():
                    nxt = q.get_nowait()
                    if isinstance(nxt, str):
                        if nxt == "end" and i == 0 and play and self.pos >= v["r"] - 1:
                            self.advance(v)
                        else:
                            self.halt()
                            self.msg.config(
                                text=message_text("player.read_interrupted_click_play_to_resume")
                            )
                        return
                    frames[i] = nxt
                pic = tk.PhotoImage(
                    data=f"P6\n{w} {h}\n255\n".encode() + frames[i][2], format="PPM"
                )
                if i == 0:
                    self.pic = pic
                else:
                    self.tiles[i] = pic
                    if i == 1:
                        self.extra = pic
            self.frame_skew = max(x[0] for x in frames) - min(x[0] for x in frames)
            self.last_frame = time.monotonic()
            self.waiting = play
            if play:
                moment = camera_time(v, frames[0][1])
                if self.motion_end and moment >= self.motion_end:
                    self.advance(v)
                    return
                if moment.date() > self.day and v["e"] > moment:
                    self.jump(v, moment)
                    return
                self.pos = (moment - self.zero).total_seconds()
                self.stage(v, w, h)
                if self.pos >= v["r"]:
                    self.advance(v)
                    return
                self.time.set(clock(self.pos))
                self.paint()
            self.draw_frame()
            if av:
                av.present(target)
            if play:
                for i in range(len(frames)):
                    frames[i] = None
                self.app.after(3, show)

        self.app.after(30, show)

    # Requests destination and export a capture or a video fragment.
    def save(self, v, at, end=None):
        if self.exporting:
            return
        ext = ".png" if end is None else ".mp4"
        name = "Tris_" + camera_time(v, at).strftime("%Y-%m-%d_%H-%M-%S") + ext
        target = filedialog.asksaveasfilename(
            parent=self.app,
            title=message_text("player.save_as_new_file"),
            initialfile=name,
            defaultextension=ext,
            filetypes=[
                (message_text("player.png_image") if end is None else "Video MP4", "*" + ext)
            ],
        )
        if not target:
            return
        if not target.lower().endswith(ext):
            return msg.showerror(
                message_text("player.file"), message_text("player.choose_a_file", after=" ") + ext
            )
        self.exporting = True
        self.msg.config(text=message_text("player.saving_copy"))

        # Runs the backup player's homework at the background.
        def work():
            try:
                multimedia_module.export(v["p"], target, at, end)
                text = message_text("player.saved", after=" ") + Path(target).name
            except Exception as e:
                text = message_text("player.could_not_save", after=" ") + str(e)[:95]
            self.tasks.put(("saved", text))

        threading.Thread(target=work, daemon=True).start()

    # Exports selection of supported video.
    def capture(self):
        if not self.pic or not self.current:
            return msg.showinfo(
                message_text("player.snapshot"), message_text("player.display_the_video_first")
            )
        self.halt()
        self.save(self.current, offset(self.current, self.zero + T(seconds=self.pos)))

    # Exports selection of supported video.
    def cut(self):
        v = self.current
        if not v or not v["p"]:
            return msg.showinfo(
                message_text("synchronization.interval"),
                message_text("player.open_or_download_the_video_first"),
            )
        self.halt()
        w = desk.Sheet(self.app)
        w.title(message_text("player.export_segment"))
        w.transient(self.app)
        w.grab_set()
        f = ttk.Frame(w, padding=20)
        f.pack()
        ttk.Label(
            f, text=v["name"] + "   ·   " + v["origin"], font=("Segoe UI Semibold", 11)
        ).pack()
        ttk.Label(
            f,
            text=message_text("player.available_interval", after="   ")
            + clock(v["l"])
            + " – "
            + clock(v["r"]),
        ).pack(pady=8)
        boxes = []
        for label_, val in [
            (message_text("player.home"), self.pos),
            (message_text("player.end"), min(v["r"], self.pos + 60)),
        ]:
            line = strip(f)
            ttk.Label(line, text=label_, width=12).pack(side="left")
            e = ttk.Entry(line)
            e.insert(0, clock(val))
            e.pack(side="left")
            boxes.append(e)

        # Convert the cutting boundaries to seconds and valid the select range.
        def save():
            try:
                # Convert the time mark to seconds.
                def seconds(value):
                    if value == "24:00:00":
                        return 86400
                    t = D.strptime(value, "%H:%M:%S")
                    return t.hour * 3600 + t.minute * 60 + t.second

                a, b = [seconds(x.get()) for x in boxes]
                if not v["l"] <= a < b <= v["r"]:
                    raise ValueError()
            except ValueError:
                return msg.showerror(
                    message_text("player.segment"),
                    message_text("player.enter_hh_mm_ss_within_the_displayed"),
                    parent=w,
                )
            w.destroy()
            end = (
                v["rows"][-1][3]
                if b == v["r"] and v["rows"]
                else offset(v, self.zero + T(seconds=b))
            )
            self.save(v, offset(v, self.zero + T(seconds=a)), end)

        ttk.Button(
            f, text=message_text("player.save_mp_with_audio"), command=save, style="Go.TButton"
        ).pack(pady=10)

    # Unleases the active resources of the backup player.
    def close(self):
        if self.live and self.live.winfo_exists():
            self.live.shutdown()
        self.preview.hide()
        self.mini += 1
        self.thumbjobs.shutdown(wait=False, cancel_futures=True)
        super().close()
        self.player.close()
