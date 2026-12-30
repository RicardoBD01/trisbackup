# Inspect optional vendor SDK compatibility.
from trisbackup.cameras import sdk_registration as sdk_registration_module
from trisbackup.messages import message_text

"""Prueba de lectura de CloudID sin acceso DVRIP, catálogo ni subidas."""
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from trisbackup.backup.engine import pieces, require
from trisbackup.cameras import identity as identity_module
from trisbackup.cameras.remote_reader import Remote, label


# Reacts the diagnosis to show a useful indication.
def diagnose(profile, user, password, check, show, now=None):
    sn = identity_module.serial(profile)
    end = (now or datetime.now()).replace(microsecond=0) - timedelta(minutes=3)
    begin = end - timedelta(hours=6)
    show(
        "1/3 · "
        + label(profile["sdk42"])
        + (message_text("sdk_diagnostics.app", before=" ") if profile.get("uuid44") else " · serie")
        + " · conectando…"
    )
    with Remote(
        profile["sdk42"], sn, user, password, check, sdk_registration_module.read(profile, sn)
    ) as remote:
        show(message_text("sdk_diagnostics.identity_verified_checking_sd_card"))
        rows = remote.fetch(begin, end)["OPFileQuery"]
        clips = [
            r
            for r in rows
            if str(begin) <= r["BeginTime"] < r["EndTime"] <= str(end)
            and 0 < int(r["FileLength"], 16) <= 62500
        ]
        require(
            clips,
            message_text("sdk_diagnostics.the_first_page_for_the_last_six"),
        )
        clip = min(clips, key=lambda r: int(r["FileLength"], 16))
        size = int(clip["FileLength"], 16) * 1024
        show(
            message_text("sdk_diagnostics.index_loaded_downloading", after=" ")
            + clip["BeginTime"]
            + f" · {size / 1e6:.2f} MB…"
        )
        with TemporaryDirectory(prefix="tris-test-") as folder:
            path = Path(folder) / "sample.h26x"
            remote.get(clip, path)
            require(
                path.stat().st_size == size, message_text("sdk_diagnostics.incomplete_transfer")
            )
            frames = 0
            for typ, _, _ in pieces(path):
                check()
                if typ == 252:
                    frames += 1
            require(frames, message_text("sdk_diagnostics.sample_contains_no_readable_video"))
    return message_text(
        "sdk_diagnostics.video_received_and_validated_mb_temporary_sample",
        f"{size / 1000000.0:.2f}",
    )


# Summarize the remote connection status to show to the user.
def explain(error):
    text = str(error)
    for code, msg in [
        ("-11200", message_text("sdk_diagnostics.index_read_successfully_but_the_video_channel")),
        ("-10005", message_text("sdk_diagnostics.service_connection_timed_out")),
        ("-12003", message_text("sdk_diagnostics.the_sdk_could_not_start_a_session")),
    ]:
        if code in text:
            return msg + " (" + code + ")"
    return text[:180]
