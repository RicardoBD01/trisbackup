# Manage the Windows notification area icon and menu.
import tempfile
import time
from pathlib import Path

import win32api
import win32con as wc
import win32gui as gui
from PIL import Image, ImageDraw

from trisbackup.localization import notice, translate
from trisbackup.messages import message_text


# Build an icon with an appropriate visual status.
def logo():
    im = Image.new("RGBA", (256, 256))
    g = ImageDraw.Draw(im)
    g.rounded_rectangle((3, 3, 252, 252), radius=62, fill="#004f52")
    for i, color in enumerate(("#62ffe2", "#5edcfa", "#a7c9ff")):
        x = 44 + i * 58
        y = 81 - i * 16
        g.polygon([(x, y), (x + 48, y - 20), (x + 48, y + 105), (x, y + 125)], fill=color)
    return im


# Draw the transfer and connection signals.
def indicator(mask):
    if mask & 4:
        im = indicator(mask & 3)
        g = ImageDraw.Draw(im)
        g.ellipse((106, 4, 255, 153), fill="#e52042", outline="#ffffff", width=9)
        g.rounded_rectangle((169, 27, 191, 91), radius=8, fill="white")
        g.ellipse((168, 104, 192, 128), fill="white")
        return im
    if not mask:
        return logo()
    im = Image.new("RGBA", (256, 256))
    g = ImageDraw.Draw(im)
    g.rounded_rectangle((2, 2, 253, 253), radius=52, fill="#092234", outline="#36758b", width=7)
    for bit, x, col in ((1, 68, "#6bd9ff"), (2, 188, "#61ffd1")):
        if not mask & bit:
            continue
        if mask != 3:
            x = 128
        sign = 1 if bit == 1 else -1
        w = 51 if mask == 3 else 75
        g.polygon(
            [
                (x + i, 128 + j * sign)
                for i, j in [(-19, -89), (19, -89), (19, 8), (w, 8), (0, 91), (-w, 8), (-19, 8)]
            ],
            fill=col,
        )
    return im


# Build an icon with an appropriate visual status.
def ico(p):
    logo().save(p, format="ICO", sizes=[(i, i) for i in [16, 20, 24, 32, 40, 48, 64, 128, 256]])


# Administering the icon and actions of the reporting area.
class Tray:
    msg = wc.WM_APP + 48

    # Initialize this object's state and dependencies.
    def __init__(self, app, restore, quit):
        self.app = app
        self.restore = restore
        self.quit = quit
        self.live = False
        self.hwnd = None
        self.restart = gui.RegisterWindowMessage("TaskbarCreated")
        self.instance = win32api.GetModuleHandle(None)
        cls = gui.WNDCLASS()
        cls.hInstance = self.instance
        cls.lpszClassName = "TrisBackupTray" + str(id(self))
        cls.lpfnWndProc = self.proc
        self.name = cls.lpszClassName
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "Tris.ico"
            ico(p)
            app.iconbitmap(default=str(p))
            size = win32api.GetSystemMetrics(wc.SM_CXSMICON)
            self.icon = gui.LoadImage(0, str(p), wc.IMAGE_ICON, size, size, wc.LR_LOADFROMFILE)
            self.icons = {0: self.icon}
            self.mask = 0
            self.routes = {}
            for m in range(1, 8):
                indicator(m).save(p, format="ICO", sizes=[(x, x) for x in (16, 20, 24, 32, 48, 64)])
                self.icons[m] = gui.LoadImage(
                    0, str(p), wc.IMAGE_ICON, size, size, wc.LR_LOADFROMFILE
                )
        gui.RegisterClass(cls)
        self.hwnd = gui.CreateWindow(self.name, "", 0, 0, 0, 0, 0, 0, 0, self.instance, None)
        self.fallback38 = lambda *args: None
        self.notices38 = []
        self.report38 = lambda message: None
        self.commands = []
        self.add()
        self.app.after(75, self.dispatch)

    # Rebuild the native tooltip from the original status, including when idle.
    def refresh_language(self):
        self.status(
            getattr(self, "source_status", message_text("tray.starting_no_transfers")),
            getattr(self, "rows", {}),
        )

    # Refresh transfer indicators in the Windows system tray.
    def status(self, text, rows=None):
        from trisbackup.backup.estimates import tooltip

        self.source_status = text
        self.rows = rows or {}
        mask = int("down" in self.rows) + 2 * int("up" in self.rows)
        offline = getattr(self, "offline", "")
        if offline:
            mask |= 4
        tip = translate(
            (
                "Tris Backup · "
                + (message_text("tray.offline", after=" ") + offline[:31] + "\n" if offline else "")
                + tooltip(self.rows, text.split("\n")[0] if offline else text)
            )
        )
        tip = tip.encode("utf-16le")[:248].decode("utf-16le", "ignore")
        if not self.live or (getattr(self, "tip", None) == tip and mask == self.mask):
            return
        try:
            flag = gui.NIF_TIP | (gui.NIF_ICON if mask != self.mask else 0)
            gui.Shell_NotifyIcon(
                gui.NIM_MODIFY, (self.hwnd, 1, flag, self.msg, self.icons[mask], tip)
            )
            self.tip = tip
            if mask != self.mask:
                self.mask = mask
                self.icon = self.icons[mask]
                from PIL import ImageTk

                self.photo = ImageTk.PhotoImage(
                    indicator(mask).resize((64, 64), Image.Resampling.LANCZOS), master=self.app
                )
                self.app.iconphoto(True, self.photo)
        except Exception:
            self.tip = None

    # Applying for a notice from the area of notifications.
    def balloon(self, title, text, warn=False, action=None):
        if not self.live:
            return False
        try:
            title, text = notice(title), notice(text, preserve=True)
            self.notices38.append([title, action or self.restore, None, text, action])
            gui.Shell_NotifyIcon(
                gui.NIM_MODIFY,
                (
                    self.hwnd,
                    1,
                    gui.NIF_INFO,
                    self.msg,
                    self.icon,
                    "",
                    text[:245],
                    10000,
                    "Tris Backup · " + title[:45],
                    0x10 | (2 if warn else 1),
                ),
            )
            self.report38(message_text("tray.windows_notification_requested", after=" ") + title)
            return True
        except Exception:
            if self.notices38:
                self.notices38.pop()
            return False

    # Redistribute outstanding events to their managers.
    def dispatch(self):
        if not self.hwnd:
            return
        self.app.after(75, self.dispatch)
        while self.commands and self.hwnd:
            self.commands.pop(0)()

    # Incorporates an item into the Windows plate registry.
    def add(self):
        self.notices38.clear()
        self.live = False
        try:
            gui.Shell_NotifyIcon(
                gui.NIM_ADD,
                (
                    self.hwnd,
                    1,
                    gui.NIF_ICON | gui.NIF_MESSAGE | gui.NIF_TIP,
                    self.msg,
                    self.icon,
                    translate(message_text("tray.tris_backup_starting_no_transfers")),
                ),
            )
            self.tip = None
            self.live = True
        except Exception:
            self.commands.append(self.restore)

    # Processes the messages from the system tray window.
    def proc(self, h, m, w, l):
        if m == self.msg:
            if l in (wc.WM_USER + 2, wc.WM_USER + 3, wc.WM_USER + 4, wc.WM_USER + 5):
                if self.notices38:
                    notice = self.notices38[0]
                    if l == wc.WM_USER + 2:
                        notice[2] = time.monotonic()
                    else:
                        self.notices38.pop(0)
                    status = {
                        2: message_text("tray.notification_displayed"),
                        3: message_text("tray.notification_hidden"),
                        4: message_text("tray.notification_closed"),
                        5: message_text("tray.notification_clicked"),
                    }[l - wc.WM_USER]
                    if l == wc.WM_USER + 4 and notice[2] is not None:
                        duration = time.monotonic() - notice[2]
                        status += message_text(
                            "tray.s_between_streams", f"{duration:.2f}", before=" "
                        )
                        if duration < 1:
                            self.commands.append(lambda n=notice: self.fallback38(n[0], n[3], n[4]))
                    self.commands.append(
                        lambda s=status, t=notice[0]: self.report38("Windows · " + s + " · " + t)
                    )
                    if l == wc.WM_USER + 5:
                        self.commands.append(notice[1])
                elif l == wc.WM_USER + 5:
                    self.commands.append(self.restore)
            elif l in (wc.WM_LBUTTONUP, wc.WM_LBUTTONDBLCLK):
                self.commands.append(self.restore)
            elif l == wc.WM_RBUTTONUP:
                self.commands.append(self.menu)
            return 0
        if m == self.restart and self.hwnd:
            self.commands.append(self.add)
            return 0
        if m == wc.WM_COMMAND:
            cmd = w & 65535
            if cmd == 5:
                self.commands.append(self.restore)
                self.commands.append(self.retry50)
            if cmd in (3, 4):
                key = "down" if cmd == 3 else "up"
                self.commands.append(self.restore)
                if key in self.routes:
                    self.commands.append(self.routes[key])
            if cmd in (1, 2):
                self.commands.append(self.restore if cmd == 1 else self.quit)
            return 0
        return gui.DefWindowProc(h, m, w, l)

    # Display the actions of the system tray icon.
    def menu(self):
        if not self.live:
            return
        menu = gui.CreatePopupMenu()
        try:
            if not getattr(self, "rows", {}):
                for line in (
                    (getattr(self, "tip", None) or translate(message_text("tray.starting_no_transfers")))
                    .removeprefix("Tris Backup · ")
                    .splitlines()
                ):
                    gui.AppendMenu(menu, wc.MF_GRAYED, 0, line.replace("&", "&&"))
                gui.AppendMenu(menu, wc.MF_SEPARATOR, 0, "")
            if getattr(self, "offline", ""):
                gui.AppendMenu(
                    menu, wc.MF_STRING, 5, translate(message_text("tray.try_reconnecting"))
                )
            gui.AppendMenu(menu, wc.MF_STRING, 1, translate(message_text("tray.open")))
            for i, k, title in [
                (3, "down", message_text("tray.downloads")),
                (4, "up", message_text("tray.uploads")),
            ]:
                r = getattr(self, "rows", {}).get(k)
                gui.AppendMenu(
                    menu,
                    wc.MF_STRING,
                    i,
                    translate(title)
                    + (
                        f"   {min(99.9, r['pct']):.1f} %"
                        if r
                        else translate(message_text("tray.history", before="   "))
                    ),
                )
            gui.AppendMenu(menu, wc.MF_SEPARATOR, 0, "")
            gui.AppendMenu(menu, wc.MF_STRING, 2, translate(message_text("tray.quit")))
            x, y = gui.GetCursorPos()
            try:
                gui.SetForegroundWindow(self.hwnd)
            except Exception:
                pass
            gui.TrackPopupMenu(
                menu, wc.TPM_RIGHTBUTTON | wc.TPM_BOTTOMALIGN, x, y, 0, self.hwnd, None
            )
            gui.PostMessage(self.hwnd, wc.WM_NULL, 0, 0)
        finally:
            gui.DestroyMenu(menu)

    # Withdraw only the selected elements from the Windows plate.
    def remove(self):
        if not self.hwnd:
            return
        if self.live:
            try:
                gui.Shell_NotifyIcon(gui.NIM_DELETE, (self.hwnd, 1))
            except Exception:
                pass
        self.live = False
        h = self.hwnd
        self.hwnd = None
        gui.DestroyWindow(h)
        for icon in self.icons.values():
            gui.DestroyIcon(icon)
        gui.UnregisterClass(self.name, self.instance)
