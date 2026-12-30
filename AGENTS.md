# Tris Backup

- Work at the repository root. Keep application.py and trisbackup/ here.
- Use English for code, comments, paths and documentation. Place user-facing strings in assets/locales and update all translations together.
- Use build.ps1 for isolated checks and builds. Keep installers, executables and source snapshots under dist/. Never commit downloaded tools.
- Keep the MSI upgrade family stable. Read CONTRIBUTING.md before changing dependencies or preparing releases.
- Never distribute personal settings, camera data, recordings or credentials. Use synthetic examples and isolated test profiles.
