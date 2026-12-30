# Request and validate cloud video data.

import http.client
import json
import ssl
import threading
import time
from urllib.parse import quote

from trisbackup.backup.engine import require
from trisbackup.cloud.catalog import check, raw
from trisbackup.messages import message_text
from trisbackup.playback.adaptive import backoff, cooldown, retry_after


# Indicates that the remote file changed during reading.
class Changed(ValueError):
    pass


# Indicates that the supplier limited access temporarily.
class Limited(OSError):
    # Initialize this object's state and dependencies.
    def __init__(self, delay):
        self.delay = delay


# Gets bytes intervals with remote copies validation.
class Reader:
    # Initialize this object's state and dependencies.
    def __init__(self, video):
        self.v = video
        self.r = video.remote
        self.f = video.meta
        self.google = getattr(self.r, "ac", {}).get("provider") == "drive" and bool(
            self.f["hashes"].get("md5")
        )
        self.account = getattr(video, "v", {}).get("aid") if self.google else None
        self.auth = None
        self.auth_lock = threading.Lock()
        self.speed = None
        self.history = set()
        self.waiting = 0
        self.online = True
        self.drive_lock = threading.Lock()
        self.last_get = 0
        self.last_error = ""
        self.microsoft = None
        if getattr(self.r, "ac", {}).get("provider") == "onedrive" and self.f["hashes"].get(
            "quickxor"
        ):
            from trisbackup.playback.onedrive import Microsoft

            self.microsoft = Microsoft(self.r, self.f)
        self.gate = None
        self.mode = "ID" if self.google else "Graph" if self.microsoft else "rclone"

    # Gets the access identifier for the request.
    def token(self, renew):
        with self.auth_lock:
            if renew or not self.auth:
                if renew:
                    self.r.call("about", "cuenta:", "--json")
                c = json.loads(self.r.call("config", "dump"))["cuenta"]
                require(c["type"] == "drive", message_text("reading.different_provider"))
                self.auth = json.loads(c["token"])["access_token"]
            return self.auth

    # Gets requested data from remote reading.
    def get(self, span=None):
        with self.drive_lock:
            wait = self.last_get + 0.18 - time.monotonic()
            if wait > 0 and self.v.host.stop.wait(wait):
                raise InterruptedError()
            self.last_get = time.monotonic()
            return self.fetch(span)

    # Gets requested data from remote reading.
    def fetch(self, span=None):
        path = "/drive/v3/files/" + quote(self.f["rid"], safe="") + "?supportsAllDrives=true&"
        path += "alt=media" if span else "fields=id,size,md5Checksum,trashed"
        for renew in [False, True]:
            if self.account:
                cooldown.wait(self.account, self.v.host.stop)
            h = {"Authorization": "Bearer " + self.token(renew), "Accept-Encoding": "identity"}
            if span:
                start, size = span
                stop = start + size - 1
                h["Range"] = f"bytes={start}-{stop}"
            c = http.client.HTTPSConnection("www.googleapis.com", timeout=25)
            try:
                c.request("GET", path, headers=h)
                res = c.getresponse()
                if res.status == 401 and not renew:
                    continue
                if res.status in (429, 403, 408):
                    pause = res.getheader("Retry-After", "")
                    if res.status == 403:
                        reason = res.read(65536).lower()
                        if (
                            not any(
                                x in reason for x in (b"ratelimit", b"rate limit", b"quotaexceeded")
                            )
                            or b"downloadquotaexceeded" in reason
                        ):
                            raise Changed(message_text("reading.check_read_permission_or_quota"))
                    raise Limited(retry_after(pause) or 1)
                if res.status in (401, 404, 410):
                    raise Changed(
                        message_text("reading.check_authorization_and_refresh_the_library")
                    )
                if res.status >= 500:
                    raise Limited(retry_after(res.getheader("Retry-After", "")))
                if span:
                    if (
                        res.status != 206
                        or res.getheader("Content-Range", "").lower()
                        != f"bytes {start}-{stop}/{self.f['size']}"
                    ):
                        raise Changed(message_text("reading.invalid_range"))
                    buf = res.read(size + 1)
                    if len(buf) != size:
                        raise ConnectionError()
                    return buf
                if res.status != 200:
                    raise ConnectionError()
                row = json.loads(res.read(65536))
                if (
                    row.get("trashed")
                    or row.get("id") != self.f["rid"]
                    or int(row.get("size", -1)) != self.f["size"]
                    or row.get("md5Checksum") != self.f["hashes"]["md5"]
                ):
                    raise Changed(message_text("reading.video_changed_refresh_the_library"))
                return
            finally:
                c.close()

    # Validate the entrance before using it at remote reading.
    def validate(self):
        if self.microsoft:
            from trisbackup.playback.onedrive import Compatibility

            try:
                return self.microsoft.validate()
            except Compatibility:
                self.microsoft = None
                self.mode = "rclone"
        if self.google:
            self.get()
        else:
            try:
                check(self.r, self.f)
            except ValueError:
                raise Changed(message_text("reading.backup_changed")) from None

    # Read the data required by remote reading.
    def read(self, start, size):
        if self.gate:
            self.gate(start, size)
        before = time.monotonic()
        if self.microsoft:
            from trisbackup.playback.onedrive import Compatibility

            try:
                data = self.microsoft.read(start, size)
            except Compatibility:
                self.microsoft = None
                self.mode = "rclone"
                self.validate()
                data = raw(self.r, self.f, start, size)
        else:
            data = self.get((start, size)) if self.google else raw(self.r, self.f, start, size)
        self.speed = size / max(time.monotonic() - before, 0.001)
        return data

    # Trying to get the operation up and running.
    def recover(self, fn):
        stop = self.v.host.stop
        began = time.monotonic()
        count = 0
        while not stop.is_set():
            try:
                data = fn()
                if count:
                    self.v.host.notice(message_text("reading.reconnected_reading_resumed"))
                self.online = True
                return data
            except (Changed, InterruptedError, ssl.SSLCertVerificationError):
                raise
            except (RuntimeError, ValueError, OSError, http.client.HTTPException) as err:
                count += 1
                self.v.retries += 1
                self.online = False
                delay = max(min(count, 5), getattr(err, "delay", 0))
                if self.google:
                    self.last_error = (
                        message_text("reading.google_drive_delay")
                        if isinstance(err, Limited)
                        else message_text("reading.google_drive_connection")
                    )
                    delay = backoff(count, getattr(err, "delay", 0))
                    if self.account and isinstance(err, Limited):
                        cooldown.defer(self.account, delay)
                if time.monotonic() - began + delay > 300:
                    raise
                self.v.host.notice(
                    (
                        self.last_error
                        or (
                            message_text("folders.onedrive")
                            if self.microsoft
                            else message_text("profiles.connection_d70cf0")
                        )
                    )
                    + message_text("reading.retry_in_s", f"{count}", f"{delay:.1f}", before=" ")
                )
                if stop.wait(delay):
                    break
        raise InterruptedError()
