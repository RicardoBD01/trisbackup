# Changelog

## 1.0

- Track camera downloads and cloud uploads separately with progress rings, recent speed charts and a three-stage recording timeline.
- Browse storage by camera and account, open the selected cloud folder and review all its recording pairs before moving them to the provider’s trash.
- Preserve the existing Windows upgrade path. The public version is 1.0 and the MSI comparison version is 66.0.0.

## 65

- Choose English (default) or Spanish before installing or upgrading.
- Apply language changes to the app, system tray and new alerts without restarting backups.
- Clarify how to reopen the window or quit from the Windows system tray.

## 64

- Fix startup on new Windows accounts without an existing Run registry key.
- Test playback timing on machines without audio hardware as well as on desktops.
- Build from a clean Windows checkout with automatic, checksum-verified downloads of Python, pinned wheels, rclone and FFmpeg.
- Validate the installer and launch the packaged app in English and Spanish with temporary profiles before publishing.
- Publish the Windows installer and its SHA-256 checksum on GitHub Releases.
- Document setup, source builds, contributions and security reporting. The project code is available under the MIT license.

## 63

- Initial public source snapshot with camera and VMS import, cloud backup, playback and desktop notifications.
