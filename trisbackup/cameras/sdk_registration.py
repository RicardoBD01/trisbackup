# Manage local settings for vendor application registration.

import base64
import re
from pathlib import Path

import win32crypt

from trisbackup.messages import message_text

SERIES = message_text("sdk_registration.by_serial_number")
APP = message_text("sdk_registration.approved_application")


# Valids the entry before using it in the application registry.
def validate(value, sn):
    if not re.fullmatch(r"[A-Za-z0-9_-]{8,64}", value) or value.lower() == sn.lower():
        raise ValueError(
            message_text("sdk_registration.enter_only_the_windows_application_uuid_do")
        )
    return value


# Read the information required by the application record.
def read(c, sn):
    if not c.get("uuid44"):
        return ""
    try:
        raw = win32crypt.CryptUnprotectData(
            base64.b64decode(c["uuid44"], validate=True), None, None, None, 1
        )[1].decode("ascii")
    except Exception:
        raise ValueError(
            message_text("sdk_registration.windows_could_not_read_the_uuid_enter")
        ) from None
    return validate(raw, sn)


# Configure the necessary options for record of the application.
def configure(old, profile, mode, value, sn):
    if mode == SERIES:
        return profile
    if mode != APP or not (Path(profile["sdk42"]) / "XNetSDK.dll").is_file():
        raise ValueError(message_text("sdk_registration.application_mode_requires_the_vms_pro_sdk"))
    uid = validate(value.strip() or read(old, sn), sn)
    profile["uuid44"] = base64.b64encode(
        win32crypt.CryptProtectData(
            uid.encode(),
            message_text("sdk_registration.tris_backup_application_uuid"),
            None,
            None,
            None,
            1,
        )
    ).decode()
    return profile


# Start the camera session with the configured credentials.
def login(api, sn, user, pw, info, err, uid):
    args = (sn.encode(), 34567, user.encode(), pw.encode(), info)
    if uid:
        return api["Login_Cloud"](*args, err, validate(uid, sn).encode())
    return api["LoginEx_V2"](*args, 3, err, 2)
