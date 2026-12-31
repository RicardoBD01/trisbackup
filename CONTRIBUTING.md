# Contributing to Tris Backup

Start with the [Windows build steps](README.md#build-the-windows-installer). Use a feature branch. Keep changes focused, include a regression test and explain any assumptions about firmware or Windows. Use a separate Windows test account for live camera work. Never attach a personal profile, real recordings or raw diagnostics.

## Before opening a pull request

1. Use English for source identifiers, comments and documentation. Keep UI text in all [locale catalogs](assets/locales/) with matching keys and placeholders.
2. Follow [pyproject.toml](pyproject.toml). Add tests under tests/test_*.py. Each module runs in its own interpreter.
3. Run the test, smoke and build actions from the README. Report the Windows version and results. For visible changes, use fictional data in screenshots.
4. Review your staged diff. Keep downloads, profiles and generated files out of Git. Leave VERSION changes to the release maintainer.

## Updating dependencies

Review upstream licenses and distribution rights. Pin Windows x64 CPython wheels and all transitive requirements with SHA-256 hashes in requirements.txt. Verify downloads against upstream digests. Review build.ps1 for CPython, tools/bootstrap.py for rclone and FFmpeg, and the runtime checksum in trisbackup/cloud/accounts.py and MSI version in installer/package.py for rclone. Use a new empty -CacheDir to test the result. Python 3.12 supplies msilib for this installer.

## Maintainer release checklist

1. Increment VERSION (major.minor.patch) and update CHANGELOG.md. Preserve the MSI upgrade family and verify upgrades on a disposable Windows profile.
2. Test the committed tree in a fresh checkout. Confirm both startup checks, the MSI validation and the test suite succeed.
3. After review, push main and an annotated tag named v followed by the exact VERSION number. Never retarget a published tag. Keep the mapping in trisbackup/version.py so Windows Installer orders upgrades correctly. The first stable tag is v1.0.0 (displayed as 1.0). Never reuse the v1.0 preview tag or its MSI version 66.0.0.
4. Check the Windows workflow and verify the downloaded installer against its published checksum. Builds include timestamps, so compare files from the same run. Publish only the MSI and its checksum.
