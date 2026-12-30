# Build playback controls and shortcuts.


import tkinter as tk
from datetime import timedelta
from tkinter import ttk

from trisbackup.messages import message_text
from trisbackup.playback.calendar import camera_time, clock, offset

BG = "#10182e"
INK = "#eff8ff"
ACCENT = "#99baff"
MUTED = "#a5bece"


# Calculates the navigation boundaries of the video.
def limits(v):
    rows = v.get("rows") or []
    return max(0.01, rows[-1][3] if rows else (v["e"] - v["b"]).total_seconds())


# Turn the video's position at camera time.
def to_camera(v, zero, frac):
    seconds = limits(v) * max(0, min(1, frac))
    return max(v["l"], min(v["r"] - 0.01, (camera_time(v, seconds) - zero).total_seconds()))


# Formatting the video's position for the time bar.
def stamp(x):
    s = int(max(0, x))
    return clock(s) if s >= 3600 else f"{s // 60:02}:{s % 60:02}"


# Manages the playbar and time leapes.
class Deck:
    # Initialize this object's state and dependencies.
    def __init__(self, v, parent, full=False):
        self.v = v
        self.full = full
        self.drag = None
        self.saved = None
        self.box = f = tk.Frame(parent, bg=BG, padx=10, pady=4)
        self.hover = None
        self.seekbar = c = tk.Canvas(
            f, height=21, width=10, bg=BG, highlightthickness=0, cursor="hand2"
        )
        c.pack(fill="x")
        c.bind("<Button-1>", self.press)
        c.bind("<B1-Motion>", self.move)
        c.bind("<ButtonRelease-1>", self.release)

        # Updating your preview under your pointer.
        def hover(e):
            self.hover = e.x if e.type != tk.EventType.Leave else None
            self.draw()

        c.bind("<Motion>", hover)
        c.bind("<Leave>", hover)
        row = tk.Frame(f, bg=BG)
        row.pack(fill="x", pady=(0, 4))

        # Creates a button and links the corresponding action.
        def btn(text, fn, side="left", main=False):
            b = tk.Button(
                row,
                text=text,
                command=fn,
                font=("Segoe UI Semibold", 10),
                bg=ACCENT if main else BG,
                fg=BG if main else INK,
                activebackground="#24526b",
                activeforeground="white",
                relief="flat",
                bd=0,
                highlightthickness=0,
                cursor="hand2",
                padx=8,
                pady=5,
            )
            b.pack(side=side, padx=2)
            return b

        self.play = btn("▶", v.toggle, main=True)
        self.play.configure(width=3, font=("Segoe UI Symbol", 13), pady=2)
        self.back = btn("−10 s", lambda: self.jump(-10))
        self.forward = btn("+10 s", lambda: self.jump(10))
        self.elapsed = tk.Label(row, bg=BG, fg=INK, font=(message_text("activity.consoles"), 10))
        self.elapsed.pack(side="left", padx=5)
        self.back.pack_configure(before=self.play)
        self.expand = btn(
            message_text("controls.exit_esc") if full else "⛶  F11", v.fullscreen, "right"
        )
        self.speed = btn("1×", self.rate, "right")
        self.audio = btn("Audio", v.sound_toggle, "right")
        if full:
            self.origin = tk.Label(row, bg=BG, fg=ACCENT, font=("Segoe UI Semibold", 10))
            self.origin.pack(side="right", padx=14)
        self.tick()

    # Determines playback rate.
    def rate(self):
        self.v.speeds.current((self.v.speeds.current() + 1) % 5)
        self.v.speed()

    # Moves the view to the select destination.
    def jump(self, delta):
        v = self.v
        if v.current:
            v.seek(max(v.current["l"], min(v.current["r"] - 0.05, v.pos + delta)), v.playing)

    # Start selection at the press point.
    def press(self, e):
        v = self.v
        if not v.current:
            return
        self.saved = v.current
        self.resume = v.playing
        v.halt()
        v.pending = None
        self.move(e)

    # Retiring selection as per user entry.
    def move(self, e):
        if self.saved is not None:
            self.drag = max(0, min(1, (e.x - 9) / max(1, self.seekbar.winfo_width() - 18)))
            self.draw()

    # Confirm the position by releasing the pointer.
    def release(self, e):
        if self.saved is None:
            return
        self.move(e)
        item = self.saved
        frac = self.drag
        self.saved = self.drag = None
        if self.v.current is item:
            self.v.seek(to_camera(item, self.v.zero, frac), self.resume)

    # Benefits from regular update of playback controls.
    def tick(self):
        if self.box.winfo_ismapped():
            self.draw()
        self.box.after(120, self.tick)

    # Redraw the control using the current layout and theme.
    def draw(self):
        v = self.v
        item = v.current
        c = self.seekbar
        w = max(20, c.winfo_width())
        c.delete("all")
        total = limits(item) if item else 0
        now = min(total, max(0, offset(item, v.zero + timedelta(seconds=v.pos)))) if item else 0
        if self.drag is not None:
            now = total * self.drag
        self.elapsed.config(text=stamp(now) + " / " + stamp(total))
        self.play.config(text="Ⅱ" if v.playing else "■" if v.pending else "▶")
        self.audio.config(
            text=message_text("controls.unmute") if v.mute else message_text("controls.mute")
        )
        self.speed.config(text=v.speeds.get())
        for b in [self.play, self.back, self.forward]:
            b.config(state="normal" if item else "disabled")
        if self.full:
            self.origin.config(
                text=message_text("controls.cloud", after="   ")
                + v.account.get()
                + "    ·    "
                + clock(v.pos)
            )
        c.create_line(9, 10, w - 9, 10, width=5, fill="#384764", capstyle="round")
        if item:
            end = 9 + (w - 18) * now / total
            c.create_line(9, 10, end, 10, width=5, fill=ACCENT, capstyle="round")
            for b, e, l, r, motion in item["rows"]:
                if motion:
                    x = 9 + (w - 18) * l / total
                    c.create_line(x, 2, x, 6, fill="#ff8299", width=2)
            if self.hover is not None:
                x = max(9, min(w - 9, self.hover))
                label = stamp(total * (x - 9) / (w - 18))
                tip = max(36, min(w - 36, x))
                c.create_rectangle(tip - 34, 0, tip + 34, 20, fill="#26475a", outline="")
                c.create_text(
                    tip, 10, text=label, fill="white", font=(message_text("activity.consoles"), 9)
                )
            c.create_oval(end - 6, 4, end + 6, 16, fill="white", outline=ACCENT, width=2)


# Connect controls with the rest of the interface.
def install(v):
    top = v.camera.master
    v.camera.config(width=24)
    v.account.config(width=22)
    ttk.Label(top, text=message_text("activity.account")).pack(side="left", before=v.account)
    ttk.Label(top, text=message_text("accounts.camera")).pack(
        side="left", before=v.camera, padx=(4, 5)
    )
    ttk.Button(
        v.list.master.master, text=message_text("controls.next_motion_event"), command=v.next_event
    ).pack(fill="x", before=v.list.master, pady=(0, 4))
    v.info.pack_forget()
    v.playbtn.master.pack_forget()
    v.deck = Deck(v, v.right)
    v.deck.box.pack(fill="x", side="bottom", before=v.screen)
    v.meter.canvas.pack_forget()
    v.meter.canvas.pack(fill="x", side="bottom", before=v.screen)
    v.tools = v.second.master
    v.tools.pack_forget()
    v.gallery.pack_forget()
    v.tools_on = False

    # Alterates additional player controls.
    def showtools():
        v.tools_on = not v.tools_on
        if v.tools_on:
            v.tools.pack(side="top", fill="x", before=v.screen, pady=(0, 4))
        else:
            v.tools.pack_forget()
        more.config(
            text=message_text("controls.hide_options")
            if v.tools_on
            else message_text("controls.more_options")
        )

    more = ttk.Button(top, text=message_text("controls.more_options"), command=showtools)
    more.pack(side="right")
    band = tk.Frame(top.master, bg="#17294e", padx=10, pady=4)
    band.pack(fill="x", after=top, pady=(0, 7))
    tk.Label(
        band,
        text=message_text("controls.playback_directly_from_the_cloud"),
        font=("Segoe UI Semibold", 10),
        fg="#c5dcff",
        bg="#17294e",
    ).pack(side="left")

    # Alterates additional player controls.
    def toggle_dates():
        if v.dates49.winfo_manager():
            v.dates49.pack_forget()
            dates.config(text=message_text("controls.show_calendar"))
        else:
            v.dates49.pack(side="right", fill="y", padx=(12, 0), before=v.right)
            dates.config(text=message_text("controls.hide_calendar"))

    dates = tk.Button(
        band,
        text=message_text("controls.hide_calendar"),
        command=toggle_dates,
        bg="#17294e",
        fg="white",
        activebackground="#2a4376",
        activeforeground="white",
        bd=0,
        padx=10,
        cursor="hand2",
        font=("Segoe UI Semibold", 10),
    )
    dates.pack(side="right")
    v.fold_dates49 = toggle_dates

    # Adapts distribution to available space.
    def adapt49(e):
        compact = e.width < 1040
        v.camera.config(width=17 if compact else 24)
        v.account.config(width=15 if compact else 22)
        if 10 < e.width < 870 and v.dates49.winfo_manager():
            toggle_dates()

    top.bind("<Configure>", adapt49, add="+")
    v.screen.configure(cursor="hand2", takefocus=True)

    # Execut the action associated with the pressurized position.
    def click(e):
        if not v.current:
            return
        v.screen.focus_set()

        # Alterates the select option of playback controls.
        def toggle():
            v.click29 = None
            if v.current and v.book.select() == str(v.page):
                v.toggle()

        if not getattr(v, "click29", None):
            v.click29 = v.screen.after(270, toggle)

    # Double-click the image.
    def double(e):
        if getattr(v, "click29", None):
            v.screen.after_cancel(v.click29)
            v.click29 = None
        v.fullscreen()

    v.screen.bind("<Button-1>", click)
    v.screen.bind("<Double-1>", double)
    v.screen.bind("<space>", lambda e: v.toggle())
    v.screen.bind("<Left>", lambda e: v.deck.jump(-10))
    v.screen.bind("<Right>", lambda e: v.deck.jump(10))
    v.screen.bind("<m>", lambda e: v.sound_toggle())
    v.msg.configure(font=("Segoe UI", 9))
    v.timeline.configure(height=83)
    v.meter.canvas.configure(height=26)
