# Run isolated camera connection checks.

import http.client
import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from trisbackup.backup import provenance as provenance_module
from trisbackup.cameras import network
from trisbackup.messages import message_text


# Looks at the identity and information about its origin.
def inspect(ip, expected):
    if not network.local(ip) or not expected:
        raise ValueError()
    route = provenance_module.route(ip)[0]
    if network.identity(ip) != expected:
        return dict(identity=False, route=route, services=message_text("connection.another_camera"))
    status = message_text("diagnostics.unconfirmed_services")
    conn = http.client.HTTPConnection(ip, 8899, timeout=4)
    try:
        ns = "http://www.onvif.org/ver10/device/wsdl"
        body = f'<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope" xmlns:d="{ns}"><s:Body><d:GetServices><d:IncludeCapability>false</d:IncludeCapability></d:GetServices></s:Body></s:Envelope>'
        conn.request(
            "POST",
            "/onvif/device_service",
            body.encode(),
            {"Content-Type": "application/soap+xml; charset=utf-8; action=" + ns + "/GetServices"},
        )
        root = ET.fromstring(conn.getresponse().read(131072))
        namespaces = [x.text or "" for x in root.findall(".//{*}Namespace")]
        if namespaces:
            status = "ONVIF · " + (
                message_text("diagnostics.search_and_playback_advertised")
                if all(any("/" + s + "/" in n for n in namespaces) for s in ("search", "replay"))
                else message_text("diagnostics.search_and_playback_not_fully_advertised")
            )
    except Exception:
        pass
    finally:
        conn.close()
    return dict(identity=True, route=route, services=status)


# Starts the network diagnosis process.
def main():
    try:
        if not sys.stdin or not sys.stdout:
            import win32api
            import win32file

            raw = win32file.ReadFile(win32api.GetStdHandle(-10), 512)[1]
            res = inspect(*json.loads(raw))
            win32file.WriteFile(win32api.GetStdHandle(-11), json.dumps(res).encode())
            return
        res = inspect(*json.loads(sys.stdin.buffer.readline(512)))
        sys.stdout.buffer.write(json.dumps(res).encode() + b"\n")
        sys.stdout.buffer.flush()
    except Exception:
        sys.exit(2)


# Check the availability of the set up camera.
def probe(ip, expected):
    args = (
        [sys.executable, "--enlace48"]
        if getattr(sys, "frozen", False)
        else [sys.executable, "-m", "trisbackup.cameras.diagnostics"]
    )
    try:
        r = subprocess.run(
            args,
            input=json.dumps([ip, expected]).encode() + b"\n",
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            cwd=None if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[2],
            creationflags=subprocess.CREATE_NO_WINDOW,
            timeout=23,
            check=True,
        )
        return json.loads(r.stdout)
    except (ValueError, subprocess.SubprocessError, OSError):
        raise ValueError(message_text("diagnostics.could_not_verify_camera_check_the_ip")) from None


if __name__ == "__main__":
    main()
