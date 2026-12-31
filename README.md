# Tris Backup 1.0

[**Download the Windows installer**](https://github.com/RicardoBD01/trisbackup/releases/latest/download/TrisBackup.msi) · [SHA-256 checksum](https://github.com/RicardoBD01/trisbackup/releases/latest/download/TrisBackup.msi.sha256) · [Release notes](CHANGELOG.md)

Back up recordings from a compatible camera’s SD card to **your own OneDrive or Google Drive account**. Tris Backup runs on Windows, groups clips into MP4 videos, and keeps a CSV index of motion events when the camera supplies them. Browse the cloud library by camera, date, and time, then play or download the footage you need.

[Install](#install-on-windows) · [Make a first backup](#make-a-first-backup) · [Recover older footage](#recover-older-footage) · [Troubleshoot](#troubleshooting) · [Build and modify](#build-and-modify)

## Will it work with my camera?

Tris Backup is an independent desktop application tested on **64-bit Windows 11** with cameras used through Tris Home. Compatibility depends on the camera model and firmware. Test one short recording before scheduling a large backup.

| What you have | How to connect |
| --- | --- |
| A camera on the same network | Use **Local**. The PC needs a route to the camera’s private IPv4 address, the device username and password, and access to SD recordings over DVRIP. Discovery alone cannot confirm recording access. |
| A camera at another location | Use a routed VPN that can reach the camera’s network. The VPN must already be connected. |
| Recordings downloaded with VMS | Point the VMS import profile at the download folder and match the device alias. Tris Backup recognizes completed VMS `.h265` exports. **Local + VMS** can also fetch recordings directly from the camera. |
| Only the mobile app’s remote connection | Direct CloudID access is experimental. It depends on a compatible external SDK and may require vendor approval. Read the [CloudID guide](assets/guides/cloudid.txt) before enabling it. |

The PC can catch up after being off, provided the recordings are still on the SD card. **If the card overwrites a clip before the PC copies it, Tris Backup cannot retrieve it from the card.**

## Install on Windows

**First stable release · v1.0.0** — The app displays **Tris Backup 1.0**. If you installed the earlier **v1.0** preview, exit Tris Backup from the Windows system tray and run the stable MSI. It updates your existing installation in place. Check the installed version in Windows to distinguish the stable build (66.0.1) from the preview (66.0.0).

**[Download TrisBackup.msi](https://github.com/RicardoBD01/trisbackup/releases/latest/download/TrisBackup.msi)** · [SHA-256 checksum](https://github.com/RicardoBD01/trisbackup/releases/latest/download/TrisBackup.msi.sha256) · [All releases](https://github.com/RicardoBD01/trisbackup/releases)

Download both files from the same release. In PowerShell, run `Get-FileHash .\TrisBackup.msi -Algorithm SHA256` in the download folder and compare the hash with the first value in the `.sha256` file. If they differ, stop. GitHub’s **Code → Download ZIP** contains source for [building the MSI](#build-the-windows-installer).

1. **Check FFmpeg.** Run `ffmpeg -version` in PowerShell. If it is missing, add the folder containing `ffmpeg.exe` to your user `PATH` and reopen PowerShell to check again. You can use [FFmpeg for Windows](https://ffmpeg.org/download.html#build-windows). Tris Backup also checks `%ProgramFiles%\VMS\ffmpeg.exe`.
2. **Run `TrisBackup.msi`** as the Windows user who will run backups. Select your language, then choose the installation folder and shortcuts for a new installation. The installer includes the application, its Python runtime, rclone, and help files. FFmpeg is a separate runtime requirement. VMS is optional.
3. **Choose a language.** The installer offers English (default) and Español before installation or upgrade. This choice sets the app language on first launch. To switch later, open **Settings → Appearance → Language** and choose **Apply changes**. In Spanish, use **Configuración → Apariencia → Idioma → Aplicar cambios**. The interface, Windows system tray and new alerts update without restarting. Existing notifications keep their original text.

**Updating an existing installation?** Finish or pause transfers and choose **Quit Tris Backup**. Closing the window keeps the app running in the notification area. Run a newer MSI under the same Windows account. It reuses the installation folder and preserves your profiles. An installer for the same version stops after a notice.

## Make a first backup

![Illustrated workflow with fictional data showing a camera, a cloud account and a verified MP4 and CSV](assets/screenshots/backup.svg)

Start with a camera that has a few minutes of completed recordings. The sync mode applies to all cameras. Choose **Manual** for a controlled test or **Automatic** to start checking for recordings when you save.

1. Open **Get started** and confirm that FFmpeg and rclone are available.
2. Go to **Home → Accounts and cameras → Link account**. Choose OneDrive or Google Drive, set a unique alias, and finish authorization in the browser. Keep Tris Backup open until the account appears. For a personal Google OAuth client, open the [Google Drive guide](assets/html/google_drive_oauth.html) in a browser from the source folder, or open `Google-Drive-OAuth.html` in the installation folder.
3. Choose **Add camera**. Enter a name, the local IP address, and the camera’s own credentials. The Tris Home account password is separate. Choose a local working folder with enough room for original clips and the assembled video.
4. Select one linked account for this camera and optionally a cloud subfolder such as `Home/Entrance`. For a short test, choose a start time with at least five minutes of completed footage, set the block length to five minutes, and select **Manual**. Save the profile.
5. In **My backup**, click **Back up now** if you chose Manual. Open **Uploads** and wait for both the MP4 and CSV to show **Verified**.
6. Open **Library**, select the account and camera, and play the recording. In **Playback**, choose **Complete MP4** and a new filename to save the whole video. Use **Export segment** for a shorter clip.

```mermaid
flowchart LR
    A["SD card"] --> C["Local working folder"]
    B["VMS exports"] --> C
    C --> D["MP4 + motion CSV"]
    D --> E["OneDrive or Google Drive"]
    E --> F["Verify both files"]
    F --> G["Library and playback"]
```

After the test, set your preferred block length and schedule. Pause sync before editing a camera. The default block length is 60 minutes.

**Playback uses the selected cloud backup** and a local playback cache. **Live view** connects directly to the camera. A camera can be offline while its backed-up recordings remain available.

## Read the dashboard

**Home → My backup** shows a blue download ring for the SD card and a green upload ring for the cloud. Each percentage refers to its own transfer or batch. A full ring can still be waiting for cloud verification. Expand **Show details** for the last minute of transfer speeds, remaining data and the recording end time reached at each stage. Check **Overview** for gaps between recordings.

## Browse and manage camera storage

1. Open **Library → Refresh cloud**. Each row represents a camera on one account. Its storage includes both MP4 and CSV files. The bar shows its share of the account’s indexed backups. The account summary above also includes other files in that account.
2. If you have changed the camera’s destination, select a folder to see its size and latest preview. **Cloud folder** opens that location in your browser. Sign in with the matching account.
3. To clear a folder, pause sync and playback. Choose the red **Empty folder** button and check the account, camera, folder and total across **all pages**. Choose **Move to trash** and type the confirmation shown. Cancel the confirmation to keep the recordings. During review, you can switch sections without deleting anything. Sync stays paused until you resume it. In automatic mode, **Resume backup** closes the review and starts syncing. During a confirmed deletion, wait for it to finish or choose **Stop**. Stopping does not restore items already moved to the trash.
4. Only verified video and index pairs in that folder are eligible. The app checks for changes and protected videos before removal. This operation keeps the folder, unrelated files, other cameras, local files and SD recordings. The provider controls trash retention. If interrupted, refresh the cloud library before trying again.

## Recover older footage

- **For a specific period**, open **Home → Pending**, choose a camera, and click **Refresh list**. Select a day on the chart or enter a time range. Check the proposed batch and destination before clicking **Sync now**. Pause or resume it from **Uploads**.
- **For all available history**, edit the camera and choose **Entire SD card and new recordings**. Check the estimated volume and your storage limits first.

The batch limit controls how many **source** bytes are selected for one run. The duration or approximate size per video controls how clips are grouped. For example, a 500 MB batch limit with 60-minute videos can produce several shorter files if the camera stopped recording. MP4 sizes may differ from the source sizes.

## Manage storage and background backups

| Goal | Where to look |
| --- | --- |
| Back up while the window is closed | Choose **Automatic** for sync. In the installed app, enable **Settings → Start when I sign in to Windows**. The PC must be awake, with Tris Backup running. |
| Check progress or interrupted transfers | **Uploads** shows transfers and verification. **Recovery** lists incomplete backups. **History** records what happened in each cycle. |
| Review missing time | **Overview** shows coverage. Check **Notifications** for gaps, overlaps, and recovered clips. A gap on the SD card can remain even after every available clip is backed up. |
| Control disk and cloud use | Set local limits per camera and cloud limits per account. A value of `0` disables that limit. Review the limits before enabling **Allow automatic cleanup** in Settings. |

**Unlinking an account keeps its recordings.** Deleting cloud backups removes the copy used for playback. Before removing an account, make sure you can still access any files you want to keep.

## Troubleshooting

<details>
<summary>My phone can see the camera, but Tris Backup says it is offline.</summary>

The phone may be using a vendor relay. Check the camera’s current IP in your router, confirm that the PC can reach the camera network, and use **Check connection**. Guest Wi-Fi can block communication between devices on the same router. If the camera is remote, check the VPN route or use a VMS export.
</details>

<details>
<summary>Downloads are active, but the Library is empty.</summary>

Look in **My backup** for the next video’s progress. A 60-minute block can stay open while more footage arrives. Check **Uploads** for both files, then select the correct account in **Library** and use **Refresh cloud**. For a quick check, choose one complete interval in **Pending**.
</details>

<details>
<summary>Windows played a sound, but I missed the banner.</summary>

Open Notification Center with **Win + N**. Check **Settings → System → Notifications → Tris Backup** in Windows, including banners and Do not disturb. Use **Settings → Send test notification** in Tris Backup. Windows controls the language of standard dialog buttons.
</details>

<details>
<summary>Why are older Google Drive files missing after I changed OAuth clients?</summary>

The restricted `drive.file` scope can limit which files a client sees. Keep the old profile until you have verified access with the new client. Reauthorize the original account before attempting to upload the same recordings again.
</details>

## Build and modify

### Build the Windows installer

Use a Windows x64 PC with PowerShell, Windows curl.exe and tar.exe, and internet access on the first run. For a source ZIP, extract it and open PowerShell beside `build.ps1`, skipping the two Git commands. A shallow clone avoids downloading archived binaries from older commits. Review [build.ps1](build.ps1) and [tools/bootstrap.py](tools/bootstrap.py) before running them.

```powershell
git clone --depth 1 https://github.com/RicardoBD01/trisbackup.git
Set-Location .\trisbackup
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\build.ps1 -Action environment
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\build.ps1 -Action test
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\build.ps1 -Action smoke
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\build.ps1 -Action build
```

Run each command only after the previous one succeeds. The execution policy above applies to that PowerShell process. If your organization restricts scripts, use an approved build environment.

The scripts fetch a standalone CPython 3.12 build from Astral, locked Windows wheels from PyPI, FFmpeg from imageio-ffmpeg and rclone from downloads.rclone.org. Versions and SHA-256 hashes are pinned in the scripts and [requirements.txt](requirements.txt). Python stays in an isolated build cache with its own virtual environment. FFmpeg is added to the child process path. The verified rclone executable is copied into `components/` and included in the MSI.

- **environment** prepares the tools and prints the versions and paths. The default cache is `%LOCALAPPDATA%\TrisBackupBuild`. To test a new cache, pass the same `-CacheDir C:\path\to\empty-folder` to each command. If verification fails, check the download source and retry in a fresh folder.
- **test** runs the test modules in separate processes. A successful run ends with `failures []`.
- **smoke** launches the interface in English and Spanish using disposable profiles and exits.
- **build** packages the app with PyInstaller, tests the packaged app in both languages, creates and validates the MSI, and writes the results to `dist\<VERSION>\`. It runs separately from the tests.

Read [VERSION](VERSION) for the folder name. For example, release 1.0.0 produces `dist\1.0.0\TrisBackup.msi`. Repeat builds of the same version go in `dist\<VERSION>\builds\<timestamp>\`. Open the MSI and follow [Install on Windows](#install-on-windows).

### Run from source

**Normal startup uses the installed app’s real profile and may start automatic transfers.** Quit any running copy first. Use a separate Windows test account if you want to experiment without touching an existing library.

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\build.ps1 -Action run -Language en
```

Use `-Language es` for Spanish or omit the option to use the saved preference. The override lasts for one session.

### Where to make changes

| Task | Start here |
| --- | --- |
| Follow startup, scheduling, and background work | [Entry point](application.py) → [controllers](trisbackup/controllers/) → [backup cycle](trisbackup/backup/cycle.py) |
| Support a camera or change VMS import | [Camera access](trisbackup/cameras/) and [VMS exports](trisbackup/backup/exports.py) |
| Change video grouping, coverage, or recovery | [Backup engine](trisbackup/backup/engine.py), [batches](trisbackup/backup/batches.py), [incidents](trisbackup/backup/incidents.py) |
| Work on cloud providers, retries, or the library | [Cloud accounts](trisbackup/cloud/accounts.py), [upload sessions](trisbackup/cloud/sessions.py), [catalog](trisbackup/cloud/catalog.py) |
| Change controls, playback, or Windows alerts | [UI](trisbackup/ui/), [playback](trisbackup/playback/), [notifications](trisbackup/notifications/), [system integration](trisbackup/system/) |
| Change the installer | [Build pipeline](tools/build.py), [PyInstaller spec](trisbackup.spec), [MSI package and dialogs](installer/) |

**Translations.** Copy [en.json](assets/locales/en.json) to a new locale file such as `assets/locales/fr.json`. Set `_language` to a unique display name. Preserve all keys and numbered placeholders such as `{0}`. Add new keys to every catalog, including [es.json](assets/locales/es.json), which supplies the reference strings. [The loader](trisbackup/messages.py) checks the catalogs at startup. Rebuild to include new resources in the executable.

**Tests and updates.** Add a focused test under [tests](tests/). Run the full suite, increase the public [VERSION](VERSION) using major.minor or major.minor.patch, and rebuild. Keep the MSI upgrade family stable. Windows Installer adds 65 to the public major version for ordering, and reserves 66.0.0 for the preview. Stable 1.0.0 uses 66.0.1 and each subsequent 1.0.x patch increments the last MSI field. Windows may show this internal number under installed apps. Check an upgrade with a test profile and verify that the next sync skips the files already uploaded. The generated `source\` snapshot omits `tools/python.zip`, `tools/ffmpeg/ffmpeg.exe`, and `components/rclone.exe`. Use the full checkout for a rebuild. The build script checks the Python archive checksum and the cloud client checks the rclone checksum. [requirements.txt](requirements.txt) lists the Python dependencies. The MSI builder uses Python 3.12’s `msilib`.

**Local data.** Tris Backup stores profiles, SQLite catalogs, logs, and upload state under `%LOCALAPPDATA%\TrisBackup\Cloud`. Camera working folders are separate. Older installations migrate their app-managed paths on startup. If a migration reports conflicting folders, preserve both copies while you check their contents. Keep recordings, account files, OAuth JSON, tokens, and unredacted logs out of Git and issue reports.

## License and support

Tris Backup’s own code is available under the [MIT license](LICENSE). See the [changelog](CHANGELOG.md) for release notes and [SECURITY.md](SECURITY.md) for private reporting guidance.

**Third-party notices.** See the bundled [DVR client](assets/licenses/dvr.txt) and [rclone](assets/licenses/rclone.txt) license files. They cover their respective components.
