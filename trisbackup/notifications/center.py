# Route in-app notifications to the relevant view.


import tkinter as tk
from collections import deque
from tkinter import ttk

from trisbackup.cloud import catalog as lib
from trisbackup.cloud import origin as source_labels
from trisbackup.messages import message_text
from trisbackup.system import history as history_module
from trisbackup.ui import components as components_module
from trisbackup.ui.navigation import DARK, button

ACCENTS = {
    message_text("center.jade"): "#006d72",
    message_text("center.blue"): "#175eab",
    message_text("center.purple"): "#6249a9",
}


# Determines if it's appropriate to notify about little space.
def space_event(a, o, limit):
    free = o.get("free")
    total = o.get("total")
    low = bool(total and free is not None and free / total * 100 <= limit)
    near = bool(a.get("gb") and o.get("app", 0) and o["app"] >= a["gb"] * 1e9 * (1 - limit / 100))
    if not low and not near:
        return
    text = source_labels.label(a) + "   ·   "
    if low:
        text += message_text(
            "center.gb_available_in_the_account", f"{free / 1000000000.0:.2f}", after=" "
        )
    if near:
        text += message_text("center.approaching_the_backup_limit")
    return text


from trisbackup.ui import appearance as appearance_module

components_module.PALETTES = appearance_module.PAPER
ACCENTS = appearance_module.ACC


# Keep the warnings and open your destination to the application.
class Center:
    # Initialize this object's state and dependencies.
    def __init__(self, app, top, sty, v, base):
        self.app = app
        self.sty = sty
        self.v = v
        self.file = base / "appearance.json"
        cfg = lib.read(self.file)
        self.dark = bool(cfg.get("dark"))
        self.theme = cfg.get(
            "theme", message_text("center.dark") if self.dark else message_text("center.light")
        )
        if self.theme not in components_module.PALETTES:
            self.theme = message_text("center.light")
        self.dark = self.theme != message_text("center.light")
        self.accent = cfg.get("accent", message_text("center.jade"))
        self.limit = cfg.get("limit", 10)
        self.events = deque(reversed(list(history_module.notices(base))), maxlen=160)
        self.unread = 0
        self.current = {}
        self.win = None
        self.badge = button(top, message_text("center.notifications"), self.open)
        self.badge.pack(side="left", padx=(12, 6))
        self.apply()
        app.bind_all("<Map>", self.mapped, add="+")
        self.check()

    # Check the necessary conditions for the information centre.
    def check(self):
        active = {}
        for a in self.v.view.accounts:
            o = lib.read(lib.folder(self.v.view.base, a) / "index.json")
            text = space_event(a, o, self.limit)
            if text:
                active[a["id"]] = text
                if text != self.current.get(a["id"]):
                    self.add(message_text("center.storage"), text)
        self.current = active

    # Incorporates an item into the notice centre's register.
    def add(self, kind, text):
        now = history_module.now()
        if self.events and self.events[0][1:] == (kind, text):
            return
        history_module.notice(self.file.parent, (now, kind, text))
        self.events.appendleft((now, kind, text))
        if hasattr(self, "notify55"):
            if kind == message_text("center.storage"):
                self.notify55(message_text("center.low_storage"), text, True, self.open)
            if kind == message_text("profiles.connection_d70cf0"):
                self.notify55(
                    message_text("center.camera_status"),
                    text,
                    message_text("connection.offline_b0d9c8") in text.lower(),
                    self.open,
                )
        if self.win and self.win.winfo_exists():
            self.render()
        else:
            self.unread += 1
            self.badge.config(text=message_text("center.notifications_3bda74", f"{self.unread}"))

    # Open the viewing of the information centre with the current selection.
    def open(self):
        from trisbackup.ui import workspace as workspace_module

        return workspace_module.notices(self)

    # Save the information centre changes for the next session.
    def save34(self, theme, accent, limit):
        lib.atomic(
            self.file,
            dict(
                theme=theme, dark=theme != message_text("center.light"), accent=accent, limit=limit
            ),
        )
        self.theme = theme
        self.accent = accent
        self.dark = theme != message_text("center.light")
        self.limit = limit
        self.apply()
        self.check()

    # Adjust your vision as you display them on screen.
    def mapped(self, event):
        if isinstance(event.widget, tk.Misc):
            self.color(event.widget)

    # Gets the color associated with the status of the notice.
    def color(self, x):
        if getattr(x, "keep50", False):
            return
        if isinstance(x, (tk.Tk, tk.Toplevel)):
            x.configure(bg=self.bg34)
            return
        if isinstance(x, ttk.Widget):
            if isinstance(x, ttk.Label) and x.cget("foreground"):
                if not hasattr(x, "fg20"):
                    x.fg20 = x.cget("foreground")
                x.configure(foreground="#c1ddea" if self.dark else x.fg20)
            return
        if not isinstance(
            x, (tk.Tk, tk.Toplevel, tk.Frame, tk.Label, tk.Button, tk.Canvas, tk.Listbox)
        ):
            return
        if (
            isinstance(x, tk.Button)
            and x.cget("anchor") == "w"
            and x.cget("background") in ("#155062", DARK)
        ):
            return
        if not hasattr(x, "old20"):
            x.old20 = {k: x.cget(k) for k in ("background", "foreground") if k in x.keys()}
        props = x.old20.copy()
        bg = str(props.get("background", ""))
        if bg == "#0d2234":
            props["background"] = "#000000" if self.theme == message_text("center.black") else bg
        elif bg == "#006d72":
            props["background"] = ACCENTS[self.accent]
        elif self.dark and bg.lower() in (
            "white",
            "#ffffff",
            "#edf3f6",
            "#d8e7ed",
            "#dce7ed",
            "#e6f3f9",
            "#e2f5f0",
            "#e3edf5",
            "#f1f5f8",
            "systembuttonface",
            "#e8f0f6",
            "#f0f0f0",
        ):
            props["background"] = self.card34 if bg == "white" else self.bg34
            if "foreground" in props:
                props["foreground"] = "#dcedf7"
        else:
            if not getattr(x, "themed20", False):
                return
        x.themed20 = True
        x.config(**props)

    # Apply the chosen options at the information centre.
    def apply(self):
        if self.dark != (self.theme != message_text("center.light")):
            self.theme = message_text("center.dark") if self.dark else message_text("center.light")
        self.bg34, self.card34, fg = components_module.PALETTES[self.theme][:3]
        bg, card = self.bg34, self.card34
        sty = self.sty
        accent = ACCENTS[self.accent]
        for name in [
            "TFrame",
            "TLabel",
            "TCheckbutton",
            "TRadiobutton",
            "TLabelframe",
            "TLabelframe.Label",
        ]:
            sty.configure(name, background=bg, foreground=fg)
        for name in ["Treeview", "TEntry", "TCombobox"]:
            sty.configure(
                name, background=card, fieldbackground=card, foreground=fg, insertcolor=fg
            )
        from trisbackup.ui import forms as forms_module

        forms_module.colors(sty, card, fg)
        sty.configure(
            "Treeview.Heading", background=card if self.dark else "#dbe9f0", foreground=fg
        )
        sty.configure("Go.TButton", background=accent)
        sty.configure("TButton", background="#294758" if self.dark else "#d9e7ee", foreground=fg)
        if self.dark:
            sty.map("TButton", background=[("active", "#34586f"), ("pressed", "#356683")])
        else:
            sty.map("TButton", background=[("active", "#c4dfe9"), ("pressed", "#a6cbd6")])

        # Check children's checks to update the issue.
        def walk(x):
            self.color(x)
            if isinstance(x, ttk.Treeview):
                x.tag_configure("ok", foreground="#ccefe8" if self.dark else "#075c59")
                x.tag_configure("warn", foreground="#ffc980" if self.dark else "#913906")
            for child in x.winfo_children():
                walk(child)

        walk(self.app)
        components_module.theme(self)
        if hasattr(self.app, "profiles50"):
            self.app.profiles50.draw()
        if hasattr(self.v.view, "summary50"):
            from trisbackup.ui import workspace as workspace_module

            workspace_module.show_summary(self.v.view)
        if self.win and self.win.winfo_exists():
            self.render()
        self.v.dark20 = self.dark
        self.v.paint()
