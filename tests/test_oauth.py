# Exercise oauth behavior in an isolated test environment.
import json
import tempfile
from pathlib import Path

from trisbackup.cloud.oauth import apply, desktop, store

with tempfile.TemporaryDirectory() as d:
    conf = Path(d) / "perfil.conf"
    p = Path(d) / "example.json"
    data = {
        "client_id": "123456-synthetic.apps.googleusercontent.com",
        "client_secret": "synthetic_secret_123",
        "auth_uri": "https://example.invalid",
    }
    for x in [
        {"web": data},
        {"installed": {}},
        {"installed": dict(data, client_id="wrong")},
        {"installed": dict(data, client_secret="bad\n")},
        {},
    ]:
        p.write_text(json.dumps(x))
        try:
            desktop(p)
            raise AssertionError()
        except ValueError:
            pass
    p.write_text(json.dumps({"installed": data}))
    pair = desktop(p)
    assert len(pair) == 2
    store(conf, pair)
    enc = conf.with_suffix(".oauth")
    assert all(v.encode() not in enc.read_bytes() for v in pair.values())
    env = {}
    apply(conf, env)
    assert (
        env["RCLONE_CONFIG_CUENTA_CLIENT_ID"] == data["client_id"]
        and env["RCLONE_CONFIG_CUENTA_CLIENT_SECRET"] == data["client_secret"]
    )
    try:
        store(conf, pair)
        raise AssertionError()
    except FileExistsError:
        pass
    enc.write_bytes(b"invalid")
    try:
        apply(conf, {})
        raise AssertionError()
    except ValueError:
        pass
    print("Validación del cliente, protección de Windows y fallo seguro OK")
