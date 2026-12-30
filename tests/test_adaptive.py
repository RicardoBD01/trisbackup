# Exercise adaptive behavior in an isolated test environment.
from types import SimpleNamespace
from unittest.mock import Mock

from trisbackup.playback.adaptive import Cooldown, M, Window, backoff, predict, retry_after
from trisbackup.playback.buffer import progress


# Executs the operation of the adaptive test and communicates its result.
def run():
    w = Window(SimpleNamespace(v={}, n=20 * M))
    assert w.blocks(512) == 8
    w.sample(M / 8)
    assert w.blocks(512) == 1
    w.sample(5 * M)
    assert w.blocks(512) == 8 and w.blocks(4) == 2
    assert progress([(0, 4 * M)], 16 * M, 0, 2)[0] == 100
    assert retry_after("9") == 9 and retry_after("x") == 0 and backoff(1, 7) == 7
    assert backoff(10, 0) <= 19.2
    c = Cooldown()
    s = Mock()
    s.wait.return_value = True
    c.defer("a", 2)
    c.wait("b", s)
    s.wait.assert_not_called()
    try:
        c.wait("a", s)
        raise AssertionError()
    except InterruptedError:
        pass
    clip = dict(l=10, r=44)
    t = ("a", "cam", 1, 30)
    assert predict(("a", "cam", 1, 25), t, clip)[-1] == 35
    assert predict(("a", "cam", 1, 31), t, clip)[-1] == 29
    assert not predict(("b", "cam", 1, 31), t, clip)
    assert not predict(("a", "cam", 1, 15), t, clip)
    print("OK adaptativo, esperas, cuentas y predicción")


if __name__ == "__main__":
    run()
