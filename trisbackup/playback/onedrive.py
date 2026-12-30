# Read remote media ranges from OneDrive.


import base64
import http.client
import json
import threading
import time
from urllib.parse import quote, urlsplit

from trisbackup.messages import message_text
from trisbackup.playback.reading import Changed, Limited


# Requested the account-compatible reading mechanism.
class Compatibility(Exception):
    pass


# Resolves the destination of the selected operation.
def target(url):
    u = urlsplit(url)
    host = u.hostname or ""
    if (
        u.scheme != "https"
        or u.port not in (443, None)
        or u.username is not None
        or u.password is not None
        or not any(
            host == suffix or host.endswith("." + suffix)
            for suffix in (
                "sharepoint.com",
                "1drv.com",
                "onedrive.com",
                "storage.live.com",
                "my.microsoftpersonalcontent.com",
                "1drv.ms",
                "files.1drv.com",
            )
        )
    ):
        raise Compatibility()
    return host, u.path + ("?" + u.query if u.query else "")


# Detects the supplier's time limitation.
def limited(res):
    if res.status in (429, 503):
        delay = res.getheader("Retry-After", "")
        raise Limited(int(delay) if delay.isdigit() else 5)


# Adjust reading at intervals to OneDrive.
class Microsoft:
    # Initialize this object's state and dependencies.
    def __init__(self, remote, f):
        self.remote = remote
        self.f = f
        self.link = None
        self.stamp = None
        self.lock = threading.Lock()

    # Gets requested data from onedrive's reading.
    def fetch(self):
        for renew in (False, True):
            if renew:
                self.remote.call("about", "cuenta:", "--json")
            config = json.loads(self.remote.call("config", "dump"))["cuenta"]
            if config.get("type") != "onedrive":
                raise Changed(message_text("sessions.different_account"))
            drive = config.get("drive_id")
            if not drive:
                raise Compatibility()
            prefix, sep, item = self.f["rid"].rpartition("#")
            if sep and prefix.casefold() != drive.casefold():
                raise Changed(message_text("onedrive.different_drive"))
            path = "/v1.0/drives/" + quote(drive, safe="!") + "/items/" + quote(item, safe="!")
            headers = {
                "Authorization": "Bearer " + json.loads(config["token"])["access_token"],
                "Accept-Encoding": "identity",
            }
            con = http.client.HTTPSConnection("graph.microsoft.com", timeout=15)
            try:
                con.request("GET", path, headers=headers)
                res = con.getresponse()
                if res.status == 401 and not renew:
                    continue
                limited(res)
                if res.status in (401, 403, 404, 410):
                    raise Changed(message_text("onedrive.onedrive_access_unavailable"))
                if res.status != 200:
                    raise Compatibility()
                row = json.loads(res.read(131072))
            finally:
                con.close()
            if (
                row.get("id") != item
                or row.get("size") != self.f["size"]
                or row.get("parentReference", {}).get("driveId", drive).casefold()
                != drive.casefold()
            ):
                raise Changed(message_text("onedrive.object_changed"))
            value = row.get("file", {}).get("hashes", {}).get("quickXorHash")
            if not value:
                raise Compatibility()
            if base64.b64decode(value, validate=True).hex() != self.f["hashes"]["quickxor"].lower():
                raise Changed(message_text("onedrive.onedrive_checksum_changed"))
            if row.get("@microsoft.graph.downloadUrl"):
                return target(row["@microsoft.graph.downloadUrl"])
            con = http.client.HTTPSConnection("graph.microsoft.com", timeout=15)
            try:
                con.request("GET", path + "/content", headers=headers)
                res = con.getresponse()
                limited(res)
                if res.status not in (302, 307):
                    raise Compatibility()
                return target(res.getheader("Location", ""))
            finally:
                con.close()

    # Validate the entrance before using it at OneDrive's reading.
    def validate(self, expired=None):
        with self.lock:
            if expired and self.link != expired:
                return
            if not expired and self.link and time.monotonic() - self.stamp < 120:
                return
            self.link = self.fetch()
            self.stamp = time.monotonic()

    # Read the data required by OneDrive's reading.
    def read(self, start, size):
        if self.link is None:
            self.validate()
        for attempt in range(2):
            link = self.link
            host, path = link
            end = start + size - 1
            c = http.client.HTTPSConnection(host, timeout=25)
            try:
                c.request(
                    "GET",
                    path,
                    headers={"Range": f"bytes={start}-{end}", "Accept-Encoding": "identity"},
                )
                r = c.getresponse()
                limited(r)
                if not attempt and r.status in (401, 403, 404, 410):
                    self.validate(link)
                    continue
                if r.status >= 500:
                    raise ConnectionError()
                if r.status != 206:
                    raise Compatibility()
                if (
                    r.getheader("Content-Range", "").lower()
                    != f"bytes {start}-{end}/{self.f['size']}"
                ):
                    raise Changed(message_text("catalog.incorrect_range"))
                data = r.read(size + 1)
                if len(data) != size:
                    raise ConnectionError()
                return data
            finally:
                c.close()
