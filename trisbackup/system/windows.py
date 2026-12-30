# Coordinate desktop windows and single-instance activation.

import os
import tkinter as tk
from hashlib import sha256

import win32api
import win32event
import win32gui

from trisbackup.messages import message_text


# Identifies the Windows event from the current instance.
def event_name(base):
    key = sha256(os.path.normcase(str(base.resolve())).encode("utf8")).hexdigest()
    return "Local\\TrisBackupRestore_" + key


# Asking an active instance to restore the window.
def notify(base):
    try:
        event = win32event.OpenEvent(2, False, event_name(base))
        try:
            win32event.SetEvent(event)
        finally:
            event.Close()
        return True
    except win32api.error:
        return False


# Manages the light and window restoration of the application.
class Windows:
    # Initialize this object's state and dependencies.
    def __init__(self, app, base):
        self.app = app
        self.modal = None
        self.focus = None
        self.closing = False
        self.signal = win32event.CreateEvent(None, False, False, event_name(base))
        app.bind("<Unmap>", self.hide, add="+")
        app.bind("<Map>", self.show, add="+")
        app.after(250, self.poll)

    # Processes available results without blocking the interface.
    def poll(self):
        if self.closing:
            return
        if win32event.WaitForSingleObject(self.signal, 0) == 0:
            self.restore()
        self.app.after(250, self.poll)

    # Hide the face as soon as the face's up.
    def hide(self, e):
        if e.widget != self.app or self.closing:
            return
        w = self.app.grab_current()
        if isinstance(w, tk.Toplevel):
            self.modal = w
            self.focus = w.focus_lastfor()
            w.grab_release()

    # Displays a view of Windows windows with available data.
    def show(self, e):
        if e.widget == self.app and self.modal is not None:
            self.app.after_idle(self.resume)

    # The outstanding work of today's selection continues.
    def resume(self):
        if self.closing or self.app.state() in ("iconic", "withdrawn"):
            return
        w = self.modal
        self.modal = None
        if not w or not w.winfo_exists():
            return
        if self.app.grab_current() not in (None, w):
            return
        if not w.winfo_viewable():
            w.deiconify()
        w.lift()
        w.grab_set()
        focus = self.focus
        self.focus = None
        if not focus or not focus.winfo_exists() or not focus.winfo_viewable():
            focus = w
        focus.focus_force()

    # Reforms the preserved status of Windows windows.
    def restore(self):
        if self.closing:
            return
        h = win32gui.GetParent(self.app.winfo_id())
        if win32gui.IsIconic(h):
            self.app.deiconify()
        elif self.app.state() == "withdrawn":
            self.app.deiconify()
        self.app.update_idletasks()
        self.resume()
        w = self.app.grab_current() or self.app
        if w == self.app:
            steps = getattr(self.app, "steps27", None)
            if steps and steps.winfo_exists() and steps.winfo_viewable():
                w = steps
        if not isinstance(w, (tk.Toplevel, tk.Tk)):
            self.app.lift()
            w.lift()
            (w.focus_lastfor() or w).focus_force()
            return w
        if not w.winfo_viewable():
            w.deiconify()
        w.lift()
        focus = w.focus_lastfor()
        (focus if focus and focus.winfo_viewable() else w).focus_force()
        return w

    # Requests confirmation before applying the operation.
    def confirm(self, ask):
        if self.closing:
            return True
        w = self.modal or self.app.grab_current()
        if w is not None and w.winfo_exists():
            self.restore()
            if not ask(
                message_text("windows.quit_tris_backup"),
                message_text("windows.a_window_is_still_open_quitting_will"),
                parent=w,
                default="no",
            ):
                self.restore()
                return False
        self.closing = True
        return True
