# Define interactive Windows Installer dialogs.


from trisbackup.messages import catalog

REPEAT = "Installed AND UILevel = 5 AND NOT (REMOVE OR REINSTALL OR ADDLOCAL OR ADDSOURCE OR ADDDEFAULT OR ADVERTISE OR PATCH OR UPGRADINGPRODUCTCODE OR RESUME)"


# Persist a versioned selection only as part of a successful per-user installation.
def register_language(add, version):
    add(
        "Registry",
        (
            "SetupLanguage",
            1,
            r"Software\TrisBackup\Installer",
            "Language",
            version + ":[SETUPLANG]",
            "Payload0",
        ),
    )


# Configure the necessary options for installer dialogues.
def configure(m, db, add, product_version):
    # Omits final zeros only in the visible text of the assistant.
    release = product_version.removesuffix(".0").removesuffix(".0")
    product_title = f"Tris Backup {release}"
    labels = {}

    # Controls use formatted MSI properties, initialized in English before the UI starts.
    def message_text(key, *args):
        style = r"{\Step}" if catalog("en")[key].startswith(r"{\Step}") else ""
        values = tuple(
            (text.format(*args) if args else text).replace("[ProductVersion]", release)
            for text in (catalog(code)[key].removeprefix(style) for code in ("en", "es"))
        )
        if values not in labels:
            prop = "TBSTRING" + str(len(labels))
            labels[values] = prop
            add("Property", (prop, values[0]))
        return style + "[" + labels[values] + "]"

    add("Property", ("DefaultUIFont", "Normal"))
    add(
        "TextStyle",
        ("Normal", "Segoe UI", 9, 0x46311C, 0),
        ("Title", "Segoe UI", 15, 0x625600, 1),
        ("Step", "Segoe UI", 9, 0x625600, 1),
    )

    # Creates the appropriate form within the work space.
    def dialog(name, first, default, cancel, attr=3):
        return m.Dialog(db, name, 50, 50, 400, 242, attr, product_title, first, default, cancel)

    # Prepare the label that identifies the selection.
    def label(d, name, x, y, w, h, text):
        return d.control(name, "Text", x, y, w, h, 3, None, text, None, None)

    # Creates a button and links the corresponding action.
    def btn(d, n, x, y, width, title, nxt):
        return d.control(n, "PushButton", x, y, width, 20, 3, None, title, nxt, None)

    # Build Section Header.
    def header(d, step, title):
        label(d, "Brand", 18, 14, 362, 15, "{\\Step}TRIS BACKUP     /     " + step)
        label(d, "Heading", 18, 34, 362, 26, "{\\Title}" + title)
        d.control("Separator", "Line", 0, 196, 400, 1, 1, None, None, None, None)

    # InstallValidate re-checks the files at each Retry, before InstallInitiative.
    add(
        "Property",
        ("MSIRESTARTMANAGERCONTROL", "DisableShutdown"),
        ("ErrorDialog", "InstallerError"),
    )
    d = dialog("FilesInUse", "Retry", "Retry", "Cancel")
    header(d, message_text("setup.update_paused"), message_text("setup.tris_backup_is_running"))
    label(
        d,
        "Note",
        18,
        63,
        363,
        43,
        message_text("setup.wait_for_any_active_sync_to_finish"),
    )
    d.control("List", "ListBox", 18, 108, 362, 44, 3, "FileInUseProcess", None, None, None)
    label(
        d,
        "Help",
        18,
        159,
        362,
        33,
        message_text("setup.click_retry_after_closing_the_applications_cancel"),
    )
    btn(d, "Retry", 140, 208, 91, message_text("incidents.retry"), "Cancel").event(
        "EndDialog", "Retry"
    )
    btn(d, "Cancel", 237, 208, 145, message_text("setup.cancel_update"), "Retry").event(
        "EndDialog", "Exit"
    )
    # Windows Installer chooses and puts buttons according to the message type.
    d = dialog("InstallerError", "ErrorText", None, None, 3 | 65536)
    label(d, "ErrorText", 18, 18, 364, 172, "")
    for key, caption in [
        ("Abort", message_text("setup.abort")),
        ("Cancel", message_text("folders.cancel")),
        ("Ignore", message_text("setup.skip")),
        ("No", "No"),
        ("Ok", message_text("setup.ok")),
        ("Retry", message_text("incidents.retry")),
        ("Yes", message_text("setup.yes")),
    ]:
        btn(d, key, 155, 208, 90, caption, None).event(
            "EndDialog", "Error" + key
        )
    add("Property", ("STARTLINK", "1"), ("DESKLINK", "1"))
    add("CheckBox", ("STARTLINK", "1"), ("DESKLINK", "1"))
    add("CheckBox", ("OpenAfter", "1"))
    d = dialog("Current", "Close", "Close", "Close")
    header(
        d,
        message_text("setup.installation_status"),
        message_text("setup.this_version_is_already_installed"),
    )
    label(
        d,
        "Info",
        18,
        68,
        360,
        43,
        message_text("setup.tris_backup_productversion_is_already_installed_for"),
    )
    label(
        d,
        "Hint",
        18,
        123,
        360,
        27,
        message_text("setup.open_trisbackup_exe_in_the_installation_folder"),
    )
    label(d, "Path", 18, 153, 362, 40, "[INSTALLDIR]")
    btn(d, "Close", 293, 207, 88, message_text("authorization.close"), "Close").event(
        "EndDialog", "Return"
    )
    add("InstallUISequence", ("Current", REPEAT, 1240))
    # Keep the same final dialog to preserve the opening option.
    for seq, (key, normal, upgrade) in enumerate(
        [
            (
                "DoneTitle",
                message_text("setup.installation_complete"),
                message_text("setup.update_complete"),
            ),
            (
                "DoneNote",
                message_text("setup.tris_backup_is_ready_link_google_drive"),
                message_text("setup.tris_backup_was_updated_to_version_your", f"{release}"),
            ),
            (
                "StepTitle",
                message_text("setup.preparing_tris_backup"),
                message_text("setup.refreshing_tris_backup"),
            ),
            ("StepLabel", message_text("setup.progress_step"), message_text("setup.update_a99b0c")),
            ("EndLabel", message_text("setup.result_step"), message_text("setup.update_result_step")),
        ]
    ):
        add("CustomAction", ("Init" + key, 51, key, normal))
        add("InstallUISequence", ("Init" + key, "NOT Installed", 1201 + seq))
        add("CustomAction", ("Set" + key, 51, key, upgrade))
        add("InstallUISequence", ("Set" + key, "PREVIOUS AND NOT Installed", 1210 + seq))
    d = dialog("UpgradePrompt", "Update", "Update", "Cancel")
    header(
        d,
        message_text("setup.update"),
        message_text("setup.update_tris_backup_to_version", f"{release}"),
    )
    label(
        d,
        "Note",
        18,
        64,
        362,
        39,
        message_text("setup.a_previous_installation_was_found_setup_will"),
    )
    label(d, "Field", 18, 108, 362, 16, message_text("shared.step_current_folder"))
    label(d, "Folder", 18, 127, 362, 37, "[INSTALLDIR]")
    label(
        d,
        "CloseApp",
        18,
        169,
        362,
        21,
        message_text("setup.choose_quit_from_the_tray_icon_before"),
    )
    btn(d, "Update", 209, 208, 91, message_text("setup.update_button"), "Cancel").event(
        "EndDialog", "Return"
    )
    btn(d, "Cancel", 306, 208, 75, message_text("folders.cancel"), "Update").event(
        "EndDialog", "Exit"
    )
    add("InstallUISequence", ("UpgradePrompt", "PREVIOUS AND NOT Installed", 1245))
    d = dialog("Welcome", "Next", "Next", "Cancel")
    header(d, message_text("setup.welcome_step"), message_text("setup.welcome_to_tris_backup"))
    label(
        d,
        "Intro",
        18,
        63,
        362,
        42,
        message_text("setup.back_up_camera_recordings_to_google_drive"),
    )
    label(d, "Tools", 18, 110, 362, 16, message_text("shared.step_backup_and_playback_tools"))
    label(
        d,
        "Info",
        18,
        130,
        362,
        34,
        message_text("setup.setup_includes_rclone_video_processing_requires_ffmpeg"),
    )
    d.control(
        "Download",
        "Hyperlink",
        18,
        168,
        362,
        22,
        3,
        None,
        '<a href="https://ffmpeg.org/download.html#build-windows">'
        + message_text("setup.download_ffmpeg")
        + "</a>",
        "Next",
        None,
    )
    btn(d, "Next", 209, 208, 91, message_text("profiles.next"), "Cancel").event(
        "NewDialog", "Location"
    )
    btn(d, "Cancel", 306, 208, 75, message_text("folders.cancel"), "Download").event(
        "EndDialog", "Exit"
    )
    d = dialog("Location", "Browse", "Next", "Cancel")
    header(d, message_text("setup.location"), message_text("setup.install", f"{product_title}"))
    label(
        d,
        "Note",
        18,
        65,
        363,
        30,
        message_text("setup.choose_a_dedicated_installation_folder_only_your"),
    )
    label(d, "Field", 18, 103, 360, 14, message_text("shared.step_installation_folder"))
    d.control("Path", "PathEdit", 18, 121, 281, 20, 1, "INSTALLDIR", None, "Browse", None)
    btn(d, "Browse", 305, 121, 76, message_text("setup.browse"), "Back").event(
        "SpawnDialog", "Browser"
    )
    label(
        d,
        "Hint",
        18,
        151,
        360,
        37,
        message_text("setup.accounts_and_recordings_are_stored_separately_choose"),
    )
    btn(d, "Back", 128, 208, 75, message_text("profiles.back"), "Next").event(
        "NewDialog", "Welcome"
    )
    b = btn(d, "Next", 209, 208, 91, message_text("profiles.next"), "Cancel")
    b.event("SetTargetPath", "INSTALLDIR", "1", 1)
    b.event("NewDialog", "Options", "1", 2)
    btn(d, "Cancel", 306, 208, 75, message_text("folders.cancel"), "Path").event(
        "EndDialog", "Exit"
    )
    d = dialog("Options", "Desktop", "Install", "Cancel")
    header(d, message_text("setup.options_step"), message_text("setup.choose_shortcuts"))
    label(
        d,
        "Info",
        18,
        65,
        362,
        22,
        message_text("setup.you_can_change_these_options_before_installation"),
    )
    d.control(
        "Desktop",
        "CheckBox",
        18,
        90,
        360,
        20,
        3,
        "DESKLINK",
        message_text("setup.create_a_desktop_shortcut"),
        "Start",
        None,
    )
    d.control(
        "Start",
        "CheckBox",
        18,
        114,
        360,
        20,
        3,
        "STARTLINK",
        message_text("setup.create_a_start_menu_shortcut"),
        "Back",
        None,
    )
    label(
        d,
        "Note",
        18,
        146,
        362,
        42,
        message_text("setup.you_can_also_open_trisbackup_exe_from"),
    )
    btn(d, "Back", 128, 208, 75, message_text("profiles.back"), "Install").event(
        "NewDialog", "Location"
    )
    b = btn(d, "Install", 209, 208, 91, message_text("setup.install_ccb19c"), "Cancel")
    for i, key in enumerate(("STARTLINK", "DESKLINK")):
        b.event("AddLocal", "Link" + str(i) + "Feature", key, 2 * i + 1)
        b.event("Remove", "Link" + str(i) + "Feature", "NOT " + key, 2 * i + 2)
    b.event("EndDialog", "Return", "1", 5)
    btn(d, "Cancel", 306, 208, 75, message_text("folders.cancel"), "Desktop").event(
        "EndDialog", "Exit"
    )
    d = dialog("Browser", "Combo", "Accept", "Cancel")
    d.control(
        "Combo",
        "DirectoryCombo",
        15,
        12,
        268,
        65,
        3 | 131072 | 524288,
        "INSTALLDIR",
        None,
        "Up",
        None,
    )
    btn(d, "Up", 289, 11, 39, message_text("setup.upload"), "New").event("DirectoryListUp", "0")
    btn(d, "New", 332, 11, 54, message_text("setup.new"), "List").event("DirectoryListNew", "0")
    d.control("List", "DirectoryList", 15, 37, 370, 114, 3, "INSTALLDIR", None, "Path", None)
    label(d, "Help", 15, 155, 370, 15, message_text("setup.double_click_a_folder_to_open_it"))
    d.control("Path", "PathEdit", 15, 173, 370, 20, 1, "INSTALLDIR", None, "Accept", None)
    b = btn(d, "Accept", 220, 207, 79, message_text("setup.ok"), "Cancel")
    b.event("SetTargetPath", "INSTALLDIR", "1", 1)
    b.event("EndDialog", "Return", "1", 2)
    btn(d, "Cancel", 305, 207, 80, message_text("folders.cancel"), "Combo").event(
        "Reset", "0", "1", 1
    )
    m.add_data(db, "ControlEvent", [("Browser", "Cancel", "EndDialog", "Return", "1", 2)])
    d = dialog("Progress", "Cancel", None, "Cancel", 1)
    header(d, "[StepLabel]", "[StepTitle]")
    label(
        d,
        "Info",
        18,
        72,
        360,
        32,
        message_text("setup.windows_is_processing_the_application_files_wait"),
    )
    d.control("Bar", "ProgressBar", 18, 111, 362, 14, 65537, None, None, None, None).mapping(
        "SetProgress", "Progress"
    )
    label(d, "Stage", 18, 141, 360, 35, message_text("setup.starting")).mapping(
        "ActionText", "Text"
    )
    btn(d, "Cancel", 306, 208, 75, message_text("folders.cancel"), "Cancel").event(
        "EndDialog", "Exit"
    )
    for name, title, text, code in [
        (
            "Complete",
            message_text("setup.installation_complete"),
            message_text("setup.open_trisbackup_exe_in_the_installation_folder_217bfa"),
            "Return",
        ),
        (
            "Aborted",
            message_text("setup.installation_canceled"),
            message_text("setup.setup_was_canceled_you_can_run_the"),
            "Exit",
        ),
        (
            "Failure",
            message_text("setup.installation_failed"),
            message_text("setup.check_available_disk_space_folder_permissions_and"),
            "Exit",
        ),
    ]:
        d = dialog(name, "Finish", "Finish", "Finish")
        header(d, "[EndLabel]", "[DoneTitle]" if name == "Complete" else title)
        if name == "Complete":
            label(d, "Message", 18, 65, 362, 38, "[DoneNote]")
            label(d, "Folder", 18, 106, 362, 43, "[INSTALLDIR]")
            d.control(
                "Open",
                "CheckBox",
                18,
                158,
                362,
                24,
                3,
                "OpenAfter",
                message_text("setup.open_tris_backup_when_setup_finishes"),
                "Finish",
                None,
            )
            b = btn(d, "Finish", 293, 207, 88, message_text("setup.finish"), "Open")
            b.event("DoAction", "OpenTris", 'OpenAfter = "1" AND NOT Installed AND UILevel = 5', 1)
            b.event("EndDialog", code, "1", 2)
        else:
            label(d, "Message", 18, 80, 360, 60, text)
            btn(d, "Finish", 293, 207, 88, message_text("setup.finish"), "Finish").event(
                "EndDialog", code
            )
    add(
        "InstallUISequence",
        ("Welcome", "NOT Installed AND NOT PREVIOUS", 1250),
        ("Progress", "NOT Installed", 1280),
        ("Complete", "NOT Installed", -1),
        ("Aborted", "NOT Installed", -2),
        ("Failure", "NOT Installed", -3),
    )
    from msilib import sequence

    explicit = {
        "InstallFiles",
        "CreateShortcuts",
        "RemoveExistingProducts",
        "RegisterProduct",
        "InstallFinalize",
    }
    seen = set()
    for action, _, order in list(sequence.InstallExecuteSequence) + [
        ("RollbackCleanup", None, 6800)
    ]:
        if action in explicit or action in seen or order < 0:
            continue
        seen.add(action)
        text = (
            message_text("setup.checking_requirements_and_disk_space")
            if order < 1500
            else message_text("setup.preparing_componentes_del_programa")
            if order < 4000
            else message_text("setup.setting_up")
            if order < 6600
            else message_text("setup.completing_installation")
        )
        add("ActionText", (action, text, None))
    for action, text in [
        ("InstallFiles", message_text("setup.copiando_files")),
        ("CreateShortcuts", message_text("setup.creating_shortcuts")),
        ("RemoveExistingProducts", message_text("setup.updating_the_previous_version")),
        ("RegisterProduct", message_text("setup.registering_the_application")),
        ("InstallFinalize", message_text("setup.finishing_installation")),
    ]:
        add("ActionText", (action, text, None))

    # Only interactive installs and upgrades explicitly select a language.
    # A silent upgrade leaves the saved profile language untouched.
    d = dialog("Language", "English", "English", "Cancel")
    header(d, "LANGUAGE     /     IDIOMA", catalog("en")["setup.language_title"])
    label(d, "EnglishNote", 18, 64, 364, 38, catalog("en")["setup.language_note"])
    label(d, "SpanishTitle", 18, 106, 364, 24, "{\\Title}" + catalog("es")["setup.language_title"])
    label(d, "SpanishNote", 18, 137, 364, 45, catalog("es")["setup.language_note"])
    for name, code, x, nxt in (
        ("English", "en", 18, "Spanish"),
        ("Spanish", "es", 140, "Cancel"),
    ):
        select = btn(d, name, x, 207, 114, catalog(code)["_language"], nxt)
        select.event("[SETUPLANG]", code, "1", 1)
        select.event("EndDialog", "Return", "1", 2)
    btn(d, "Cancel", 262, 207, 120, "Cancel / Cancelar", "English").event("EndDialog", "Exit")
    add("InstallUISequence", ("Language", "NOT Installed AND UILevel = 5", 1050))
    for index, ((_, spanish), prop) in enumerate(labels.items()):
        if index >= 100:
            raise ValueError("Reserve more localization sequence numbers")
        action = "Translate" + prop
        add("CustomAction", (action, 51, prop, spanish))
        add("InstallUISequence", (action, 'SETUPLANG = "es"', 1100 + index))
