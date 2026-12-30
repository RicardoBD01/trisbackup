# Track resumable cloud upload sessions.


import http.client
import json
import os
import re
import ssl
import time
from pathlib import Path
from urllib.parse import quote, urlsplit

import win32crypt

from trisbackup.backup.engine import key, require, sha
from trisbackup.backup.retries import Deferred
from trisbackup.messages import message_text

BLOCK = 5 * 1024 * 1024


# Indicates that remote sessions no longer admit transfers.
class Expired(Exception):
    pass


# Indicates a temporary misconduct of the transfer.
class Transient(Exception):
    pass


# Communicate a demand from the supplier.
class RateLimit(Transient):
    pass


# Manages the reopening point of a transfer.
def checkpoint(base, account, path):
    return base / "sessions" / (key(account + "\n" + path) + ".bin")


# Manages the reopening point of a transfer.
def load_state(file):
    if not file.exists():
        return None
    try:
        return json.loads(win32crypt.CryptUnprotectData(file.read_bytes(), None, None, None, 1)[1])
    except Exception:
        raise ValueError(message_text("sessions.could_not_open_local_upload_session")) from None


# Manages the reopening point of a transfer.
def persist(file, state):
    file.parent.mkdir(exist_ok=True, parents=True)
    blob = win32crypt.CryptProtectData(json.dumps(state).encode(), None, None, None, None, 1)
    tmp = file.with_suffix(".tmp")
    with tmp.open("wb") as out:
        out.write(blob)
        out.flush()
        os.fsync(out.fileno())
    tmp.replace(file)


# Interpreting how many bytes the supplier confirmed.
def parse_offset(google, status, headers, data, total):
    if status in (404, 410):
        raise Expired()
    if status in (429, 408) or status >= 500:
        raise Transient()
    if google:
        if status in (200, 201):
            return total
        require(
            status == 308,
            message_text("shared.google_drive_returned_http_during_transfer", str(status)),
        )
        value = headers.get("range", "")
        if not value:
            return 0
        m = re.fullmatch(r"bytes=0-(\d+)", value)
        require(m, message_text("sessions.unexpected_google_drive_range"))
        n = int(m[1]) + 1
    else:
        require(
            status in (200, 201, 202),
            message_text("shared.onedrive_returned_http_during_transfer", str(status)),
        )
        ranges = data.get("nextExpectedRanges")
        if ranges is None and status in (200, 201) and data.get("id") and data.get("size") == total:
            return total
        require(
            isinstance(ranges, list) and len(ranges) == 1 and re.fullmatch(r"\d+-\d*", ranges[0]),
            message_text("sessions.onedrive_returned_nonconsecutive_ranges_keeping_the_session"),
        )
        n = int(ranges[0].split("-")[0])
    require(0 <= n < total, message_text("sessions.remote_position_out_of_bounds"))
    return n


# Keeps the point of re-loading.
class Upload:
    # Initialize this object's state and dependencies.
    def __init__(self, remote, f, partial, log):
        self.r = remote
        self.f = f
        self.k = f["path"]
        self.p = Path(f["local"])
        self.n = f["size"]
        self.google = remote.ac["provider"] == "drive"
        self.log = log
        self.partial = partial
        self.file = checkpoint(remote.conf.parent, remote.ac["id"], self.k)
        self.full = remote.remote.split(":", 1)[1] + "/" + self.k
        require(
            self.full.startswith("TrisBackup/" + remote.ac["id"] + "/")
            and re.fullmatch(r"[\w .\-/]+", self.full)
            and ".." not in self.full
            and "//" not in self.full
            and not any(
                part in ("", ".", "..") or part != part.strip() for part in self.full.split("/")
            ),
            message_text("sessions.invalid_upload_path"),
        )
        self.auth = None
        self.sent = 0
        self.reused = 0

    # Check the necessary conditions for the uploading session.
    def check(self):
        if self.r.stop():
            raise InterruptedError()

    # Gets the permission for the uploading session.
    def authorize(self):
        # Rclone updates OAuth and keeps the configuration protected.
        try:
            self.r.call("about", "cuenta:", "--json")
            c = json.loads(self.r.call("config", "dump"))["cuenta"]
            require(c["type"] == self.r.ac["provider"], message_text("sessions.different_account"))
            self.auth = json.loads(c["token"])["access_token"]
            self.drive = c.get("drive_id", "")
        except InterruptedError:
            raise
        except Exception:
            raise ValueError(
                message_text("sessions.could_not_renew_account_authorization")
            ) from None

    # Sends the request for a transfer with bug control.
    def request(self, url, method, body=None, headers=None, api=False, refresh=True):
        self.check()
        u = urlsplit(url)
        host = u.hostname or ""
        require(
            u.scheme == "https" and u.port in (None, 443) and not u.username and not u.password,
            message_text("sessions.invalid_session_destination"),
        )
        if self.google:
            require(
                host in ("www.googleapis.com", "content.googleapis.com", "drive.googleapis.com"),
                message_text("sessions.unrecognized_google_server"),
            )
        elif api:
            require(
                host == "graph.microsoft.com",
                message_text("sessions.unrecognized_microsoft_server"),
            )
        else:
            require(
                any(
                    host == d or host.endswith("." + d)
                    for d in (
                        "1drv.com",
                        "sharepoint.com",
                        "onedrive.com",
                        "storage.live.com",
                        "my.microsoftpersonalcontent.com",
                        "1drv.ms",
                    )
                ),
                message_text("sessions.unrecognized_onedrive_upload_server"),
            )
        h = dict(headers or {})
        if self.google or api:
            if self.auth is None:
                self.authorize()
            h["Authorization"] = "Bearer " + self.auth
        con = http.client.HTTPSConnection(host, timeout=90)
        try:
            con.request(method, u.path + ("?" + u.query if u.query else ""), body=body, headers=h)
            res = con.getresponse()
            raw = res.read(1024 * 1024)
            status = res.status
            head = {k.lower(): v for k, v in res.getheaders()}
        except ssl.SSLCertVerificationError:
            raise ValueError(message_text("sessions.could_not_verify_secure_connection")) from None
        except (OSError, http.client.HTTPException):
            raise Transient() from None
        finally:
            con.close()
        if status == 401 and refresh and (api or self.google):
            self.authorize()
            return self.request(url, method, body, headers, api, False)
        try:
            data = json.loads(raw) if raw else {}
        except ValueError:
            data = {}
        limited = (
            self.google
            and status == 403
            and any(
                x.get("reason") in ("rateLimitExceeded", "userRateLimitExceeded")
                for x in data.get("error", {}).get("errors", [])
            )
        )
        if limited or status in (429, 408) or status >= 500:
            delay = retry_after(head.get("retry-after", ""))
            if delay:
                raise Deferred(message_text("sessions.the_provider_requested_a_delay"), delay)
            if limited:
                raise RateLimit()
            raise Transient()
        return status, head, data

    # Expects an answer while respecting the cancellation.
    def wait(self, seconds):
        signal = getattr(getattr(self.r, "progress", None), "file", None)
        if signal:
            signal(waiting=message_text("sessions.waiting_retrying_in_s", f"{seconds}"))
        for i in range(int(seconds * 4)):
            self.check()
            time.sleep(0.25)

    # Creates the necessary resources for the uploading session.
    def create(self):
        if self.auth is None:
            self.authorize()
        parent, name = self.full.rsplit("/", 1)
        folder = "cuenta:" + parent
        self.r.call("mkdir", folder)
        previous = self.partial
        current = self.r.inventory().get(self.k)
        if previous:
            require(
                current
                and current.get("ID")
                and all(
                    previous.get(k) == current.get(k) for k in ("ID", "Size", "ModTime", "Hashes")
                ),
                message_text("sessions.partial_copy_changed_before_upload"),
            )
        else:
            require(
                not current, message_text("sessions.path_already_exists_check_the_inventory_again")
            )
        h = {"Content-Type": "application/json; charset=UTF-8"}
        if self.google:
            url = "https://www.googleapis.com/upload/drive/v3/files"
            if previous:
                url += "/" + quote(current["ID"], safe="")
                method = "PATCH"
                obj = {}
            else:
                up, leaf = folder.rsplit("/", 1)
                matches = [
                    o["ID"]
                    for o in json.loads(self.r.call("lsjson", up, "--dirs-only", "--no-mimetype"))
                    if o["Name"] == leaf and o.get("ID")
                ]
                require(
                    len(matches) == 1,
                    message_text("sessions.google_drive_folder_name_is_not_unique"),
                )
                pid = matches[0]
                obj = {"name": name, "parents": [pid]}
                method = "POST"
            url += "?uploadType=resumable&fields=id,size"
            h.update(
                {
                    "X-Upload-Content-Length": str(self.n),
                    "X-Upload-Content-Type": "video/mp4"
                    if name.endswith(".mp4")
                    else "application/octet-stream",
                }
            )
        else:
            require(self.drive, message_text("sessions.onedrive_drive_missing"))
            root = "https://graph.microsoft.com/v1.0/drives/" + quote(self.drive, safe="!")
            path = root + "/root:/" + quote(self.full, safe="/")
            if previous:
                code, _, item = self.request(path, "GET", api=True)
                require(
                    code == 200
                    and item.get("id") == current["ID"].split("#")[-1]
                    and item.get("size") == current["Size"]
                    and item.get("eTag"),
                    message_text("sessions.could_not_identify_the_incomplete_onedrive_copy"),
                )
                h["If-Match"] = item["eTag"]
                url = root + "/items/" + quote(item["id"], safe="!") + "/createUploadSession"
            else:
                url = path + ":/createUploadSession"
            method = "POST"
            obj = {
                "item": {
                    "@microsoft.graph.conflictBehavior": "replace" if previous else "fail",
                    "name": name,
                }
            }
        status, head, data = self.request(url, method, json.dumps(obj).encode(), h, api=True)
        require(
            status in (200, 201),
            message_text("shared.could_not_open_an_upload_session_http", str(status)),
        )
        link = head.get("location") if self.google else data.get("uploadUrl")
        require(bool(link), message_text("sessions.the_provider_did_not_return_an_upload"))
        self.state = dict(
            url=link,
            sha=self.f["sha"],
            size=self.n,
            path=self.full,
            offset=0,
            provider=self.r.ac["provider"],
            rid=previous.get("ID") if previous else None,
        )
        persist(self.file, self.state)

    # Calculates the position from which the reading will continue.
    def offset(self):
        if self.google:
            r = self.request(
                self.state["url"],
                "PUT",
                b"",
                {"Content-Range": "bytes */" + str(self.n), "Content-Length": "0"},
            )
        else:
            r = self.request(self.state["url"], "GET")
        return parse_offset(self.google, *r, self.n)

    # Begins operation of the uploading session.
    def start(self):
        s = load_state(self.file)
        if s:
            require(
                s["sha"] == self.f["sha"]
                and s["size"] == self.n
                and s["path"] == self.full
                and s["provider"] == self.r.ac["provider"],
                message_text("sessions.session_belongs_to_another_file_and_was"),
            )
            if s.get("rid"):
                require(
                    self.partial and self.partial["ID"] == s["rid"],
                    message_text("sessions.partial_object_id_changed"),
                )
            self.state = s
            try:
                n = self.offset()
                self.log(
                    message_text(
                        "sessions.resuming_provider_confirmed_of_bytes",
                        f"{n}",
                        f"{self.n}",
                        f"{self.k}",
                    )
                )
                return n
            except Expired:
                self.log(
                    message_text(
                        "sessions.session_expired_checking_the_destination_before_restarting"
                    )
                )
                if self.r.inventory().get(self.k) and not self.partial:
                    raise ValueError(
                        message_text("sessions.a_copy_exists_at_the_destination_check")
                    )
        self.create()
        return 0

    # Loads up the outstanding blocks from the place confirmed by the supplier.
    def run(self):
        require(
            self.n == self.p.stat().st_size and self.f["sha"] == sha(self.p),
            message_text("sessions.original_no_longer_matches_the_catalog"),
        )
        failures = 0
        pos = None
        with self.p.open("rb") as src:
            while True:
                self.check()
                try:
                    if pos is None:
                        pos = self.start()
                        if not self.sent:
                            self.reused = pos
                            if pos:
                                getattr(
                                    getattr(self.r, "progress", None), "resume", lambda n: None
                                )(pos)
                        self.state["offset"] = pos
                        persist(self.file, self.state)
                        self.r.meter(pos)
                    if pos == self.n:
                        break
                    self.check()
                    src.seek(pos)
                    chunk = src.read(min(BLOCK, self.n - pos))
                    require(
                        len(chunk) == min(BLOCK, self.n - pos),
                        message_text("sessions.file_changed_during_upload"),
                    )
                    end = pos + len(chunk)
                    headers = {
                        "Content-Length": str(len(chunk)),
                        "Content-Range": f"bytes {pos}-{end - 1}/{self.n}",
                        "Content-Type": "application/octet-stream",
                    }
                    self.sent += len(chunk)
                    response = self.request(self.state["url"], "PUT", chunk, headers)
                    if response[0] == 416:
                        raise Transient()
                    new = parse_offset(self.google, *response, self.n)
                    if new == pos:
                        raise Transient()
                    require(
                        pos < new <= end,
                        message_text("sessions.the_provider_confirmed_a_different_byte_range"),
                    )
                    pos = new
                    self.state["offset"] = pos
                    if hasattr(self.r, "before_commit"):
                        self.r.before_commit(self.state)
                    persist(self.file, self.state)
                    failures = 0
                    self.r.meter(pos)
                except RateLimit:
                    pos = None
                    failures += 1
                    if failures > 4:
                        raise Deferred(
                            message_text("sessions.google_drive_is_still_limiting_requests_session")
                        ) from None
                    delay = 5 * 2**failures
                    self.log(
                        message_text(
                            "sessions.google_drive_rate_limit_reached_checking_again", f"{delay}"
                        )
                    )
                    self.wait(delay)
                except (Transient, Expired):
                    pos = None
                    failures += 1
                    if failures > 4:
                        raise Deferred(
                            message_text("sessions.transfer_interrupted_session_saved_for_the_next")
                        ) from None
                    self.log(
                        message_text(
                            "sessions.connection_interrupted_checking_the_last_confirmed_byte"
                        )
                    )
                    self.wait(2**failures)
        self.log(message_text("sessions.completed_bytes", str(self.reused), str(self.sent), self.k))


# Reacts the waiting time indicated by the supplier.
def retry_after(value):
    from email.utils import parsedate_to_datetime
    from math import ceil

    try:
        v = value.strip()
        seconds = (
            int(v)
            if v.isascii() and v.isdigit()
            else ceil(parsedate_to_datetime(v).timestamp() - time.time())
        )
        if seconds > 31536000:
            raise ValueError(message_text("sessions.timeout_out_of_range_check_the_account"))
        return max(0, seconds)
    except (OverflowError, TypeError, ValueError, OSError):
        return 0
