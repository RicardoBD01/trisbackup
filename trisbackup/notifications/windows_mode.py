# Read notification restrictions without changing system settings.


import tkinter as tk
from tkinter import ttk

from trisbackup.messages import message_text

LABELS = {
    0: message_text("windows_mode.do_not_disturb_off"),
    1: message_text("windows_mode.do_not_disturb_priority_only"),
    2: message_text("windows_mode.do_not_disturb_alarms_only"),
    None: message_text("windows_mode.do_not_disturb_status_unavailable"),
}


# Check Windows Notifying Mode without changing them.
def read():
    try:
        from winrt.windows.ui.notifications import ToastNotificationManager

        mode = int(ToastNotificationManager.get_default().notification_mode)
        return mode if mode in LABELS else None
    except (ImportError, AttributeError, TypeError, ValueError, OSError, RuntimeError):
        return None


# Report the shell state without inspecting the active window or changing user preferences.
def shell_context():
    import ctypes

    try:
        state = ctypes.c_int()
        result = ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state))
        if not result:
            return {
                1: message_text("windows_mode.session_unavailable"),
                2: message_text("windows_mode.windows_busy"),
                3: message_text("windows_mode.full_screen_game"),
                4: message_text("windows_mode.presentation"),
                5: message_text("windows_mode.desktop_available"),
                6: message_text("windows_mode.quiet_period"),
                7: message_text("windows_mode.windows_app"),
            }.get(state.value, message_text("windows_mode.status_unavailable"))
    except (OSError, AttributeError):
        pass
    return message_text("windows_mode.status_unavailable")


# Show delivery restrictions independently of the application's permissions.
class Indicator:
    # Initialize this object's state and dependencies.
    def __init__(self, app, flow, prefs, book, delivery):
        self.app = app
        self.flow = flow
        self.prefs = prefs
        self.delivery = delivery
        self.text = tk.StringVar(app)
        self.mode = None
        self.diagnostic = ""
        prefs.mode57.configure(textvariable=self.text)
        # A separate line allows you to watch permissions and mode at once.
        self.line = ttk.Frame(flow.notice55.master)
        self.line.pack(fill="x", before=flow.review53, pady=(7, 0))
        ttk.Button(
            self.line,
            text=message_text("windows_mode.windows_notifications"),
            command=lambda: book.select(prefs.page),
        ).pack(side="right")
        label = ttk.Label(self.line, textvariable=self.text, justify="left")
        label.pack(side="left", expand=True, fill="x")
        self.line.bind("<Configure>", lambda e: label.configure(wraplength=max(145, e.width - 205)))
        self.refresh()
        app.after(10000, self.tick)
        app.bind("<FocusIn>", self.focus, add="+")

    # Updating the status when the window gets the focus.
    def focus(self, event):
        if event.widget == self.app:
            self.refresh()

    # Handle the next scheduled update.
    def tick(self):
        self.refresh()
        self.app.after(10000, self.tick)

    # Updating the visible data from Windows warnings.
    def refresh(self):
        mode = read()
        self.delivery.mode57 = mode
        if self.text.get() and mode == self.mode:
            return
        if self.text.get():
            self.delivery.log("Windows · " + LABELS[mode] + " · " + shell_context())
        self.mode = mode
        self.text.set(LABELS[mode])
        if (
            message_text("windows_mode.removed") in self.diagnostic
            or message_text("windows_mode.without_keeping_it") in self.diagnostic
        ):
            self.diagnostic = ""
            self.prefs.status55.set("")
            self.flow.notice55.pack_forget()

    # Reacts the diagnosis to show a useful indication.
    def diagnose(self, note):
        self.refresh()
        if message_text("windows_mode.removed") in note and self.mode in (1, 2):
            note = message_text("windows_mode.windows_saved_the_alert_without_keeping_it")
        self.diagnostic = note
        self.prefs.status55.set(note)
        line = self.flow.notice55
        if not note:
            line.pack_forget()
        elif not line.winfo_manager():
            line.pack(fill="x", before=self.flow.review53, pady=(5, 0))
        self.flow.warning55.configure(text=note)
