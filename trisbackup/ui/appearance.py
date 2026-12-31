# Draw the navigation rail, color palette and application header.

import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageDraw

from trisbackup.messages import message_text
from trisbackup.ui import components as mat
from trisbackup.version import VERSION

ACC = {
    message_text("center.blue"): "#385bea",
    message_text("center.jade"): "#007969",
    message_text("center.purple"): "#7442cf",
}
TINT = {
    message_text("center.blue"): "#94bcff",
    message_text("center.jade"): "#61e2bd",
    message_text("center.purple"): "#c8a3ff",
}
PAPER = {
    message_text("center.light"): ("#f3f6fc", "#ffffff", "#172139", "#e4eaf6", "#d7e2f7"),
    message_text("center.dark"): ("#101622", "#192334", "#eff4ff", "#222f46", "#324261"),
    message_text("center.black"): ("#000000", "#101217", "#f5f7ff", "#1b1e26", "#2c3140"),
    message_text("appearance.graphite"): ("#1b1b20", "#27282f", "#f5f3ff", "#33343d", "#464754"),
}


# Apply the colors of the selected theme.
def palette(app):
    c = app.center30
    return (*PAPER[c.theme], ACC[c.accent], TINT[c.accent] if c.dark else ACC[c.accent])


# Build an icon with an appropriate visual status.
def logo(parent):
    box = tk.Frame(parent, bg="#10182e")
    box.pack(fill="x", padx=12, pady=(13, 9))
    c = tk.Canvas(box, width=36, height=38, bg="#10182e", highlightthickness=0)
    c.pack(side="left")
    im = Image.new("RGBA", (144, 144))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((4, 4, 140, 140), radius=38, fill="#4368ff")
    for i, col in enumerate(("#b9d6ff", "#ffffff", "#83f3f2")):
        x = 32 + 29 * i
        y = 55 - 10 * i
        d.rounded_rectangle((x, y, x + 20, y + 53), radius=8, fill=col)
    c.icon = mat.image(im, 35, 35)
    c.create_image(18, 19, image=c.icon)
    tk.Label(
        box,
        text=message_text("identity.tris_backup"),
        fg="white",
        bg="#10182e",
        font=("Segoe UI Semibold", 14),
    ).pack(side="left", padx=(7, 4))
    tk.Label(box, text=VERSION, fg="#9ab8ff", bg="#10182e", font=("Segoe UI Semibold", 9)).pack(
        side="left"
    )
    return box


# Draw the side navigation and highlight the current selection.
class Rail(mat.Rail):
    # Initialize this object's state and dependencies.
    def __init__(self, app, book, rail):
        self.app = app
        self.book = book
        self.rail = rail
        self.cards = {}
        self.last = None
        self.hover = None
        self.anim = None
        self.scale = app.factor30
        self.compact = False
        self.bg = "#10182e"
        self.width = round(218 * self.scale)
        rail.config(width=self.width, bg=self.bg)
        rail.pack_propagate(False)
        self.logo = logo(rail)
        self.groups = []
        tabs = {book.tab(t, "text"): t for t in book.tabs()}
        self.crumb = tk.Label(
            app.top49, font=("Segoe UI Semibold", 15), bg=self.bg, fg="white", anchor="w"
        )
        self.toggle = tk.Button(
            app.top49,
            text="☰",
            bg=self.bg,
            fg="#bcd0f5",
            activebackground="#253250",
            activeforeground="white",
            bd=0,
            padx=12,
            pady=5,
            command=self.fold,
            font=("Segoe UI Symbol", 14),
            cursor="hand2",
        )
        first = app.top49.pack_slaves()[0]
        self.toggle.pack(side="left", before=first, pady=6)
        self.crumb.pack(side="left", before=first, padx=(0, 16))
        groups = [
            (
                message_text("appearance.workspace"),
                [
                    message_text("activity.backup"),
                    message_text("appearance.library"),
                    message_text("calendar.playback"),
                ],
            ),
            (
                message_text("appearance.activity"),
                [
                    message_text("tray.uploads"),
                    message_text("appearance.overview"),
                    message_text("appearance.history"),
                ],
            ),
            (
                message_text("appearance.system"),
                [
                    message_text("synchronization.recovery"),
                    message_text("synchronization.settings"),
                ],
            ),
        ]
        for heading, names in groups:
            sep = tk.Label(
                rail,
                bg=self.bg,
                fg="#94a6c8",
                font=("Segoe UI Semibold", 8),
                text=heading,
                anchor="w",
            )
            sep.pack(fill="x", padx=18, pady=(10, 3))
            self.groups.append((sep, heading))
            for title in names:
                if title not in tabs:
                    continue
                tab = tabs[title]
                c = tk.Canvas(
                    rail,
                    highlightthickness=0,
                    cursor="hand2",
                    height=round(46 * self.scale),
                    takefocus=True,
                )
                c.pack(fill="x", padx=8, pady=1)
                self.cards[tab] = (c, title)
                c.bind("<Configure>", lambda e, t=tab: self.draw(t))
                c.bind("<Enter>", lambda e, t=tab: self.over(t))
                c.bind("<Leave>", lambda e: self.over(None))
                for key in ("<Button-1>", "<Return>", "<space>"):
                    c.bind(key, lambda e, t=tab: self.goto(t))
                if tab == str(app.uploads.page):
                    app.uploads.attach(c)
                app.bind(
                    "<Control-Key-" + str(len(self.cards)) + ">", lambda e, t=tab: self.goto(t)
                )
        app.bind("<Control-b>", lambda e: self.fold())
        book.bind("<<NotebookTabChanged>>", self.select, add="+")
        self.palette(app.center30.dark)
        self.search = ttk.Entry(app.top49, width=18)
        self.search.pack(side="left", before=first, padx=4)
        self.hint50 = ttk.Label(
            self.search,
            text=message_text("appearance.search_ctrl_k"),
            style="Sub49.TLabel",
            cursor="xterm",
        )
        self.hint50.place(relx=0.05, rely=0.5, anchor="w")
        self.hint50.bind("<Button-1>", lambda e: self.search.focus_set())
        self.search.bind("<FocusIn>", lambda e: self.hint50.place_forget(), add="+")
        self.search.bind(
            "<FocusOut>",
            lambda e: (
                self.hint50.place(relx=0.05, rely=0.5, anchor="w")
                if not self.search.get()
                else None
            ),
        )
        app.bind("<Configure>", self.resize, add="+")

    # Open the chosen section at the side bar.
    def goto(self, t):
        from trisbackup.ui import workspace as workspace_module

        if not workspace_module.close_pages(self.app):
            return
        if self.cards[t][1] == message_text("activity.backup"):
            self.app.home28()
        else:
            self.book.select(t)

    # Adapts distribution to available space.
    def resize(self, e):
        if e.widget != self.app:
            return
        small = e.width < 1060 * self.scale
        self.search.configure(width=14 if small else 22)
        if (
            e.height > 300
            and not getattr(self, "manual", False)
            and self.compact != (e.height < 693 * self.scale or e.width < 1030 * self.scale)
        ):
            self.fold(False)

    # Alterates the width of the navigation bar.
    def fold(self, manual=True):
        self.manual = manual
        self.compact = not self.compact
        self.rail.configure(width=round(68 * self.scale) if self.compact else self.width)
        for i, label in enumerate(self.logo.winfo_children()[1:]):
            if self.compact:
                label.pack_forget()
            else:
                label.pack(side="left", padx=(7, 4) if i == 0 else 0)
        for label, title in self.groups:
            label.config(text="—" if self.compact else title)
        for x in self.rail.winfo_children():
            if isinstance(x, (tk.Button, ttk.Button)):
                if not hasattr(x, "long49"):
                    x.long49 = x.cget("text")
                x.config(text=("?" if "pasos" in x.long49 else "⏻") if self.compact else x.long49)
        for t in self.cards:
            self.draw(t)

    # Apply the colors of the selected theme.
    def palette(self, dark):
        self.dark = dark
        for t in self.cards:
            self.draw(t)

    # Redraw the control using the current layout and theme.
    def draw(self, t, phase=1):
        if not self.book.winfo_exists():
            return
        c, title = self.cards[t]
        s = self.scale
        on = self.book.select() == t
        if not c.winfo_exists():
            return
        if on:
            self.crumb.config(
                text=message_text("player.home")
                if title == message_text("activity.backup")
                else title
            )
        w, h = c.winfo_width(), c.winfo_height()
        if w < 20:
            return
        c.delete("all")
        c.config(bg=self.bg)
        fill = ACC[self.app.center30.accent] if on else "#212e49" if self.hover == t else self.bg
        fg = "white" if on else "#e1e9fb"
        if fill != self.bg:
            if getattr(c, "tile49", None) != (fill, w, h):
                im = Image.new("RGBA", (w * 3, h * 3), self.bg)
                ImageDraw.Draw(im).rounded_rectangle(
                    (0, 0, w * 3 - 1, h * 3 - 1), radius=int(28 * s), fill=fill
                )
                c.shape = mat.image(im, w, h)
                c.tile49 = (fill, w, h)
            c.create_image(0, 0, image=c.shape, anchor="nw")
        c.glyph = mat.glyph(title, fg, round(19 * s))
        c.create_image(w / 2 if self.compact else 22 * s, h / 2, image=c.glyph)
        if not self.compact:
            x = (43 + 3 * (1 - phase)) * s
            c.create_text(
                x,
                h / 2 - 8 * s,
                text=message_text("player.home")
                if title == message_text("activity.backup")
                else title,
                fill=fg,
                font=("Segoe UI Semibold", 10),
                anchor="w",
            )
            c.create_text(
                x,
                h / 2 + 9 * s,
                text=mat.LABELS.get(title, ""),
                fill="#e2edff" if on else "#a0b2d0",
                font=("Segoe UI", 8),
                anchor="w",
            )
        if t == str(self.app.uploads.page):
            badge = self.app.uploads.badge
            badge.configure(bg=fill)
            if self.app.uploads.active:
                badge.place(relx=1, x=-3, rely=0.5, anchor="e")
            else:
                badge.place_forget()


# Configure the presentation of the desk and its cards.
def visual(flow, hero):
    art = tk.Canvas(hero, width=175, height=90, bg="#152854", highlightthickness=0)
    flow.art = art
    art.pack(side="right", fill="y", padx=(12, 0))

    # Redraw the control using the current layout and theme.
    def draw(e):
        w, h = e.width, e.height
        if w < 5 or h < 5:
            return
        im = Image.new("RGBA", (w * 3, h * 3), "#152854")
        d = ImageDraw.Draw(im)
        cx = w * 1.5
        cy = h * 1.45
        for r, color in [(272, "#21396c"), (208, "#29477e"), (152, "#335898")]:
            d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=color, width=3)
        for x, y in [(-144, 72), (126, -86), (-162, -131), (193, 77)]:
            d.ellipse((cx + x - 7, cy + y - 7, cx + x + 7, cy + y + 7), fill="#77def5")
        for x, y, r in [(-61, 10, 45), (-9, -21, 63), (54, 3, 49)]:
            d.ellipse((cx + x - r, cy + y - r, cx + x + r, cy + y + r), fill="#c1dfff")
        d.rounded_rectangle((cx - 84, cy, cx + 82, cy + 54), radius=19, fill="#c1dfff")
        d.line(
            [(cx - 31, cy - 1), (cx, cy - 32), (cx + 31, cy - 1)],
            fill="#2a54cd",
            width=13,
            joint="curve",
        )
        d.line((cx, cy - 30, cx, cy + 39), fill="#2a54cd", width=13)
        d.ellipse((cx + 38, cy + 7, cx + 116, cy + 85), fill="#66f0cf", outline="#152854", width=7)
        d.polygon([(cx + 68, cy + 29), (cx + 68, cy + 63), (cx + 94, cy + 46)], fill="#103a55")
        art.img = mat.image(im, w, h)
        art.delete("all")
        art.create_image(0, 0, image=art.img, anchor="nw")

    art.bind("<Configure>", draw)

    # Adapts distribution to available space.
    def adapt(e):
        if e.width < 730 and art.winfo_manager():
            art.pack_forget()
        elif e.width >= 730 and not art.winfo_manager() and not flow.dashboard.active:
            art.pack(side="right", fill="y", before=flow.tag, padx=(12, 0))
        flow.detail.config(wraplength=max(300, e.width - (245 if e.width >= 730 else 48)))

    hero.bind("<Configure>", adapt)


# Configure the presentation of the desk and its cards.
def cards(flow, page, button):
    grid = ttk.Frame(page)
    grid.pack(fill="x", pady=(14, 4))
    flow.cards49 = []
    for i, (title, key) in enumerate(
        [
            (message_text("profiles.destination"), "profiles"),
            (message_text("accounts.camera"), "profiles"),
            (message_text("appearance.schedule"), "options"),
        ]
    ):
        grid.columnconfigure(i, weight=1, uniform="tile")
        f = ttk.Frame(grid, style="Card49.TFrame", padding=(14, 11))
        f.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 6, 0 if i == 2 else 6))
        head = ttk.Frame(f, style="Card49.TFrame")
        head.pack(fill="x")
        mark = tk.Label(head, width=2, font=("Segoe UI Semibold", 10))
        mark.pack(side="right")
        name = ttk.Label(head, text=title, style="Title49.TLabel")
        name.pack(side="left")
        sub = ttk.Label(f, style="Sub49.TLabel", justify="left", anchor="nw", wraplength=242)
        sub.pack(fill="both", expand=True, pady=(5, 8))
        f.bind("<Configure>", lambda e, s=sub: s.config(wraplength=max(125, e.width - 30)))
        act = button(f, "", lambda k=key: flow.show(k))
        act.config(style="Link49.TButton")
        act.pack(anchor="w")
        flow.rows.append((mark, sub, act))
        flow.cards49.append(name)


# Configure the presentation of the desk and its cards.
def appearance(center):
    app = center.app
    sty = center.sty
    bg, card, fg, line, hover = PAPER[center.theme]
    accent = ACC[center.accent]
    link = TINT[center.accent] if center.dark else accent
    muted = "#bbc6dc" if center.dark else "#475a76"
    sty.configure("Card49.TFrame", background=card)
    for st, font, color in [
        ("Title49.TLabel", ("Segoe UI Semibold", 12), fg),
        ("Sub49.TLabel", ("Segoe UI", 10), muted),
    ]:
        sty.configure(st, background=card, foreground=color, font=font)
        sty.map(st, background=[("!disabled", card)], foreground=[("!disabled", color)])
    sty.layout(
        "Link49.TButton",
        [
            (
                "Button.padding",
                {"sticky": "nswe", "children": [("Button.label", {"sticky": "nswe"})]},
            )
        ],
    )
    sty.configure(
        "Link49.TButton",
        padding=(0, 2),
        anchor="w",
        background=card,
        foreground=link,
        font=("Segoe UI Semibold", 10),
    )
    sty.map(
        "Link49.TButton",
        background=[("!disabled", card)],
        foreground=[("disabled", muted), ("active", fg), ("!disabled", link)],
    )
    sty.configure("Treeview", lightcolor=card, darkcolor=card, bordercolor=card, relief="flat")
    sty.configure("Side.TNotebook", lightcolor=bg, darkcolor=bg, bordercolor=bg)
    sty.configure(
        "Treeview.Heading",
        font=("Segoe UI Semibold", 10),
        borderwidth=0,
        relief="flat",
        background=line,
        padding=(8, 7),
    )
    sty.map("Treeview", background=[("selected", accent)], foreground=[("selected", "white")])
    for st in ["Horizontal.TProgressbar", "Space.Horizontal.TProgressbar"]:
        sty.layout(
            st,
            [
                (
                    "Horizontal.Progressbar.trough",
                    {
                        "sticky": "nswe",
                        "children": [
                            ("Horizontal.Progressbar.pbar", {"side": "left", "sticky": "ns"})
                        ],
                    },
                )
            ],
        )
        sty.configure(
            st,
            background=accent,
            troughcolor=line,
            lightcolor=accent,
            darkcolor=accent,
            bordercolor=line,
            borderwidth=0,
            thickness=7,
        )
    for st in ["TEntry", "TCombobox"]:
        sty.configure(
            st, lightcolor=card, darkcolor=card, bordercolor=hover, arrowcolor=link, arrowsize=14
        )
        sty.map(st, bordercolor=[("focus", accent), ("active", link)])
    for st in ["Horizontal.TScrollbar", "Vertical.TScrollbar"]:
        sty.configure(
            st,
            background=hover,
            arrowcolor=fg,
            lightcolor=hover,
            darkcolor=hover,
            troughcolor=bg,
            borderwidth=0,
            bordercolor=bg,
        )
        sty.map(st, background=[("active", accent)])
    if hasattr(app, "rail30"):
        app.rail30.palette(center.dark)
