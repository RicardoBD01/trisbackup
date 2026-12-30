# Run tests, package the application and snapshot the release.
import datetime
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYTHON = [sys.executable, "-B", "-s", "-X", "utf8", "-u"]


# Calculates a file's fingerprint without uploading an entire file into memory.
def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


# Run a compilation stage and stop delivery if you miss.
def run(cmd, cwd):
    subprocess.run(cmd, cwd=cwd, check=True)


# Run each test module in an independent process to isolate Tk and Windows states.
def tests(src):
    modules = sorted((src / "tests").glob("test_*.py"))
    if not modules:
        raise RuntimeError("Missing tests")
    failed = []
    for module in modules:
        result = subprocess.run(
            PYTHON + ["-m", "tests." + module.stem], cwd=src, capture_output=True, timeout=180
        )
        if result.returncode or b"Traceback (most recent call last)" in result.stderr:
            failed.append(module.name)
            print(module.name, result.stderr.decode("utf8", errors="replace")[-1600:])
    print("Tests", len(modules), "failures", failed)
    if failed:
        raise SystemExit(1)


# Pack the application and valid the installer dialogues before posting them.
def package(src, work, name):
    stage = src.parent
    run(
        PYTHON
        + [
            "-m",
            "PyInstaller",
            "--log-level",
            "WARN",
            "--workpath",
            str(work / "build"),
            "--distpath",
            str(stage),
            "trisbackup.spec",
        ],
        src,
    )
    run(PYTHON + ["-m", "installer.package"], src)
    run(PYTHON + ["-m", "installer.validate_msi", str(stage / "TrisBackup.msi"), name], src)
    for filename in ("TrisBackup.exe", "TrisBackup.msi", "rclone.exe"):
        if (stage / filename).stat().st_size < 10000:
            raise RuntimeError(f"Incomplete release file {filename}")


# Keep every compilation in an own folder with its source and inventory.
def publish(stage, name):
    out = ROOT / "dist" / name
    if out.exists():
        out = out / "builds" / datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    shutil.copytree(stage, out)
    hashes = [
        digest(f) + "  " + f.relative_to(out).as_posix()
        for f in sorted(out.rglob("*"))
        if f.is_file()
    ]
    (out / "SHA256.txt").write_text("\n".join(hashes) + "\n", encoding="utf8")
    print("Verified release", out)


# Copy the project to a temporary directory and run the chosen PowerShell action.
def build(action):
    import PIL  # noqa: F401
    import PyInstaller
    import win32cred  # noqa: F401
    import winrt.windows.ui.notifications  # noqa: F401

    for key in ("PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV"):
        os.environ.pop(key, None)
    os.environ.update(PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1")
    name = (ROOT / "VERSION").read_text(encoding="utf-8-sig").strip()
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+){0,2}", name):
        raise ValueError(name)
    print(
        "Tris Backup", name, sys.version.split()[0], PyInstaller.__version__, shutil.which("ffmpeg")
    )
    if action == "environment":
        return
    with tempfile.TemporaryDirectory(prefix="tris-build-") as temp:
        work = Path(temp)
        stage = work / "release"
        src = stage / "source"
        for folder in ("tests", "trisbackup", "installer", "assets"):
            shutil.copytree(
                ROOT / folder,
                src / folder,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo", ".ruff_cache"),
            )
        for item in (
            "application.py",
            "VERSION",
            "requirements.txt",
            "pyproject.toml",
            "trisbackup.spec",
            "build.ps1",
            "README.md",
            "tools/build.py",
        ):
            (src / item).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / item, src / item)
        shutil.copy2(ROOT / "VERSION", stage)
        if action == "test":
            shutil.copytree(ROOT / "components", src / "components")
            tests(src)
            return
        shutil.copy2(ROOT / "components" / "rclone.exe", stage)
        package(src, work, name)
        publish(stage, name)


if __name__ == "__main__":
    build(sys.argv[1])
