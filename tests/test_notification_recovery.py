# Verify that recovery reconciles historical notifications without masking unrelated alerts.
import tkinter as tk
from tkinter import ttk

from trisbackup import localization
from trisbackup.backup.batches import batch_failure
from trisbackup.notifications.delivery import describe
from trisbackup.ui import diagnostics as alerts

start = "2026-12-29 09:40:24"
end = "2026-12-29 09:40:32"
stamp = "2026-12-29 10:28:06"
body = f"DemoCam · Incidencia · {start} · Solapamiento · En cuarentena · Coinciden 0:00:08"
event = (stamp, "Incidencia", body)
error = (stamp, "Error", body)
anonymous = (stamp, "Error", f"Solapamiento · 2026-12-29 09:41:18 / {start}")
recovered = ("source", start, end, "Toma alternativa", "Recuperado", "")
open_clip = ("other", start, end, "Solapamiento", "En cuarentena", "")


# Render the same saved event against changing camera snapshots without editing history.
def classify(notice, issues):
    return alerts.state(notice, set(), [], issues)[0]


# Require a unique source and a known interpretation of each recovery.
def check_recovery():
    current = {"DemoCam": [recovered]}
    assert classify(event, {}) == alerts.ACTION
    assert classify(event, {"DemoCam": [open_clip]}) == alerts.ACTION
    assert classify(event, current) == alerts.DONE
    assert classify(error, current) == alerts.DONE
    assert classify(anonymous, current) == alerts.DONE
    assert classify(event, {"Patio": [recovered]}) == alerts.ACTION
    assert classify(event, {"DemoCam": [recovered, open_clip]}) == alerts.ACTION
    assert classify(anonymous, {**current, "Patio": [open_clip]}) == alerts.ACTION
    assert classify(event, {**current, "Patio": [open_clip]}) == alerts.DONE
    assert classify(event, {"DemoCam": [("other", end, end, *recovered[3:])]}) == alerts.ACTION
    assert classify(event, {"DemoCam": [(*recovered[:4], "Reintentar", "")]}) == alerts.ACTION
    assert classify(event, {"DemoCam": [(*recovered[:3], "Otro", "Recuperado", "")]}) == alerts.ACTION
    assert alerts.state(event, {alerts.token(event)}, [], {})[0] == alerts.DONE
    truncated = (stamp, "Error", body.replace("Solapamiento", "Archivo truncado"))
    assert classify(truncated, current) == alerts.ACTION
    clock = (*recovered[:3], "Reloj coincidente", "Cubierto", "")
    assert classify(truncated, {"DemoCam": [clock]}) == alerts.DONE
    assert classify(event, {"DemoCam": [clock]}) == alerts.DONE
    assert [s for _, s, _ in alerts.list54([error, event], set(), [], current)] == [
        alerts.DONE,
        alerts.DONE,
    ]


# Read the actual Tk label rather than just checking the translation catalog.
def check_counter(code, labels):
    root = tk.Tk()
    root.withdraw()
    try:
        localization.install(root, code)
        label = ttk.Label(root)
        raw = getattr(root.tk, "raw", root.tk)
        for count, expected in enumerate(labels):
            label.configure(text=alerts.attention_caption(count))
            assert raw.call(label._w, "cget", "-text") == expected
    finally:
        root.destroy()


# A failed SD connection must not imply the recordings disappeared.
def check_batch_errors():
    error = "ERROR · DemoCam · Cámara sin conexión. Se reintentará en el próximo ciclo."
    fallback = "Faltan fragmentos."
    assert batch_failure([], fallback) == fallback
    assert batch_failure(["Detalle"], fallback) == fallback + " Detalle"
    result = batch_failure(["Detalle", error], fallback)
    assert result == error
    summary = describe(result)
    assert summary == "No se pudo conectar con DemoCam. Comprueba la conexión de la cámara."
    assert localization.translate(summary, code="en") == (
        "Could not connect to DemoCam. Check the camera connection."
    )


if __name__ == "__main__":
    check_batch_errors()
    check_recovery()
    check_counter("es", ("0 por atender", "1 por atender", "2 por atender"))
    check_counter("en", ("0 alerts need attention", "1 alert needs attention", "2 alerts need attention"))
