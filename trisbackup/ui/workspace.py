# Integrated work space.


import tkinter as tk
import unicodedata
from tkinter import ttk

from trisbackup.messages import message_text
from trisbackup.ui import appearance as appearance_module


# Creates a scattering section and adapts its width.
def scroller(parent, fill=True, fluid=False):
    canvas = tk.Canvas(parent, highlightthickness=0, bd=0, yscrollincrement=1, width=1, height=1)
    sy = ttk.Scrollbar(parent, command=canvas.yview)
    sx = ttk.Scrollbar(parent, orient="horizontal", command=canvas.xview)
    canvas.pack(fill="both", expand=True)
    canvas.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
    body = ttk.Frame(canvas)
    item = canvas.create_window(0, 0, anchor="nw", window=body)

    # Adapts distribution to available space.
    def resize(e=None):
        w, h = canvas.winfo_width(), canvas.winfo_height()
        rw, rh = (w if fluid else body.winfo_reqwidth()), body.winfo_reqheight()
        if w < 5 or h < 5:
            return
        for bar, req, size, side, direction in [
            (sy, rh, h, "right", "y"),
            (sx, rw, w, "bottom", "x"),
        ]:
            if req > size and not bar.winfo_manager():
                bar.pack(side=side, fill=direction, before=canvas)
            elif req <= size and bar.winfo_manager():
                bar.pack_forget()
        canvas.itemconfigure(item, width=max(w, rw), height=h if fill and h > rh else 0)
        canvas.configure(scrollregion=(0, 0, max(w, rw), max(h, rh)))
        if rh <= h:
            canvas.yview_moveto(0)

    canvas.bind("<Configure>", resize)
    body.bind("<Configure>", resize)

    # Watch changes that require an update of work space.
    def watch():
        if not canvas.winfo_ismapped():
            return
        size = body.winfo_reqwidth(), body.winfo_reqheight()
        if size != getattr(canvas, "last50", None):
            resize()
            canvas.last50 = size
        canvas.task50 = canvas.after(250, watch)

    # Adjust your vision as you display them on screen.
    def mapped(e):
        if getattr(canvas, "task50", None):
            canvas.after_cancel(canvas.task50)
        canvas.task50 = canvas.after_idle(watch)

    canvas.bind("<Map>", mapped)
    canvas.scroll50 = canvas
    body.scroll50 = canvas
    return body


# Adjust the place or scale of the time line.
def wheel(e):
    w = e.widget
    if not isinstance(w, tk.Misc) or isinstance(w, ttk.Combobox) or getattr(w, "wheel33", False):
        return
    if isinstance(w, (ttk.Treeview, tk.Text, tk.Listbox)) and w.yview() != (0.0, 1.0):
        return
    while w:
        c = getattr(w, "scroll50", None)
        if c:
            if e.state & 1:
                c.xview_scroll(-1 if e.delta > 0 else 1, "units")
            elif c.yview() != (0.0, 1.0):
                c.yview_scroll(-int(e.delta * 0.55) or (-1 if e.delta > 0 else 1), "units")
            return
        w = w.master


# Keeps a secondary view inside the main window.
class Sheet(tk.Frame):
    # Initialize this object's state and dependencies.
    def __init__(self, parent, **kw):
        app = parent._root()
        self.owner = app
        if not hasattr(app, "sheets50"):
            app.sheets50 = []
        self.previous = app.grab_current()
        self.shell = ttk.Frame(app, padding=12)
        self.shell.inside50 = True
        self.bar = ttk.Frame(self.shell)
        self.bar.pack(fill="x", pady=(0, 8))
        ttk.Button(self.bar, text=message_text("workspace.back"), command=self.cancel).pack(
            side="left"
        )
        self.caption = ttk.Label(self.bar, font=("Segoe UI Semibold", 12))
        self.caption.pack(side="left", padx=14)
        region = ttk.Frame(self.shell)
        region.pack(fill="both", expand=True)
        body = scroller(region)
        super().__init__(body, **kw)
        self.pack(fill="both", expand=True)
        self._close = None
        self._full = False
        self.shell.place(in_=getattr(app, "workspace50", app), x=0, y=0, relwidth=1, relheight=1)
        self.shell.lift()
        app.sheets50.append(self)
        self.bind("<Destroy>", self.cleanup, add="+")
        self.focus_set()

    # Release the panel and restore the status of the window.
    def cleanup(self, e):
        if e.widget == self and self in self.owner.sheets50:
            self.owner.sheets50.remove(self)

    # Release the panel and restore the status of the window.
    def destroy(self):
        if not self.winfo_exists():
            return
        if self._full:
            self.attributes("-fullscreen", False)
        if self in self.owner.sheets50:
            self.owner.sheets50.remove(self)
        super().destroy()
        if self.shell.winfo_exists():
            self.shell.destroy()
        if self.previous and self.previous.winfo_exists():
            self.previous.grab_set()
        elif self.owner.winfo_exists():
            self.owner.focus_set()

    # Cancels action without confirming changes.
    def cancel(self):
        if self._full:
            self.attributes("-fullscreen", False)
        if self._close:
            self._close()
        else:
            self.destroy()

    # Put the panel in front of the other views.
    def lift(self, *a):
        self.shell.lift()

    # Adjust the window operation to the integrated panel.
    def protocol(self, k, fn):
        self._close = fn

    # Build Section Header.
    def title(self, s=None):
        if s is None:
            return self.caption.cget("text")
        self.caption.configure(text=s)

    # Adjust the window operation to the integrated panel.
    def attributes(self, k, *args):
        if k != "-fullscreen":
            return False
        if args:
            self._full = bool(args[0])
            self.owner.attributes(k, self._full)
            if self._full:
                self.bar.pack_forget()
                self.shell.place(in_=self.owner, x=0, y=0, relwidth=1, relheight=1)
            else:
                self.bar.pack(fill="x", before=self.shell.winfo_children()[1])
                self.shell.place(
                    in_=getattr(self.owner, "workspace50", self.owner),
                    x=0,
                    y=0,
                    relwidth=1,
                    relheight=1,
                )
        return self._full

    # Adjust the window operation to the integrated panel.
    def grab_set(self):
        # The Back button also belongs to the form.
        self.shell.grab_set()

    # Adjust the window operation to the integrated panel.
    def grab_release(self):
        self.shell.grab_release()

    # Adjust the window operation to the integrated panel.
    def transient(self, *a):
        return self.owner

    # Adjust the window operation to the integrated panel.
    def geometry(self, *a):
        return ""

    # Adjust the window operation to the integrated panel.
    def minsize(self, *a):
        pass

    # Adjust the window operation to the integrated panel.
    def resizable(self, *a):
        pass

    # Adjust the window operation to the integrated panel.
    def overrideredirect(self):
        return True


# Close the integrated and active panels.
def close_pages(app):
    while app.sheets50:
        w = app.sheets50[-1]
        if app.grab_current() or w._full:
            return False
        w.cancel()
        if w in app.sheets50:
            return False
    return True


# Normalizes text to compare searches.
def norm(s):
    return "".join(
        x for x in unicodedata.normalize("NFD", s.casefold()) if not unicodedata.combining(x)
    )


# Gets an active selection of work space.
def choice(box, title, detail, action, active=False):
    app = box._root()
    bg, card, fg, line, hover, accent, link = appearance_module.palette(app)
    f = tk.Frame(box, bg=accent if active else card, cursor="hand2", takefocus=True, padx=2, pady=2)
    f.pack(fill="x", pady=3, padx=3)
    area = tk.Frame(f, bg=card, padx=13, pady=8)
    area.pack(fill="x")
    a = tk.Label(
        area,
        text=title,
        font=("Segoe UI Semibold", 11),
        anchor="w",
        fg=link if active else fg,
        bg=card,
    )
    a.pack(fill="x")
    b = tk.Label(
        area,
        text=detail,
        font=("Segoe UI", 10),
        justify="left",
        anchor="w",
        fg=fg,
        bg=card,
        wraplength=330,
    )
    b.pack(fill="x", pady=(2, 0))

    # Calculates the useful width of the panel.
    def width(e):
        for label in (a, b):
            label.configure(wraplength=max(130, e.width - 30))

    area.bind("<Configure>", width)
    for w in (f, area, a, b):
        w.keep50 = True
        w.bind("<Button-1>", lambda e: action())
    for ev in ("<Return>", "<space>"):
        f.bind(ev, lambda e: action())
    for ev in ("<Enter>", "<FocusIn>"):
        f.bind(ev, lambda e: f.configure(bg=link))
    for ev in ("<Leave>", "<FocusOut>"):
        f.bind(ev, lambda e: f.configure(bg=accent if active else card))
    return f


from trisbackup.ui import tables as tables_module


# Divide the sorted results into pages.
class Paged(tables_module.Table):
    size = 20

    # Initialize this object's state and dependencies.
    def __init__(self, parent, **kw):
        super().__init__(parent, **kw)
        self.ids = []
        self.index = 0
        self.job50 = None
        self.controls = f = ttk.Frame(parent)
        self.info = ttk.Label(f)
        self.info.pack(side="left")
        self.next50 = ttk.Button(
            f, text=message_text("uploads.next"), command=lambda: self.page(self.index + 1)
        )
        self.next50.pack(side="right")
        self.prev50 = ttk.Button(
            f, text=message_text("uploads.previous"), command=lambda: self.page(self.index - 1)
        )
        self.prev50.pack(side="right", padx=6)
        self.bind("<Control-Next>", lambda e: self.page(self.index + 1))
        self.bind("<Control-Prior>", lambda e: self.page(self.index - 1))

    # Incorporates the line while keeping the order applied.
    def insert(self, *a, **kw):
        iid = super().insert(*a, **kw)
        self.ids.append(iid)
        if not self.job50:
            self.job50 = self.after_idle(self.flush)
        return iid

    # Apply outstanding row changes to the visible page.
    def flush(self):
        self.job50 = None
        self.page(self.index)

    # Retiring only the selected elements of the work space.
    def delete(self, *items):
        if tuple(items) == self.get_children():
            items = self.ids
            self.ids = []
            self.index = 0
        else:
            gone = set(items)
            self.ids = [i for i in self.ids if i not in gone]
        if items:
            super().delete(*items)
        if not self.job50:
            self.job50 = self.after_idle(self.flush)

    # Apply chosen options to work space.
    def apply38(self):
        if self.order is not None:
            self.set_children("", *self.ids)
            super().apply38()
            self.ids = list(self.get_children())
            self.page(0)

    # Displays the elements of the requested page.
    def page(self, i):
        total = len(self.ids)
        pages = max(1, (total + self.size - 1) // self.size)
        self.index = max(0, min(i, pages - 1))
        lo = self.index * self.size
        ids = self.ids[lo : lo + self.size]
        if self.get_children() != tuple(ids):
            lost = set(self.selection()).difference(ids)
            if lost:
                self.selection_remove(*lost)
            self.set_children("", *ids)
            self.yview_moveto(0)
            if ids and not self.selection() and str(self["selectmode"]) == "browse":
                self.selection_set(ids[0])
        if pages > 1:
            if not self.controls.winfo_manager():
                self.controls.pack(side="bottom", fill="x", pady=5, before=self)
            self.info.config(
                text=message_text(
                    "workspace.page_of_of",
                    f"{self.index + 1}",
                    f"{pages}",
                    f"{lo + 1}",
                    f"{lo + len(ids)}",
                    f"{total}",
                )
            )
            self.prev50.state(["!disabled" if lo else "disabled"])
            self.next50.state(["!disabled" if self.index + 1 < pages else "disabled"])
        else:
            self.controls.pack_forget()
        return "break"


# Resolves the destination of the selected operation.
def target(kind, text):
    t = norm(kind + " " + text)
    if message_text("workspace.offline") in t or "conexion" in norm(kind):
        return message_text("backup.accounts_and_cameras")
    if "vms" in t:
        return message_text("activity.vms_imports")
    if any(
        x in t
        for x in (
            message_text("workspace.offline"),
            "camara",
            "onvif",
            "autoriz",
            "credencial",
            "oauth",
            "renovar",
        )
    ):
        return message_text("backup.accounts_and_cameras")
    if message_text("workspace.pending") in t or "tarjeta" in t:
        return message_text("activity.pending_eaf186")
    if any(x in t for x in ("cobertura", "corte", "espacio", "limite", "hueco")):
        return message_text("appearance.overview")
    if (
        any(
            x in t
            for x in (
                message_text("workspace.incomplete_4a6bcf"),
                "recuper",
                message_text("workspace.retry"),
            )
        )
        and message_text("workspace.incomplete") not in t
    ):
        return message_text("synchronization.recovery")
    if "subida" in t or "transfer" in t:
        return message_text("tray.uploads")
    if message_text("workspace.see_backup_details") in t:
        return message_text("backup.log")
    if message_text("workspace.paused") in t:
        return message_text("player.home")
    if "error" in t:
        return message_text("appearance.history")
    if "respaldo" in t or "video" in t:
        return message_text("appearance.library")
    return message_text("player.home")


# Coordinates the search engine, destinations and desk panels.
class Workspace:
    # Initialize this object's state and dependencies.
    def __init__(self, app, book, rail):
        from trisbackup.ui.navigation import listing

        self.app = app
        self.book = book
        self.rail = rail
        self.center = app.center30
        self.routes = {
            (message_text("player.home") if t == message_text("activity.backup") else t): (
                appearance_module.mat.LABELS[t],
                lambda tab=tab: rail.goto(tab),
            )
            for tab, (_, t) in rail.cards.items()
        }
        for k, name, detail in [
            (
                "profiles",
                message_text("backup.accounts_and_cameras"),
                message_text("workspace.connection_onedrive_drive_folders_and_local_vms"),
            ),
            (
                "pending",
                message_text("activity.pending_eaf186"),
                message_text("workspace.import_older_sd_card_recordings"),
            ),
            (
                "options",
                message_text("synchronization.options"),
                message_text("workspace.sync_mode_and_frequency"),
            ),
            (
                "log",
                message_text("backup.log"),
                message_text("workspace.current_sync_details_and_processing_log"),
            ),
        ]:
            self.routes[name] = (detail, lambda k=k: app.section49(k))
        self.routes.update(
            {
                message_text("activity.vms_imports"): (
                    message_text("workspace.check_exported_files_and_their_status"),
                    app.imports49,
                ),
                message_text("center.notifications"): (
                    message_text("workspace.review_issues_and_recent_results"),
                    self.center.open,
                ),
                message_text("navigation.get_started"): (
                    message_text("workspace.set_up_a_backup_with_the_wizard"),
                    app.steps49,
                ),
                message_text("library.all_videos"): (
                    message_text("workspace.find_recordings_by_source_camera_or_date"),
                    lambda: listing(self.center.v.home),
                ),
            }
        )
        self.entry = rail.search
        self.box = ttk.Frame(app, padding=6, relief="solid", borderwidth=1)
        self.query = tk.StringVar(app)
        self.query.trace_add("write", self.suggest)
        self.entry.configure(textvariable=self.query)
        self.entry.bind("<FocusIn>", self.suggest, add="+")
        self.entry.bind("<Button-1>", self.suggest)
        self.entry.bind("<Down>", lambda e: self.move(1))
        self.entry.bind("<Up>", lambda e: self.move(-1))
        self.entry.bind(
            "<Return>", lambda e: self.go(self.results[self.idx]) if self.results else "break"
        )
        self.entry.bind("<Escape>", lambda e: self.dismiss())
        self.entry.bind("<FocusOut>", lambda e: self.box.place_forget(), add="+")
        app.bind("<Control-k>", lambda e: self.focus())
        app.bind("<Button-1>", self.outside, add="+")
        app.bind("<Escape>", self.escape, add="+")
        app.bind_all("<MouseWheel>", wheel, add="+")
        self.idx = 0
        self.results = []

    # Unpack the suggestions after interplay.
    def escape(self, e):
        if self.box.winfo_manager():
            return self.dismiss()
        if self.center.win and self.center.win.winfo_exists():
            self.center.win.destroy()
            return
        if self.app.sheets50 and not self.app.sheets50[-1]._full:
            self.app.sheets50[-1].cancel()

    # Unpack the suggestions after interplay.
    def outside(self, e):
        if e.widget != self.entry and not str(e.widget).startswith(str(self.box) + "."):
            self.box.place_forget()

    # Updating the status when the window gets the focus.
    def focus(self):
        if self.app.grab_current():
            return "break"
        self.entry.focus_set()
        self.entry.selection_range(0, "end")
        self.suggest()
        return "break"

    # Withdraw the visible element and care for the following.
    def dismiss(self):
        self.box.place_forget()
        self.app.focus_set()
        return "break"

    # Retiring selection as per user entry.
    def move(self, n):
        if self.results:
            self.idx = (self.idx + n) % len(self.results)
            self.paint()
        return "break"

    # Search destinations by name and description.
    def suggest(self, *_):
        from trisbackup.localization import translate

        q = norm(self.query.get()).split()
        self.results = [
            k
            for k, (desc, _) in self.routes.items()
            if all(
                t in norm(k + " " + desc + " " + translate(k) + " " + translate(desc)) for t in q
            )
        ]
        self.results.sort(key=lambda k: not all(t in norm(k) for t in q))
        self.idx = 0
        self.paint()

    # Refreshes current data from the on-screen work space.
    def paint(self):
        for w in self.box.winfo_children():
            w.destroy()
        if not self.results:
            ttk.Label(
                self.box, text=message_text("workspace.no_matches_try_camera_or_cloud"), padding=14
            ).pack()
        first = max(0, self.idx - 4)
        for i, k in enumerate(self.results[first : first + 5], first):
            choice(self.box, k, self.routes[k][0], lambda k=k: self.go(k), i == self.idx)
        if self.results:
            ttk.Label(
                self.box,
                text=message_text(
                    "workspace.of_enter_open_esc_close",
                    f"{self.idx + 1}",
                    f"{len(self.results)}",
                    before="  ",
                ),
            ).pack(anchor="w")
        x = min(self.entry.winfo_rootx() - self.app.winfo_rootx(), self.app.winfo_width() - 455)
        self.box.place(x=max(x, 0), y=self.app.top49.winfo_height(), width=450)
        self.box.lift()

    # Moves the view to the select destination.
    def go(self, name):
        self.query.set("")
        self.dismiss()
        self.rail.hint50.place(relx=0.05, rely=0.5, anchor="w")
        if self.center.win and self.center.win.winfo_exists():
            self.center.win.destroy()
        if close_pages(self.app):
            self.routes[name][1]()
        return "break"


# Load available warnings.
def notices(center):
    from trisbackup.localization import notice

    if center.win and center.win.winfo_exists():
        center.win.destroy()
        return
    app = center.app
    if not hasattr(app, "center30"):
        app.center30 = center
    w = center.win = ttk.Frame(app, padding=(14, 14), relief="solid", borderwidth=1)
    w.place(in_=getattr(app, "workspace50", app), relx=1, anchor="ne", width=416, relheight=1)
    w.lift()
    head = ttk.Frame(w)
    head.pack(fill="x")
    ttk.Label(head, text=message_text("center.notifications"), font=("Segoe UI Semibold", 16)).pack(
        side="left"
    )
    ttk.Button(head, text=message_text("workspace.close"), command=w.destroy).pack(side="right")
    center.unread = 0
    center.badge.config(text=message_text("center.notifications"))
    from trisbackup.ui import diagnostics as st

    center.category52 = tk.StringVar(w, value=message_text("workspace.all"))
    bar = ttk.Frame(w)
    bar.pack(fill="x", pady=(10, 0))
    pick52 = ttk.Combobox(
        bar,
        state="readonly",
        textvariable=center.category52,
        values=[message_text("workspace.all"), st.ACTION, st.DONE, st.INFO],
        width=15,
    )
    pick52.pack(side="left")
    counts52 = ttk.Label(bar)
    counts52.pack(side="right")
    center.filter = tk.StringVar(w, value=message_text("workspace.all"))
    pick = ttk.Combobox(
        w,
        textvariable=center.filter,
        state="readonly",
        values=[message_text("workspace.all")] + sorted({k for _, k, _ in center.events}),
    )
    pick.pack(fill="x", pady=10)
    center.body50 = scroller(w, False)

    # Refreshes current data from the on-screen work space.
    def render(*a):
        box = center.body50
        for child in box.winfo_children():
            child.destroy()
        count = 0
        marks = st.marked(center.file.parent)
        cycles = st.cycles(center.file.parent)
        health = getattr(app, "inc51", None)
        issues = (
            {c["name"]: health.cache[c["id"]][1] for c in health.cams if health.cache.get(c["id"])}
            if health
            else {}
        )
        rows = list(st.list54(center.events, marks, cycles, issues))
        counts52.configure(
            text=st.attention_caption(sum(status == st.ACTION for _, status, _ in rows))
        )
        for (t, k, s), status, note in rows:
            if center.category52.get() not in (message_text("workspace.all"), status):
                continue
            if center.filter.get() not in (message_text("workspace.all"), k):
                continue
            dest = target(k, s)
            count += 1
            if k in (message_text("activity.issue"), message_text("activity.coverage")) or (
                k == message_text("accounts.error") and dest == message_text("appearance.history")
            ):
                dest = message_text("appearance.history")
            visit = (
                (lambda t=t, s=s: app.inc51.jump(t, s))
                if dest == message_text("appearance.history") and hasattr(app, "inc51")
                else (lambda d=dest: app.ui50.go(d))
            )
            heading = {
                st.DONE: message_text("workspace.resolved"),
                st.INFO: message_text("workspace.information"),
            }.get(status, status)
            card = choice(
                box,
                notice(heading + "   ·   " + k),
                notice(
                    str(t) + "\n" + st.brief(s) + ("\n" + note if note else "") + "\n→  " + dest
                ),
                visit,
                status == st.ACTION,
            )
            for lab in card.winfo_children()[0].winfo_children():
                lab.configure(wraplength=290)
            if status == st.ACTION or st.token((t, k, s)) in marks:
                # Detects a change in selection and updates its status.
                def change(event=(t, k, s)):
                    try:
                        st.toggle(center.file.parent, event)
                    except OSError:
                        from tkinter import messagebox

                        messagebox.showerror(
                            message_text("center.notifications"),
                            message_text("workspace.could_not_save_notification_status"),
                        )
                        return
                    render()

                ttk.Button(
                    card,
                    text=message_text("workspace.mark_resolved")
                    if status == st.ACTION
                    else message_text("workspace.undo"),
                    command=change,
                ).pack(anchor="e", padx=6, pady=4)
        if not count:
            ttk.Label(
                box, text=message_text("workspace.no_notifications_in_this_category"), padding=12
            ).pack()
        box.scroll50.yview_moveto(0)

    center.render = render
    pick52.bind("<<ComboboxSelected>>", render)
    pick.bind("<<ComboboxSelected>>", render)
    render()
    return w


# Identifies the cameras with no connection.
def disconnected(value):
    return value.endswith(message_text("connection.offline")) or value in (
        message_text("connection.another_camera"),
        message_text("connection.no_vpn_route"),
    )


# Displays account cards and cameras with actions by selection.
class Profiles:
    # Initialize this object's state and dependencies.
    def __init__(self, app, book, mon, cams, accounts, ct, at, check):
        self.app = app
        self.mon = mon
        self.cams = cams
        self.ct = ct
        self.at = at
        self.check = check
        self.hosts = {}
        self.cache = {}
        self.wait = set()
        self.alert = ""
        self.first = True
        for table in [at, ct]:
            table.pack_forget()
            for child in table.master.winfo_children():
                if isinstance(child, ttk.Scrollbar):
                    child.pack_forget()
            box = self.hosts[table] = ttk.Frame(table.master)
            box.pack(fill="x")
        self.warn = bar = tk.Frame(app, bg="#83233a", padx=14, pady=4)
        self.text = tk.Label(
            bar, fg="white", bg="#83233a", font=("Segoe UI Semibold", 10), anchor="w"
        )
        self.retry = tk.Button(
            bar,
            text=message_text("tray.try_reconnecting"),
            bg="#ffe7ea",
            fg="#70142b",
            activebackground="white",
            activeforeground="#70142b",
            font=("Segoe UI Semibold", 10),
            relief="flat",
            bd=0,
            padx=12,
            pady=5,
            cursor="hand2",
            command=self.reconnect,
        )
        for w in (bar, self.text, self.retry):
            w.keep50 = True
        self.retry.pack(side="right")
        self.text.pack(side="left", fill="x", expand=True)
        self.book = book
        self.text.config(cursor="hand2")
        self.text.bind(
            "<Button-1>", lambda e: app.ui50.go(message_text("backup.accounts_and_cameras"))
        )

    # Requests another login attempt for the select camera.
    def reconnect(self):
        if self.wait:
            return
        self.wait = {self.mon.key(c) for c in self.cams if disconnected(self.mon.label(c))}
        if not self.wait:
            return
        self.retry.config(state="disabled", text=message_text("connection.checking"))
        for k in self.wait:
            self.mon.retry.add(k)
        self.check(True)

    # Updating visible data from work space.
    def update(self):
        lost = [c for c in self.cams if disconnected(self.mon.label(c))]
        if self.wait:
            self.wait.intersection_update(self.mon.active | self.mon.retry)
            if not self.wait:
                self.retry.config(state="normal", text=message_text("tray.try_reconnecting"))
                self.app.center30.add(
                    message_text("profiles.connection_d70cf0"),
                    message_text("workspace.still_disconnected_from", after=" ")
                    + ", ".join(c["name"] for c in lost)
                    + message_text("workspace.check_the_camera_s_power_and_network")
                    if lost
                    else message_text("diagnostics.camera_connection_restored"),
                )
        if not self.wait:
            self.alert = (
                ", ".join(c["name"] for c in lost)
                if len(lost) < 3
                else str(len(lost)) + message_text("navigation.cameras", before=" ")
            )
        if self.alert or self.wait:
            if not self.warn.winfo_manager():
                self.warn.pack(fill="x", before=self.book)
            self.text.config(
                text=message_text("workspace.checking_connection")
                if self.wait
                else message_text("workspace.offline_2ce1d4", after="   ")
                + self.alert[:46]
                + message_text("workspace.check_cameras", before="     ")
            )
        else:
            self.warn.pack_forget()
        self.draw()

    # Redraw the control using the current layout and theme.
    def draw(self):
        for t, host in self.hosts.items():
            rows = [(i, list(map(str, t.item(i, "values")))) for i in t.get_children()]
            key = (rows, t.selection(), appearance_module.palette(self.app))
            if self.cache.get(t) == key:
                continue
            self.cache[t] = key
            for widget in host.winfo_children():
                widget.destroy()
            if not rows:
                ttk.Label(
                    host,
                    text=message_text("workspace.add_a_camera_to_select_a_recording")
                    if t == self.ct
                    else message_text("workspace.link_your_first_account_to_store_videos"),
                    padding=12,
                ).pack(anchor="w")
            for i, vals in rows:
                selected = i in t.selection()
                if t == self.ct:
                    name, conn, vms, src, dest, block, folder = vals
                    title = ("●  " if disconnected(conn) else "") + name + "    ·    " + conn
                    desc = message_text(
                        "workspace.vms_videos_of",
                        f"{src}",
                        f"{vms}",
                        f"{block}",
                        f"{dest}",
                        f"{folder}",
                    )
                else:
                    service, name, unit, days, gb, count, access = vals
                    title = service + "    ·    " + name
                    desc = message_text(
                        "workspace.access_retention_storage_cameras",
                        f"{unit}",
                        f"{access}",
                        f"{days}",
                        f"{gb}",
                        f"{count}",
                    )

                # Gets an active selection of work space.
                def select(i=i, t=t):
                    if i in t.selection():
                        t.event_generate("<<Edit50>>")
                    else:
                        t.selection_set(i)
                        self.draw()

                card = choice(host, ("✓   " if selected else "") + title, desc, select, selected)
                if t == self.ct and disconnected(conn):
                    card.winfo_children()[0].winfo_children()[0].config(
                        fg="#ff879b" if self.app.center30.dark else "#ae1538"
                    )


# Show the current selection's summary.
def show_summary(view):
    app = view.app
    for t, box in [(view.table, view.camera_cards), (view.cloud, view.account_cards)]:
        t.master.pack_forget()
        for w in box.winfo_children():
            w.destroy()

    # Refreshes an account or camera as a card.
    def profile(a):
        t = app.profiles50.at
        if t.exists(a["id"]):
            t.selection_set(a["id"])
            app.profiles50.draw()
        app.ui50.go(message_text("backup.accounts_and_cameras"))

    for name, account, last, ratio, old, other, total in view.summary50:
        choice(
            view.camera_cards,
            message_text("workspace.in_the_cloud", f"{name}", f"{total}"),
            message_text(
                "workspace.last_local_segment_current_profile_batches_other",
                f"{account}",
                f"{last}",
                f"{ratio}",
                f"{old}",
                f"{other}",
            ),
            lambda: app.ui50.go(message_text("appearance.library")),
        )
    for fields, a in view.balance50:
        service, name, amount, limit, term, free, date = fields
        choice(
            view.account_cards,
            f"{service}    ·    {name}    ›",
            message_text(
                "workspace.in_backups_free_space_checked",
                f"{amount}",
                f"{limit}",
                f"{term}",
                f"{free}",
                f"{date}",
            ),
            lambda a=a: profile(a),
        )
