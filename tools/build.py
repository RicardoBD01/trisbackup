# Run tests, package the application and snapshot the release.
import ast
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


# Stop the build if any command fails.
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
            print(result.stdout.decode("utf8", errors="replace")[-800:])
            print(module.name, result.stderr.decode("utf8", errors="replace")[-1600:])
    print("Tests", len(modules), "failures", failed)
    if failed:
        raise SystemExit(1)


# Check both UI languages without opening a normal profile or running backups.
def smoke(command):
    for language in ("es", "en"):
        with tempfile.TemporaryDirectory(prefix="tris-smoke-") as folder:
            result = subprocess.run(
                command + ["--prueba-inicio", "--language", language],
                cwd=folder,
                capture_output=True,
                timeout=90,
            )
            profile = Path(folder) / "test_profile"
            error = profile / "startup_error.txt"
            if error.exists():
                raise RuntimeError(error.read_text(encoding="utf8"))
            if result.returncode or b"Traceback" in result.stderr:
                raise RuntimeError(result.stderr.decode("utf8", errors="replace"))
            state = ast.literal_eval((profile / "startup.ok").read_text(encoding="utf8"))
            if state[:2] != (8, 0):
                raise RuntimeError(f"Unexpected startup state for {language}: {state}")
            print("Startup OK", language)


# Package the application and validate the installer dialogs.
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
    smoke([stage / "TrisBackup.exe"])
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
    filename = "TrisBackup.msi"
    (out / (filename + ".sha256")).write_text(
        f"{digest(out / filename)}  {filename}\n", encoding="ascii"
    )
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
            "tools/bootstrap.py",
            ".gitignore",
            ".gitattributes",
            "AGENTS.md",
            "CHANGELOG.md",
            "CONTRIBUTING.md",
            "LICENSE",
            "SECURITY.md",
        ):
            (src / item).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / item, src / item)
        shutil.copy2(ROOT / "VERSION", stage)
        if action in ("test", "smoke"):
            (src / "components").mkdir()
            shutil.copy2(ROOT / "components/rclone.exe", src / "components")
            if action == "test":
                tests(src)
            else:
                smoke(PYTHON + [src / "application.py"])
            return
        shutil.copy2(ROOT / "components" / "rclone.exe", stage)
        package(src, work, name)
        publish(stage, name)


if __name__ == "__main__":
    build(sys.argv[1])
