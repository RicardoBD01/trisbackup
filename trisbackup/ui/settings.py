# Edit appearance, language, startup and notification preferences.


import sys
import tkinter as tk
from tkinter import messagebox, ttk

from trisbackup.localization import LANGUAGES, apply_language
from trisbackup.messages import message_text
from trisbackup.notifications import preferences as policy
from trisbackup.notifications.center import ACCENTS
from trisbackup.ui.components import PALETTES


# Displays and saves the general configuration.
class Preferences:
    # Initialize this object's state and dependencies.
    def __init__(self, book, center, data, saved, startup, signature, summary, manage, log):
        self.page = p = ttk.Frame(book, padding=(23, 13))
        book.add(p, text=message_text("synchronization.settings"))
        from trisbackup.ui import workspace as workspace_module

        foot = ttk.Frame(p)
        foot.pack(side="bottom", fill="x", pady=7)
        ttk.Separator(p).pack(side="bottom", fill="x")
        p = workspace_module.scroller(p)
        scale = center.app.factor30
        self.notice = tk.StringVar(p)
        self.mode = tk.StringVar(p)
        self.accent = tk.StringVar(p)
        self.limit = tk.StringVar(p)
        self.auto, self.prevent, self.sound, self.allow = [tk.BooleanVar(p) for i in range(4)]

        # Build Section Header.
        def title(parent, s, n=13):
            ttk.Label(parent, text=s, font=("Segoe UI Semibold", n)).pack(anchor="w", pady=(2, 5))

        # Add an explanation with the controls.
        def hint(parent, s):
            h = ttk.Label(
                parent, text=s, style="Hint34.TLabel", wraplength=int(360 * scale), justify="left"
            )
            h.pack(fill="x", pady=(1, 6))
            parent.bind(
                "<Configure>", lambda e: h.configure(wraplength=max(100, e.width - 8)), add="+"
            )

        # Check the necessary conditions for general preferences.
        def check(parent, s, v):
            b = ttk.Checkbutton(parent, text=s, variable=v, cursor="hand2")
            b.pack(anchor="w", pady=2)
            return b

        # Creates a labeled input field.
        def field(parent, s, v, items, width=12):
            f = ttk.Frame(parent)
            f.pack(fill="x", pady=5)
            ttk.Label(f, text=s).pack(side="left")
            ttk.Combobox(f, textvariable=v, values=items, state="readonly", width=width).pack(
                side="right", padx=(5, 0)
            )

        title(p, message_text("synchronization.settings"), 19)
        body = ttk.Frame(p)
        body.pack(fill="both", expand=True, pady=5)
        body.columnconfigure((0, 1), weight=1, uniform="half")

        # Gather the same category settings.
        def section(r, c, s):
            f = ttk.Frame(body)
            f.grid(row=r, column=c, sticky="new", padx=(0, 20) if c == 0 else (20, 0), pady=(3, 9))
            if r:
                ttk.Separator(f).pack(fill="x", pady=(0, 9))
            title(f, s)
            return f

        a = section(0, 0, message_text("settings.appearance"))
        self.language = tk.StringVar(p)
        field(a, message_text("settings.language_idioma"), self.language, list(LANGUAGES))
        hint(
            a,
            message_text("settings.apply_language"),
        )
        self.swatches = []

        # Redraw the control using the current layout and theme.
        def draw(*_):
            for name, c in self.swatches:
                bg, card, fg, line, hover = PALETTES[name]
                selected = self.mode.get() == name
                c.configure(bg=center.bg34)
                c.delete("all")
                w = c.winfo_width()
                h = c.winfo_height()
                if w < 20:
                    continue
                edge = ("#55e5ce" if center.dark else "#00766b") if selected else "#758a95"
                c.create_rectangle(
                    2, 2, w - 3, h - 3, fill=bg, outline=edge, width=3 if selected else 1
                )
                c.create_rectangle(8, 9, w - 9, 32 * scale, fill=line, outline="")
                c.create_rectangle(
                    13, 14, 21, 32 * scale - 5, fill=ACCENTS[self.accent.get()], outline=""
                )
                c.create_line(27, 19, w - 17, 19, fill=fg, width=2)
                c.create_text(
                    w / 2,
                    h - 18 * scale,
                    text=("✓ " if selected else "") + name,
                    fill=fg,
                    font=("Segoe UI Semibold", 9),
                )

        strip = ttk.Frame(a)
        strip.pack(fill="x", pady=4)
        for i, name in enumerate(PALETTES):
            strip.columnconfigure(i, weight=1, uniform="themes")
            c = tk.Canvas(
                strip,
                height=round(70 * scale),
                width=1,
                highlightthickness=1,
                highlightbackground=center.bg34,
                highlightcolor="#00a996",
                takefocus=True,
                cursor="hand2",
            )
            c.grid(row=0, column=i, sticky="ew", padx=2)
            self.swatches.append((name, c))
            for k in ("<Button-1>", "<space>", "<Return>"):
                c.bind(k, lambda e, n=name: self.mode.set(n))
            c.bind("<Configure>", draw)
        field(a, message_text("settings.button_color"), self.accent, list(ACCENTS))
        hint(
            a,
            message_text("settings.theme_and_color_changes_are_saved_immediately"),
        )
        b = section(0, 1, message_text("settings.startup_and_background"))
        self.start = check(b, message_text("settings.start_when_i_sign_in_to_windows"), self.auto)
        check(b, message_text("settings.prevent_sleep_during_backups"), self.prevent)
        hint(
            b,
            message_text("settings.backups_continue_when_you_close_the_window"),
        )
        c = section(1, 0, message_text("center.notifications"))
        self.events55 = {}
        for key, caption in policy.EVENTS.items():
            opt = self.events55[key] = tk.StringVar(c)
            field(c, caption, opt, [policy.OFF, policy.QUIET, policy.SOUND, policy.FRONT], 19)
        field(
            c,
            message_text("settings.warn_when_free_space_falls_to"),
            self.limit,
            [str(n) + " %" for n in (5, 10, 15, 20, 25)],
        )
        hint(
            c,
            message_text("settings.off_still_keeps_a_history_with_sound"),
        )
        c = ttk.Frame(body)
        c.grid(row=1, column=1, sticky="new", padx=(20, 0), pady=(3, 9))
        ttk.Separator(c).pack(fill="x", pady=(0, 9))
        title(c, message_text("settings.windows_notifications"))
        self.mode57 = ttk.Label(c, font=("Segoe UI Semibold", 10), wraplength=int(330 * scale))
        self.mode57.pack(fill="x", pady=(0, 5))
        self.delivery_status = tk.StringVar(
            c, value=message_text("settings.no_notifications_have_been_sent_this_session")
        )
        ttk.Label(
            c, textvariable=self.delivery_status, wraplength=int(330 * scale), justify="left"
        ).pack(anchor="w", fill="x", pady=(0, 5))
        hint(c, message_text("settings.click_send_test_notification_then_click_the"))
        controls = ttk.Frame(c)
        controls.pack(fill="x", pady=4)
        self.native54 = tk.StringVar(c)

        # Displays the result of the check.
        def result54(text):
            self.native54.set("" if self.status55.get() == text else text)
            self.try54.config(state="normal")

        # Check your chosen settings before saving them.
        def test54():
            self.try54.config(state="disabled")
            self.native54.set(message_text("settings.waiting_for_windows_to_confirm"))
            center.app.test54(result54)

        # Open the settings of general preferences.
        def settings54():
            import os

            try:
                os.startfile("ms-settings:notifications")
            except OSError:
                self.native54.set(
                    message_text("settings.open_windows_settings_system_notifications")
                )

        self.try54 = ttk.Button(
            controls, text=message_text("settings.send_test_notification"), command=test54
        )
        self.try54.pack(side="left")
        ttk.Button(
            controls, text=message_text("settings.windows_settings"), command=settings54
        ).pack(side="left", padx=5)
        ttk.Label(c, textvariable=self.native54, wraplength=int(330 * scale), justify="left").pack(
            anchor="w"
        )
        hint(
            c,
            message_text("settings.if_alerts_only_reach_notification_center_open"),
        )
        self.status55 = tk.StringVar(c)
        ttk.Label(c, textvariable=self.status55, wraplength=int(335 * scale), justify="left").pack(
            anchor="w", fill="x"
        )
        ttk.Separator(c).pack(fill="x", pady=10)
        title(c, message_text("settings.retention_and_data"))
        f = c
        check(f, message_text("settings.allow_automatic_cleanup"), self.allow)
        hint(
            f,
            message_text("settings.apply_the_age_and_storage_limits_for"),
        )
        ttk.Button(f, text=message_text("settings.manage_data"), command=manage).pack(anchor="w")
        hint(f, message_text("settings.review_and_delete_backups_or_reset_the"))

        # Updating the visible data from general preferences.
        def reload():
            self.language.set(
                next(
                    (label for label, key in LANGUAGES.items() if key == data.get("language")),
                    "English",
                )
            )
            self.mode.set(center.theme)
            self.accent.set(center.accent)
            self.limit.set(str(center.limit) + " %")
            self.auto.set(startup(sys.executable))
            for key, opt in self.events55.items():
                opt.set(policy.mode(data, key))
            self.prevent.set(data.get("prevent", True))
            self.sound.set(data.get("sound", True))
            self.sig = signature()
            self.allow.set(data.get("consent") == self.sig)
            self.notice.set("")
            draw()

        self.reload = reload

        # Persist settings and refresh the active session without restarting transfers.
        def save():
            try:
                if self.allow.get() and self.sig != signature():
                    self.allow.set(False)
                    self.sig = signature()
                    self.notice.set(message_text("settings.limits_changed_review_cleanup_settings"))
                    return
                if self.allow.get() and data.get("consent") != signature():
                    if not messagebox.askyesno(
                        message_text("panel.retention"),
                        message_text(
                            "settings.allow_deletion_of_backups_under_these_limits", after="\n"
                        )
                        + summary(),
                        parent=book.winfo_toplevel(),
                        default="no",
                    ):
                        return
                current = startup(sys.executable)
                if self.auto.get() != current:
                    if not getattr(sys, "frozen", False):
                        raise ValueError(
                            message_text("settings.use_the_installed_app_to_configure_startup")
                        )
                    startup(sys.executable, self.auto.get())
                data["alerts55"] = {k: v.get() for k, v in self.events55.items()}
                self.sound.set(data["alerts55"]["problem"] in (policy.FRONT, policy.SOUND))
                data.update(
                    consent=signature() if self.allow.get() else "",
                    prevent=self.prevent.get(),
                    sound=self.sound.get(),
                )
                data["language"] = LANGUAGES.get(self.language.get(), "en")
                saved()
                apply_language(self.page.winfo_toplevel(), data["language"])
                center.save34(self.mode.get(), self.accent.get(), int(self.limit.get().split()[0]))
                for _, canvas in self.swatches:
                    canvas.configure(highlightbackground=center.bg34)
                draw()
                self.notice.set(message_text("settings.changes_saved"))
                log(
                    message_text("settings.settings_saved_start_with_windows", after=" ")
                    + (
                        message_text("settings.on")
                        if self.auto.get()
                        else message_text("settings.off")
                    )
                )
            except Exception as e:
                messagebox.showerror(
                    message_text("synchronization.settings"), str(e), parent=book.winfo_toplevel()
                )

        self.save = save
        ttk.Button(
            foot, text=message_text("settings.save_changes"), style="Go.TButton", command=save
        ).pack(side="right")
        ttk.Button(foot, text=message_text("settings.discard_changes"), command=reload).pack(
            side="right", padx=10
        )
        ttk.Label(foot, textvariable=self.notice).pack(side="left")
        reload()
        for v in [
            self.language,
            self.auto,
            self.prevent,
            self.sound,
            self.allow,
            self.limit,
            *self.events55.values(),
        ]:
            v.trace_add(
                "write",
                lambda *_: (self.notice.set(message_text("settings.unsaved_changes")), draw()),
            )

        # Apply the topic before confirming the adjustments.
        def preview(*_):
            if self.mode.get() not in PALETTES or self.accent.get() not in ACCENTS:
                return
            if (self.mode.get(), self.accent.get()) == (center.theme, center.accent):
                return
            try:
                center.save34(self.mode.get(), self.accent.get(), center.limit)
            except OSError:
                self.notice.set(message_text("settings.could_not_save_the_theme_check_folder"))
                return
            for _, canvas in self.swatches:
                canvas.configure(highlightbackground=center.bg34)
            draw()

        for v in [self.mode, self.accent]:
            v.trace_add("write", preview)

        # Rearm the options as you enter the Section.
        def entering(*_):
            if book.select() == str(self.page):
                getattr(center.app, "permissions55", lambda: None)()
            if book.select() == str(self.page) and self.sig != signature():
                self.sig = signature()
                self.allow.set(data.get("consent") == self.sig)

        book.bind("<<NotebookTabChanged>>", entering, add="+")
