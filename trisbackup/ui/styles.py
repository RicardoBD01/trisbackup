# Define shared styles for the desktop interface.

import tkinter as tk

from trisbackup.messages import message_text


# Apply the visual identity of the application.
def brand(top):
    box = tk.Frame(top, bg="#0d2234")
    box.pack(side="left", padx=(20, 6), pady=8)
    c = tk.Canvas(box, width=36, height=36, bg="#0d2234", bd=0, highlightthickness=0)
    c.pack(side="left")
    for i, color in enumerate(("#4ee2c1", "#3cb8e3", "#348ae2")):
        x = 2 + i * 10
        c.create_polygon(
            x, 11 - i * 3, x + 8, 7 - i * 3, x + 8, 31 - i * 3, x, 35 - i * 3, fill=color
        )
    tk.Label(
        box,
        text=message_text("identity.tris_backup"),
        bg="#0d2234",
        fg="#f7fbff",
        font=("Segoe UI Semibold", 17),
    ).pack(side="left", padx=(7, 10))
    tk.Label(
        box, text="51", bg="#164054", fg="#92ebd9", padx=7, pady=1, font=("Segoe UI Semibold", 10)
    ).pack(side="left")


# Apply the visual identity of the application.
def decorate(sty):
    sty.configure("TNotebook", tabmargins=(10, 4, 0, 0), borderwidth=0, background="#0d2234")

    # Building an information card.
    def tile(color):
        pic = tk.PhotoImage(width=8, height=8)
        pic.put(color, to=(0, 0, 8, 8))
        return pic

    sty.images16 = [tile(color) for color in ("#0d2234", "#edf3f6", "#204058")]
    off, on, hover = sty.images16
    sty.element_create(
        "Tris.tab", "image", off, ("selected", on), ("active", hover), border=2, sticky="nswe"
    )
    sty.layout(
        "TNotebook.Tab",
        [
            (
                "Tris.tab",
                {
                    "sticky": "nswe",
                    "children": [
                        (
                            "Notebook.padding",
                            {
                                "sticky": "nswe",
                                "children": [("Notebook.label", {"sticky": "nswe"})],
                            },
                        )
                    ],
                },
            )
        ],
    )
    sty.configure(
        "TNotebook.Tab", foreground="#bdd3dc", background="#0d2234", borderwidth=0, padding=(12, 10)
    )
    sty.map(
        "TNotebook.Tab",
        padding=[("selected", (12, 10)), ("!selected", (12, 10))],
        background=[("selected", "#edf3f6"), ("active", "#203c51")],
        foreground=[("selected", "#0b5a69"), ("active", "white")],
    )
    sty.configure(
        "TButton", relief="flat", background="#d9e7ee", foreground="#153952", padding=(8, 6)
    )
    sty.map(
        "TButton",
        background=[("disabled", "#e5ebeF"), ("pressed", "#a6cbd6"), ("active", "#c4dfe9")],
    )
    sty.configure(
        "Go.TButton", background="#006d72", foreground="white", font=("Segoe UI Semibold", 10)
    )
    sty.map("Go.TButton", background=[("pressed", "#00444d"), ("active", "#025963")])
    sty.configure(
        "Treeview",
        rowheight=29,
        borderwidth=0,
        background="white",
        fieldbackground="white",
        foreground="#18384e",
    )
    sty.configure(
        "Treeview.Heading",
        padding=(6, 5),
        background="#dbe9f0",
        foreground="#264861",
        font=("Segoe UI Semibold", 10),
        relief="flat",
    )
    sty.map("Treeview", background=[("selected", "#086876")], foreground=[("selected", "#fff")])
    sty.configure(
        "TCombobox",
        padding=(5, 4),
        arrowsize=13,
        arrowcolor="#156978",
        bordercolor="#c6dbe3",
        lightcolor="white",
        darkcolor="white",
    )
    from trisbackup.ui import forms as forms_module

    forms_module.colors(sty, "white", "#153952")
    sty.configure(
        "Space.Horizontal.TProgressbar",
        background="#088a85",
        troughcolor="#dbebef",
        borderwidth=0,
        thickness=5,
    )
    sty.configure("TCheckbutton", padding=(3, 3))


# Refreshes the share of storage occupied.
def quota(f, title, provider, used, free, app, count, when, fraction, column):
    outer = tk.Frame(
        f, bg="white", highlightbackground="#dae6ea", highlightthickness=1, padx=14, pady=10
    )
    outer.grid(row=column // 2, column=column % 2, sticky="nsew", padx=5, pady=3)
    bar = tk.Frame(outer, bg="white")
    bar.pack(fill="x")
    c = tk.Canvas(bar, width=26, height=24, bg="white", highlightthickness=0)
    c.pack(side="left", padx=(0, 8))
    if provider == "drive":
        for coords, color in [
            ((8, 2, 16, 2, 7, 18, 0, 18), "#159665"),
            ((8, 2, 16, 2, 26, 18, 18, 18), "#f0ac25"),
            ((7, 13, 22, 13, 26, 18, 23, 22, 4, 22, 1, 18), "#3179d3"),
        ]:
            c.create_polygon(*coords, fill=color)
    else:
        for x, y, r in [(9, 10, 7), (16, 9, 8), (20, 15, 6), (6, 15, 6)]:
            c.create_oval(x - r, y - r, x + r, y + r, fill="#1673cb", outline="")
        c.create_rectangle(5, 12, 21, 21, fill="#1673cb", outline="")
    tk.Label(
        bar, text=title, bg="white", fg="#142e41", font=("Segoe UI Semibold", 11), anchor="w"
    ).pack(side="left", fill="x", expand=True)
    tk.Label(
        bar,
        text="1 video" if count == 1 else message_text("styles.videos", f"{count}"),
        fg="#07635e",
        bg="#e2f5f0",
        padx=7,
        pady=2,
        font=("Segoe UI Semibold", 9),
    ).pack(side="right")
    if used is None:
        tk.Label(
            outer,
            text=message_text("styles.click_refresh_cloud_to_load_this_account"),
            bg="white",
            fg="#364e62",
        ).pack(anchor="w")
        return
    tk.Label(
        outer,
        text=message_text("styles.used_free", f"{used}", f"{free}"),
        bg="white",
        fg="#456073",
        font=("Segoe UI", 10),
    ).pack(anchor="w", pady=(6, 5))
    strip = tk.Canvas(outer, height=6, bg="#dfecef", highlightthickness=0)
    strip.pack(fill="x")

    # Redraw the control using the current layout and theme.
    def draw(e):
        strip.delete("all")
        if fraction > 0:
            strip.create_rectangle(
                0,
                0,
                e.width * min(fraction, 100) / 100,
                6,
                fill="#078b82" if fraction < 90 else "#c2601a",
                outline="",
            )

    strip.bind("<Configure>", draw)
    line = tk.Frame(outer, bg="white")
    line.pack(fill="x", pady=(5, 0))
    tk.Label(
        line,
        text=message_text("identity.tris_backup", after="   ") + app,
        bg="white",
        fg="#214258",
        font=("Segoe UI Semibold", 9),
    ).pack(side="left")
    tk.Label(
        line,
        text=message_text("styles.updated", after="   ") + when[:16],
        bg="white",
        fg="#537083",
        font=("Segoe UI", 9),
    ).pack(side="right")
