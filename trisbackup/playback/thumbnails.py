# Generate and cache recording thumbnails.

import tkinter as tk

import win32crypt

from trisbackup.messages import message_text
from trisbackup.ui.activity import spin


# Loan the miniature corresponding to the current selection.
class Preview:
    # Initialize this object's state and dependencies.
    def __init__(self, w, tree, home, rows):
        self.w = w
        self.tree = tree
        self.home = home
        self.rows = rows
        self.target = None
        self.pending = None
        self.photo = None
        frame = tk.Frame(w, bg="#0d2234")
        frame.pack(side="bottom", fill="x")
        self.canvas = c = tk.Canvas(
            frame, width=256, height=144, bg="#081b2a", highlightthickness=0
        )
        c.pack(side="left", padx=12, pady=10)
        self.label = tk.Label(
            frame,
            text=message_text("thumbnails.move_over_a_row_to_preview_the"),
            bg="#0d2234",
            fg="#dcf5ff",
            font=("Segoe UI Semibold", 11),
            justify="left",
            wraplength=350,
        )
        self.label.pack(side="left", padx=6)
        tree.bind("<Motion>", lambda e: self.select(tree.identify_row(e.y)), add="+")
        tree.bind(
            "<<TreeviewSelect>>", lambda e: self.select((tree.selection() or [""])[0]), add="+"
        )
        tree.bind(
            "<MouseWheel>",
            lambda e: w.after_idle(lambda: self.select(tree.identify_row(e.y))),
            add="+",
        )

    # Gets an active selection of the miniatures.
    def select(self, key):
        if self.target == key:
            return
        if self.pending:
            self.w.after_cancel(self.pending)
            self.pending = None
        self.target = key
        self.canvas.delete("all")
        self.photo = None
        if not key:
            self.label.config(text=message_text("thumbnails.move_over_a_row_to_preview_the"))
            return
        v = self.rows[int(key)]
        self.label.config(
            text=v["name"]
            + "\n"
            + v["origin"]
            + "\n"
            + v["b"].strftime("%d/%m/%Y     %H:%M:%S")
            + ("\n" + v["why52"] if v.get("why52") else "")
        )
        self.pending = self.w.after(380, lambda: self.load(v, 0, False))

    # Reforms the saved status of the miniatures.
    def load(self, v, n, asked):
        self.pending = None
        k = self.home.uid(v)
        path = self.home.base / "thumbnails" / (k + ".bin")
        c = self.canvas
        if path.is_file():
            try:
                buf = win32crypt.CryptUnprotectData(path.read_bytes(), k.encode(), None, None, 1)[1]
                self.photo = tk.PhotoImage(data=b"P6\n256 144\n255\n" + buf, format="PPM")
                c.delete("all")
                c.create_image(128, 72, image=self.photo)
                return
            except Exception:
                pass
        if n >= 400 or (asked and k not in self.home.shots):
            c.delete("all")
            c.create_text(
                128, 72, text=message_text("thumbnails.thumbnail_unavailable"), fill="white"
            )
            return
        if not self.home.shots and not self.home.viewer.playing and not self.home.running:
            self.home.shot(v, True)
            asked = True
        spin(c, 128, 72, 14, n)
        self.pending = self.w.after(95, lambda: self.load(v, n + 1, asked))
