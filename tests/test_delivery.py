# Exercise delivery behavior in an isolated test environment.

import xml.etree.ElementTree as ET
from unittest.mock import Mock, patch

from trisbackup.notifications import delivery as delivery_module
from trisbackup.notifications import windows as windows_module

xml = ET.fromstring(windows_module.content("A & B", "<texto>"))
assert xml.find("audio").attrib["silent"] == "true"
assert xml.findall(".//text")[1].text == "<texto>"
assert "DemoCam" in delivery_module.describe("DemoCam · Incidencia · En cuarentena")
app = Mock()
center = Mock()
center.unread = 1
n = Mock()
tray = Mock()
prefs = {"sound": True}
ui = delivery_module.Delivery(app, center, prefs, Mock())
ui.show = Mock()
with (
    patch.object(delivery_module, "foreground", return_value=False) as focused,
    patch.object(delivery_module.winsound, "MessageBeep") as tone,
):
    n.send.return_value = True
    ui.send(n, tray, "Cuenta", "OK")
    n.send.assert_called_once()
    tray.balloon.assert_not_called()
    n.send.return_value = False
    tray.balloon.return_value = False
    ui.send(n, tray, "Error", "DemoCam", True)
    assert ui.pending
    ui.show.assert_not_called()
    tone.assert_not_called()
    focused.return_value = True
    ui.remind()
    ui.remind()
    ui.show.assert_called_once()
    ui.send(n, tray, "Error", "DemoCam", True)
    assert (
        n.send.call_count == 3
        and tray.balloon.call_count == 1
        and n.send.call_args.kwargs["mirrored"]
        and ui.show.call_count == 2
    )
    card = Mock()
    card.winfo_width.return_value = 300
    ui.card = card
    ui.sound(None)
    card.winfo_viewable.return_value = False
    ui.sound(card)
    card.winfo_viewable.return_value = True
    focused.return_value = False
    ui.sound(card)
    focused.return_value = True
    prefs["sound"] = False
    ui.sound(card)
    tone.assert_not_called()
    prefs["sound"] = True
    ui.sound(card)
    tone.assert_called_once()
print("OK 53")
