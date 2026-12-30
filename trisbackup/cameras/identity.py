# Match camera identities to saved profiles.
import base64
import re

import win32crypt

from trisbackup.backup.engine import key, require
from trisbackup.cameras import sdk_registration as sdk_registration_module
from trisbackup.cameras.remote_reader import Remote, check_sdk, label
from trisbackup.messages import message_text

DIRECT = message_text("identity.direct_cloudid_experimental")
MIX = message_text("identity.cloudid_local_download")
MODES = (DIRECT, MIX)


# Check the remote camera identifier.
def serial(c):
    sn = win32crypt.CryptUnprotectData(base64.b64decode(c["protected42"]), None, None, None, 1)[
        1
    ].decode()
    require(
        re.fullmatch("[0-9a-f]{16}", sn) and key(sn) == c["serial41"],
        message_text("identity.check_the_remote_id"),
    )
    return sn


# Associates the action or profile to its destination.
def bind(old, path, value):
    sn = value.strip().lower() or (serial(old) if old.get("protected42") else "")
    require(
        re.fullmatch("[0-9a-f]{16}", sn),
        message_text("identity.enter_your_camera_s_character_cloudid"),
    )
    require(
        not old.get("serial41") or old["serial41"] == key(sn),
        message_text("identity.cloudid_differs_from_the_saved_profile"),
    )
    return dict(
        sdk42=str(check_sdk(path)),
        serial41=key(sn),
        protected42=base64.b64encode(
            win32crypt.CryptProtectData(
                sn.encode(), message_text("identity.tris_backup"), None, None, None, 1
            )
        ).decode(),
    )


# Executs remote camera operation and communicates its result.
def run(job, c, start, until, index, pwd):
    sn = serial(c)
    previous = job.db.execute("SELECT v FROM state WHERE k='device'").fetchone()
    require(
        not previous or previous[0] == key(sn),
        message_text("identity.cloudid_does_not_match_the_registered_camera"),
    )
    job.log(
        "CloudID · "
        + (
            message_text("identity.application", after=" ")
            if c.get("uuid44")
            else message_text("identity.serial_number", after=" ")
        )
        + label(c["sdk42"])
        + (
            message_text("identity.remote_only", before=" ")
            if c["link41"] == DIRECT
            else message_text("identity.local_fallback_enabled", before=" ")
        )
    )
    with Remote(
        c["sdk42"], sn, c["user"], pwd, job.check, sdk_registration_module.read(c, sn)
    ) as client:
        job.log(message_text("identity.cloudid_identity_verified_checking_sd_card"))
        job.remote42 = (client, key(sn), c["link41"] == MIX)
        try:
            return job._sync(c["ip"], c["user"], pwd, start, until, index)
        finally:
            job.remote42 = None
