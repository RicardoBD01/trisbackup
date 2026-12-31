# Draw reusable controls and apply the selected theme.


import ctypes
import tkinter as tk
from functools import lru_cache

from PIL import Image, ImageDraw, ImageTk

from trisbackup.messages import message_text


# Adjust the scale of the interface to the screen.
def dpi():
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-2))
    except Exception:
        pass


# Redistribute controls according to available space.
def layout(app):
    w, h = app.winfo_screenwidth(), app.winfo_screenheight()
    native = app.winfo_fpixels("1i") / 96
    scale = max(0.83, min(native, w / 1160, (h - 70) / 730))
    app.tk.call("tk", "scaling", scale * 96 / 72)
    app.factor30 = scale
    app.minsize(min(w, round(scale * 1100)), min(h - 60, round(scale * 710)))
    app.geometry(f"{min(w - 20, int(1340 * scale))}x{min(h - 85, int(850 * scale))}")
    if h < 900 * scale:
        app.state("zoomed")


# Generates the visual resource of monitoring according to the topic.
def image(im, w, h):
    return ImageTk.PhotoImage(im.resize((int(w), int(h)), Image.Resampling.LANCZOS))


# Generates the visual resource of monitoring according to the topic.
def pill(bg, fill, n=38):
    im = Image.new("RGBA", (n * 4, n * 4), bg)
    ImageDraw.Draw(im).rounded_rectangle((0, 0, n * 4 - 1, n * 4 - 1), radius=4 * 8, fill=fill)
    return image(im, n, n)


PALETTES = {
    message_text("center.light"): ("#f3f7f8", "#ffffff", "#182f37", "#dfecee", "#cce3e7"),
    message_text("center.dark"): ("#101c24", "#1c303d", "#e4f2f3", "#243c49", "#315061"),
    message_text("appearance.graphite"): ("#19191e", "#28282f", "#f0eff7", "#363640", "#484857"),
    message_text("center.black"): ("#000000", "#121212", "#fafafa", "#232323", "#373737"),
}


# Generates the visual resource of monitoring according to the topic.
def checks(sty, app, bg, fg, accent, dark):
    size = max(20, round(22 * app.factor30))
    key = (size, bg, accent)
    if not hasattr(sty, "checks34"):
        sty.checks34 = {}
    if key not in sty.checks34:
        # Generates the visual resource of monitoring according to the topic.
        def pic(on, active=False, disabled=False):
            im = Image.new("RGBA", (132, 100))
            d = ImageDraw.Draw(im)
            edge = (
                ("#99b2ba" if dark else "#536874")
                if not active
                else ("#ffffff" if dark else accent)
            )
            if disabled:
                edge = "#849299"
            fill = ("#536874" if disabled else accent) if on else bg
            d.rounded_rectangle(
                (5, 5, 94, 94),
                radius=19,
                fill=fill,
                outline=edge if not on or active or dark else accent,
                width=8,
            )
            if on:
                d.line((24, 48, 43, 67, 77, 30), fill="white", width=12, joint="curve")
            return image(im, round(size * 1.32), size)

        imgs = [
            pic(False),
            pic(True),
            pic(False, True),
            pic(True, True),
            pic(False, False, True),
            pic(True, False, True),
        ]
        name = "Check34_" + str(len(sty.checks34)) + ".indicator"
        sty.element_create(
            name,
            "image",
            imgs[0],
            ("disabled", "selected", imgs[5]),
            ("disabled", imgs[4]),
            ("selected", "active", imgs[3]),
            ("selected", imgs[1]),
            ("active", imgs[2]),
            sticky="w",
        )
        sty.checks34[key] = name, imgs
    name = sty.checks34[key][0]
    sty.layout(
        "TCheckbutton",
        [
            (
                "Checkbutton.padding",
                {
                    "sticky": "nswe",
                    "children": [
                        (name, {"side": "left"}),
                        (
                            "Checkbutton.focus",
                            {
                                "side": "left",
                                "sticky": "w",
                                "children": [("Checkbutton.label", {"sticky": "w"})],
                            },
                        ),
                    ],
                },
            )
        ],
    )
    for st in ("TCheckbutton", "TRadiobutton"):
        sty.map(
            st,
            background=[("disabled", bg), ("!disabled", bg)],
            foreground=[("disabled", "#9baab4" if dark else "#586975"), ("!disabled", fg)],
        )
    sty.map("TLabel", background=[("active", bg)])
    sty.configure("TCheckbutton", padding=(1, 3), focuscolor=fg)
    sty.configure("Hint34.TLabel", foreground="#b3c5cf" if dark else "#465e68")
    sty.map("Hint34.TLabel", foreground=[("!disabled", "#b3c5cf" if dark else "#465e68")])


# Apply the chosen topic to the controls.
def theme(center):
    app = center.app
    sty = center.sty
    bg, card, fg, line, hover = PALETTES[center.theme]
    from trisbackup.ui import appearance as appearance_module

    accent = appearance_module.ACC[center.accent]
    for style in [
        "TFrame",
        "TLabel",
        "TCheckbutton",
        "TRadiobutton",
        "TLabelframe",
        "TLabelframe.Label",
        "TNotebook",
        "Side.TNotebook",
    ]:
        sty.configure(style, background=bg, foreground=fg)
    checks(sty, app, bg, fg, accent, center.dark)
    sty.map("Treeview.Heading", background=[("active", hover)], foreground=[("active", fg)])
    sty.configure(
        "Treeview",
        rowheight=round(32 * app.factor30),
        background=card,
        fieldbackground=card,
        foreground=fg,
        borderwidth=0,
    )
    sty.configure("Treeview.Heading", background=line, foreground=fg, relief="flat", padding=6)
    sty.configure("TSeparator", background=line)
    sty.configure("Side.TNotebook", borderwidth=0, relief="flat")
    sty.configure(
        "Horizontal.TProgressbar",
        background="#21b09a",
        troughcolor=line,
        thickness=8,
        borderwidth=0,
    )
    sty.configure(
        "Space.Horizontal.TProgressbar", background="#19b9a8", troughcolor=line, thickness=7
    )
    if not hasattr(sty, "tokens30"):
        sty.tokens30 = {}
    for name, regular, active, ink in [
        ("TButton", line, hover, fg),
        ("Danger.TButton", "#c62838", "#a11a2c", "white"),
        (
            "Go.TButton",
            accent,
            "#2944b0" if center.accent == message_text("center.blue") else "#184458",
            "white",
        ),
    ]:
        key = (bg, regular)
        if key not in sty.tokens30:
            tiles = [pill(bg, col) for col in (regular, active, hover)]
            element = "Round" + str(len(sty.tokens30)) + ".border"
            sty.element_create(
                element,
                "image",
                tiles[0],
                ("disabled", tiles[2]),
                ("active", tiles[1]),
                ("pressed", tiles[1]),
                border=9,
                padding=(4, 1),
                sticky="nswe",
            )
            sty.tokens30[key] = element, tiles
        element = sty.tokens30[key][0]
        sty.layout(
            name,
            [
                (
                    element,
                    {
                        "sticky": "nswe",
                        "children": [
                            (
                                "Button.padding",
                                {
                                    "sticky": "nswe",
                                    "children": [("Button.label", {"sticky": "nswe"})],
                                },
                            )
                        ],
                    },
                )
            ],
        )
        sty.configure(
            name,
            padding=(10, 6),
            anchor="center",
            font=("Segoe UI Semibold", 10),
            foreground=ink,
            background=regular,
            width=-4,
        )
        sty.map(name, foreground=[("disabled", "#879ba6"), ("!disabled", ink)])
    appearance_module.appearance(center)


# Generates the visual resource of monitoring according to the topic.
@lru_cache(180)
def glyph(symbol, color, size):
    im = Image.new("RGBA", (128, 128))
    d = ImageDraw.Draw(im)

    # Builds a line of information about visual controls.
    def line(*xy):
        d.line(xy, fill=color, width=9, joint="curve")

    # Generates the visual resource of monitoring according to the topic.
    def rect(box):
        d.rounded_rectangle(box, 10, outline=color, width=9)

    if symbol == message_text("synchronization.settings"):
        for y, x in [(28, 43), (64, 87), (100, 52)]:
            line(11, y, x - 14, y)
            line(x + 14, y, 117, y)
            d.ellipse((x - 13, y - 13, x + 13, y + 13), outline=color, width=8)
    elif symbol == message_text("appearance.library"):
        for x in (12, 70):
            for y in (12, 70):
                rect((x, y, x + 46, y + 46))
    elif symbol == message_text("calendar.playback"):
        d.ellipse((9, 9, 119, 119), outline=color, width=9)
        d.polygon((51, 37, 94, 64, 51, 91), fill=color)
    elif symbol == message_text("tray.uploads"):
        line(64, 86, 64, 16)
        line(29, 50, 64, 15, 99, 50)
        line(15, 80, 15, 110, 113, 110, 113, 80)
    elif symbol == message_text("appearance.overview"):
        rect((12, 12, 116, 116))
        for x, y in [(38, 69), (64, 34), (90, 50)]:
            line(x, y, x, 93)
    elif symbol == message_text("activity.backup"):
        line(64, 8, 111, 27, 107, 76, 93, 97, 64, 117, 35, 97, 21, 76, 17, 27, 64, 8)
        line(40, 60, 58, 78, 88, 44)
    elif symbol == message_text("synchronization.recovery"):
        d.arc((13, 14, 114, 116), 205, 515, fill=color, width=9)
        line(15, 15, 15, 49, 48, 49)
        line(64, 39, 64, 89)
        line(41, 69, 64, 91, 87, 69)
    else:
        d.ellipse((10, 10, 118, 118), outline=color, width=9)
        line(64, 30, 64, 67, 88, 82)
    return image(im, size, size)


LABELS = {
    message_text("synchronization.settings"): message_text("components.theme_startup_and_alerts"),
    message_text("appearance.library"): message_text("components.browse_backups"),
    message_text("calendar.playback"): message_text("components.find_by_date_and_time"),
    message_text("tray.uploads"): message_text("components.track_progress"),
    message_text("appearance.overview"): message_text("components.usage_and_coverage"),
    message_text("activity.backup"): message_text("components.set_up_and_sync"),
    message_text("synchronization.recovery"): message_text("components.retry_failed_items"),
    message_text("appearance.history"): message_text("components.view_activity"),
}


# Draw the side navigation and highlight the current selection.
class Rail:
    # Initialize this object's state and dependencies.
    def __init__(self, app, book, rail):
        self.app = app
        self.book = book
        self.rail = rail
        self.cards = {}
        self.dark = False
        self.last = None
        self.hover = None
        self.scale = app.factor30
        self.anim = None
        self.compact = app.winfo_screenwidth() < 1230 * self.scale
        rail.config(width=int((194 if self.compact else 224) * self.scale))
        rail.pack_propagate(False)
        for i, tab in enumerate(book.tabs()):
            title = book.tab(tab, "text")
            c = tk.Canvas(
                rail,
                highlightthickness=0,
                cursor="hand2",
                height=round(55 * self.scale),
                takefocus=True,
            )
            c.pack(fill="x", padx=7, pady=2)
            self.cards[tab] = (c, title)
            c.bind("<Configure>", lambda e, t=tab: self.draw(t))
            c.bind("<Enter>", lambda e, t=tab: self.over(t))
            c.bind("<Leave>", lambda e: self.over(None))
            for k in ["<Button-1>", "<Return>", "<space>"]:
                c.bind(k, lambda e, t=tab: book.select(t))
            if tab == str(app.uploads.page):
                app.uploads.attach(c)
            app.bind("<Control-Key-" + str(i + 1) + ">", lambda e, t=tab: book.select(t))
        book.bind("<<NotebookTabChanged>>", self.select, add="+")
        self.palette(app.center30.dark)

    # Highlights control as the pointer enters.
    def over(self, t):
        old = self.hover
        self.hover = t
        for key in (old, t):
            if key:
                self.draw(key)

    # Gets an active selection of visual controls.
    def select(self, *args):
        if self.anim:
            self.app.after_cancel(self.anim)
        for t in self.cards:
            self.draw(t)

        # The next step of visual controls will be undertaken.
        def step(n):
            self.anim = None
            if not self.book.winfo_exists():
                return
            if self.book.select() in self.cards:
                self.draw(self.book.select(), n / 8)
            if n < 8:
                self.anim = self.app.after(20, lambda: step(n + 1))

        step(1)

    # Apply the colors of the selected theme.
    def palette(self, dark):
        self.dark = dark
        self.bg = {
            message_text("center.light"): "#e6f0f2",
            message_text("center.black"): "#101010",
            message_text("appearance.graphite"): "#212127",
            message_text("center.dark"): "#152732",
        }[self.app.center30.theme]
        self.rail.config(bg=self.bg)
        for tab in self.cards:
            self.draw(tab)

    # Redraw the control using the current layout and theme.
    def draw(self, t, phase=1):
        if not self.book.winfo_exists() or not self.cards[t][0].winfo_exists():
            return
        c, title = self.cards[t]
        on = t == self.book.select()
        s = self.scale
        w = c.winfo_width()
        h = c.winfo_height()
        if w < 30 or h < 24:
            return
        c.delete("all")
        c.config(bg=self.bg)
        if on:
            fill, fg, sub = (
                ("#14574f", "#adf9e8", "#c2e8e5")
                if self.dark
                else ("#b2eee1", "#00483f", "#245d56")
            )
        else:
            fill, fg, sub = (
                ("#203c4a" if self.dark else "#d7e8eb") if t == self.hover else self.bg,
                "#edf8ff" if self.dark else "#1c363e",
                "#b0cbd4" if self.dark else "#4b626a",
            )
        if fill != self.bg:
            key = (w, h, fill, self.bg)
            if getattr(c, "shape_key", None) != key:
                im = Image.new("RGBA", (w * 3, h * 3), self.bg)
                ImageDraw.Draw(im).rounded_rectangle(
                    (0, 0, w * 3 - 1, h * 3 - 1), radius=round(55 * s), fill=fill
                )
                c.shape = image(im, w, h)
                c.shape_key = key
            c.create_image(0, 0, image=c.shape, anchor="nw")
        x = round(s * (43 + 4 * (1 - phase)))
        c.glyph = glyph(title, fg, round(21 * s))
        c.create_image(22 * s, h / 2, image=c.glyph)
        c.create_text(
            x, h / 2 - 9 * s, text=title, fill=fg, font=("Segoe UI Semibold", 11), anchor="w"
        )
        c.create_text(
            x,
            h / 2 + 10 * s,
            text=LABELS.get(title, message_text("components.view_details")),
            fill=sub,
            font=("Segoe UI", 9),
            anchor="w",
        )
        if on:
            c.create_line(
                6,
                h / 2 - 12 * s * phase,
                6,
                h / 2 + 12 * s * phase,
                width=3,
                fill=fg,
                capstyle="round",
            )
        if t == str(self.app.uploads.page):
            badge = self.app.uploads.badge
            badge.configure(bg=fill)
            if self.app.uploads.active:
                badge.place(relx=1, x=-3, rely=0.38, anchor="e")
            else:
                badge.place_forget()


# Adjust the place or scale of the time line.
@lru_cache(180)
def wheel(radius, phase, color):
    size = (radius + 4) * 2
    n = size * 4
    im = Image.new("RGBA", (n, n))
    d = ImageDraw.Draw(im)
    box = (10, 10, n - 11, n - 11)
    d.ellipse(box, outline="#507482", width=11)
    d.arc(box, phase, phase + 115, fill=color, width=12)
    return image(im, size, size)


# Advance the lively activity indicator.
def spin(c, x, y, r, phase, color, tag):
    c.delete(tag)
    radius = round(r * getattr(c.winfo_toplevel(), "factor30", 1))
    if not hasattr(c, "wheels30"):
        c.wheels30 = {}
    c.wheels30[tag] = wheel(radius, (phase * 12) % 360, color)
    c.create_image(x, y, image=c.wheels30[tag], tags=tag)
