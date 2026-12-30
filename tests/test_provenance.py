# Exercise provenance behavior in an isolated test environment.
import os
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from trisbackup.backup import exports as exports_module
from trisbackup.backup import provenance as o
from trisbackup.cameras import access as access_module
from trisbackup.system import history as history_module

assert o.classify("tun", "Tailscale Tunnel", 53, 3) == "VPN"
assert o.classify("Wi-Fi", "Wireless", 71, 3) == "Red local"
assert o.classify("Ethernet", "Realtek", 6, 4) == "IP enrutada"
with patch.object(o, "route", return_value=("Red local", 7)):
    try:
        o.guard("192.168.9.103")
    except ConnectionError:
        pass
    else:
        raise AssertionError()
with patch.object(o, "route", return_value=("VPN", 8)):
    assert o.guard("192.168.9.103") == 8
with tempfile.TemporaryDirectory() as folder:
    p = Path(folder)
    f = p / "test.csv"
    for rows, kind in [
        ("Tipo\nRegular", "Sin registro"),
        ("Tipo\nSin clasificar", "VMS"),
        ("Tipo,Origen\nRegular,Red local\nMovimiento,VPN", "Mixto"),
        ("Tipo,Origen\nRegular,VPN", "VPN"),
    ]:
        f.write_text(rows, encoding="utf8")
        assert o.from_csv(f) == kind
    db = history_module.Store(p)
    for key in ("VMS", "VPN"):
        db.put(key, dict(camera="c", account="a", path=key, source46=key, size=22), "Verificado")
    assert [r[-1] for r in db.rows(0, "Origen", False, True, True)] == ["VMS", "VPN"]
    assert len(db.rows()[0]) == 6
    c = dict(id="abc", vms41=folder, alias41="Entrada", link41=access_module.REMOTE)
    watcher = exports_module.watch([c])
    assert not watcher()
    target = p / "Entrada_1_20261226170000.h265"
    target.write_bytes(b"abc")
    assert not watcher()
    os.utime(target, (time.time() - 20,) * 2)
    assert watcher()
    item = (target, 1, 2, 0, 3, target.stat().st_mtime_ns)
    assert exports_module.unique([item, item], lambda: None, print) == [item]
    try:
        exports_module.unique([item, (target, 1, 3, 0, 3, item[-1])], lambda: None, print)
    except ValueError:
        pass
    else:
        raise AssertionError()
print("OK rutas, historial, CSV, VMS")
