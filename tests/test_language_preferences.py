# Exercise installer preferences and the tray adapter without modifying the desktop.
from types import SimpleNamespace
from unittest.mock import Mock, patch

from trisbackup import localization
from trisbackup.messages import message_text
from trisbackup.system import tray


# An explicit installer language applies once and never resets unrelated preferences.
def check_preferences():
    data = {"interval": 15, "cams": [{"name": "DemoCam"}], "language": "es"}
    assert localization.profile_language({}) == "en"
    assert localization.profile_language(data) == "es"
    assert localization.profile_language(data, "1:en") == "en"
    data["language"] = "es"
    assert localization.profile_language(data, "1:en") == "es"
    assert localization.profile_language(data, "2:en") == "en"
    assert data["cams"] == [{"name": "DemoCam"}] and data["interval"] == 15


# Capture the text handed to Windows while keeping the native APIs disconnected.
def check_tray():
    icon = tray.Tray.__new__(tray.Tray)
    icon.hwnd = icon.msg = icon.icon = 1
    icon.icons = {0: 1, 4: 1}
    icon.mask = 0
    icon.notices38 = []
    icon.restore = Mock()
    icon.report38 = Mock()
    root = SimpleNamespace(tk=None)
    with patch.object(tray, "gui") as gui:
        gui.GetCursorPos.return_value = (0, 0)
        for code in ("es", "en", "es"):
            localization.install(root, code, {"cams": [{"name": "DemoCam"}]})
            english = code == "en"
            icon.add()
            initial = gui.Shell_NotifyIcon.call_args.args[1][-1]
            assert ("Starting" if english else "Iniciando") in initial, initial
            icon.status(message_text("connection.no_transfers") + " · " +
                        message_text("connection.next_check") + " 12:15:00")
            assert ("Next check" if english else "Próxima revisión") in icon.tip, icon.tip
            assert "12:15:00" in icon.tip
            icon.offline = "DemoCam"
            icon.mask = 4
            icon.refresh_language()
            assert ("Offline" if english else "Sin conexión") in icon.tip, icon.tip
            gui.AppendMenu.reset_mock()
            icon.menu()
            labels = {call.args[2]: call.args[3] for call in gui.AppendMenu.call_args_list}
            assert labels[1] == ("Open" if english else "Abrir")
            assert labels[2] == ("Quit" if english else "Salir")
            assert labels[3].startswith("Downloads" if english else "Descargas")
            assert labels[4].startswith("Uploads" if english else "Subidas")
            assert labels[5] == ("Try reconnecting" if english else "Intentar reconectar")
            assert icon.balloon("Respaldo completado", "DemoCam")
            balloon = gui.Shell_NotifyIcon.call_args.args[1]
            assert ("Backup complete" if english else "Respaldo completado") in balloon[8]
            icon.offline = ""
            icon.mask = 0


if __name__ == "__main__":
    check_preferences()
    check_tray()
