# Exercise uploads behavior in an isolated test environment.

import time
import tkinter as tk
from tkinter import ttk

from trisbackup.ui.uploads import Uploads

app = tk.Tk()
book = ttk.Notebook(app)
book.pack()
for x in range(3):
    book.add(ttk.Frame(book))
u = Uploads(book)
b = tk.Button(app, width=15, height=3)
b.pack()
u.attach(b)
app.update()
u.badge.event_generate("<Button-1>", x=14, y=14)
app.update()
assert book.select() == str(u.page)
for alias in ["prueba", "prueba one"]:
    # Upgrade progress with the data from the transfer received.
    def progress(pct):
        u.progress(dict(total=100, pct=pct, text=alias + "    MB"))
        app.update()

    progress(0)
    u.file(dict(camera="Entrada", account=alias, path="Mi área/Prueba.mp4", size=99))
    k = u.row
    progress(0)
    assert u.row == k and u.tree.set(k, "Estado") == "Subiendo"
    u.file(dict(waiting="En espera"))
    assert u.tree.set(k, "Estado") == "En espera"
    for n in (15, 51, 99.99999):
        progress(n)
        # No interpolation between confirmed figures.
        expected = min(99.9, n)
        for _ in range(3):
            assert float(u.bar["value"]) == u.slide.value == expected
            assert u.detail.cget("text").startswith(f"{expected:.1f} %".replace(".", ","))
            app.update()
            time.sleep(0.015)
        assert (
            u.row == k
            and u.tree.set(k, "Estado") == "Subiendo"
            and "100.0 %" not in u.detail.cget("text")
        )
        for c in (u.badge, u.large):
            assert (
                c.winfo_ismapped()
                and abs(float(c.itemcget("fill", "extent")) + 3.6 * min(99.9, n)) < 0.01
            )
    u.file(dict(checking=True))
    assert u.tree.set(k, "Estado") == "Verificando"
    u.file(dict(verified=True))
    assert u.tree.set(k, "Estado") == "Verificado"
    u.tree.selection_set(k)
    app.update()
    assert "Mi área/Prueba.mp4" in u.location.cget("text")
    progress(100)
    assert (
        not u.active
        and not u.badge.find_withtag("fill")
        and float(u.bar["value"]) == 0
        and u.tree.set(k, "Estado") == "Verificado"
    )
progress(0)
u.file(dict(camera="Entrada", account="prueba", path="Mi área/Prueba.mp4", size=99))
k = u.row
u.finish("Transferencia finalizada")
assert u.tree.set(k, "Estado") == "Pendiente" and not u.active
app.destroy()
print("OK panel 24")
