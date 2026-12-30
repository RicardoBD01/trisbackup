# Exercise cache behavior in an isolated test environment.
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from trisbackup.backup.engine import key
from trisbackup.playback.progressive import Cache, M, Player, Video

with tempfile.TemporaryDirectory() as td:
    base = Path(td)
    c = Cache(base)
    c.set(2)
    a, b = key("uno"), key("dos")
    data = b"x" * M
    c.put(a, data)
    assert c.get(a) == data and data not in c.paths()[0].read_bytes()
    c.put(b, data)
    assert c.size() < 2 * M and not c.get(a) and c.get(b) == data
    c.set(0)
    c.put(b, data)
    assert not c.size()
    c.set(8)
    host = Player(SimpleNamespace(base=base))
    try:
        f = dict(path="p", size=M + 10, modified="m", rid="i", hashes={})
        vs = [Video(host, dict(aid=id, ob=dict(files=[f])), None) for id in ("a", "b")]
        assert vs[0].identity != vs[1].identity
        url = "http://" + host.address + "/test"
        host.paths["/test"] = vs[0]
        client = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with (
            patch("trisbackup.playback.reading.check"),
            patch(
                "trisbackup.playback.reading.raw",
                side_effect=lambda r, m, i, n: (b"a" if not i else b"b") * n,
            ) as download,
        ):
            req = urllib.request.Request(url, headers={"Range": f"bytes={M - 2}-{M + 2}"})
            for _ in range(2):
                with client.open(req) as r:
                    assert r.status == 206 and r.read() == b"aabbb"
            assert download.call_count == 2
            for path, h, expected in [(url + "1", "bytes=0-1", 404), (url, "bytes=9999999-", 416)]:
                try:
                    client.open(urllib.request.Request(path, headers={"Range": h}))
                    assert False
                except urllib.error.HTTPError as e:
                    assert e.code == expected
    finally:
        host.close()
print("OK cache, ranges, isolation")
