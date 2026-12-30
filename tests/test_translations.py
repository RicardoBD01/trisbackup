# Check localized UI labels, notification payloads and confirmations without external effects.
import tkinter as tk
from tkinter import ttk
from types import SimpleNamespace
from unittest.mock import patch
from xml.etree.ElementTree import fromstring

from trisbackup import localization as language
from trisbackup.notifications import preferences, windows
from trisbackup.ui import administration

profile = {
    "cams": [{"name": "DemoCam", "cloud": "Casa/Inicio"}],
    "accounts": [{"alias": "demo cloud"}],
}


# Validate both the visible string and the value that is returned to controllers.
def check_widgets():
    root = tk.Tk()
    root.withdraw()
    try:
        language.install(root, "en", profile)
        badge = language.translate("Descargando grabaciones de la tarjeta SD")
        assert badge == "Downloading from the SD card" and len(badge) < 35
        assert language.translate(badge) == badge
        notebook = ttk.Notebook(root)
        notebook.add(ttk.Frame(notebook), text="Respaldo")
        assert notebook.tab(0, "text") == "Respaldo"
        notebook.insert(0, ttk.Frame(notebook), text="Biblioteca")
        assert notebook.tab(0, "text") == "Biblioteca"
        tabs = ttk.Notebook(root)
        tabs.add(ttk.Frame(tabs), text="Configuración")
        assert tabs.tab(0, "text") == "Settings"
        button = ttk.Button(root, text="Cambiar selección")
        assert button.cget("text") == "Cambiar selección"
        assert root.tk.raw.call(button._w, "cget", "-text") == "Change selection"
        table = ttk.Treeview(root, columns=["name", "state"])
        item = table.insert("", "end", values=("DemoCam", "Sin conexión"))
        assert table.item(item, "values") == ("DemoCam", "Offline")
        values = ("Local", "Local + VMS", "CloudID vía VMS")
        selected = tk.StringVar(root, values[2])
        box = ttk.Combobox(root, values=values, textvariable=selected, state="readonly")
        assert root.tk.raw.call(box._w, "get") == "CloudID via VMS"
        box.current(0)
        assert selected.get() == "Local" and box.get() == "Local"
        selected.set(values[2])
        assert box.current() == 2
        assert tuple(box["values"]) == values
        label = ttk.Label(root, textvariable=selected)
        assert root.getvar(label.cget("textvariable")) == "CloudID via VMS"
        assert language.translate("20,2 de 31,4 MB") == "20.2 of 31.4 MB"
        assert language.translate("0,4 Mbps") == "0.4 Mbps"
        assert language.translate("1   Elige el intervalo") == "1   Choose a time range"
        assert language.translate("Cuenta · demo cloud") == "Account · demo cloud"
        assert (
            language.translate("Origen · C:\\Videos\\Inicio\\Subidas.mp4")
            == "Source · C:\\Videos\\Inicio\\Subidas.mp4"
        )
        assert language.translate("Carpeta · Casa/Inicio") == "Folder · Casa/Inicio"
        assert language.translate("¿Quitar DemoCam?") == "Remove DemoCam?"
        assert language.translate("Respaldo automático") == "Automatic backup"
        canvas = tk.Canvas(root)
        text = canvas.create_text(2, 2, text="Biblioteca")
        table.heading("state", text="Configuración")
        for code in ("es", "en", "es", "en"):
            language.apply_language(root, code)
            english = code == "en"
            assert canvas.itemcget(text, "text") == ("Library" if english else "Biblioteca")
            assert tabs.tab(0, "text") == ("Settings" if english else "Configuración")
            assert table.heading("state", "text") == tabs.tab(0, "text")
            assert table.item(item, "values")[1] == ("Offline" if english else "Sin conexión")
            assert root.tk.raw.call(button._w, "cget", "-text") == (
                "Change selection" if english else "Cambiar selección"
            )
            assert selected.get() == values[2] and box.current() == 2
            assert root.tk.raw.call(box._w, "get") == ("CloudID via VMS" if english else values[2])
            assert language.notice("Respaldo completado") == (
                "Backup complete" if english else "Respaldo completado"
            )
    finally:
        root.destroy()


# Inspect XML and mock typed confirmations. No files or settings are changed.
def check_language(code):
    language.install(SimpleNamespace(tk=None), code, profile)
    english = code == "en"
    title = "Respaldo completado"
    body = "DemoCam → demo cloud · Video e índice verificados. Pulsa para abrir la Biblioteca."
    toast = fromstring(windows.content(title, body))
    texts = [n.text for n in toast.findall(".//text")]
    assert texts == (
        [
            "Backup complete",
            "DemoCam → demo cloud · Video and index verified. Click to open the Library.",
        ]
        if english
        else [title, body]
    ), texts
    assert all(language.translate(t) != t for t in preferences.EVENTS.values()) == english
    for canonical, en in [
        ("RESTABLECER TODO", "RESET EVERYTHING"),
        ("RESTABLECER", "RESET"),
        ("BORRAR 3", "DELETE 3"),
    ]:
        expected = en if english else canonical
        with patch.object(administration, "askstring", return_value=expected) as dialog:
            assert administration.confirm(None, canonical, "")
            assert expected in dialog.call_args.args[1]
        with patch.object(administration, "askstring", return_value=expected + "!"):
            assert not administration.confirm(None, canonical, "")


if __name__ == "__main__":
    check_widgets()
    for code in ("es", "en", "es"):
        check_language(code)
