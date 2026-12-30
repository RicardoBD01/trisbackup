# Tris Backup

A Windows desktop app for backing up recordings from compatible network cameras to **OneDrive or Google Drive**. Keep a separate destination for each camera, recover older footage from the SD card, and play verified cloud recordings by date and time. You can close the main window while backups continue in the notification area.

**[Quick start](assets/guides/guide.txt)** · **[Google Drive setup](assets/html/google_drive_oauth.html)** · **[Optional CloudID integration](assets/guides/cloudid.txt)**

## How a recording reaches your library

```mermaid
flowchart LR
    A["Camera SD card"] -->|Local network or routed VPN| B["Local staging"]
    V["Completed VMS export"] --> B
    B --> C["MP4 video and motion CSV"]
    C --> D{"Camera destination"}
    D --> E["OneDrive"]
    D --> F["Google Drive"]
    E --> G["Verify and index"]
    F --> G
    G --> H["Library, playback and export"]
```

The SD card and VMS supply the backup process. Library playback uses the selected account's cloud copy, with a local playback cache. Live view is a separate camera connection. Event availability depends on what the source provides.

## Installation

Use a 64-bit Windows 11 PC with a standard user account, internet access and sufficient local space to stage recordings. The camera must be reachable from that PC for direct downloads. A guest Wi-Fi network may isolate clients even when they share a router.

| Step | What to do | What you should see |
| --- | --- | --- |
| 1 · Check video tools | Run `ffmpeg -version` in PowerShell. If missing, install a [Windows build of FFmpeg](https://ffmpeg.org/download.html#build-windows) and add its bin directory to PATH. | A version line, or an accessible VMS copy at `%ProgramFiles%\VMS\ffmpeg.exe`. |
| 2 · Install | Open `dist/<release>/TrisBackup.msi` from a trusted build. Choose the directory and shortcuts, then finish. | Tris Backup in the selected folder with rclone and help files. |
| 3 · Choose a language | The installer and initial UI use Spanish. In **Configuración → Apariencia → Idioma / Language**, select English and click **Guardar cambios**. | Quit using **Salir** in the tray and reopen. The desktop interface now uses English. |
| 4 · Link storage | Go to **Home → Accounts and cameras → Link account**. Choose a provider, assign a unique alias and complete authorization in your browser. | The linked account appears. Check its available space. |
| 5 · Add a camera | Select **Add camera**. Enter its local address and device credentials. Select an account, folder, start time and block size. | A camera card shows the connection state and destination. |
| 6 · Verify | Check **My backup** and **Uploads**. Wait for a complete recording block. | Confirm the new entry in **Library** and play it. |

For an upgrade, finish or pause any active transfer and use **Quit Tris Backup**. Closing the window only hides it. Open the newer MSI with the same Windows user. The installer detects the existing program directory. Keep your profiles, credential storage and video folders in place. An installer matching the installed version stops after displaying a notice.

## Everyday use

```text
Home                    Library                 Settings
├─ My backup            ├─ Refresh cloud        ├─ Language and theme
├─ Pending              ├─ Account → Camera     ├─ Sign-in and sleep
├─ Accounts and cameras └─ Video → Play / MP4   ├─ Notification tests
└─ Options and log                              └─ Retention and data
```

- **Schedule.** Automatic sync runs while the app is running. Manual mode runs on demand. Enable launch at sign-in for unattended operation. Screen lock, sleep and shutdown are different states. The app cannot fetch recordings while the computer is off.
- **Older recordings.** Refresh Pending, select a camera and range, preview the proposed batch and start it. The batch cap limits the input selected for one run. The per-video duration or size determines how it is grouped. Final MP4 sizes can differ. Pause and resume from the transfer controls.
- **Review.** Use the timeline and motion markers in Playback. Check the source, coverage, storage summary, history and recovery views for gaps or interrupted uploads. The local index helps skip previously verified clips.
- **Storage.** A zero retention limit disables that particular limit. Review local and cloud settings separately before allowing automatic cleanup. Removing a cloud backup can make its video unavailable to playback. Unlinking a provider and deleting recordings are separate operations.
- **Notifications.** In Settings, choose the event and sound policy and send a test. Open the alert to follow its action. Windows may keep it in Notification Center (Win + N) without showing a banner. Mode changes detected during the session are logged with the shell status. The app leaves Windows notification rules untouched.

## Runtime and architecture

| Component | Role |
| --- | --- |
| `application.py`, `trisbackup/controllers/` | Desktop entry point, profile and session lifecycle, scheduling, worker events |
| `trisbackup/cameras/`, `trisbackup/backup/` | Camera access, SD indexing, VMS imports, video assembly, recovery and coverage |
| `trisbackup/cloud/` | OAuth, provider operations, upload sessions, retention and catalog reconciliation |
| `trisbackup/playback/`, `trisbackup/ui/` | Buffered playback, timeline, thumbnails and Tk widgets |
| `trisbackup/notifications/`, `trisbackup/system/` | Windows toasts, delivery preferences, tray, single instance and history |
| `trisbackup/localization.py`, `assets/locales/` | Catalog lookup and localized controls. See [Translating the app](#translating-the-app). |
| `installer/`, `tools/build.py`, `trisbackup.spec` | MSI database and dialogs, isolated packaging, PyInstaller |
| `tests/`, `assets/`, `dist/` | Standalone test modules, shared resources, immutable release snapshots |

**Data boundaries.** User settings and indexes are stored under `%LOCALAPPDATA%\TrisBackup\Cloud`. Camera staging directories are selected per profile. SQLite databases, JSON settings and activity logs survive app restarts. Windows protects credentials for the current user. Do not commit runtime folders, account exports, OAuth JSON, tokens or recordings. Copying a profile to another Windows account may require fresh authorization.

**Dependencies.** The installed executable bundles Python and its libraries. The MSI supplies rclone. FFmpeg is external. VMS is optional for importing finished exports. Direct CloudID access is experimental and requires compatible vendor components and authorization. The installer does not include a vendor SDK. Use a routed VPN or supported VMS exports when direct camera access is unavailable.

## Translating the app

The [Spanish catalog](assets/locales/es.json) and [English catalog](assets/locales/en.json) share stable message IDs. To add another language, copy the English file to a new UTF-8 JSON file such as `assets/locales/fr.json`. Set `_language` to the language's own display name. Use a two-letter code or a language and region such as `pt-BR`. The menu discovers the packaged catalogs automatically.

1. Edit values only. Keep keys, numbered placeholders such as `{0}`, line breaks and Windows Installer markup. Placeholders may move within a sentence. A message such as `"{0} offline cameras"` can become `"{0} caméras hors ligne"`.
2. Keep the Spanish reference catalog compatible with saved values and historical entries. Use the same key for a message across languages. Add new UI text with `message_text("section.semantic_name", value)` and provide its translation in every catalog. The display layer retains the underlying routing and selection values.
3. Run `./build.ps1 -Action test` in PowerShell. The checks flag missing or repeated keys, empty text and incompatible placeholders. Build the package again after editing resources. To preview a single session, run `.\TrisBackup.exe --language fr` from its folder.
4. Save a language in Settings to use it immediately for new Windows notifications, the notification feed and in-app alerts. Quit from the tray and reopen for the other controls. Previously delivered Windows entries keep their original text. Windows chooses the native dialog button language. The MSI uses the Spanish reference text at build time.

## Storage upgrades

On first launch the app migrates its local data in place. Close older instances before updating. The session lock prevents concurrent changes. If both names exist, startup stops and reports the conflicting path. Keep both copies until you have checked their contents. Never run an older binary against migrated data.

| Previous name | Current name |
| --- | --- |
| `Nube/perfiles.json` | `Cloud/profiles.json` |
| `nube.sqlite`, `subidas30.sqlite` | `cloud.sqlite`, `uploads.sqlite` |
| `biblioteca14`, `sesiones8` | `library`, `sessions` |
| `avisos30.jsonl`, `ciclos.jsonl`, `actividad.txt` | `notices.jsonl`, `cycles.jsonl`, `activity.txt` |
| `Camara-<id>`, `Originales`, `Tandas31` | `Camera-<id>`, `Originals`, `Batches` |
| `historial.sqlite`, `proceso.lock` | `history.sqlite`, `process.lock` |

Only the autogenerated camera root under `Videos/TrisBackup` is renamed. User-selected paths, provider object names, camera names, credentials and VMS export names are retained. Batch and session identifiers stay stable. The catalog transaction changes local file references only.

## Building an update

Use the project root on Windows x64. The build uses the checksum-pinned `tools/python.zip` with CPython 3.12, Tk, PyInstaller, Pillow, pywin32, WinRT and the [pinned packages](requirements.txt). The MSI builder depends on Python 3.12's msilib. Provide `components/rclone.exe` and `tools/ffmpeg/ffmpeg.exe`. A source-only snapshot needs these external build inputs restored separately.

1. Edit the active packages at the project root. Do not edit a released snapshot. Add tests and update all language catalogs for new interface messages.
2. Increase the numeric value in `VERSION`. Keep the Windows Installer upgrade family stable. The product ID is derived from the normalized release number.
3. Run the following commands from PowerShell. Stop if a test or validation fails.

```powershell
.\build.ps1 -Action environment
.\build.ps1 -Action test
.\build.ps1 -Action build
```

4. Review `dist/<release>/SHA256.txt`, the source snapshot, executable, rclone and MSI. Additional builds of the same release go under `builds/<timestamp>`. Publish a higher version for users who already installed that release.
5. Smoke-test the upgrade and both languages. Compare the camera, account, scheduling and retention settings against the original profile. With consent, sync a small previously uncovered interval and verify both remote objects, the catalog and the next sync for duplicates. Keep real account data out of the release.

## Frequently asked questions

**Why can the phone see a camera that the PC cannot?** The mobile app can use a vendor relay. Direct SD access requires a working network route, device credentials and compatible firmware. Check guest isolation and the camera IP. Avoid exposing camera ports to the internet.

**Why are downloads active but no video appears yet?** A recording block can remain open until it reaches its configured length. Check the last verified cloud entry and review any gaps or damaged fragments in History.

**Can I recover footage from before I installed the app?** Yes, when the camera still retains the corresponding clips or a completed VMS export exists. Select a short batch in Pending first. Overwritten SD recordings cannot be retrieved from the card.

**Why do alerts disappear?** Check Windows Settings → System → Notifications → Tris Backup. Allow banners and inspect Do not disturb, Focus and the automatic full-screen, gaming and projection rules. An accepted toast alone cannot prove that a banner was visible.

**Can I preview a language?** Run the executable with the option `--language en` or `--language es` after quitting any running instance. The override applies to this session only. Use Settings to save a permanent preference.

**How do I return to Spanish?** In Settings → Appearance choose Español, save changes, quit from the tray and reopen the app.

**What if a cloud login expires?** Reauthorize the same account and verify access to its original folder. Changing Google OAuth clients may change which files are visible. Review the linked guide before migrating.
