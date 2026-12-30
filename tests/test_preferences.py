# Exercise preferences behavior in an isolated test environment.
import time
import xml.etree.ElementTree as ET
from unittest.mock import Mock, patch

from trisbackup.backup import summary as summary_module
from trisbackup.notifications import delivery as delivery_module
from trisbackup.notifications import preferences as p
from trisbackup.notifications import windows as windows_module
from trisbackup.ui import state as state_module
from trisbackup.ui.transfers import State, percent

assert p.mode({"sound": True}, "problem") == p.FRONT
assert p.mode({"sound": False}, "problem") == p.QUIET
for title, key in list(p.TITLES.items()) + [("Revisa el respaldo", "problem")]:
    for mode in [p.OFF, p.QUIET, p.SOUND, p.FRONT]:
        n = Mock()
        app = Mock()
        center = Mock()
        dl = delivery_module.Delivery(app, center, dict(alerts55={key: mode}), Mock())
        dl.show = Mock()
        with patch.object(delivery_module, "foreground", return_value=True):
            dl.send(n, None, title, "dato", key == "problem")
        assert dl.show.call_count == n.send.call_count == int(mode != p.OFF)
        if mode != p.OFF:
            assert n.send.call_args.kwargs["audible"] == (mode == p.SOUND)
            assert dl.show.call_args.args[-1] == (mode == p.FRONT)
            xml = ET.fromstring(windows_module.content(title, "dato", mode == p.SOUND))
            assert ("src" in xml.find("audio").attrib) == (mode == p.SOUND)
            assert xml.find("audio").get("silent") == (None if mode == p.SOUND else "true")
assert len({p.blocked(i) for i in range(1, 5)}) == 4
for reason, delay, found, early in [
    ("TIMED_OUT", 0.1, True, True),
    ("TIMED_OUT", 6, True, False),
    ("USER_CANCELED", 0.2, True, False),
    ("TIMED_OUT", 0.1, False, False),
]:
    t = windows_module.Toast(Mock(), Mock(), Mock(), Mock())
    t.diagnosis55 = Mock()
    t.history = lambda: {"id"} if found else set()
    cb = Mock()
    t.active["id"] = (Mock(), "Caso", "Texto", None, time.monotonic() - delay, False, cb)
    t.jobs.put(("dismiss", "id", reason))
    t.dispatch()
    t.check("id", "Caso", cb)
    assert ("No molestar" in cb.call_args.args[0]) == early
    assert bool(t.diagnosis55.call_args.args[0]) == (not found or early)
    t.close()

assert summary_module.remaining(1, 3662, 1) == "Faltan ≈ 1 h 01 min"
assert summary_module.remaining(10, 100, 5) == "Faltan ≈ 18 s"
assert not summary_module.remaining(10, 100, 0)
assert not summary_module.remaining(100, 100, 1)
s = State()
values = []
bar = state_module.Confirmed(values.append)
for k in ["down", "up"]:
    for pct in [0.2, 35, 45.6, 99.999]:
        s.observe(
            dict(
                kind=k,
                pct=pct,
                total=100000000,
                bytes29=int(pct * 1000000),
                text="Dato",
                rate36=1000000,
                elapsed36=pct,
            )
        )
        bar.set(min(99.9, pct))
        text = summary_module.line(k, s.rows[k])
        assert percent(values[-1]) in text
        if pct < 1 or (k == "up" and pct > 99.9):
            assert "Faltan" not in text
        else:
            assert "Faltan" in text
assert len(values) == 8
s.observe(dict(kind="upload-file", checking=True))
assert "Verificando" in summary_module.describe(s.rows)
s.observe(dict(reset=True))
assert not s.rows
print("OK 55")
