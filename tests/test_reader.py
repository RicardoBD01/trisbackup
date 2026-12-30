# Exercise reader behavior in an isolated test environment.

import threading
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from trisbackup.cloud.catalog import atomic, read
from trisbackup.playback.buffer import progress, ranges, rate
from trisbackup.playback.clock import Sync
from trisbackup.playback.progressive import M
from trisbackup.playback.reading import Changed, Limited, Reader


# Check the conditions necessary for reader testing.
def check():
    with TemporaryDirectory() as td:
        state = Path(td) / "avance.json"
        atomic(state, dict(pos=1))
        replace = Path.replace
        tries = []

        # Simulates an operation that's still under way.
        def busy(src, dest):
            tries.append(1)
            if len(tries) < 4:
                assert read(dest) == {"pos": 1}
                raise PermissionError()
            return replace(src, dest)

        with patch.object(Path, "replace", busy):
            atomic(state, dict(pos=2))
        assert read(state) == {"pos": 2} and len(tries) == 4 and not list(Path(td).glob("*.tmp"))
    assert ranges([0, 1, 3, 4], 3 * M + 10) == [(0, 2 * M), (3 * M, 3 * M + 10)]
    assert progress([(0, 4 * M)], 16 * M, 0) == (50, 25)
    assert progress([(0, M), (7 * M, 8 * M)], 8 * M, 0.999) == (100, 25)
    assert progress([], 100, 1) == (0, 0)
    assert rate(M) == "1,00 MiB/s"
    stop = threading.Event()
    msg = []
    host = SimpleNamespace(stop=stop, notice=msg.append)
    remote = SimpleNamespace(ac={"provider": "drive"})
    f = {"rid": "abc", "hashes": {"md5": "test"}, "size": 12}
    v = SimpleNamespace(meta=f, host=host, remote=remote, retries=0)
    reader = Reader(v)
    with patch.object(stop, "wait", return_value=False) as wait:
        assert reader.recover(Mock(side_effect=[Limited(7), ConnectionError(), b"abc"])) == b"abc"
        assert reader.online and wait.call_args_list[0][0][0] == 7 and v.retries == 2
        try:
            reader.recover(Mock(side_effect=Changed()))
        except Changed:
            pass
        else:
            raise AssertionError()
        assert v.retries == 2
    with (
        patch("trisbackup.playback.reading.http.client.HTTPSConnection") as https,
        patch.object(reader, "token", return_value="demo"),
    ):
        conn = https.return_value
        response = conn.getresponse.return_value
        response.status = 206
        response.getheader.return_value = "bytes 1-3/12"
        response.read.return_value = b"xyz"
        assert reader.get((1, 3)) == b"xyz"
        response.getheader.return_value = "bytes 1-3/13"
        try:
            reader.get((1, 3))
            raise AssertionError()
        except Changed:
            pass
        response.status = 200
        response.read.return_value = (
            b'{"id":"abc","size":"12","md5Checksum":"test","trashed":false}'
        )
        reader.validate()
        response.read.return_value = b'{"id":"xyz","size":"12","md5Checksum":"test"}'
        try:
            reader.validate()
            raise AssertionError()
        except Changed:
            pass
        assert not any(c.args[0] != "GET" for c in conn.request.call_args_list)
    av = Sync(stop, msg.append, True)
    assert not av.due(0)
    av.ready = True
    assert av.due(0)
    av.present(0)
    assert not av.due(0.5)
    av.played = 0.498
    assert av.due(0.5)
    stop.set()
    try:
        reader.recover(lambda: 0)
        raise AssertionError()
    except InterruptedError:
        pass
    print("OK · rangos, identidad, lectura, reintentos, reloj y cancelación")


if __name__ == "__main__":
    check()
