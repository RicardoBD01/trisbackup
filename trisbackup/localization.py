# Translate presentation strings without changing saved settings, routes or cloud identifiers.
import re
import tkinter as tk
from functools import lru_cache

from trisbackup.messages import LANGUAGES, SOURCE, TemplateText, catalog

_enum_values = frozenset(SOURCE.values())
_catalog = {}
_phrases = None
_profiles = {}
_notice_code = "es"
_ui_code = "es"
_days = {"lu", "ma", "mi", "ju", "vi", "sá", "do"}
_literal = re.compile(
    r"(?:https?://|[a-zA-Z]:[\\/]|\\\\)\S+|[\w.-]+@[\w.-]+|[\w.-]+\.(?:csv|mp4|json|sqlite|h26x)\b",
    re.I,
)


# Avoid re-translating notifications when their language changes before the next restart.
class Rendered(str):
    pass


# Build the fallback phrase matcher for historical events and composite captions.
@lru_cache(maxsize=None)
def table(code):
    if code == "es":
        return {}, None
    target = catalog(code)
    pairs = {
        s: target[k]
        for k, s in SOURCE.items()
        if k != "_language" and not k.startswith("units.") and s != target[k] and "{" not in s
    }
    phrases = sorted(pairs.keys() - _days, key=lambda x: (-len(x), x))
    return pairs, re.compile(r"(?<![\w.])(?:" + "|".join(map(re.escape, phrases)) + r")(?![\w])")


# Change delivery language immediately, without changing stored notification types or actions.
def set_notice_language(code):
    global _notice_code
    _notice_code = code if code in LANGUAGES.values() else "es"


# Use the same translator for Windows toasts, tray balloons and in-app notifications.
def notice(value, *, preserve=False):
    return Rendered(translate(value, preserve=preserve, code=_notice_code))


# Set the session language and attach the Tk display adapter once.
def install(root, code, profiles=None):
    global _catalog, _phrases, _profiles, _ui_code
    _profiles = profiles or {}
    set_notice_language(code)
    _ui_code = _notice_code
    _catalog, _phrases = table(_ui_code)
    if not isinstance(root.tk, Display):
        root.tk = Display(root)


# Read only the versioned choice written by this user's installer.
def setup_choice(version):
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\TrisBackup\Installer") as key:
            value = winreg.QueryValueEx(key, "Language")[0]
    except OSError:
        return None
    return value if value in (version + ":en", version + ":es") else None


# Apply a new installer selection once. Later preference changes take precedence.
def profile_language(data, setup=None):
    if setup and data.get("setup_language") != setup:
        data.update(language=setup.split(":")[-1], setup_language=setup)
    if data.get("language") not in LANGUAGES.values():
        data["language"] = "en"
    return data["language"]


# Refresh visible content in place and leave camera and cloud workers running.
def apply_language(root, code):
    previous = _ui_code
    install(root, code, _profiles)
    if previous != _ui_code:
        root.tk.refresh()
        refresh_tray = getattr(root, "refresh_tray_language", None)
        if refresh_tray:
            refresh_tray()
        root.event_generate("<<LanguageChanged>>", when="tail")


# Keep names chosen by the user out of translation, including names inside notification bodies.
def protected_names():
    return {
        str(item[field])
        for group, field in (("cams", "name"), ("cams", "cloud"), ("accounts", "alias"))
        for item in _profiles.get(group, [])
        if item.get(field)
    }


# Translate interface fragments while retaining names, paths, IDs and dates verbatim.
def translate(value, *, preserve=False, code=None):
    if isinstance(value, Rendered):
        return value
    code = code or _ui_code
    words, matcher = table(code)
    if not words or not isinstance(value, str) or not value:
        return value
    names = protected_names()
    if preserve and value in names:
        return value
    if isinstance(value, TemplateText):
        key, args, before, after = value.template
        translated = [translate(arg, preserve=True, code=code) for arg in args]
        return before + catalog(code)[key].format(*translated) + after
    if value in words:
        return words[value]
    if value.isascii() and not any(c.isalpha() for c in value):
        return value

    # Only protect paths when they are not part of a complete localized instruction.
    def render(line):
        trimmed = line.strip()
        if trimmed in words and trimmed not in names:
            return line.replace(trimmed, words[trimmed], 1)
        if trimmed in names:
            return line
        spans = [m.span() for m in _literal.finditer(line)]
        for name in names:
            if name in line:
                spans.extend(
                    m.span() for m in re.finditer(r"(?<!\w)" + re.escape(name) + r"(?!\w)", line)
                )

        # Preserve data tokens while translating their surrounding labels.
        def replace(match):
            if any(a <= match.start() and match.end() <= b for a, b in spans):
                return match.group()
            return words[match.group()]

        result = matcher.sub(replace, line)
        if not spans:
            result = re.sub(
                r"(?<![\d.])(\d+),(\d{1,2})(?=\s*(?:%|[KMG]i?B|Mbps|de\b))", r"\1.\2", result
            )
        if result != line or re.search(r"\d de \d", line):
            of = catalog(code)["units.of"]
            to = catalog(code)["units.to"]
            result = re.sub(r"(\d+) de (\d+)", lambda m: f"{m[1]} {of} {m[2]}", result)
            result = re.sub(r"(\d+) a (\d+)", lambda m: f"{m[1]} {to} {m[2]}", result)
            result = re.sub(r"(?<=\d) de (?=\d)", lambda _: f" {of} ", result)
            result = re.sub(r"(?<=\d) min de (?=\d)", lambda _: f" min {of} ", result)
            result = re.sub(r"(?<=\d) s de (?=\d)", lambda _: f" s {of} ", result)
            result = result.replace("¿", "")
        return result

    return "\n".join(map(render, value.split("\n")))


# Mirror label variables and enum choices without translating editable text.
class Display:
    # Initialize this object's state and dependencies.
    def __init__(self, root):
        self.raw = root.tk
        self.root = root
        self.mirrors = {}
        self.choices = {}
        self.captions = {}
        self.trees = set()
        self.tabs = set()
        self.notebooks = set()
        self.refreshers = []
        self.labels = {}
        self.windows = {}
        self.updating = False

    # Change controlled choices without overwriting user input or firing selection events.
    def refresh(self):
        raw = self.raw.call
        self.updating = True
        try:
            for path, title in list(self.windows.items()):
                if raw("winfo", "exists", path):
                    raw("wm", "title", path, translate(title))
            for path, mapping in list(self.choices.items()):
                if not raw("winfo", "exists", path):
                    continue
                values = tuple(mapping.values())
                selected = raw(path, "current")
                self.call(path, "configure", "-values", values)
                if int(selected) >= 0 and not raw(path, "cget", "-textvariable"):
                    raw(path, "current", selected)
            for forward in self.refreshers:
                forward()
            for path, (source, previous) in list(self.captions.items()):
                try:
                    if raw(path, "cget", "-text") == previous:
                        self.call(path, "configure", "-text", source)
                except tk.TclError:
                    self.captions.pop(path, None)
            for command, value in list(self.labels.items()):
                try:
                    self.call(*command, value)
                except tk.TclError:
                    self.labels.pop(command, None)
        finally:
            self.updating = False

    # Delegate non-display operations directly to Tk.
    def __getattr__(self, name):
        return getattr(self.raw, name)

    # Bind a localized view to the application's original variable.
    def mirror(self, name, choices=None):
        key = (str(name), tuple(choices or ()))
        if key in self.mirrors:
            return str(self.mirrors[key])
        raw = self.raw
        var = tk.StringVar(self.root)
        self.mirrors[key] = var
        reverse = {}

        # Render canonical values whenever a controller updates them.
        def forward(*args):
            try:
                current = raw.globalgetvar(str(name))
                if choices:
                    reverse.clear()
                    reverse.update({translate(x, preserve=True): x for x in choices})
                var.set(
                    translate(current, preserve=True)
                    if not choices or current in choices
                    else current
                )
            except tk.TclError:
                pass

        # Convert controlled choices back to their stable stored values.
        def backward(*args):
            if not self.updating and var.get() in reverse:
                raw.globalsetvar(str(name), reverse[var.get()])

        raw.call("trace", "add", "variable", str(name), "write", self.root.register(forward))
        self.refreshers.append(forward)
        forward()
        if choices:
            var.trace_add("write", backward)
        return str(var)

    # Drop stale drawing and table entries as soon as they leave the interface.
    def forget(self, path):
        for key in list(self.labels):
            if key[0] == path:
                self.labels.pop(key)

    # Localize display options only, leaving Tcl scripts, input fields and selection IDs alone.
    def call(self, *args):
        if len(args) == 1 and isinstance(args[0], tuple):
            args = args[0]
        if len(args) < 2 or not isinstance(args[0], str):
            return self.raw.call(*args)
        cmd, op = args[:2]
        if cmd == "ttk::treeview":
            self.trees.add(str(op))
        if cmd == "ttk::notebook":
            self.notebooks.add(str(op))
            if not self.tabs:
                self.tabs.add(str(op))
        if cmd == "destroy":
            for path in args[1:]:
                self.captions.pop(str(path), None)
                self.choices.pop(str(path), None)
                self.trees.discard(str(path))
                self.notebooks.discard(str(path))
                self.windows.pop(str(path), None)
                if str(path) != ".":
                    self.forget(str(path))
        if op == "cget" and len(args) == 3 and args[2] == "-text" and cmd in self.captions:
            value = self.raw.call(*args)
            source, display = self.captions[cmd]
            return source if value == display else value
        if cmd == "wm" and op == "title" and len(args) == 4 and args[3] is not None:
            self.windows[str(args[2])] = args[3]
            return self.raw.call(*args[:3], translate(args[3]))
        if cmd.startswith(".") and op == "delete" and len(args) > 2:
            if str(args[2]) == "all" and cmd not in self.trees:
                self.forget(cmd)
            elif cmd in self.trees:
                ids = {str(i) for i in self.raw.splitlist(args[2])}
                for item in ids:
                    self.labels.pop((cmd, "item", item, "-values"), None)
            elif str(args[2]).isdigit():
                self.labels.pop((cmd, "itemconfigure", str(args[2]), "-text"), None)
        if cmd.startswith(".") and cmd in self.choices:
            choices = self.choices[cmd]
            if op == "get":
                v = self.raw.call(*args)
                return choices.get(v, v)
            if op == "set" and len(args) == 3:
                return self.raw.call(
                    cmd, op, next((k for k, v in choices.items() if v == args[2]), args[2])
                )
            if op == "cget" and args[2] == "-values":
                return tuple(choices.values())
        if (
            cmd.startswith(".")
            and op == "insert"
            and len(args) >= 4
            and "!text" in cmd.split(".")[-1]
        ):
            return self.raw.call(*args[:3], translate(args[3]), *args[4:])
        if cmd.startswith(".") and op == "insert" and "!listbox" in cmd.split(".")[-1]:
            return self.raw.call(cmd, op, args[2], *(translate(v, preserve=True) for v in args[3:]))
        if len(args) < 4:
            return self.raw.call(*args)
        if cmd.startswith("."):
            if op not in (
                "configure",
                "itemconfigure",
                "itemconfig",
                "heading",
                "insert",
                "add",
                "entryconfigure",
                "create",
                "item",
                "tab",
            ):
                return self.raw.call(*args)
            start = {
                "heading": 3,
                "insert": 4,
                "add": 3,
                "itemconfigure": 3,
                "itemconfig": 3,
                "entryconfigure": 3,
                "item": 3,
                "tab": 3,
            }.get(op, 2)
            widget = cmd
        else:
            start = 1 if cmd.startswith("tk_") else 2
            widget = str(op)
        if cmd in (
            "bind",
            "after",
            "trace",
            "font",
            "option",
            "image",
            "ttk::style",
            "wm",
            "grid",
            "pack",
            "place",
            "event",
        ):
            return self.raw.call(*args)
        if widget in self.tabs and op in ("add", "insert"):
            return self.raw.call(*args)
        data = list(args)
        enum = None
        if "-values" in args and ("combobox" in widget.split(".")[-1] or cmd == "ttk::combobox"):
            i = args.index("-values") + 1
            if i < len(args) and isinstance(args[i], (list, tuple, str)):
                seq = self.raw.splitlist(args[i]) if isinstance(args[i], str) else args[i]
                names = protected_names()
                if seq and all(isinstance(v, str) for v in seq):
                    mapping = {v if v in names else translate(v, preserve=True): v for v in seq}
                    if len(mapping) == len(seq) and (
                        widget in self.choices or any(v in _enum_values for v in seq)
                    ):
                        self.choices[widget] = mapping
                        data[i] = tuple(mapping)
                        enum = seq
                    elif widget in self.choices:
                        self.choices.pop(widget)
        for i in range(start, len(args) - 1):
            key = args[i]
            if (
                not isinstance(key, str)
                or not key.startswith("-")
                or (cmd.startswith(".") and op == "create" and i < 4)
            ):
                continue
            value = args[i + 1]
            if key in ("-text", "-title", "-message", "-detail", "-label"):
                display = translate(
                    value,
                    preserve=key == "-text"
                    and not any(tag in widget.split(".")[-1] for tag in ("button", "menu")),
                )
                data[i + 1] = display
                if (
                    key == "-text"
                    and (op == "configure" or not cmd.startswith("."))
                    and widget.startswith(".")
                ):
                    self.captions[widget] = (value, display)
            elif (
                key == "-textvariable"
                and value
                and (enum or "label" in widget.split(".")[-1] or "button" in widget.split(".")[-1])
            ):
                data[i + 1] = self.mirror(value, enum)
            elif (
                key == "-values" and widget in self.trees and isinstance(value, (str, list, tuple))
            ):
                cells = self.raw.splitlist(value) if isinstance(value, str) else value
                data[i + 1] = tuple(translate(v, preserve=True) for v in cells)
        result = self.raw.call(*data)
        if cmd.startswith(".") and isinstance(op, str):
            if cmd in self.notebooks and op in ("add", "insert") and "-text" in args[:-1]:
                page = args[2] if op == "add" else args[3]
                self.labels[cmd, "tab", str(page), "-text"] = args[args.index("-text") + 1]
            if op == "create" and "-text" in args[:-1]:
                self.labels[cmd, "itemconfigure", str(result), "-text"] = args[args.index("-text") + 1]
            if op in ("heading", "itemconfigure", "itemconfig", "tab") and "-text" in args[:-1]:
                self.labels[cmd, op, str(args[2]), "-text"] = args[args.index("-text") + 1]
            if cmd in self.trees and op in ("insert", "item") and "-values" in args[:-1]:
                item = result if op == "insert" else args[2]
                self.labels[cmd, "item", str(item), "-values"] = args[args.index("-values") + 1]
            if op in ("add", "entryconfigure") and "-label" in args[:-1]:
                index = self.raw.call(cmd, "index", "end") if op == "add" else args[2]
                self.labels[cmd, "entryconfigure", str(index), "-label"] = args[args.index("-label") + 1]
        return result
