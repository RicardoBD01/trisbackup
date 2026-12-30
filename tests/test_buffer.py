# Exercise buffer behavior in an isolated test environment.

import tempfile
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from trisbackup.backup.engine import key
from trisbackup.playback.progressive import Cache, M, Video
from trisbackup.playback.timeline import group_cards


# Keeping track of the result of the operation.
def record(k, cam="Entrada_94a8beac", name="Entrada"):
    return dict(
        aid=k,
        origin=k,
        group=k + "//" + cam + "/60",
        camera=name,
        name=name + " · 60 min",
        ob=dict(files=[dict(path="p", size=12 * M, modified="m", rid=k, hashes={})]),
    )


# Executs the buffer test operation and communicates its result.
def run(base):
    messages = []
    host = SimpleNamespace(stop=threading.Event(), cache=Cache(base), notice=messages.append)
    movie = Video(host, record("a"), None)
    source = Mock(side_effect=[RuntimeError("temporal"), b"a" * M])
    with (
        patch("trisbackup.playback.reading.raw", source),
        patch("trisbackup.playback.reading.check"),
        patch.object(host.stop, "wait", return_value=False),
    ):
        movie.warm()
        assert len(messages) == 2 and "recuperada" in messages[-1] and movie.part(0) == b"a" * M
        assert source.call_count == 2
    assert movie.retries == 1
    with patch(
        "trisbackup.playback.reading.raw",
        side_effect=lambda r, m, start, size: bytes([start // M]) * size,
    ) as cat:
        movie.seq = True
        for n in range(1, 9):
            assert movie.part(n) == bytes([1]) * M
        assert cat.call_count == 1
        assert movie.bytes == 9 * M
    bad = Video(host, record("b"), None)
    with (
        patch("trisbackup.playback.reading.raw", return_value=b"b" * M),
        patch("trisbackup.playback.reading.check", side_effect=ValueError()),
    ):
        try:
            bad.warm()
            raise AssertionError()
        except ValueError:
            pass
        assert host.cache.get(key(bad.identity + "|0")) is None
        assert not bad.recent
    host.stop.set()
    try:
        movie.part(9)
        raise AssertionError()
    except InterruptedError:
        pass
    clips = [record("A"), record("B"), record("C", "Entrada_11111111")]
    assert len(group_cards(clips)) == 2 and len(group_cards(clips, "B")) == 1
    assert len(next(iter(group_cards(clips, "B").values()))) == 1
    print(
        "OK · reintento, lectura anticipada, rechazo de identidad, cancelación y fuentes agrupadas"
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as td:
        run(Path(td))
