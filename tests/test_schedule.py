# Exercise schedule behavior in an isolated test environment.
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

from trisbackup.backup.cycle import retry_due, wait_pending
from trisbackup.backup.retries import Agenda, Deferred

with tempfile.TemporaryDirectory() as td:
    base = Path(td)
    a = dict(id="a", alias="uno")
    b = dict(id="b", alias="dos")
    active = [(a, []), (b, [])]
    noop = lambda *x: None
    stop = threading.Event()
    with patch("time.time", return_value=1000):
        q = Agenda(base)
        assert q.defer(a, Deferred("x"), noop) == 1060
        assert Agenda(base).all() == {"a": (1, 1060)}
        assert q.defer(b, Deferred("y", 350), noop) == 1350
        assert q.next(active) == 1060

        # Simulates the service that's replaced by the test.
        class Fake:
            pass

        # Creates an instance for the requested operation.
        def factory(*args):
            return Fake()

        with patch("trisbackup.backup.cycle.reconcile") as f:
            assert not retry_due(base, None, active, stop, noop, noop, False, factory)
            f.assert_not_called()
        stop.set()
        wait_pending(base, None, active, stop, noop, noop, False, 600, noop, factory)
        stop.clear()
        assert len(q.all()) == 2
    with (
        patch("time.time", return_value=1061),
        patch("trisbackup.backup.cycle.reconcile", side_effect=Deferred("429")) as f,
    ):
        assert retry_due(base, None, active, stop, noop, noop, False, factory)
        assert q.all()["a"] == (2, 1181) and q.all()["b"] == (1, 1350)
        assert f.call_count == 1
    with (
        patch("time.time", return_value=1182),
        patch("trisbackup.backup.cycle.reconcile", return_value=(0, 0)) as f,
    ):
        assert not retry_due(base, None, active, stop, noop, noop, False, factory)
        assert all(c.kwargs.get("defer") and not c.args[6] for c in f.call_args_list)
        assert f.call_count == 2 and "a" not in q.all() and "b" in q.all()
    with (
        patch("time.time", return_value=1351),
        patch("trisbackup.backup.cycle.reconcile", side_effect=ValueError("conflicto")),
    ):
        assert retry_due(base, None, active, stop, noop, noop, False, factory)
        assert not q.all()
    with patch("time.time", return_value=2000):
        assert [q.defer(a, Deferred("x"), noop) - 2000 for _ in range(8)] == [
            60,
            120,
            240,
            480,
            960,
            1920,
            3600,
            3600,
        ]
    print("Persistencia, pausa, aislamiento, espera, conflicto y ausencia de retiros OK")

from trisbackup.cloud.sessions import retry_after

with patch("time.time", return_value=0):
    assert retry_after("Thu, 01 Jan 1970 00:03:00 GMT") == 180
    assert retry_after("125") == 125 and retry_after("error") == 0
