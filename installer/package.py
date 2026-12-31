# Build the Windows Installer database and upgrade rules.


import msilib as m
import uuid
from msilib import schema, sequence
from pathlib import Path

from installer import dialogs as dialogs_module
from trisbackup.messages import catalog
from trisbackup.version import RELEASE, VERSION, installer_version


# Record Windows components, dialogues and update rules.
def build_package():
    # MSI metadata and non-interactive diagnostics use English.
    message_text = catalog("en").__getitem__
    out = Path(__file__).resolve().parents[2]
    version = installer_version(RELEASE)
    upgrade = "{CAE86DC8-3D49-4E62-BF26-5C243207B930}"
    product = "{" + str(uuid.uuid5(uuid.UUID(upgrade), version)).upper() + "}"
    assert m.AMD64
    db = m.init_database(
        str(out / "TrisBackup.msi"),
        schema,
        message_text("identity.tris_backup") + " " + VERSION,
        product,
        version,
        message_text("identity.tris_backup"),
    )
    si = db.GetSummaryInformation(20)
    si.SetProperty(m.PID_WORDCOUNT, 10)
    si.Persist()

    # Insert the logs into the set table of the installer.
    def add(tab, *rows):
        m.add_data(db, tab, list(rows))

    add(
        "Property",
        ("UpgradeCode", upgrade),
        ("SecureCustomProperties", "PREVIOUS;NEWER;INSTALLDIR;SETUPLANG"),
        ("INSTALLLEVEL", "1"),
        ("ARPNOMODIFY", "1"),
        ("REINSTALLMODE", "amus"),
    )
    add(
        "Upgrade",
        (upgrade, None, version, None, 1, None, "PREVIOUS"),
        (upgrade, version, None, None, 258, None, "NEWER"),
    )
    add(
        "LaunchCondition",
        ("Installed OR NOT NEWER", message_text("setup.the_same_or_a_newer_version_of")),
        ("NOT ALLUSERS", message_text("setup.install_for_the_current_user_only")),
    )
    # Avoid implicit maintenance while re-opening the same MSI.

    for table in [
        "InstallUISequence",
        "InstallExecuteSequence",
        "AdminUISequence",
        "AdminExecuteSequence",
    ]:
        for action, cond, n in getattr(sequence, table):
            if n < 0:
                continue
            if action == "RemoveExistingProducts":
                n = 1510
                cond = "PREVIOUS"
            if action == "LaunchConditions":
                n = 550
            if table == "InstallUISequence" and action == "ExecuteAction":
                cond = "NOT (" + dialogs_module.REPEAT + ")"
            add(table, (action, cond, n))
    dialogs_module.configure(m, db, add, VERSION)
    cab = m.CAB("Tris.cab")

    # Define a directory in the MSI hierarchy.
    def directory(parent, logical, name):
        return m.Directory(db, cab, parent, str(out), logical, name)

    root = directory(None, "TARGETDIR", "SourceDir")
    local = directory(root, "LocalAppDataFolder", ".")
    programs = directory(local, "AppsFolder", "Programs")
    app = directory(programs, "INSTALLDIR", "TRISBKUP|TrisBackup")
    feature = m.Feature(
        db,
        "Main",
        message_text("identity.tris_backup"),
        message_text("setup.application_and_shortcuts"),
        1,
    )
    # Keep the identity of the components installed.
    ids = [
        "{D694521B-E3E1-4FED-A604-E38A8293AE49}",
        "{79D2F70E-CCA0-477F-9986-D03883C6294C}",
        "{CCAF33CB-A76C-48ED-9665-A575C8D108EA}",
        "{0BF1D1B0-F84E-4FFC-81B3-D9E2AEA844CE}",
        "{F60C0987-6B4A-4E0E-B238-FB1FE655D5ED}",
        "{FF5251CB-24F4-49B0-B9C4-CF3F76BEBD04}",
        "{ABF6F257-223D-4276-9941-764D261BCAEE}",
        "{93DF266C-B003-4A50-80DC-02D489D84151}",
    ]
    # The main component keeps its GUID. The search returns its directory.
    add("CompLocator", ("ExistingExe", ids[0], 1))
    add("AppSearch", ("TRISDIR", "ExistingExe"))
    add("CustomAction", ("KeepFolder", 51, "INSTALLDIR", "[TRISDIR]"))
    add(
        "LaunchCondition",
        (
            "Installed OR NOT PREVIOUS OR TRISDIR",
            message_text("setup.previous_folder_not_found_check_the_tris"),
        ),
    )
    for table in ("InstallUISequence", "InstallExecuteSequence"):
        add(table, ("KeepFolder", "PREVIOUS AND NOT Installed AND TRISDIR", 500))
    for i, (src, dest) in enumerate(
        [
            ("TrisBackup.exe", "TrisBackup.exe"),
            ("rclone.exe", None),
            ("source/assets/guides/guide.txt", "Guide.txt"),
            ("source/assets/html/google_drive_oauth.html", "Google-Drive-OAuth.html"),
            ("source/assets/licenses/rclone.txt", "LICENSE-rclone.txt"),
            ("source/assets/licenses/dvr.txt", "LICENSE-DVR.txt"),
        ]
    ):
        name = dest or src
        app.start_component("Payload" + str(i), feature, 0, name, uuid=ids[i])
        fid = app.add_file(
            name, str(out / src), version="1.76.1.0" if name == "rclone.exe" else None
        )
        if i == 0:
            exe = fid
        if name == "Guide.txt":
            app.add_file("LICENSE.txt", str(out / "source/LICENSE"))
            app.add_file("Guide-CloudID.txt", str(out / "source/assets/guides/cloudid.txt"))
    dialogs_module.register_language(add, RELEASE)
    add(
        "Registry",
        (
            "ToastName39",
            1,
            r"Software\Classes\AppUserModelId\TrisBackup.Desktop",
            "DisplayName",
            message_text("identity.tris_backup"),
            "Payload0",
        ),
    )
    for i, key in enumerate(["ProgramMenuFolder", "DesktopFolder"]):
        directory(root, key, ".")
        comp = "Link" + str(i)
        add("Registry", (comp, 1, r"Software\TrisBackup\Installer", comp, version, comp))
        add("Component", (comp, ids[6 + i], key, 260, None, comp))
        m.Feature(
            db,
            comp + "Feature",
            (message_text("setup.start_menu"), message_text("setup.desktop"))[i],
            message_text("setup.tris_backup_shortcut"),
            i + 2,
        )
        add("FeatureComponents", (comp + "Feature", comp))
        add(
            "Shortcut",
            (
                comp,
                key,
                "TRISBACK|Tris Backup",
                comp,
                "[#" + exe + "]",
                None,
                message_text("setup.open_tris_backup"),
                None,
                None,
                None,
                1,
                "INSTALLDIR",
            ),
        )
    # Run the file installed in user context only from Finalise.
    add("CustomAction", ("OpenTris", 18 | 64 | 128, exe, None))
    cab.commit(db)
    db.Commit()


if __name__ == "__main__":
    build_package()
