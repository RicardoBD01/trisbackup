# Exercise onedrive reading behavior in an isolated test environment.

import base64
import json
import tempfile
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from trisbackup.playback.onedrive import Compatibility, Microsoft, target
from trisbackup.playback.progressive import Cache, M, Video
from trisbackup.playback.reading import Changed


# Build the test response.
def response(status, body, headers={}):
    obj = Mock(status=status)
    obj.read.return_value = body
    obj.getheader.side_effect = lambda name, default=None: headers.get(name, default)
    return obj


# Check your chosen settings before saving them.
def test():
    for url in (
        "http://my.microsoftpersonalcontent.com/",
        "https://example.com/",
        "https://onedrive.com.example.net",
        "https://n@onedrive.com/",
        "https://onedrive.com:3000/",
    ):
        try:
            target(url)
            raise AssertionError()
        except Compatibility:
            pass
    f = dict(
        path="p", size=4 * M + 19, rid="test#one", modified="today", hashes=dict(quickxor="11" * 20)
    )
    remote = Mock(ac=dict(provider="onedrive"))
    remote.call.return_value = json.dumps(
        {
            "cuenta": dict(
                type="onedrive", drive_id="test", token=json.dumps(dict(access_token="fake"))
            )
        }
    )
    meta = dict(
        id="one",
        size=f["size"],
        file=dict(hashes=dict(quickXorHash=base64.b64encode(bytes.fromhex("11" * 20)).decode())),
    )
    meta["@microsoft.graph.downloadUrl"] = "https://my.microsoftpersonalcontent.com/first"
    fresh = dict(meta)
    fresh["@microsoft.graph.downloadUrl"] = "https://my.microsoftpersonalcontent.com/second"
    with patch("trisbackup.playback.onedrive.http.client.HTTPSConnection") as client:
        con = client.return_value
        con.getresponse.side_effect = [
            response(200, json.dumps(meta).encode()),
            response(403, b""),
            response(200, json.dumps(fresh).encode()),
            response(206, b"xyz", {"Content-Range": f"bytes 2-4/{f['size']}"}),
        ]
        reader = Microsoft(remote, f)
        assert reader.read(2, 3) == b"xyz"
        calls = con.request.call_args_list
        assert len(calls) == 4 and calls[3].args[1] == "/second"
        for i, call in enumerate(calls):
            assert call.args[0] == "GET"
            assert ("Authorization" in call.kwargs["headers"]) == (i in (0, 2))
        con.getresponse.side_effect = [response(206, b"xyz", {"Content-Range": "bytes 0-2/3"})]
        try:
            reader.read(2, 3)
            raise AssertionError()
        except Changed:
            pass
        con.getresponse.side_effect = [response(200, json.dumps(dict(meta, id="other")).encode())]
        try:
            Microsoft(remote, f).validate()
            raise AssertionError()
        except Changed:
            pass
    with tempfile.TemporaryDirectory() as d:
        host = SimpleNamespace(cache=Cache(Path(d)), stop=threading.Event(), notice=lambda s: None)
        v = dict(aid="a", ob=dict(files=[f]))
        with (
            patch.object(Microsoft, "validate"),
            patch.object(Microsoft, "read", side_effect=lambda start, n: b"x" * n) as get,
        ):
            movie = Video(host, v, remote)
            movie.warm()
            get.assert_called_once_with(0, 3 * M)
            for i in range(3):
                assert movie.part(i) == b"x" * M
            again = Video(host, v, remote)
            again.warm()
            assert again.bytes == 0 and again.hits == 3
            host.cache.set(0)
            short = Video(host, dict(aid="b", ob=dict(files=[dict(f, size=42)])), remote)
            short.warm()
            assert short.part(0) == b"x" * 42 and host.cache.size() == 0
        with (
            patch.object(Microsoft, "validate", side_effect=Compatibility()),
            patch("trisbackup.playback.reading.check") as verify,
            patch("trisbackup.playback.reading.raw", return_value=b"y" * (3 * M)),
        ):
            compat = Video(host, v, remote)
            compat.warm()
            assert compat.reader.mode == "rclone" and compat.part(1) == b"y" * M
            verify.assert_called_once_with(remote, f)
    print("OK Graph · renovación, identidad, permisos, rangos, caché y alternativa")


if __name__ == "__main__":
    test()
