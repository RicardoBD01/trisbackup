# Run authenticated cloud operations using rclone.
import contextlib
import hashlib
import json
import os
import re
import secrets
import sqlite3
import subprocess
import threading
import time
from datetime import datetime as D
from datetime import timedelta as T
from pathlib import Path

import win32crypt

from trisbackup.backup import provenance as provenance_module
from trisbackup.backup.engine import dt, require, sha
from trisbackup.cloud import destinations as destinations_module
from trisbackup.cloud import oauth as camera_client
from trisbackup.cloud.sessions import Upload, checkpoint
from trisbackup.messages import message_text

RC = "a85e45ea173c71fba29698c784a2af6173a3baaFc522e67b409c3de6c4ad80c7".lower()


# Manages the supplier's access and the verification of their archives.
class CloudAccount:
    # Initialize this object's state and dependencies.
    def __init__(self, base, ac, rc, stop=lambda: False):
        self.ac = ac
        self.rc = Path(rc)
        self.stop = stop
        require(
            sha(self.rc) == RC,
            message_text("accounts.rclone_exe_mismatch_extract_the_full_package"),
        )
        self.conf = base / (ac["id"] + ".conf")
        self.key = self.conf.with_suffix(".dpapi")
        self.remote = "cuenta:TrisBackup/" + ac["id"]
        if not self.key.exists():
            require(
                not self.conf.exists(),
                message_text("accounts.windows_credential_missing_link_the_account_again"),
            )
            self.key.write_bytes(
                win32crypt.CryptProtectData(
                    secrets.token_hex(32).encode(), None, None, None, None, 1
                )
            )
        self.password = win32crypt.CryptUnprotectData(self.key.read_bytes(), None, None, None, 1)[
            1
        ].decode()
        if not self.conf.exists():
            self.conf.write_text("[inicio]\ntype = local\n", encoding="ascii")
            self.call(
                "config",
                "encryption",
                "set",
                "--password-command",
                "cmd.exe /d /c echo %TRIS_PASS%",
                init=True,
            )
        require(
            b"RCLONE_ENCRYPT_V" in self.conf.read_bytes()[:150],
            message_text("accounts.could_not_validate_account_encryption"),
        )

    # Run the account command with your settings.
    def call(self, *args, init=False, missing=False):
        for attempt in range(3):
            try:
                return self._run(*args, init=init, missing=missing)
            except RuntimeError:
                if args[0] not in ("lsjson", "about", "copyto") or attempt == 2:
                    raise
                for _ in range(10 * (attempt + 1)):
                    if self.stop():
                        raise InterruptedError()
                    time.sleep(0.25)

    # Executs the operation of the storage account and communicates its result.
    def _run(self, *args, init=False, missing=False, binary=False):
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("RCLONE_")}
        env["TRIS_PASS" if init else "RCLONE_CONFIG_PASS"] = self.password
        if self.ac.get(message_text("accounts.custom")) and not init:
            camera_client.apply(self.conf, env)
        cmd = [
            str(self.rc),
            "--config",
            str(self.conf),
            "--retries",
            "3",
            "--low-level-retries",
            "5",
            "--contimeout",
            "15s",
            "--timeout",
            "2m",
            "--log-level",
            "ERROR",
            *map(str, args),
        ]
        meter = getattr(self, "meter", None) if args[0] == "copyto" else None
        if meter:
            cmd.extend(["--stats", "1s", "--stats-log-level", "ERROR", "--use-json-log"])
        with subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            creationflags=0x08000000,
        ) as p:
            if meter:
                # Processes the statistics issued by rclone.
                def read_stats(pipe):
                    for line in pipe:
                        try:
                            stats = json.loads(line).get("stats", {})
                            if "bytes" in stats:
                                meter(stats["bytes"])
                        except Exception:
                            pass

                stream = p.stderr
                p.stderr = None
                worker = threading.Thread(target=read_stats, args=(stream,), daemon=True)
                worker.start()
            t = time.monotonic()
            while True:
                try:
                    o, err = p.communicate(timeout=0.6)
                    break
                except subprocess.TimeoutExpired:
                    if self.stop() or (
                        ("create" in args or "--continue" in args) and time.monotonic() - t > 420
                    ):
                        p.kill()
                        p.communicate()
                        raise InterruptedError(message_text("accounts.operation_canceled"))
            if meter:
                worker.join()
                stream.close()
        if p.returncode:
            if missing and p.returncode in (3, 4):
                return "[]"
            if args[0] == "about" and any(
                x in (err or b"").lower()
                for x in (
                    b"invalid_grant",
                    b"invalid_client",
                    b"interaction_required",
                    b"token has been expired or revoked",
                )
            ):
                raise PermissionError(
                    message_text("accounts.authorization_rejected_open_oauth_access")
                )
            raise RuntimeError(
                "rclone · "
                + str(args[0])
                + message_text("accounts.code", before=" ", after=" ")
                + str(p.returncode)
                + message_text("accounts.check_account_authorization_connection_and_free_space")
            )
        return o if binary else o.decode("utf8", errors="replace")

    # Select Microsoft account drive.
    def microsoft(self, select=None, resume=False):
        # Responds to the selection of the supplier's unit.
        def answer(state, value):
            raw = self.call(
                "config",
                "update",
                "cuenta",
                "--continue",
                "--state",
                state,
                "--result",
                value,
                "--non-interactive",
            )
            return json.loads(raw.strip() or "{}")

        if resume:
            step = answer("choose_type_done", "onedrive")
        else:
            step = json.loads(
                self.call(
                    "config",
                    "create",
                    "cuenta",
                    "onedrive",
                    "access_scopes",
                    "Files.Read Files.ReadWrite offline_access",
                    "--non-interactive",
                )
            )
        selected = False
        for _ in range(8):
            require(
                not step.get(message_text("accounts.error")),
                message_text("accounts.microsoft_could_not_complete_drive_selection_check"),
            )
            option = step.get("Option") or {}
            name = option.get("Name")
            if name == "config_is_local":
                value = "true"
            elif name == "config_type":
                value = "onedrive"
            elif name == "config_driveid":
                options = option.get("Examples") or []
                preferred = [
                    x
                    for x in options
                    if x["Help"].casefold() in ("onedrive (personal)", "onedrive (business)")
                ]
                if len(preferred) == 1:
                    choice = preferred[0]
                elif len(options) == 1:
                    choice = options[0]
                else:
                    require(options and select, message_text("accounts.select_a_onedrive_drive"))
                    choice = options[select([x["Help"] for x in options])]
                self.ac["unit"] = choice["Help"]
                value = choice["Value"]
                selected = True
            elif name == "config_drive_ok" and selected:
                value = "true"
            else:
                raise ValueError(
                    message_text("accounts.unknown_authorization_step_check_the_rclone_version")
                )
            step = answer(step["State"], value)
            if (
                name == "config_drive_ok"
                and not step.get("State")
                and not step.get(message_text("accounts.error"))
            ):
                return
        raise ValueError(message_text("accounts.onedrive_selection_incomplete"))

    # Complete the matching of the selected account.
    def link(self, select=None):
        if self.ac["provider"] == "onedrive":
            self.microsoft(select)
        else:
            self.call(
                "config",
                "create",
                "cuenta",
                "drive",
                "scope",
                "drive.file",
                "--no-output",
            )
        return self.info()

    # Check the account storage data.
    def info(self):
        d = json.loads(self.call("about", "cuenta:", "--json"))
        try:
            u = json.loads(self.call("config", "userinfo", "cuenta:", "--json"))
            email = (
                u.get("email")
                or u.get("Email")
                or u.get("userPrincipalName")
                or u.get("mail")
                or ""
            )
        except Exception:
            email = ""
        return email, d.get("free")

    # List the remote folder files with their identifiers and prints.
    def inventory(self):
        values = json.loads(
            self.call(
                "lsjson", self.remote, "-R", "--files-only", "--hash", "--no-mimetype", missing=True
            )
        )
        require(
            len(values) == len({v["Path"] for v in values}),
            message_text("accounts.duplicate_paths_in_the_account_cleanup_blocked"),
        )
        return {v["Path"]: v for v in values}

    # Check the metadata from a destination file.
    def stat(self, k):
        return json.loads(
            self.call("lsjson", self.remote + "/" + k, "--stat", "--hash", "--no-mimetype")
        )

    # Transfer the file and check its final status.
    def upload(self, p, k):
        self.call("copyto", p, self.remote + "/" + k, "--immutable", "--checksum")

    # Resumes the repair of an incomplete backup.
    def repair(self, p, k, previous):
        current = self.stat(k)
        require(
            same_object(current, previous),
            message_text("accounts.backup_changed_before_recovery_keeping_the_file", after=" ") + k,
        )
        if self.stop():
            raise InterruptedError()
        # A single attempt at the same path. re - inventory before any later attempt.
        self._run("copyto", p, self.remote + "/" + k, "--ignore-times", "--retries", "1")

    # Calculates the print to compare contents.
    def digest(self, k):
        return (
            self.call("hashsum", "SHA-256", self.remote + "/" + k, "--download").split()[0].lower()
        )

    # Valids the first bytes of the file to be resumed.
    def check_prefix(self, p, k, n):
        h = hashlib.sha256()
        with p.open("rb") as src:
            while n:
                if self.stop():
                    raise InterruptedError()
                buf = src.read(min(n, 1024 * 1024))
                require(buf, message_text("accounts.local_original_is_incomplete"))
                h.update(buf)
                n -= len(buf)
        return h.hexdigest() == self.digest(k)

    # Withdraw the remote object after check that it remains the same.
    def remove(self, k):
        self.call("deletefile", self.remote + "/" + k)

    # Identifies the configuration with which the backup was authorized.
    def signature(self, p):
        algo = "quickxor" if self.ac["provider"] == "onedrive" else "md5"
        return algo, self.call("hashsum", algo, p).split()[0].lower()


# Compare identity and metadata to detect copies.
def same_object(current, prior):
    return bool(
        current.get("ID")
        and all(current.get(k) == prior.get(k) for k in ("ID", "Size", "ModTime", "Hashes"))
    )


# Compare identity and metadata to detect copies.
def match(v, ob):
    return bool(
        v
        and v["Size"] == ob["size"]
        and v.get("Hashes", {}).get(ob["algo"], "").lower() == ob["sum"]
        and (not ob.get("rid") or v.get("ID") == ob["rid"])
    )


# Obtains an active selection of the storage account.
def choose(items, days, cap, now):
    cutoff = now - T(days=days) if days else None
    keep = set()
    used = 0
    for k, x in sorted(
        items.items(), key=lambda kv: (kv[1]["protect"], kv[1]["end"], kv[0]), reverse=True
    ):
        if not x["protect"]:
            if cutoff and dt(x["end"]) <= cutoff:
                continue
            if cap and used + x["size"] > cap:
                require(keep, message_text("accounts.the_limit_is_too_low_for_the"))
                break
        keep.add(k)
        used += x["size"]
    return keep, used


# Gather local videos and indexes by camera.
def gather(cams):
    found = {}
    flags = {}
    for cam in cams:
        root = Path(cam["dir"]).resolve()
        db = root / "history.sqlite"
        require(
            db.is_file(),
            message_text("accounts.no_local_catalog_found_for", after=" ") + cam["name"],
        )
        with contextlib.closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as cx:
            for vid, b, e, m, path, h, ch, prot in cx.execute("SELECT * FROM video"):
                code = cam["id"] + "/" + vid
                flags[code] = bool(prot)
                if m != int(cam["mins"]):
                    continue
                p = root / path
                require(
                    p.resolve().is_relative_to(root)
                    and p.suffix == ".mp4"
                    and re.fullmatch("[0-9a-f]{64}", vid),
                    message_text("accounts.invalid_local_path"),
                )
                label = re.sub("[^a-zA-Z0-9_-]+", "_", cam["name"])[:36]
                stem = f"{label}_{cam['id'][:8]}/{b[:10]}/{b[11:].replace(':', '')[:6]}_{m}min_{vid[:16]}"
                prefix = destinations_module.folder(cam.get("cloud", ""))
                if prefix:
                    stem = prefix + "/" + stem
                files = []
                for f, check in [(p, h), (p.with_suffix(".csv"), ch)]:
                    require(
                        f.is_file() and f.resolve().is_relative_to(root),
                        message_text("accounts.missing_local_file_for", after=" ") + cam["name"],
                    )
                    files.append(
                        dict(path=stem + f.suffix, local=str(f), sha=check, size=f.stat().st_size)
                    )
                found[code] = dict(
                    source46=provenance_module.from_csv(p.with_suffix(".csv")),
                    start54=b,
                    end=e,
                    protect=bool(prot),
                    size=sum(o["size"] for o in files),
                    files=files,
                )
    return found, flags


# Compare catalog and destination before transferring or withdrawing files.
def reconcile(
    base,
    ac,
    cams,
    remote,
    log=print,
    preview=True,
    allow=False,
    stop=lambda: False,
    now=None,
    defer=False,
    only=None,
):
    now = now or D.now()
    db = sqlite3.connect(base / "cloud.sqlite")
    native = isinstance(remote, CloudAccount) and remote.remote.startswith(
        "cuenta:TrisBackup/" + ac["id"]
    )

    # Prepare the context of the active session.
    def session(f):
        return checkpoint(remote.conf.parent, ac["id"], f["path"])

    try:
        db.execute(
            "CREATE TABLE IF NOT EXISTS catalog(account,code,data, PRIMARY KEY(account,code))"
        )

        # Updating the corresponding entry into the account catalog.
        def save(k, x):
            with db:
                db.execute(
                    "INSERT OR REPLACE INTO catalog VALUES(?,?,?)", (ac["id"], k, json.dumps(x))
                )

        hist = {
            k: json.loads(v)
            for k, v in db.execute("SELECT code,data FROM catalog WHERE account=?", (ac["id"],))
        }
        if only is not None:
            require(
                defer and not allow and only in hist,
                message_text("accounts.invalid_isolated_recovery"),
            )
        local, flags = gather(cams)
        items = dict(hist)
        for k, x in local.items():
            old = hist.get(k)
            if old:
                if old.get("verified29"):
                    x["verified29"] = old["verified29"]
                for f, prev in zip(x["files"], old["files"]):
                    require(
                        f["sha"] == prev["sha"],
                        message_text("accounts.a_previously_indexed_local_copy_changed"),
                    )
                    require(
                        prev["size"] == f["size"],
                        message_text("accounts.local_size_differs_from_the_recorded_size"),
                    )
                    f.update(
                        {
                            a: prev[a]
                            for a in ("path", "rid", "algo", "sum", "attempt", "partial_id")
                            if a in prev
                        }
                    )
            items[k] = x
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='retired21'").fetchone():
            retired = {
                path
                for (path,) in db.execute("SELECT path FROM retired21 WHERE account=?", (ac["id"],))
            }
            for code, item in list(items.items()):
                if item["files"][0]["path"] in retired:
                    items.pop(code)
                    local.pop(code, None)
                    log(
                        message_text("accounts.skipped_after_manual_deletion", after=" ")
                        + item["files"][0]["path"]
                    )
        for k in items:
            if k in flags:
                items[k]["protect"] = flags[k]
        inv = remote.inventory()
        for k, x in list(items.items()):
            if k not in local and not any(f["path"] in inv for f in x["files"]):
                del items[k]
        cap = int(float(ac["gb"]) * 1e9)
        keep, used = choose(items, int(ac["days"]), cap, now)
        if only is not None:
            require(
                only in keep and only in local,
                message_text("accounts.backup_is_unavailable_or_outside_the_current"),
            )
        if cap and used > cap:
            log(message_text("accounts.protected_items_exceed_the_limit_and_will"))
        erase = []
        put = []
        same = 0
        repairs = {}
        for k, x in items.items():
            if only is not None and k != only:
                continue
            if stop():
                raise InterruptedError()
            for f in x["files"]:
                path = f["path"]
                v = inv.get(path)
                if k not in keep:
                    if v and k in hist:
                        if not match(v, f) or not f.get("rid"):
                            raise ValueError(
                                message_text(
                                    "accounts.backup_changed_or_missing_an_id_cleanup", after=" "
                                )
                                + path
                            )
                        erase.append((path, f))
                    continue
                if k not in local:
                    if not v or not match(v, f):
                        if (
                            (f.get("attempt") or not f.get("rid"))
                            and f.get("local")
                            and Path(f["local"]).is_file()
                        ):
                            log(
                                message_text("accounts.pending_outside_this_batch", after=" ")
                                + path
                            )
                        else:
                            log(
                                message_text(
                                    "accounts.check_the_cloud_copy_outside_this_batch", after=" "
                                )
                                + path
                            )
                    continue
                if v and "sum" in f and match(v, f):
                    if not f.get("rid"):
                        require(
                            not f.get("partial_id") or f["partial_id"] == v.get("ID"),
                            message_text("accounts.object_changed_during_recovery", after=" ")
                            + path,
                        )
                        require(
                            remote.digest(path) == f["sha"],
                            message_text(
                                "accounts.unconfirmed_copy_differs_from_the_local_file", after=" "
                            )
                            + path,
                        )
                    f["rid"] = v.get("ID")
                    f.pop("attempt", None)
                    f.pop("partial_id", None)
                    same += 1
                    continue
                p = Path(f["local"])
                require(
                    sha(p) == f["sha"],
                    message_text("accounts.local_file_changed", after=" ") + p.name,
                )
                tracked = (
                    k in hist
                    and "sum" in f
                    and "algo" in f
                    and not f.get("rid")
                    and f.get("attempt", True)
                )
                if "sum" not in f:
                    f["algo"], f["sum"] = remote.signature(p)
                if v:
                    if tracked and v.get("ID") and 0 <= v["Size"] < f["size"]:
                        require(
                            not f.get("partial_id") or f["partial_id"] == v["ID"],
                            message_text("accounts.pending_file_identity_changed", after=" ")
                            + path,
                        )
                        require(
                            remote.signature(p) == (f["algo"], f["sum"]),
                            message_text(
                                "accounts.local_signature_differs_from_the_saved_signature"
                            ),
                        )
                        require(
                            not v["Size"] or remote.check_prefix(p, path, v["Size"]),
                            message_text(
                                "accounts.partial_content_differs_keeping_the_file", after=" "
                            )
                            + path,
                        )
                        log(
                            message_text(
                                "accounts.recovery_pending_visible_size_of_bytes",
                                f"{path}",
                                f"{v['Size']}",
                                f"{f['size']}",
                            )
                        )
                        repairs[path] = v
                        put.append((k, f))
                        continue
                    require(
                        k in hist and match(v, f),
                        message_text("accounts.cloud_conflict", after=" ") + path,
                    )
                    f["rid"] = v.get("ID")
                    same += 1
                else:
                    f.setdefault("attempt", False)
                    put.append((k, f))
        known = {f["path"] for x in items.values() for f in x["files"]}
        unmanaged = sum(v["Size"] for path, v in inv.items() if path not in known)
        total = sum(v["Size"] for v in inv.values())
        log(
            message_text(
                "accounts.gb_in_folder_target_usage_gb_verified",
                f"{ac['alias']}",
                f"{total / 1000000000.0:.3f}",
                f"{used / 1000000000.0:.3f}",
                f"{same}",
            )
        )
        log(
            message_text(
                "accounts.uploads_files_mb_removals_files_excluded_by",
                f"{len(put)}",
                f"{sum((f['size'] for _, f in put)) / 1000000.0:.2f}",
                f"{len(erase)}",
                f"{len(items) - len(keep)}",
            )
        )
        if unmanaged:
            log(
                message_text(
                    "accounts.mb_outside_the_catalog_these_files_will",
                    f"{unmanaged / 1000000.0:.2f}",
                )
            )
        for path, _ in erase:
            log(message_text("accounts.remove", after=" ") + path)
        if preview:
            return len(put), len(erase)
        if defer and erase:
            log(message_text("accounts.deletions_deferred_until_a_full_check_finishes"))
            erase = []
        require(not erase or allow, message_text("accounts.permission_required_to_remove_files"))
        for k in keep:
            if k in local and (only is None or only == k):
                save(k, items[k])
                if native:
                    for f in items[k]["files"]:
                        if f.get("rid") and not f.get("attempt") and f["path"] in inv:
                            session(f).unlink(missing_ok=True)

        # The pairings have been published and have been put to some priority over new ones.
        # Identifies files without your video or index partners.
        def orphan(k, f):
            video = items[k]["files"][0]
            return (
                f["path"].endswith(".csv")
                and video.get("rid")
                and match(inv.get(video["path"]), video)
            )

        put.sort(key=lambda pair: 0 if orphan(*pair) else 1)
        # Upload and verify both members before expiring any old copies.
        report = getattr(remote, "progress", lambda *a: None)
        total = sum(f["size"] for _, f in put)
        done = 0
        file_event = getattr(report, "file", lambda **kw: None)
        if hasattr(report, "plan36"):
            report.plan36(len({k for k, f in put}), total)
        report(done, total)
        for k, f in put:
            if stop():
                raise InterruptedError()
            path = f["path"]
            partial = repairs.get(path)
            p = Path(f["local"])
            require(
                sha(p) == f["sha"],
                message_text("accounts.local_file_changed_before_upload", after=" ") + path,
            )
            f["attempt"] = True
            f.pop("rid", None)
            if partial:
                f["partial_id"] = partial["ID"]
            else:
                f.pop("partial_id", None)
            save(k, items[k])
            log(
                (
                    message_text("accounts.recovering", after=" ")
                    if partial
                    else message_text("accounts.uploading", after=" ")
                )
                + path
            )
            file_event(
                begin54=items[k].get("start54"),
                end54=items[k].get("end"),
                batch54=len(put) > 1,
                source46=items[k].get("source46", message_text("provenance.unknown")),
                camera=next(
                    (cam["name"] for cam in cams if k.startswith(cam["id"] + "/")),
                    message_text("accounts.camera"),
                ),
                account=ac["alias"],
                path=path,
                size=f["size"],
            )
            remote.meter = lambda n: report(min(total - 1, done + min(f["size"], n)), total)
            if native and not partial and orphan(k, f) and f["size"] <= 5 * 1024 * 1024:
                # A small figure with no published objects. Do not overwrite or repeat them blindly.
                video = items[k]["files"][0]
                current = remote.inventory()
                require(
                    same_object(current.get(video["path"], {}), inv[video["path"]]),
                    message_text("accounts.mp_changed_before_index_recovery"),
                )
                require(
                    path not in current,
                    message_text("accounts.the_csv_appeared_during_the_check_keeping"),
                )
                log(
                    message_text("accounts.automatic_csv_recovery_keeping_the_mp", after=" ") + path
                )
                remote._run(
                    "copyto",
                    p,
                    remote.remote + "/" + path,
                    "--immutable",
                    "--checksum",
                    "--retries",
                    "1",
                )
                checked = remote.inventory()
                require(
                    same_object(checked.get(video["path"], {}), inv[video["path"]])
                    and match(checked.get(path), dict(f, rid=None))
                    and remote.digest(path) == f["sha"],
                    message_text("accounts.check_the_recovered_pair"),
                )
                log(
                    message_text("accounts.index_recovered_and_verified_using_sha", after=" ")
                    + path
                )
            elif native:
                Upload(remote, f, partial, log).run()
            elif partial:
                remote.repair(p, path, partial)
            else:
                remote.upload(p, path)
            file_event(checking=True)
            v = remote.stat(f["path"])
            require(match(v, dict(f, rid=None)), message_text("accounts.could_not_verify_upload"))
            if partial:
                require(
                    v.get("ID")
                    and (not native or v["ID"] == partial["ID"])
                    and remote.digest(path) == f["sha"],
                    message_text("accounts.incorrect_id_or_sha_after_recovery"),
                )
                log(message_text("accounts.recovery_verified_using_sha", after=" ") + path)
            f.pop("attempt", None)
            f.pop("partial_id", None)
            f["rid"] = v.get("ID")
            if len(items[k]["files"]) == 2 and all(
                y.get("rid") and not y.get("attempt") for y in items[k]["files"]
            ):
                items[k]["verified29"] = D.now().isoformat(timespec="seconds")
            save(k, items[k])
            if partial:
                inv[path] = v
            if native and f.get("rid"):
                session(f).unlink(missing_ok=True)
            file_event(verified=True)
            # Notify only after monitoring the two files of this block.
            if (
                all(x.get("rid") and not x.get("attempt") for x in items[k]["files"])
                and len(items[k]["files"]) == 2
            ):
                camera_name = next(
                    (c["name"] for c in cams if k.startswith(c["id"] + "/")),
                    message_text("accounts.camera"),
                )
                getattr(report, "cloud52", lambda *_: None)(k.split("/")[0], items[k]["end"])
                getattr(report, "paired", lambda *_: None)(camera_name + "  →  " + ac["alias"])
            done += f["size"]
            report(done, total)
        for path, f in erase:
            if stop():
                raise InterruptedError()
            require(
                match(remote.stat(path), f),
                message_text("accounts.external_change_detected_cleanup_stopped"),
            )
            remote.remove(path)
        if not defer:
            with db:
                for k in hist.keys() - keep:
                    db.execute("DELETE FROM catalog WHERE account=? AND code=?", (ac["id"], k))
        log(message_text("accounts.account_sync_complete"))
        return len(put), len(erase)
    finally:
        db.close()
