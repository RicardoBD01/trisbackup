# Exercise windows notifications behavior in an isolated test environment.
import time
from unittest.mock import Mock, patch

from trisbackup.backup.cycle import meter
from trisbackup.backup.summary import describe, span
from trisbackup.notifications import delivery as delivery_module
from trisbackup.notifications import windows as windows_module
from trisbackup.ui.transfers import State

s = State()
u = meter("up", "prueba one", s.observe)
u(0, 336761576)
u.file(
    camera="Entrada",
    account="prueba one",
    path="folder/094138_secret.mp4",
    begin54="2026-12-29 09:41:38",
    end54="2026-12-29 10:41:38",
    batch54=True,
)
s.observe(
    dict(
        kind="up",
        name54="prueba one",
        bytes29=194000000,
        total=336761576,
        pct=57.6,
        text="x",
        rate36=1322500,
    )
)
t = describe(s.rows)
for word in [
    "Entrada",
    "prueba one",
    "09:41:38–10:41:38",
    "57,6 %",
    "194,0 de 336,8 MB",
    "10,58 Mbps",
]:
    assert word in t, t
assert "secret" not in t
u.file(checking=True)
assert "Verificando" in describe(s.rows)
u.file(
    camera="Entrada",
    account="prueba one",
    path="test.csv",
    begin54="2026-12-29 09:41:38",
    end54="2026-12-29 10:41:38",
    batch54=True,
)
assert "Índice de movimiento" in describe(s.rows)
d = meter("down", "Puerta", s.observe)
d(0, 12300000)
d.clip54("2026-12-29 10:40:00", "2026-12-29 10:45:00", False)
assert (
    "Puerta" in describe(s.rows)
    and "10:40–10:45" in describe(s.rows)
    and "Subida" in describe(s.rows)
)
d(12300000, 12300000)
assert "Puerta" not in describe(s.rows)
s.observe({"errors": []})
assert not s.rows
assert "30/12" in span("2026-12-29 23:40:00", "2026-12-30 00:10:00")
for visible in [True, False]:
    app = Mock()
    m = Mock()
    center = Mock()
    ui = delivery_module.Delivery(app, center, {}, Mock())
    ui.show = Mock()
    with patch.object(delivery_module, "foreground", return_value=visible):
        ui.send(m, None, "Respaldo", "Terminado")
        assert m.send.call_count == 1 and m.send.call_args.kwargs["mirrored"] == visible
        assert ui.show.call_count == int(visible)
    toast = windows_module.Toast(app, Mock(), Mock(), Mock())
    toast.active["id"] = (Mock(), "Prueba", "Texto", None, time.monotonic(), visible, None)
    toast.jobs.put(("dismiss", "id", "TIMED_OUT"))
    toast.dispatch()
    assert toast.inline.call_count == int(not visible)
    toast.close()
from trisbackup.ui import diagnostics as st

body = "Entrada · Incidencia · 2026-12-29 09:40:00 · Archivo truncado · En cuarentena · Límites de reloj inciertos"
events = [
    ("10:34", "Error", body),
    ("10:28", "Incidencia", body),
    ("09:42", "Conexión", "Conexión con la cámara restablecida."),
]
assert [s for _, s, _ in st.list54(events, set(), [], {})] == [st.ACTION, st.INFO, st.DONE]
assert [s for _, s, _ in st.list54(events, {st.token(events[0])}, [], {})] == [
    st.DONE,
    st.INFO,
    st.DONE,
]
print("OK 54")


# Prepare an event watch with an independent interface thread.
def pending_notice_test():
    toast = windows_module.Toast(Mock(), Mock(), Mock(), Mock())
    toast.status = Mock()
    toast.latest = toast.latest_test = "actual"
    toast.history = lambda: {"actual"}
    callback, action = Mock(), Mock()
    toast.active["actual"] = (Mock(), "Prueba", "Texto", action, 10, False, callback)
    return toast, callback, action


# A notice that Windows removes soon will be preserved but the interface will be late to respond.
t, cb, action = pending_notice_test()
t.jobs.put(("dismiss", "actual", "TIMED_OUT", 10.1))
t.dispatch()
t.check("actual", "Prueba", cb)
assert "retiró" in cb.call_args.args[0]
t.inline.assert_called_once()
t.close()

# The track record doesn 't show that the banner's been visible.
t, cb, action = pending_notice_test()
t.check("actual", "Prueba", cb)
assert "no confirma" in cb.call_args.args[0]
t.jobs.put(("open", "actual"))
t.dispatch()
t.restore.assert_called_once()
action.assert_called_once()
assert "abierta" in cb.call_args.args[0]
t.close()

# An explicit discount does not produce a second notice or a false permit alert.
t, cb, action = pending_notice_test()
t.jobs.put(("dismiss", "actual", "USER_CANCELED", 11))
t.dispatch()
t.check("actual", "Prueba", cb)
cb.assert_called_once()
assert "descartado" in cb.call_args.args[0]
t.inline.assert_not_called()
t.close()

# A late response should not be a substitute for the status of the most recent notice.
t, cb, action = pending_notice_test()
t.latest = t.latest_test = "nuevo"
t.check("actual", "Prueba", cb)
cb.assert_not_called()
t.status.assert_not_called()
t.close()

# When you get disabled Do not disturb just before sending, you use the current status.
with patch.object(delivery_module, "foreground", return_value=False):
    delivery = delivery_module.Delivery(Mock(), Mock(), {}, Mock())
    delivery.mode57 = 2
    delivery.send(Mock(last_mode=0), None, "Respaldo completado", "Entrada")
    assert not delivery.pending
