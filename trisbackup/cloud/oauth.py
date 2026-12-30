# Handle desktop OAuth configuration.


import json
import re
from pathlib import Path

import win32crypt

from trisbackup.messages import message_text


# Validate the entrance before using it to the OAuth client.
def validate(pair):
    if not isinstance(pair, dict) or not all(
        isinstance(pair.get(k), str) for k in ("client_id", "client_secret")
    ):
        raise ValueError()
    if not re.fullmatch(
        r"\d+-[A-Za-z0-9_-]+\.apps\.googleusercontent\.com", pair["client_id"]
    ) or not re.fullmatch(r"[A-Za-z0-9_-]{10,256}", pair["client_secret"]):
        raise ValueError()
    return {k: pair[k] for k in ("client_id", "client_secret")}


# Matters how an OAuth desktop client's configuration works.
def desktop(path):
    try:
        with Path(path).open("rb") as f:
            data = f.read(65537)
        if len(data) > 65536:
            raise ValueError()
        return validate(json.loads(data.decode("utf-8-sig"))["installed"])
    except Exception:
        raise ValueError(message_text("oauth.choose_a_google_desktop_oauth_json_file")) from None


# Protects Windows access configuration.
def store(conf, pair):
    p = conf.with_suffix(".oauth")
    with p.open("xb") as f:
        f.write(
            win32crypt.CryptProtectData(
                json.dumps(validate(pair)).encode(), None, conf.stem.encode(), None, None, 1
            )
        )


# Apply your chosen options to the OAuth client.
def apply(conf, env):
    try:
        pair = validate(
            json.loads(
                win32crypt.CryptUnprotectData(
                    conf.with_suffix(".oauth").read_bytes(), conf.stem.encode(), None, None, 1
                )[1]
            )
        )
        for prefix in ("RCLONE_CONFIG_CUENTA_", "RCLONE_DRIVE_"):
            for k, v in pair.items():
                env[prefix + k.upper()] = v
    except Exception:
        raise ValueError(message_text("oauth.could_not_load_the_custom_oauth_client")) from None
