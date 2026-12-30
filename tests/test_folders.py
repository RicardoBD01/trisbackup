# Exercise folders behavior in an isolated test environment.
from types import SimpleNamespace

from trisbackup.cloud.folders import historical, routes
from trisbackup.cloud.paths import lookup

a = dict(id="1", alias="Trabajo", provider="drive")
b = dict(id="2", alias="Casa", provider="onedrive")
c = dict(id="0123456789", name="Entrada", account="2", cloud="Mi casa")
d = dict(id="abcdef0123", name="Patio", account="1", cloud="")
items = routes([c, d, dict(c, detached=True), dict(c, account="0")], [a, b])
assert len(items) == 2 and items[0][1] == b and items[1][1] == a
assert items[0][2] == "Mi casa/Entrada_01234567"
old = "Original/Patio_abcdef01/2026-12-26"
p = old + "/161000_5min_abcd123.mp4"
assert historical("Trabajo", p, [a, b]) == (a, old)
for alias, path, accounts in [("A", p, [a, b]), ("Casa", "../" + p, [b]), ("Casa", p, [b, b])]:
    try:
        historical(alias, path, accounts)
    except ValueError:
        pass
    else:
        raise AssertionError()
r = SimpleNamespace(ac=a, stat=lambda path: dict(IsDir=path == old, ID="id_unico"))
assert lookup(r, None, old) == "https://drive.google.com/drive/folders/id_unico"
print("OK destinos y cuenta por perfil")
