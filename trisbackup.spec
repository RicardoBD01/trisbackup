# Bundle the application and its resources into a single Windows executable.
# -*- mode: python ; coding: utf-8 -*-


from pathlib import Path

from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo,
    StringFileInfo,
    StringStruct,
    StringTable,
    VarFileInfo,
    VarStruct,
    VSVersionInfo,
)

release = Path("VERSION").read_text(encoding="utf-8-sig").strip()
number = tuple(map(int, release.split(".")))
number += (0,) * (4 - len(number))
metadata = VSVersionInfo(
    ffi=FixedFileInfo(filevers=number, prodvers=number, fileType=1, OS=0x40004),
    kids=[
        StringFileInfo(
            [
                StringTable(
                    "040904B0",
                    [
                        StringStruct("ProductName", "Tris Backup"),
                        StringStruct("FileDescription", "Tris Backup"),
                        StringStruct("ProductVersion", "1.0" if release == "1.0.0" else release),
                        StringStruct("FileVersion", release),
                        StringStruct("OriginalFilename", "TrisBackup.exe"),
                    ],
                )
            ]
        ),
        VarFileInfo([VarStruct("Translation", [1033, 1200])]),
    ],
)

a = Analysis(
    ["application.py"],
    pathex=[],
    binaries=[],
    datas=[("VERSION", "."), ("assets/locales", "assets/locales")],
    hiddenimports=[
        "win32timezone",
        "winrt._winrt",
        "winrt.windows.foundation.collections",
        "winrt.windows.system",
        "winrt.windows.storage.streams",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="TrisBackup",
    version=metadata,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=["assets/img/trisbackup.ico"],
)
