# Store delivery preferences for each event type.


from trisbackup.messages import message_text

OFF, QUIET, SOUND, FRONT = (
    message_text("preferences.off"),
    message_text("preferences.silent"),
    message_text("preferences.with_sound"),
    message_text("preferences.sound_in_foreground"),
)
EVENTS = {
    "backup": message_text("activity.backup_complete"),
    "problem": message_text("preferences.backup_issues"),
    "pending": message_text("activity.pending_recordings"),
    "coverage": message_text("preferences.gaps_on_the_sd_card"),
    "pause": message_text("activity.pause_saved"),
    "space": message_text("center.low_storage"),
    "link": message_text("preferences.camera_connection"),
}
TITLES = {
    message_text("activity.backup_complete"): "backup",
    message_text("activity.pending_recordings"): "pending",
    message_text("activity.sd_card_coverage"): "coverage",
    message_text("activity.pause_saved"): "pause",
    message_text("center.low_storage"): "space",
    message_text("center.camera_status"): "link",
}


# Determines the selected operation mode.
def mode(config, key):
    options = config.get("alerts55", {})
    choice = options.get(key) if isinstance(options, dict) else None
    if choice in (OFF, QUIET, SOUND, FRONT):
        return choice
    return FRONT if key == "problem" and config.get("sound", True) else QUIET


# explain why an operation isn 't allowed.
def blocked(setting):
    return {
        1: message_text("preferences.tris_backup_notifications_are_disabled_in_windows"),
        2: message_text("preferences.windows_notifications_are_off_for_this_user"),
        3: message_text("preferences.windows_notifications_are_blocked_by_your_administrator"),
        4: message_text("preferences.windows_does_not_recognize_the_notification_sender"),
    }.get(setting, message_text("preferences.windows_notifications_are_off"))


# Displays the result of the check.
def result(found, early):
    if not found:
        return message_text("preferences.notification_center_did_not_confirm_delivery_check")
    if early:
        return message_text("preferences.windows_received_the_notification_and_immediately_removed")
    return message_text("preferences.saved_in_notification_center_windows_n_history")
