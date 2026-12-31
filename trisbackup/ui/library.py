# Display cloud accounts, camera storage and previews.
import queue
import threading
import tkinter as tk
from tkinter import messagebox as msg
from tkinter import ttk

import win32crypt

from trisbackup.backup.engine import key, require
from trisbackup.cloud import catalog as lib
from trisbackup.cloud import folders
from trisbackup.cloud import origin as sources
from trisbackup.cloud.accounts import CloudAccount
from trisbackup.cloud.maintenance import CameraFolder
from trisbackup.messages import message_text
from trisbackup.playback import multimedia as multimedia_module
from trisbackup.ui import workspace as desk
from trisbackup.ui.panel import navy, strip
from trisbackup.ui.styles import quota


# Check the space used and available.
def space(n):
    if n is None:
        return "—"
    return (
        (f"{n / 1e9:,.2f} GB" if n >= 10**9 else f"{n / 1e6:,.1f} MB")
        .replace(",", " ")
        .replace(".", ",")
    )


# Creates an action from the card.
def action(f, name, cmd, main=False):
    x = tk.Button(
        f,
        text=name,
        command=cmd,
        bg="#006d72" if main else "#d8e7ed",
        fg="white" if main else "#154162",
        activebackground="#bee6f7",
        font=("Segoe UI Semibold", 10),
        bd=0,
        padx=14,
        pady=7,
        cursor="hand2",
    )
    x.pack(side="left", padx=(0, 7))
    return x


# Group each verified pair by account and stable profile suffix, never by display name.
def camera_groups(records, accounts):
    groups = {}
    seen = set()
    for video in sorted(records, key=lambda item: item["b"], reverse=True):
        aid = video["aid"]
        path = video["ob"]["files"][0]["path"]
        match = lib.PAT.fullmatch(path)
        if aid not in accounts or not match or (aid, path) in seen:
            continue
        seen.add((aid, path))
        directory = path.rsplit("/", 2)[0]
        groups.setdefault((aid, match[4]), {}).setdefault(directory, []).append(video)
    return groups


# Sum both the video and its movement index, including all historical folders.
def usage(videos):
    return sum(f["size"] for video in videos for f in video["ob"]["files"])


# Present camera rows and previews for the selected cloud accounts.
class Home:
    # Initialize this object's state and dependencies.
    def __init__(self, viewer):
        self.viewer = viewer
        self.view = viewer.view
        self.jobs = queue.Queue()
        self.running = False
        self.shots = set()
        self.cleaning = False
        self.attempted = set()
        self.cards = {}
        self.choices = {}
        self.auto = None
        self.base = self.view.base
        self.photos = {}
        self.progress = {}
        self.page = tk.Frame(viewer.book, bg="#edf3f6")
        viewer.book.insert(0, self.page, text=message_text("appearance.library"))
        f = tk.Frame(self.page, bg="#edf3f6")
        f.pack(fill="x", padx=20, pady=(14, 9))
        tk.Label(
            f,
            text=message_text("appearance.library"),
            font=("Segoe UI Semibold", 19),
            bg="#edf3f6",
            fg=navy,
        ).pack(side="left", padx=(0, 20))
        self.filter = ttk.Combobox(f, state="readonly", width=24)
        self.filter.pack(side="left", padx=(0, 10))
        self.filter.bind("<<ComboboxSelected>>", lambda e: self.draw())
        from trisbackup.ui.navigation import listing

        action(f, message_text("library.all_videos"), lambda: listing(self))
        self.refreshbtn = action(f, message_text("library.refresh_cloud"), self.update, True)
        action(f, message_text("library.cache"), self.settings)
        action(f, message_text("library.live"), viewer.direct)
        self.status = tk.Label(
            self.page,
            text=message_text("library.choose_a_camera_and_account_to_browse"),
            bg="#edf3f6",
            fg="#425e73",
            anchor="w",
        )
        self.status.pack(fill="x", padx=21, pady=(0, 8))
        box = tk.Frame(self.page)
        box.pack(fill="both", expand=True)
        self.canvas = c = tk.Canvas(box, bg="#edf3f6", highlightthickness=0)
        scr = ttk.Scrollbar(box, command=c.yview)
        c.config(yscrollcommand=scr.set)
        c.pack(fill="both", expand=True)
        self.content = tk.Frame(c, bg="#edf3f6")
        wid = c.create_window(0, 0, anchor="nw", window=self.content)

        # Adapts distribution to available space.
        def fit(e):
            w, h = self.content.winfo_reqwidth(), self.content.winfo_reqheight()
            c.configure(
                scrollregion=(0, 0, max(1, c.winfo_width()), max(h, c.winfo_height())),
                yscrollincrement=1,
            )
            if h <= c.winfo_height():
                c.yview_moveto(0)
                scr.pack_forget()
            elif not scr.winfo_manager():
                scr.pack(side="right", fill="y", before=c)

        self.content.bind("<Configure>", fit)
        c.bind("<Configure>", lambda e: (c.itemconfig(wid, width=e.width), fit(e)))
        self.page.scroll50 = c
        self.view.app.after(150, self.poll)
        self.view.app.after(400, self.draw)
        viewer.book.bind(
            "<<NotebookTabChanged>>",
            lambda e: self.draw() if viewer.book.select() == str(self.page) else None,
            add="+",
        )

    # The library's view with available information.
    def show(self, text):
        self.status.configure(text=text)

    # Gets the library's active selection.
    def selected(self):
        return [
            a
            for a in self.view.accounts
            if self.filter.get() in (message_text("library.all_accounts"), "", sources.label(a))
        ]

    # Updating the library's visible data.
    def update(self, all_accounts=False):
        if self.running:
            return
        accounts = list(self.view.accounts) if all_accounts else self.selected()
        if not accounts:
            self.show(message_text("library.link_an_account_under_sync"))
            return
        self.running = True
        self.refreshbtn.config(state="disabled")
        self.show(message_text("library.reading_catalogs_for_the_selected_accounts"))

        # Runs the library operation and communicates the result.
        def run():
            msgs = []
            for a in accounts:
                if self.viewer.stop.is_set():
                    return
                try:
                    r = CloudAccount(self.base, a, self.view.rc, self.viewer.stop.is_set)
                    ob = lib.rebuild(
                        self.base,
                        r,
                        lambda text: self.jobs.put(("msg", a["alias"] + "   ·   " + text)),
                    )
                    msgs.append(
                        message_text(
                            "library.videos_incomplete",
                            f"{a['alias']}",
                            f"{len(ob['entries'])}",
                            f"{len(ob['missing'])}",
                        )
                    )
                except Exception:
                    msgs.append(
                        a["alias"]
                        + message_text(
                            "library.check_failed_keeping_the_previous_catalog", before=" "
                        )
                    )
            self.jobs.put(("ready", "     /     ".join(msgs)))

        threading.Thread(target=run, daemon=True).start()

    # Open the library settings.
    def settings(self):
        cache = self.viewer.player.cache
        w = desk.Sheet(self.page)
        w.title(message_text("library.video_cache"))
        w.transient(self.view.app)
        w.grab_set()
        f = ttk.Frame(w, padding=20)
        f.pack()
        ttk.Label(
            f, text=message_text("library.playback_cache"), font=("Segoe UI Semibold", 15)
        ).pack(anchor="w")
        used = ttk.Label(
            f, text=space(cache.size()) + message_text("library.on_this_computer", before=" ")
        )
        used.pack(anchor="w", pady=8)
        val = tk.StringVar(value=str(cache.limit))
        line = strip(f)
        ttk.Label(line, text=message_text("library.limit_in_mib", after="   ")).pack(side="left")
        ttk.Entry(line, textvariable=val, width=9).pack(side="left")
        ttk.Label(
            f,
            text=message_text("library.disables_video_storage_on_disk_the_cache"),
            wraplength=395,
        ).pack(pady=10)

        # Norma the contents before showing them.
        def clean(clear=False):
            if self.cleaning:
                return
            try:
                mb = int(val.get()) if not clear else cache.limit
                if not 0 <= mb <= 102400:
                    raise ValueError()
            except ValueError:
                return msg.showerror(
                    message_text("library.cache"),
                    message_text("library.enter_a_whole_number_from_to"),
                    parent=w,
                )
            self.cleaning = True
            w.destroy()
            self.show(message_text("library.refreshing_cache"))

            # Runs the library operation and communicates the result.
            def run():
                try:
                    if clear:
                        cache.trim(clear=True)
                    else:
                        cache.set(mb)
                    text = (
                        message_text("library.cache_updated", after="   ")
                        + space(cache.size())
                        + message_text("library.on_disk", before=" ")
                    )
                except Exception:
                    text = message_text("library.could_not_refresh_cache")
                self.jobs.put(("clean", text))

            threading.Thread(target=run, daemon=True).start()

        # Save the cache limit without emptying available blocks.
        def save():
            clean()

        # Clean up library data that no longer corresponds.
        def clear():
            clean(True)

        line = strip(f)
        action(line, message_text("library.save"), save, True)
        action(line, message_text("library.clear_cache"), clear)

    # Redraw the control using the current layout and theme.
    def draw(self):
        options = [message_text("library.all_accounts")] + [
            sources.label(a) for a in self.view.accounts
        ]
        self.filter["values"] = options
        if self.filter.get() not in options:
            self.filter.current(0)
        for widget in self.content.winfo_children():
            widget.destroy()
        self.photos = {}
        f = tk.Frame(self.content, bg="#edf3f6")
        f.pack(fill="x", padx=14)
        filtered = self.selected()
        for col in range(min(len(filtered), 2)):
            f.columnconfigure(col, weight=1, uniform="service")
        for i, a in enumerate(filtered):
            o = lib.read(lib.folder(self.base, a) / "index.json")
            total = o.get("total")
            free = o.get("free")
            occupied = total - free if total and free is not None else o.get("used")
            quota(
                f,
                sources.label(a),
                a["provider"],
                space(occupied) if o else None,
                space(free),
                space(o.get("app")),
                len(o.get("entries", [])),
                o.get("when", ""),
                100 * occupied / total if total and occupied else 0,
                i,
            )
        section = tk.Frame(self.content, bg="#edf3f6")
        section.pack(fill="x", padx=20, pady=(10, 0))
        tk.Label(
            section,
            text=message_text("administration.recordings"),
            font=("Segoe UI Semibold", 14),
            fg="#19394c",
            bg="#edf3f6",
        ).pack(side="left")
        grid = tk.Frame(self.content, bg="#edf3f6")
        grid.pack(fill="x", padx=14, pady=6)
        grid.columnconfigure(0, weight=1)
        accounts = {a["id"]: a for a in filtered}
        groups = camera_groups(getattr(self.viewer, "library", []), accounts)
        totals = {aid: 0 for aid in accounts}
        for (aid, profile), directories in groups.items():
            totals[aid] += sum(usage(items) for items in directories.values())
        tk.Label(
            section,
            text=message_text("library.camera_count", str(len(groups))),
            fg="#46677a",
            bg="#edf3f6",
        ).pack(side="right")
        self.cards = {}
        self.sources = {}
        for i, (ident, directories) in enumerate(sorted(groups.items())):
            aid, profile = ident
            account = accounts[aid]
            directory = self.choices.get(ident)
            if directory not in directories:
                directory = next(iter(directories))
            videos = directories[directory]
            v = videos[0]
            name = v["camera"]
            scope = CameraFolder(
                aid,
                profile,
                name,
                directory,
                frozenset(x["ob"]["files"][0]["path"] for x in videos),
            )
            row = ttk.Frame(grid, padding=12, style="Card49.TFrame")
            row.grid(row=i, column=0, padx=6, pady=5, sticky="ew")
            row.columnconfigure(1, weight=1)
            thumb = tk.Canvas(
                row, height=144, width=256, bg="#0b2336", highlightthickness=0, cursor="hand2"
            )
            thumb.grid(row=0, column=0, padx=(0, 16))
            thumb.create_text(
                128,
                55,
                text="▶   " + v["b"].strftime("%H:%M"),
                fill="white",
                font=("Segoe UI Semibold", 17),
            )
            thumb.create_text(
                128,
                94,
                text=v["b"].strftime("%d/%m/%Y"),
                fill="#a9dbf3",
                font=("Segoe UI", 11),
            )
            thumb.bind("<Button-1>", lambda e, v=v: self.play(v))
            self.cards[self.uid(v)] = v
            self.photos[self.uid(v)] = thumb
            self.paint(v)
            body = ttk.Frame(row, style="Card49.TFrame")
            body.grid(row=0, column=1, sticky="ew")
            header = ttk.Frame(body, style="Card49.TFrame")
            header.pack(fill="x")
            total = sum(usage(items) for items in directories.values())
            share = round(100 * total / max(1, totals[aid]), 1)
            ttk.Label(header, text=space(total), style="Title49.TLabel").pack(side="right")
            ttk.Label(header, text=name, style="Title49.TLabel").pack(side="left")
            count = sum(map(len, directories.values()))
            info = (
                message_text("library.single_share", str(share))
                if count == 1
                else message_text("library.storage_share", str(count), str(share))
            )
            details = ttk.Frame(body, style="Card49.TFrame")
            details.pack(fill="x", pady=(2, 6))
            ttk.Label(details, text=sources.label(account), style="Sub49.TLabel").pack(side="left")
            ttk.Label(details, text=info, style="Sub49.TLabel").pack(side="right")
            ttk.Progressbar(
                body, value=share, maximum=100, style="Space.Horizontal.TProgressbar"
            ).pack(fill="x")
            if len(directories) > 1:
                picker = ttk.Combobox(
                    body,
                    state="readonly",
                    values=[
                        d.split("/", 1)[1] + "   ·   " + space(usage(items))
                        for d, items in directories.items()
                    ],
                )
                self.sources[ident] = picker
                picker.current(list(directories).index(directory))
                picker.pack(fill="x", pady=(8, 0))

                # Use the selected index so translated labels cannot alter a path.
                def choose(event, key=ident, paths=tuple(directories)):
                    self.choices[key] = paths[event.widget.current()]
                    self.draw()

                picker.bind("<<ComboboxSelected>>", choose)
            else:
                ttk.Label(body, text=directory.split("/", 1)[1], style="Sub49.TLabel").pack(
                    anchor="w", pady=(5, 0)
                )
            controls = ttk.Frame(body, style="Card49.TFrame")
            controls.pack(fill="x", pady=(8, 0))
            commands = [
                (message_text("library.play"), lambda v=v: self.play(v)),
                (message_text("library.refresh_snapshot"), lambda v=v: self.shot(v)),
                (
                    message_text("folders.cloud_folder"),
                    lambda a=account, s=scope: folders.launch(
                        self.folder_window,
                        self.base,
                        self.view.rc,
                        a,
                        s.directory.split("/", 1)[1],
                        s.name,
                    ),
                ),
                (message_text("library.empty"), lambda s=scope: self.manage_folder(s)),
            ]
            for n, (caption, command) in enumerate(commands):
                btn = ttk.Button(
                    controls,
                    text=caption,
                    command=command,
                    style="Danger.TButton" if n == 3 else "Go.TButton" if n == 0 else "TButton",
                )
                btn.grid(row=0, column=n, padx=(0, 5), pady=2, sticky="ew")
                if n >= 2 and not scope.contains(v["ob"]["files"][0]["path"]):
                    btn.state(["disabled"])

            # Stack the preview and wrap actions on narrower displays.
            def fit(event, preview=thumb, content=body, buttons=controls):
                stacked = event.width < 280 + 540 * getattr(self.view.app, "factor30", 1)
                preview.grid_configure(
                    columnspan=2 if stacked else 1, padx=0 if stacked else (0, 16)
                )
                content.grid_configure(
                    row=int(stacked), column=int(not stacked), columnspan=2 if stacked else 1
                )
                children = buttons.winfo_children()
                width = event.width - (30 if stacked else 300)
                columns = 4 if sum(b.winfo_reqwidth() + 5 for b in children) < width else 2
                for i, child in enumerate(children):
                    child.grid_configure(row=i // columns, column=i % columns)

            row.bind("<Configure>", fit)
        if self.auto:
            self.view.app.after_cancel(self.auto)
        self.auto = self.view.app.after(650, self.next_shot)
        if not groups:
            tk.Label(
                grid,
                text=message_text("library.refresh_the_cloud_library_or_add_a"),
                bg="#edf3f6",
                fg=navy,
            ).grid(row=0, column=0, columnspan=1, pady=25)

    # Choose the following miniature to be requested.
    def next_shot(self):
        self.auto = None
        if (
            self.viewer.stop.is_set()
            or self.viewer.book.select() != str(self.page)
            or self.running
            or self.shots
        ):
            return
        for k, v in self.cards.items():
            if k not in self.attempted and not hasattr(self.photos[k], "img"):
                self.attempted.add(k)
                self.shot(v, True)
                break

    # Identifies an account and camera card.
    def uid(self, v):
        return key(str(sources.cachekey(v)))

    # Refreshes the current data from the online library.
    def paint(self, v):
        k = self.uid(v)
        p = self.base / "thumbnails" / (k + ".bin")
        if k not in self.photos or not p.exists():
            return
        try:
            c = self.photos[k]
            buf = win32crypt.CryptUnprotectData(p.read_bytes(), k.encode(), None, None, 1)[1]
            c.img = tk.PhotoImage(data=b"P6\n256 144\n255\n" + buf, format="PPM")
            c.delete("all")
            c.create_image(max(128, c.winfo_width() // 2), 72, image=c.img, tags="photo")
            c.create_rectangle(7, 109, 158, 136, fill="#10283e", outline="")
            c.create_text(
                15,
                122,
                text=v["b"].strftime("▶   %d/%m   %H:%M"),
                anchor="w",
                fill="white",
                font=("Segoe UI Semibold", 10),
            )
        except Exception:
            pass

    # Gets a miniature from the video.
    def shot(self, v, auto=False):
        k = self.uid(v)
        if k in self.shots:
            return
        self.shots.add(k)
        if not auto:
            self.show(message_text("library.preparing_thumbnail", after=" ") + v["origin"])

        # A backrunner with the library's work.
        def job():
            try:
                p = self.viewer.player.prepare(v).url
                buf = multimedia_module.thumbnail(p, 0)
                require(len(buf) == 27648, message_text("library.incomplete_thumbnail"))

                lines = [
                    b"".join(buf[j : j + 3] * 2 for j in range(i, i + 384, 3)) * 2
                    for i in range(0, len(buf), 384)
                ]
                path = self.base / "thumbnails" / (k + ".bin")
                path.parent.mkdir(exist_ok=True)
                path.write_bytes(
                    win32crypt.CryptProtectData(b"".join(lines), None, k.encode(), None, None, 1)
                )
                self.jobs.put(("shot", (v, auto)))
            except Exception:
                self.jobs.put(("failed", (v, auto)))

        threading.Thread(target=job, daemon=True).start()

    # Replay select backup.
    def play(self, v):
        e = self.viewer
        if e.busy:
            self.show(message_text("library.wait_for_the_current_read_to_finish"))
            return
        e.halt()
        e.account.set(v["origin"])
        e.camera.set(v["name"])
        e.second.set(message_text("player.one_camera"))
        e.more = ["", ""]
        e.skip_tab = True
        e.book.select(e.page)
        e.select_source(v)
        e.choose(
            v["b"].date(),
            (v["b"] - v["b"].replace(hour=0, minute=0, second=0, microsecond=0)).total_seconds(),
            True,
        )

    # Processes available results without blocking the interface.
    def poll(self):
        while not self.jobs.empty():
            k, x = self.jobs.get()
            if k == "msg":
                self.show(x)
            elif k == "clean":
                self.cleaning = False
                self.show(x)
            elif k == "ready":
                if hasattr(self.viewer, "center"):
                    if message_text("library.failed") in x or x != getattr(
                        self, "last_summary38", None
                    ):
                        self.viewer.center.add(
                            message_text("accounts.error")
                            if message_text("library.failed") in x
                            else message_text("activity.backup"),
                            x,
                        )
                    self.last_summary38 = x
                    self.viewer.center.check()
                self.running = False
                self.attempted.clear()
                self.refreshbtn.config(state="normal")
                self.show(x)
                self.viewer.refresh()
            elif k in ("shot", "failed"):
                v, auto = x
                self.shots.discard(self.uid(v))
                self.paint(v)
                if not auto:
                    self.show(
                        message_text("library.thumbnail_updated")
                        if k == "shot"
                        else message_text("library.could_not_load_thumbnail")
                    )
                if self.auto:
                    self.view.app.after_cancel(self.auto)
                self.auto = self.view.app.after(400, self.next_shot)
        self.view.app.after(150, self.poll)
