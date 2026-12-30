# Exercise limits behavior in an isolated test environment.
import json
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from trisbackup.backup.engine import sha
from trisbackup.cloud.sessions import Upload, persist

with tempfile.TemporaryDirectory() as temp:
    base = Path(temp)
    p = base / "test"
    p.write_bytes(b"x" * 100)
    f = dict(path="ruta/test", sha=sha(p), size=100, local=str(p))
    r = SimpleNamespace(
        conf=base / "test.conf",
        ac=dict(id="cuenta", provider="drive"),
        remote="cuenta:TrisBackup/cuenta",
        stop=lambda: False,
        meter=lambda n: None,
    )
    u = Upload(r, f, None, print)
    u.auth = "test"
    url = "https://www.googleapis.com/unused"
    persist(
        u.file,
        dict(url=url, sha=f["sha"], size=100, path=u.full, offset=0, provider="drive", rid=None),
    )
    with patch("http.client.HTTPSConnection") as mock:
        con = mock.return_value

        # Build the test response.
        def response(code, data, headers):
            return SimpleNamespace(
                read=lambda _: json.dumps(data).encode(), getheaders=lambda: headers, status=code
            )

        rate = response(403, {"error": {"errors": [{"reason": "rateLimitExceeded"}]}}, [])
        con.getresponse.side_effect = [
            rate,
            rate,
            response(308, {}, [("Range", "bytes=0-49")]),
            response(200, {}, []),
        ]
        delays = []
        u.wait = delays.append
        u.run()
        assert delays == [10, 20] and u.reused == u.sent == 50
        assert (
            con.request.call_args_list[-1].kwargs["headers"]["Content-Range"] == "bytes 50-99/100"
        )
        con.getresponse.side_effect = [rate] * 5
        try:
            u.run()
            raise AssertionError()
        except RuntimeError:
            pass
        assert u.file.exists() and delays[-4:] == [10, 20, 40, 80]
    print("Reintentos y conservación de sesión OK")
