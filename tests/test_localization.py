# Exercise language changes in isolated desktop sessions without cloud or camera traffic.
import json
import subprocess
import sys
import tempfile
import tkinter as tk
from pathlib import Path
from tkinter import ttk
from unittest.mock import patch

from trisbackup.controllers.application import Application
from trisbackup.localization import translate


# Confirm that localized controls expose stable IDs and preserve editable values.
def check_session(language):
    ctx = Application()
    with patch.object(ctx, "test_startup"), patch.object(ctx, "start_cycles"):
        try:
            ctx.launch()
        except Exception:
            if hasattr(ctx, "guard"):
                ctx.guard.close()
            raise
    try:
        app = ctx.app
        app.update_idletasks()
        english = language == "English"
        assert ctx.prefs.language.get() == language
        assert len(ctx.book.tabs()) == 8
        assert set(app.rail30.cards) == set(ctx.book.tabs())
        assert {name for _, name in app.rail30.cards.values()} == {
            "Respaldo",
            "Biblioteca",
            "Reproducción",
            "Subidas",
            "Resumen",
            "Historial",
            "Recuperación",
            "Configuración",
        }
        assert ("Cameras and cloud" if english else "Cámaras y nube") in app.title(), app.title()
        assert translate("Respaldo completado") == (
            "Backup complete" if english else "Respaldo completado"
        )
        v = tk.StringVar(app, "Inicio")
        field = ttk.Entry(app, textvariable=v)
        assert field.get() == "Inicio"
        label = ttk.Label(app, textvariable=v)
        v.set("Biblioteca")
        assert app.getvar(label.cget("textvariable")) == ("Library" if english else "Biblioteca")
        mode = tk.StringVar(app, "Automática")
        box = ttk.Combobox(
            app, values=["Automática", "Manual"], state="readonly", textvariable=mode
        )
        assert box.current() == 0
        box.current(1)
        assert mode.get() == "Manual"
        box.current(0)
        assert mode.get() == "Automática"
        assert box.get() == "Automática"
        for tab in ctx.book.tabs():
            ctx.book.select(tab)
            app.update_idletasks()
        ctx.prefs.language.set("Español" if english else "English")
        ctx.prefs.save()
        app.update_idletasks()
        assert ("Cámaras y nube" if english else "Cameras and cloud") in app.title(), app.title()
        assert box.current() == 0 and box.get() == "Automática"
        assert field.get() == "Biblioteca"
        assert app.getvar(label.cget("textvariable")) == ("Biblioteca" if english else "Library")
        data = json.loads(ctx.config.read_text(encoding="utf8"))
        assert data["language"] == ("es" if english else "en")
        assert data["cams"] == [] and data["accounts"] == []
    finally:
        ctx.explorer.close()
        ctx.app.destroy()
        ctx.guard.close()


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--session":
        language = sys.argv[2]
        with patch.object(sys, "argv", ["application.py", "--prueba-inicio"]):
            check_session(language)
    else:
        with tempfile.TemporaryDirectory() as temp:
            code = "import runpy,sys;sys.path.insert(0,sys.argv.pop(1));runpy.run_module('tests.test_localization',run_name='__main__')"
            for name in ["English", "Español", "English"]:
                subprocess.run(
                    [
                        sys.executable,
                        "-I",
                        "-B",
                        "-X",
                        "utf8",
                        "-c",
                        code,
                        str(Path(__file__).resolve().parents[1]),
                        "--session",
                        name,
                    ],
                    cwd=temp,
                    check=True,
                    timeout=35,
                )
