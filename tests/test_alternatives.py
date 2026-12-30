# Exercise alternatives behavior in an isolated test environment.
import hashlib
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock, patch

from trisbackup.backup import clips as clips_module
from trisbackup.notifications import delivery as delivery_module
from trisbackup.notifications import windows_mode as windows_mode_module


# Check the retention and identification of alternative shots.
class AlternativesAndAlerts(unittest.TestCase):
    # Check how and how Windows lacks data.
    def test_modes(self):
        with patch("winrt.windows.ui.notifications.ToastNotificationManager") as api:
            for n, expected in ((0, 0), (1, 1), (2, 2), (42, None)):
                api.get_default.return_value.notification_mode = n
                self.assertEqual(windows_mode_module.read(), expected)
            api.get_default.side_effect = OSError()
            self.assertIsNone(windows_mode_module.read())

    # Check that outstanding warnings are grouped without repeating them.
    @patch("trisbackup.notifications.delivery.foreground")
    def test_remind(self, front):
        d = delivery_module.Delivery(Mock(), Mock(unread=1), {}, Mock())
        d.show = Mock()
        action = Mock()
        front.return_value = False
        for i in range(2):
            d.fallback("Listo", "Entrada", action)
        d.remind()
        d.show.assert_not_called()
        front.return_value = True
        d.remind()
        d.remind()
        d.show.assert_called_once_with("Listo", "Entrada", action, False, False)
        d.show.reset_mock()
        front.return_value = False
        d.fallback("Uno", "A")
        d.fallback("Dos", "B")
        front.return_value = True
        d.remind()
        d.show.assert_called_once_with("2 avisos recientes", "Dos · B", d.center.open, False, False)
        front.return_value = False
        d.fallback("Tres", "C")
        d.center.unread = 0
        front.return_value = True
        d.remind()
        self.assertEqual(d.show.call_count, 1)

    # Check the retention of warnings with Don 't disturb.
    @patch("trisbackup.notifications.delivery.foreground", return_value=False)
    def test_silent_windows(self, front):
        d = delivery_module.Delivery(Mock(), Mock(unread=1), {}, Mock())
        d.mode57 = 1
        native = Mock()
        d.send(native, None, "Respaldo completado", "Entrada")
        d.fallback("Respaldo completado", "Entrada")
        self.assertEqual(len(d.saved57), 1)
        d.settings = {"alerts55": {"backup": "Sin aviso"}}
        d.send(native, None, "Respaldo completado", "Otra")
        self.assertEqual(native.send.call_count, 1)
        self.assertEqual(len(d.saved57), 1)

    # Valids the identification of a photo by its index and its fingerprint.
    def test_evidence(self):
        with tempfile.TemporaryDirectory() as tmp, closing(sqlite3.connect(":memory:")) as db:
            db.executescript("""
            create table source(id,b,e,hash);
            create table incident51(id,b,e,status,reason,detail,parts,updated);
            create table video(id,b,e,path,csvhash,minutes);
            insert into video values('main','10','19','main.mp4','',60);
            insert into source values('src','11','12','hash');
            insert into incident51 values('src','11','12','Cubierto','Solapamiento','','','');
            """)
            vid = hashlib.sha256(("60" + str([("11", "12", "src", "hash")])).encode()).hexdigest()
            data = "Motivo de cierre,Inicio original,Fin original,SHA256 original,Desde cámara,Hasta cámara\nToma alternativa · breve,11,12,hash,11,12\n".encode()
            db.execute(
                "insert into video values(?,'11','12','a.mp4',?,60)",
                (vid, hashlib.sha256(data).hexdigest()),
            )
            path = Path(tmp) / "a.csv"
            path.write_bytes(data)
            self.assertEqual(clips_module.restore(db, tmp), 0)
            path.with_suffix(".mp4").write_bytes(b"mp4")
            path.write_bytes(data + b" ")
            self.assertEqual(clips_module.restore(db, tmp), 0)
            path.write_bytes(data)
            self.assertEqual(clips_module.restore(db, tmp), 1)
            self.assertEqual(clips_module.restore(db, tmp), 0)
            self.assertEqual(
                db.execute("select status,reason from incident51").fetchone(),
                ("Recuperado", "Toma alternativa"),
            )


if __name__ == "__main__":
    unittest.main()
