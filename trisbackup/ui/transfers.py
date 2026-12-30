# Display independent upload and download progress.


import tkinter as tk

from trisbackup.messages import message_text


# Calculates the percentage transferred.
def percent(n):
    return f"{min(99.9, max(0, n)):.1f} %".replace(".", ",")


# Retains measures of a sense of transfer.
class State:
    # Initialize this object's state and dependencies.
    def __init__(self):
        self.rows = {}

    # Integrates an event into progress metrics.
    def observe(self, e):
        kind = e.get("kind")
        if "reset" in e or "errors" in e or "retry28" in e:
            self.rows.clear()
        if "end35" in e:
            self.rows.pop(e["end35"], None)
        if kind in ("down", "up"):
            if not e.get("total") or e["pct"] >= 100:
                self.rows.pop(kind, None)
                return
            prev = self.rows.get(kind, {})
            self.rows[kind] = dict(
                prev,
                pct=e["pct"],
                text=e["text"],
                speed=e.get("rate36", 0),
                elapsed55=e.get("elapsed36"),
                done=e.get("bytes29", 0),
                total=e["total"],
                camera=e.get("name54", "") if kind == "down" else prev.get("camera", ""),
                phase="",
            )
            if kind == "up" and "name54" in e:
                self.rows[kind]["account54"] = e["name54"]
        elif kind == "clip54" and "down" in self.rows:
            self.rows["down"].update(
                begin54=e["begin54"], end54=e["end54"], index54=e["index54"], batch54=True
            )
        elif kind == "upload-file" and "up" in self.rows:
            row = self.rows["up"]
            if "camera" in e:
                row.update(
                    camera=e["camera"],
                    phase="",
                    account54=e.get("account", ""),
                    begin54=e.get("begin54"),
                    end54=e.get("end54"),
                    batch54=e.get("batch54", True),
                    index54=e.get("path", "").lower().endswith(".csv"),
                )
            elif e.get("checking"):
                row["phase"] = message_text("transfers.verifying_file")
            elif e.get("waiting"):
                row["phase"] = e["waiting"]
            elif e.get("verified"):
                row["phase"] = message_text("summary.verified_file")

    # Summarize the status of performance indicators to show to the user.
    def describe(self, k):
        r = self.rows[k]
        return "\n".join(s for s in [r["camera"], r["text"], r["phase"]] if s)

    # Summarize the active transfer for the header.
    def headline(self):
        if len(self.rows) == 2:
            return message_text("transfers.downloading_from_the_sd_card_and_uploading")
        if "up" in self.rows:
            return message_text("backup.uploading_files_to_the_cloud")
        if "down" in self.rows:
            return message_text("backup.downloading_from_the_sd_card")


# Shows independent progress from downloads and uploads.
class Summary(State):
    # Initialize this object's state and dependencies.
    def __init__(self, app, top, badge, actions):
        super().__init__()
        self.app = app
        self.badge = badge
        self.actions = actions
        self.root = tk.Frame(top, bg=top.cget("bg"))
        self.tip = None
        self.timer = None
        self.inside = False
        self.buttons = {}
        self.lines = {}
        self.widgets = {}
        self.colors = {"down": "#6edaff", "up": "#69ebbe"}
        self.names = {
            "down": message_text("transfers.download"),
            "up": message_text("transfers.upload"),
        }
        self.dest = {"down": message_text("backup.my_backup"), "up": message_text("tray.uploads")}
        for index, k in enumerate(self.names):
            f = tk.Frame(self.root, bg="#173343")
            f.grid(row=0, column=index, padx=4)
            b = tk.Button(
                f,
                command=lambda key=k: self.go(key),
                font=("Segoe UI Semibold", 10),
                width=18,
                anchor="center",
                bd=0,
                highlightthickness=1,
                highlightbackground="#173343",
                highlightcolor=self.colors[k],
                bg="#173343",
                activebackground="#214859",
                activeforeground="white",
                pady=3,
            )
            b.pack(fill="x")
            b.bind("<Return>", lambda e, key=k: self.go(key))
            line = tk.Canvas(f, bg="#345366", height=4, width=1, highlightthickness=0)
            line.pack(fill="x")
            line.bind("<Button-1>", lambda e, key=k: self.go(key))
            line.bind("<Configure>", lambda e, key=k: self.paint(key))
            self.buttons[k] = b
            self.lines[k] = line
            self.bind(f)
        self.root.pack(side="right", before=badge, padx=5)
        self.root.bind("<Unmap>", lambda e: self.close())
        app.bind("<Escape>", lambda e: self.close(), add="+")

    # Associates the action or profile to its destination.
    def bind(self, w):
        w.bind("<Enter>", self.enter)
        w.bind("<Leave>", self.leave)
        w.bind("<FocusIn>", self.enter)
        w.bind("<FocusOut>", self.leave)
        for x in w.winfo_children():
            self.bind(x)

    # Highlights control as the pointer enters.
    def enter(self, *_):
        self.inside = True
        if self.timer:
            self.root.after_cancel(self.timer)
            self.timer = None
        if not self.tip:
            self.timer = self.root.after(230, self.show)

    # Retract the sign as the pointer goes out.
    def leave(self, *_):
        self.inside = False
        if self.timer:
            self.root.after_cancel(self.timer)
        self.timer = self.root.after(220, self.close)

    # Frees the active resources of the indicators of achievement.
    def close(self):
        if self.timer:
            self.root.after_cancel(self.timer)
            self.timer = None
        if self.tip:
            self.tip.destroy()
            self.tip = None
            self.widgets.clear()
        self.inside = False

    # Moves the view to the select destination.
    def go(self, k):
        self.close()
        self.actions[k]()

    # Looks at the indicators of achievement with available data.
    def show(self):
        self.timer = None
        if not self.inside:
            return
        s = self.app.factor30
        self.tip = tk.Frame(
            self.app,
            bg="#122c3c",
            highlightbackground="#537686",
            highlightthickness=1,
            padx=14,
            pady=8,
        )
        for k in self.names:
            box = tk.Frame(self.tip, bg="#122c3c")
            box.pack(fill="x", pady=5)
            head = tk.Label(
                box, anchor="w", font=("Segoe UI Semibold", 11), fg=self.colors[k], bg="#122c3c"
            )
            head.pack(fill="x")
            detail = tk.Label(
                box,
                wraplength=round(395 * s),
                justify="left",
                anchor="w",
                fg="#f3f9fc",
                bg="#122c3c",
                font=("Segoe UI", 10),
            )
            detail.pack(fill="x")
            link = tk.Button(
                box,
                bd=0,
                command=lambda key=k: self.go(key),
                text=message_text("tray.open", after=" ") + self.dest[k] + "  →",
                font=("Segoe UI Semibold", 10),
                bg="#22475a",
                activebackground="#30576a",
                activeforeground="white",
                padx=8,
                pady=3,
            )
            link.pack(anchor="w", pady=(5, 1))
            self.widgets[k] = head, detail, link
            self.paint(k)
        self.bind(self.tip)
        x = self.root.winfo_rootx() - self.app.winfo_rootx() + self.root.winfo_width()
        y = self.root.winfo_rooty() - self.app.winfo_rooty() + self.root.winfo_height() + 2
        self.tip.place(x=x, y=y, anchor="ne", width=round(430 * s))
        self.tip.lift()

    # Refreshes current data from on-screen performance indicators.
    def paint(self, k):
        on = k in self.rows
        value = self.rows[k]["pct"] if on else 0
        title = self.names[k] + "  " + (percent(value) if on else "—")
        color = self.colors[k] if on else "#99aeba"
        self.buttons[k].configure(
            text=title,
            fg=color,
            disabledforeground=color,
            state="normal",
            takefocus=True,
            cursor="hand2",
        )
        line = self.lines[k]
        line.configure(cursor="hand2")
        line.delete("all")
        if on:
            line.create_rectangle(0, 0, line.winfo_width() * value / 100, 5, fill=color, width=0)
        if k in self.widgets:
            h, d, l = self.widgets[k]
            h.configure(text=title, fg=color)
            d.configure(
                text=self.describe(k) if on else message_text("activity.no_active_transfer")
            )
            l.configure(
                fg=self.colors[k],
                cursor="hand2",
                text=(
                    message_text("tray.open", after=" ") + self.dest[k]
                    if on
                    else (
                        message_text("transfers.download_history")
                        if k == "down"
                        else message_text("transfers.upload_history")
                    )
                )
                + "  →",
            )

    # Integrates an event into progress metrics.
    def observe(self, e):
        before = {k: r.copy() for k, r in self.rows.items()}
        super().observe(e)
        if before == self.rows:
            return
        if self.rows:
            self.badge.pack_forget()
        elif not self.badge.winfo_manager():
            self.badge.pack(side="right", before=self.app.activity35.h)
        for k in self.names:
            self.paint(k)
