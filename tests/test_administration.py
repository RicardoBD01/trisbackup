# Exercise administration behavior in an isolated test environment.

import time
import tkinter as tk
from pathlib import Path
from tempfile import TemporaryDirectory
from tkinter import ttk
from types import SimpleNamespace
from unittest.mock import Mock, patch

from tests.test_maintenance import Fake
from trisbackup.cloud import catalog as lib
from trisbackup.ui import administration as ui


# Check the test window controls.
def widgets(w):
    for x in w.winfo_children():
        yield x
        yield from widgets(x)


# Executs the operation of the administration test and communicates its result.
def run(base):
    a = dict(id="a" * 32, provider="drive", alias="prueba")
    profile = dict(cams=[], accounts=[a])
    stem = a["id"] + "/Demo_bbbbbbbb/2026-12-25/120500_60min_" + "c" * 16
    fs = [
        dict(path=stem + ext, size=32, rid=ext, modified="date", hashes={})
        for ext in (".mp4", ".csv")
    ]
    lib.atomic(
        lib.folder(base, a) / "index.json",
        dict(
            entries=[dict(files=fs, mins=60, name="Demo", b="2026-12-25 12:05:00", moves=0)], app=64
        ),
    )
    fake = Fake(a, fs)
    root = tk.Tk()
    errors = []
    root.report_callback_exception = lambda *args: errors.append(args[1])
    closed = Mock()
    v = SimpleNamespace(refresh=Mock())
    w = ui.manage(root, base, profile, None, v, lambda: True, closed)
    root.update()
    tabs = next(x for x in widgets(w) if isinstance(x, ttk.Notebook))
    buttons = {x.cget("text"): x for x in widgets(w) if isinstance(x, (tk.Button, ttk.Button))}
    with (
        patch.object(ui, "askstring", return_value=None) as confirm,
        patch.object(ui, "CloudAccount", return_value=fake) as factory,
        patch.object(ui, "reset") as restore,
        patch.object(ui.msg, "showinfo"),
        patch.object(ui.msg, "showwarning") as warning,
    ):
        buttons["Restablecer toda la configuración"].invoke()
        restore.assert_not_called()
        tabs.select(1)
        root.update()
        combo = next(x for x in widgets(w) if isinstance(x, ttk.Combobox))
        combo.current(0)
        combo.event_generate("<<ComboboxSelected>>")
        root.update()
        buttons["Seleccionar visibles"].invoke()
        root.update()
        send = buttons["Enviar a la papelera"]
        assert send.cget("style") == "Danger.TButton"
        confirm.return_value = "BORRAR 2"
        send.invoke()
        factory.assert_not_called()
        confirm.return_value = "BORRAR 1"
        send.invoke()
        end = time.monotonic() + 5
        while not v.refresh.called and time.monotonic() < end:
            root.update()
            time.sleep(0.04)
        assert not errors and not warning.called and v.refresh.called and len(fake.calls) == 2, (
            errors,
            warning.call_args,
        )
        tabs.select(0)
        confirm.return_value = "RESTABLECER"
        buttons["Restablecer preferencias"].invoke()
        restore.assert_called_once_with(base, profile, False)
        closed.assert_called_once()
    root.destroy()
    print("OK selección, cancelación, confirmación y actualización")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        run(Path(tmp).resolve())
