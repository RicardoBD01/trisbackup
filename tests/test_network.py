# Exercise network behavior in an isolated test environment.
import json
import tempfile
from datetime import timedelta as T
from pathlib import Path
from unittest.mock import patch

from trisbackup.backup.cycle import priority
from trisbackup.backup.engine import Backup, dt
from trisbackup.cameras import network
from trisbackup.playback.calendar import camera_time, offset

with (
    patch.object(network, "discover", return_value=["192.168.9.107", "192.168.9.110"]),
    patch.object(
        network, "identity", side_effect=lambda ip, *a: "original" if ip.endswith("110") else "otra"
    ),
):
    assert network.resolve("192.168.9.103", "original") == ("192.168.9.110", "original")
    try:
        network.resolve("192.168.9.103", "desconocida")
        raise AssertionError()
    except ConnectionError:
        pass
assert network.local("192.168.9.103") and not network.local("8.8.8.8")
with tempfile.TemporaryDirectory() as td:
    j = Backup(Path(td))
    c = dict(start="2026-12-20 00:00:00")
    assert priority(c, j) == dt(c["start"])
    with j.db:
        j.db.execute(
            "insert into state values('cursor5',?)",
            (json.dumps({"from": c["start"], "end": "2026-12-24 02:00:00"}),),
        )
    assert priority(c, j) > priority(dict(start="2026-12-23 00:00:00"), j)
    with (
        patch.object(j, "delay") as wait,
        patch.object(j, "_sync", side_effect=[TimeoutError(), ConnectionError(), 123]),
    ):
        j.address = "192.168.9.110"
        assert j.sync("", None, None, None) == 123 and wait.call_count == 2
    with (
        patch.object(j, "delay") as wait,
        patch.object(j, "_sync", side_effect=ValueError("Acceso rechazado")),
    ):
        try:
            j.sync("", None, None, None)
            raise AssertionError()
        except ValueError:
            assert not wait.call_count
    j.db.close()
t = dt("2026-12-25 10:00:00")
v = dict(b=t, rows=[(t, t + T(seconds=10), 0, 11, True)])
assert offset(v, t + T(seconds=5)) == 5.5 and camera_time(v, 5.5) == t + T(seconds=5)
print("IP simulada, rechazo de otro dispositivo, prioridad SD, reconexión y tiempo CSV OK")
