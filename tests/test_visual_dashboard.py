# Exercise chart layout, language updates and the camera-specific review with fictional data.
import tempfile
import time
import tkinter as tk
from datetime import datetime, timedelta
from pathlib import Path
from tkinter import ttk
from types import SimpleNamespace
from unittest.mock import Mock, patch

from tests.test_camera_folders import entry
from trisbackup.cloud import catalog
from trisbackup.localization import apply_language, install
from trisbackup.messages import message_text
from trisbackup.ui import administration, library, workspace
from trisbackup.ui.charts import Dashboard, Trend


# Inspect controls in the isolated Tk tree, including the embedded review panel.
def children(widget):
    for child in widget.winfo_children():
        yield child
        yield from children(child)


# Reflow simultaneous and single transfers without leaving stale indicators.
def transfers(root):
    page = ttk.Frame(root)
    page.pack(fill="both", expand=True)
    top = tk.Frame(page)
    top.pack(fill="x")
    title = tk.Label(top)
    title.pack()
    tracks = ttk.Frame(page)
    tracks.pack(fill="x")
    board = Dashboard(SimpleNamespace(title=title, more53=page, app=root, tracks=tracks))
    row = dict(
        pct=20,
        total=1000000,
        done=200000,
        camera="Gate",
        speed=100000,
        begin54="2026-10-01 13:00:00",
        end54="2026-10-01 14:00:00",
    )
    both = {"down": row, "up": dict(row, pct=91, account54="Work", done=910000)}
    for width, column in [(1150, 1), (710, 0)]:
        root.geometry(f"{width}x700")
        board.update(both, None)
        root.update()
        assert int(board.lanes["up"].frame.grid_info()["column"]) == column
        assert board.lanes["up"].last[0] == 91 and board.lanes["down"].last[0] == 20
        assert board.lanes["up"].graph.find_all()
    board.update({"down": dict(row, pct=0.1)}, None)
    ring = board.lanes["down"].ring
    line = next(item for item in ring.find_all() if ring.type(item) == "line")
    assert max(ring.coords(line)[1::2]) < 10
    apply_language(root, "es")
    board.update({"down": row}, None)
    root.update()
    assert not board.lanes["up"].frame.winfo_manager()
    board.update({}, None)
    assert not board.details.winfo_manager() and not board.top.winfo_manager()
    page.destroy()


# Confirm the selected directory, scope and cancellation using an in-memory account.
def review(root, base):
    a = dict(id="a" * 32, alias="Trial", provider="onedrive")
    directory = a["id"] + "/Home/Gate_bbbbbbbb"
    entries = [entry(directory, n) for n in range(22)]
    entries.append(entry(directory.replace("Home", "Archive"), 100))
    catalog.atomic(
        catalog.folder(base, a) / "index.json",
        dict(entries=entries, app=64 * 23, total=100000, free=50000, when="2026-10-01"),
    )
    now = datetime.now()
    videos = [
        dict(b=now, e=now + timedelta(hours=1), aid=a["id"], camera="Gate", ob=item)
        for item in entries
    ]
    book = ttk.Notebook(root)
    book.pack(fill="both", expand=True)
    book.add(ttk.Frame(book))
    view = SimpleNamespace(app=root, base=base, accounts=[a], rc="unused")
    viewer = SimpleNamespace(view=view, book=book, library=videos, direct=Mock())
    home = viewer.home = library.Home(viewer)
    home.folder_window = Mock()
    home.manage_folder = Mock()
    book.select(home.page)
    home.draw()
    root.update()
    assert len(home.cards) == 1
    buttons = [b for b in children(home.content) if isinstance(b, ttk.Button)]
    assert len(buttons) == 4
    assert buttons[3].cget("style") == "Danger.TButton"
    with patch("trisbackup.cloud.folders.launch") as launch:
        buttons[2].invoke()
        assert launch.call_args.args[4] == "Home/Gate_bbbbbbbb"
    buttons[3].invoke()
    scope = home.manage_folder.call_args.args[0]
    assert len(scope.paths) == 22
    with (
        patch.object(administration, "askstring", return_value=None) as prompt,
        patch.object(administration, "CloudAccount") as remote,
    ):
        window = administration.manage(
            root, base, dict(accounts=[a], cams=[]), "unused", viewer, lambda: True, Mock(), scope
        )
        root.update()
        table = next(c for c in children(window) if isinstance(c, ttk.Treeview))
        assert len(table.ids) == 22 and len(table.get_children()) == 20
        table.page(1)
        assert len(table.get_children()) == 2
        trash = next(
            c
            for c in children(window)
            if isinstance(c, ttk.Button)
            and c.cget("text") == message_text("administration.move_to_trash")
        )
        assert trash.cget("style") == "Danger.TButton"
        assert root.grab_current() is None
        trash.invoke()
        assert "Home/Gate_bbbbbbbb" in prompt.call_args.args[1]
        assert "22" in prompt.call_args.args[1]
        assert root.grab_current() is None
        assert workspace.close_pages(root) and not window.winfo_exists()
        resume = Mock()
        for action in ("tab", "resume"):
            window = administration.manage(
                root,
                base,
                dict(accounts=[a], cams=[]),
                "unused",
                viewer,
                lambda: True,
                Mock(),
                scope,
                resume,
            )
            root.update()
            if action == "tab":
                book.select(1)
                root.update()
                resume.assert_not_called()
                book.select(home.page)
            else:
                next(
                    c
                    for c in children(window)
                    if isinstance(c, ttk.Button)
                    and c.cget("text") == message_text("library.resume")
                ).invoke()
                resume.assert_called_once()
            assert not window.winfo_exists() and not root.sheets50
        remote.assert_not_called()
    # A confirmed operation may lock navigation only until its worker returns.
    viewer.refresh = Mock()
    with (
        patch.object(administration, "confirm", return_value=True),
        patch.object(administration, "CloudAccount", return_value=Mock()),
        patch.object(administration, "remove", return_value=22) as remove,
        patch.object(administration.msg, "showinfo") as notice,
        patch.object(administration.msg, "showwarning") as warning,
    ):
        window = administration.manage(
            root,
            base,
            dict(accounts=[a], cams=[]),
            "unused",
            viewer,
            lambda: True,
            Mock(),
            scope,
            resume,
        )
        root.update()
        next(
            c
            for c in children(window)
            if isinstance(c, ttk.Button) and c.cget("style") == "Danger.TButton"
        ).invoke()
        deadline = time.monotonic() + 5
        while window.winfo_exists() and time.monotonic() < deadline:
            root.update()
            time.sleep(0.01)
        assert not window.winfo_exists() and root.grab_current() is None
        assert len(remove.call_args.args[2]) == 22 and remove.call_args.args[-1] == scope
        viewer.refresh.assert_called_once()
        notice.assert_called_once()
        warning.assert_not_called()
        resume.assert_called_once()
    book.destroy()


if __name__ == "__main__":
    trend = Trend()
    for second in range(100):
        trend.record(second, 1)
        trend.record(second, 2)
    assert len(trend.samples) == 60 and trend.samples[0] == (40, 2)
    root = tk.Tk()
    root.geometry("1150x700+0+0")
    root.attributes("-alpha", 0)
    root.factor30 = 1
    install(root, "en")
    try:
        transfers(root)
        with tempfile.TemporaryDirectory() as temp:
            review(root, Path(temp))
    finally:
        root.destroy()
