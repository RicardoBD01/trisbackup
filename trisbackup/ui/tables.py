# Sort and paginate tabular data.


import json
import re
import unicodedata
from tkinter import ttk

from trisbackup.messages import message_text


# Manages the order preference of each table.
def save_order(table):
    path = getattr(table._root(), "sortfile39", None)
    if not path:
        return
    temp = path.with_suffix(".tmp")
    try:
        data = orders(path)
        data[table.key39] = [str(table.order), table.reverse]
        temp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")
        temp.replace(path)
    except OSError:
        pass


# Manages the order preference of each table.
def orders(path):
    try:
        data = json.loads(path.read_text(encoding="utf8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


# Prepare a natural order key to text.
def textkey(value):
    s = "".join(
        ch
        for ch in unicodedata.normalize("NFD", str(value).casefold())
        if not unicodedata.combining(ch)
    )
    return tuple((1, int(v)) if v.isdecimal() else (0, v) for v in re.split(r"(\d+)", s))


# Generates a stable key to identify the element.
def key(value):
    s = str(value).strip().removeprefix("≈").strip()
    if s in (
        "",
        "—",
        "-",
        message_text("profiles.unlimited"),
        message_text("profiles.no_expiry"),
        message_text("history.previous"),
    ):
        return None
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})(.*)", s)
    if m:
        return 1, (int(m[3]), int(m[2]), int(m[1]), textkey(m[4]))
    m = re.fullmatch(r"(\d+(?:[.,]\d+)?)\s*(B|KB|MB|GB|TB|min|días|%)?", s, re.I)
    if m:
        return 0, float(m[1].replace(",", ".")) * {
            "KB": 1000,
            "MB": 1e6,
            "GB": 1e9,
            "TB": 1e12,
        }.get((m[2] or "").upper(), 1)
    m = re.fullmatch(r"(\d+)\s*/\s*(\d+)", s)
    if m:
        return 2, (int(m[1]), int(m[2]))
    return 3, textkey(s)


# Orders rows for natural values without losing the identifiers.
class Table(ttk.Treeview):
    # Initialize this object's state and dependencies.
    def __init__(self, *a, **kw):
        self.order = None
        self.reverse = False
        self.labels38 = {}
        self.job38 = None
        self.external = None
        super().__init__(*a, **kw)
        self.key39 = None
        self.saved39 = None
        self.cell50 = None
        self.tip50 = None
        self.timer50 = None
        self.bind("<Motion>", self.hint50, add="+")
        for event in ("<Leave>", "<ButtonPress>", "<MouseWheel>", "<Unmap>", "<Destroy>"):
            self.bind(event, self.hide50, add="+")

    # Hide the face as soon as the face's up.
    def hide50(self, e=None):
        if self.timer50:
            self.after_cancel(self.timer50)
            self.timer50 = None
        if self.tip50 and self.tip50.winfo_exists():
            self.tip50.destroy()
        self.tip50 = None
        self.cell50 = None

    # Add an explanation with the controls.
    def hint50(self, e):
        key = (self.identify_row(e.y), self.identify_column(e.x))
        if self.cell50 == key:
            return
        self.hide50()
        if not all(key) or key[1] == "#0":
            return
        self.cell50 = key

        # Displays the viewing of the rows of the table with available data.
        def show():
            self.timer50 = None
            if not self.winfo_ismapped() or not self.exists(key[0]):
                return
            box = self.bbox(*key)
            if not box:
                return
            text = self.set(*key)
            font = ttk.Style(self).lookup("Treeview", "font") or "TkDefaultFont"
            if self.tk.call("font", "measure", font, text) + 12 <= box[2]:
                return
            root = self._root()
            tip = self.tip50 = ttk.Label(
                root, text=text, wraplength=445, padding=8, relief="solid", borderwidth=1
            )
            x = self.winfo_rootx() - root.winfo_rootx() + box[0]
            y = self.winfo_rooty() - root.winfo_rooty() + box[1]
            tip.place(
                x=max(0, min(x, root.winfo_width() - tip.winfo_reqwidth() - 8)),
                y=max(0, y - tip.winfo_reqheight() - 2),
            )
            tip.lift()

        self.timer50 = self.after(500, show)

    # Build Section Header.
    def heading(self, column, option=None, **kw):
        if "text" in kw and "command" not in kw:
            self.labels38[column] = kw["text"]
            if self.key39 is None:
                self.key39 = kw["text"] + "|" + ",".join(map(str, self["columns"]))
                path = getattr(self._root(), "sortfile39", None)
                if path:
                    self.saved39 = orders(path).get(self.key39)
            saved = self.saved39
            if (
                isinstance(saved, list)
                and len(saved) == 2
                and saved[0] == str(column)
                and type(saved[1]) is bool
            ):
                self.order = column
                self.reverse = saved[1]
                kw["text"] += " ▼" if self.reverse else " ▲"
            kw["command"] = lambda k=column: self.sort38(k)
        return super().heading(column, option, **kw)

    # Reverse or apply the order of the chosen column.
    def sort38(self, col):
        self.reverse = self.order == col and not self.reverse
        self.order = col
        save_order(self)
        for k, label in self.labels38.items():
            super().heading(k, text=label + ((" ▼" if self.reverse else " ▲") if col == k else ""))
        if self.external and self.external():
            return
        self.apply38()

    # Apply choice options to the rows of the table.
    def apply38(self):
        if self.order is None:
            return
        values = []
        empty = []
        for iid in self.get_children():
            v = key(self.set(iid, self.order))
            if v is None:
                empty.append(iid)
            else:
                values.append((v, iid))
        values.sort(key=lambda item: item[0], reverse=self.reverse)
        self.set_children("", *[iid for _, iid in values], *empty)

    # Do the next attempt after a wait.
    def defer38(self):
        if self.order is not None and self.job38 is None:
            # Executs operation of the rows of the table and communicates its result.
            def run():
                self.job38 = None
                if not self.external:
                    self.apply38()

            self.job38 = self.after_idle(run)

    # Incorporates the line while keeping the order applied.
    def insert(self, *a, **kw):
        item = super().insert(*a, **kw)
        self.defer38()
        return item

    # Apply the new value of the rows of the table.
    def set(self, item, column=None, value=None):
        r = super().set(item, column, value)
        if value is not None and self.order == column:
            self.defer38()
        return r
