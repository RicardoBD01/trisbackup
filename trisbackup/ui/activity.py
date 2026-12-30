# Render active transfer indicators and navigation shortcuts.


import time
import tkinter as tk

from trisbackup.messages import message_text


# Advance the lively activity indicator.
def spin(c, x, y, r, phase, color="#33caff", tag="spin"):
    from trisbackup.ui import components as components_module

    components_module.spin(c, x, y, r, phase, color, tag)


# Gather visible tasks and direct the user to the active section.
class Activity:
    # Initialize this object's state and dependencies.
    def __init__(self, top, viewer, task):
        self.v = viewer
        self.task = task
        self.phase = 0
        self.stamp = None
        self.h = tk.Canvas(top, width=250, height=38, bg=top.cget("bg"), highlightthickness=0)
        self.h.pack(side="right", padx=4)
        self.tip = None
        self.timer = None
        self.entries = []
        self.hover = False
        self.h.bind("<Enter>", self.enter)
        self.h.bind("<Leave>", self.leave)
        self.h.bind("<Unmap>", self.leave)
        self.h.bind("<Button-1>", self.jump)
        for k in ("<space>", "<Return>"):
            self.h.bind(k, self.jump)
        self.h.bind("<FocusIn>", self.enter)
        self.h.bind("<FocusOut>", self.leave)
        self.refresh()

    # Highlights control as the pointer enters.
    def enter(self, *_):
        self.hover = True
        if self.entries and not self.timer and not self.tip:
            self.timer = self.h.after(280, self.show)

    # Retract the sign as the pointer goes out.
    def leave(self, *_):
        self.hover = False
        if self.timer:
            self.h.after_cancel(self.timer)
            self.timer = None
        if self.tip:
            self.tip.destroy()
            self.tip = None

    # Moves the view to the select destination.
    def jump(self, *_):
        if self.entries:
            _, page, _, action = self.entries[0]
            self.leave()
            self.v.book.select(page)
            if action:
                action()

    # Offers an overview of the activity currently under way with available data.
    def show(self):
        self.timer = None
        if not self.hover or not self.entries:
            return
        app = self.v.app
        if not self.tip:
            self.tip = tk.Label(
                app,
                justify="left",
                anchor="w",
                padx=15,
                pady=11,
                wraplength=round(395 * app.factor30),
                font=("Segoe UI", 10),
                bg="#173849",
                fg="white",
                highlightthickness=1,
                highlightbackground="#50958e",
            )
        lines = [
            title + ("  ·  " + detail if detail else "")
            for title, page, detail, action in self.entries
        ]
        self.tip.config(
            text="\n".join(lines)
            + message_text("activity.click_to_open", before="\n\n", after=" ")
            + self.v.book.tab(self.entries[0][1], "text")
        )
        x = self.h.winfo_rootx() - app.winfo_rootx() + self.h.winfo_width()
        y = self.h.winfo_rooty() - app.winfo_rooty() + self.h.winfo_height() + 5
        self.tip.place(x=max(round(430 * app.factor30), x), y=y, anchor="ne")
        self.tip.lift()

    # Updates the visible data of the activity currently under way.
    def refresh(self):
        self.phase = (self.phase + 1) % 3600
        v = self.v
        home = v.home
        now = time.monotonic()
        screen = v.fullscreen_canvas if v.full else v.screen
        buffering = v.waiting and now - v.last_frame > 0.32
        active = v.book.select() == str(v.page)
        if active:
            if buffering and v.pic and self.phase % 10 == 0:
                v.draw_frame()
            screen.delete("activity")
            if buffering or v.pending:
                x = screen.winfo_width() / 2
                y = screen.winfo_height() / 2
                screen.create_rectangle(
                    x - 100,
                    y - 28,
                    x + 100,
                    y + 28,
                    fill="#0c273c",
                    outline="#22638b",
                    tags="activity",
                )
                spin(screen, x - 72, y, 12, self.phase, tag="dial")
                screen.create_text(
                    x + 18,
                    y,
                    text=message_text("activity.reconnecting_540671")
                    if v.meter.offline
                    else message_text("activity.loading_video")
                    if v.pending
                    else message_text("activity.preparing_image"),
                    fill="white",
                    font=("Segoe UI Semibold", 10),
                    tags="activity",
                )
            else:
                screen.delete("dial")
        if v.preview:
            v.preview.animate(self.phase)
        for k, c in list(home.photos.items()):
            if k in home.shots:
                spin(c, c.winfo_width() - 24, 22, 12, self.phase)
            else:
                c.delete("spin")
        entries = []

        # Incorporates an item into the record of the activity currently under way.
        def add(t, page=v.page, detail="", action=None):
            entries.append((t, page, detail, action))

        if active and v.meter.offline:
            add(message_text("activity.reconnecting"))
        elif v.pending or buffering:
            add(
                message_text("activity.loading_video"),
                v.page,
                message_text("activity.reading_recording_from_the_cloud"),
            )
        elif v.warming:
            add(message_text("activity.preparing_view"))
        if v.exporting:
            add(
                message_text("activity.saving_file"),
                v.page,
                message_text("activity.downloading_the_backed_up_mp"),
            )
        task = self.task()
        if task:
            add(*task)
        if home.running:
            add(
                message_text("activity.refreshing_cloud_library"),
                home.page,
                message_text("activity.checking_available_recordings"),
            )
        if home.cleaning:
            add(message_text("activity.clearing_cache"), home.page)
        if v.view.checking:
            add(message_text("application.checking_storage"), v.view.dash)
        if v.busy and not v.pending:
            add(message_text("activity.reading_catalog"), home.page)
        if v.preparing or v.staging:
            add(message_text("activity.preparing_next_item"))
        if home.shots:
            add(message_text("activity.thumbnails", after=" ") + str(len(home.shots)), home.page)
        if v.images:
            add(message_text("activity.thumbnails", after=" ") + str(len(v.images)))
        if v.view.running:
            add(message_text("activity.refreshing_dashboard"), v.view.dash)
        dual = bool(getattr(v.app, "transfers35", None) and v.app.transfers35.rows)
        desired = round(175 * v.app.factor30) if entries else 1
        if self.stamp != desired:
            self.h.config(width=desired)
            self.stamp = desired
        old = self.entries
        self.entries = entries
        if bool(entries) != bool(old):
            self.h.configure(cursor="hand2" if entries else "", takefocus=bool(entries))
            if not entries:
                hover = self.hover
                self.leave()
                self.hover = hover
            elif self.hover:
                self.enter()
        if self.tip and entries != old:
            self.show()
        tasks = [x[0] for x in entries]
        c = self.h
        c.delete("all")
        if tasks:
            spin(c, 18, 19, 10, self.phase)
            text = tasks[0] + ("   +" + str(len(tasks) - 1) if len(tasks) > 1 else "")
            c.create_text(
                40, 19, anchor="w", text=text, fill="#d7f2ff", font=("Segoe UI Semibold", 10)
            )
        self.active = tasks
        v.app.after(40 if tasks else 150, self.refresh)
