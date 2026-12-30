# Select the notification channel and handle fallback delivery.

import tkinter as tk
import winsound
from collections import deque

from trisbackup.localization import notice
from trisbackup.messages import message_text
from trisbackup.notifications import preferences as policy


# Check if the application can show a foreground notice.
def foreground(app):
    try:
        import win32gui

        if not app.winfo_viewable() or app.grab_current():
            return False
        handle = app.winfo_id()
        return win32gui.GetForegroundWindow() in (handle, win32gui.GetParent(handle))
    except (KeyError, tk.TclError, AttributeError, OSError):
        return False


# Summarize the status of the delivery of warnings to show to the user.
def describe(text):
    if message_text("cycle.quarantined") in text:
        return text.split(" · ")[0] + message_text(
            "delivery.has_a_recording_that_needs_review_the", before=" "
        )
    if message_text("application.camera_offline") in text:
        return (
            message_text("delivery.could_not_connect_to", after=" ")
            + text.replace("ERROR · ", "").split(" · ")[0]
            + message_text("delivery.check_the_camera_connection")
        )
    return text


# Coordinates delivery to Windows and main window cards.
class Delivery:
    # Initialize this object's state and dependencies.
    def __init__(self, app, center, settings, log):
        self.app = app
        self.center = center
        self.settings = settings
        self.log = log
        self.card = None
        self.queue = deque(maxlen=12)
        self.pending = False
        self.saved57 = deque(maxlen=12)
        self.mode57 = None
        self.current57 = None
        app.bind("<FocusIn>", self.back, add="+")

    # Reforms the retention notices after re-applying.
    def back(self, e):
        if self.pending:
            self.app.after_idle(self.remind)

    # Reforms the retention notices after re-applying.
    def remind(self):
        if self.pending and foreground(self.app):
            self.pending = False
            saved = list(self.saved57)
            self.saved57.clear()
            if not self.center.unread:
                return
            if not saved:
                self.show(
                    message_text("delivery.recent_notifications"),
                    message_text("delivery.check_the_latest_backup_activity"),
                    self.center.open,
                )
            elif len(saved) == 1:
                title, text, action = saved[0]
                self.show(title, text, action, False, False)
            else:
                title, text, _ = saved[-1]
                self.show(
                    message_text("delivery.recent_notifications_aa3b6b", f"{len(saved)}"),
                    title + " · " + text,
                    self.center.open,
                    False,
                    False,
                )

    # Keep the notice if Windows doesn 't show them.
    def fallback(self, title, text, action=None):
        if self.current57 == (title, text) or any(v[:2] == (title, text) for v in self.queue):
            return
        if foreground(self.app):
            self.show(title, text, action)
        else:
            if not any(v[:2] == (title, text) for v in self.saved57):
                self.saved57.append((title, text, action))
            self.pending = True

    # Sends out a request for the delivery of warnings and controls the response.
    def send(self, native, tray, title, text, warning=False, action=None):
        action = action or self.center.open
        key = policy.TITLES.get(title, "problem" if warning else "backup")
        choice = policy.mode(self.settings, key)
        if choice == policy.OFF:
            return
        text = describe(text)
        visible = foreground(self.app)
        if visible:
            self.show(title, text, action, warning, choice == policy.FRONT)
        if native and native.send(
            title, text, action, mirrored=visible, audible=choice == policy.SOUND
        ):
            # Some teams do not emit the backup event with Do No To Mess.
            mode = getattr(native, "last_mode", None)
            if mode not in (0, 1, 2):
                mode = self.mode57
            if not visible and mode in (1, 2):
                self.fallback(title, text, action)
            return
        if visible:
            return
        if not tray or not tray.balloon(title, text, warning, action):
            self.log(message_text("delivery.notification_saved_in_the_app", after=" ") + title)
            self.fallback(title, text, action)

    # Displays an overview of the delivery of warnings with available data.
    def show(self, title, text, action=None, warning=False, ring=False):
        if not foreground(self.app):
            self.pending = True
            return
        if self.card is not None:
            item = (title, text, action, warning, ring)
            if warning and not self.warning:
                self.queue.appendleft(item)
                self.dismiss()
            elif not any(v[:2] == item[:2] for v in self.queue):
                self.queue.append(item)
            return
        self.current57 = (title, text)
        self.warning = warning
        accent = "#ffcc83" if warning else "#7cf3da"
        bg = "#13294a"
        card = self.card = tk.Frame(
            self.app, bg=bg, highlightthickness=1, highlightbackground=accent, padx=15, pady=11
        )
        card.keep50 = True
        self.app.inline38 = card

        # Creates a button and links the corresponding action.
        def button(label, command):
            b = tk.Button(
                card,
                text=notice(label),
                command=command,
                relief="flat",
                bd=0,
                bg=bg,
                fg=accent,
                activebackground="#25477a",
                activeforeground="white",
                cursor="hand2",
                font=("Segoe UI Semibold", 10),
            )
            b.keep50 = True
            return b

        # Open the target of the selected notice.
        def visit():
            self.dismiss()
            (action or self.center.open)()

        button(message_text("authorization.close"), self.dismiss).grid(
            row=0, column=1, sticky="ne", padx=(10, 0)
        )
        for row, value in enumerate([title, text]):
            w = tk.Label(
                card,
                text=notice(value, preserve=row == 1),
                wraplength=330,
                justify="left",
                anchor="w",
                bg=bg,
                fg=accent if row == 0 else "white",
                font=("Segoe UI Semibold" if row == 0 else "Segoe UI", 11 if row == 0 else 10),
            )
            w.keep50 = True
            w.grid(row=row, column=0, columnspan=row + 1, sticky="w", pady=3)
        button(message_text("delivery.view_details"), visit).grid(row=2, column=0, sticky="w")
        card.place(relx=1, rely=1, x=-22, y=-22, anchor="se")
        card.lift()
        self.log(message_text("delivery.in_app_notification", after=" ") + title)
        # A single sound after drawing the card and only if it's still close up.
        if ring:
            card.after(180, lambda: self.sound(card, True))
        # The retainer's warnings are held longer and have no other sound.
        card.after(22000 if self.mode57 in (1, 2) else 18000 if warning else 8500, self.dismiss)

    # Retiring only if the card remains visible.
    def sound(self, card, requested=False):
        if (
            self.card is card
            and (requested or self.settings.get("sound", True))
            and card.winfo_viewable()
            and card.winfo_width() > 1
            and foreground(self.app)
        ):
            try:
                winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
            except (OSError, RuntimeError):
                self.log(message_text("delivery.could_not_play_notification_sound"))

    # Withdraw the visible element and care for the following.
    def dismiss(self):
        if self.card:
            self.card.destroy()
            self.card = None
            self.current57 = None
        if not foreground(self.app):
            waiting = list(self.queue)
            self.queue.clear()
            for item in waiting:
                self.fallback(*item[:3])
        elif self.queue:
            self.show(*self.queue.popleft())
