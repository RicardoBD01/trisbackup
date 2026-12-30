# Prepare a pinned toolchain and run the selected command in a dedicated virtual environment.
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "requirements.txt"
RCLONE = (
    "https://downloads.rclone.org/v1.76.1/rclone-v1.76.1-windows-amd64.zip",
    "dd427474e0cdb8bf1461c742340c893f153ec7bede92e5c1c80659248ec1dfa8",
    "rclone-v1.76.1-windows-amd64/rclone.exe",
    "a85e45ea173c71fba29698c784a2af6173a3baafc522e67b409c3de6c4ad80c7",
)
FFMPEG = (
    "https://files.pythonhosted.org/packages/2c/c6/"
    "fa760e12a2483469e2bf5058c5faff664acf66cadb4df2ad6205b016a73d/"
    "imageio_ffmpeg-0.6.0-py3-none-win_amd64.whl",
    "02fa47c83703c37df6bfe4896aab339013f62bf02c5ebf2dce6da56af04ffc0a",
    "imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v7.1.exe",
    "2ce797a0f88d7f067180338fb227f7b1928ea727bd9a4d7a1d022f7c52af71a3",
)


# Reject partial or unexpected files before extraction or execution.
def check(path, expected):
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError(f"Checksum mismatch: {path}. Use a fresh build cache.")


# Extract only the named executable, and publish it after verifying both hashes.
def fetch(spec, target):
    url, archive_hash, member, binary_hash = spec
    if target.is_file():
        check(target, binary_hash)
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    print("Downloading", target.name)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        archive = Path(tmp) / "download"
        curl = Path(os.environ["SystemRoot"]) / "System32/curl.exe"
        subprocess.run(
            [curl, "--disable", "-fsSL", "--proto", "=https", "--retry", "3",
             "--max-time", "300", "-o", archive, url],
            check=True,
        )
        check(archive, archive_hash)
        staged = Path(tmp) / target.name
        with zipfile.ZipFile(archive) as z, z.open(member) as src, staged.open("wb") as dst:
            shutil.copyfileobj(src, dst)
        check(staged, binary_hash)
        staged.replace(target)


# A change in Python or the wheel lock selects a new environment.
def environment(cache, runtime):
    key = hashlib.sha256(runtime.encode() + LOCK.read_bytes()).hexdigest()[:16]
    folder = cache / ("env-" + key)
    python = folder / "Scripts/python.exe"
    ready = folder / "ready"
    if not (ready.is_file() and python.is_file()):
        subprocess.run([sys.executable, "-I", "-m", "venv", folder], check=True)
        pip = [python, "-I", "-m", "pip", "--isolated", "--disable-pip-version-check"]
        subprocess.run(
            pip + ["install", "--no-cache-dir", "--only-binary=:all:", "--require-hashes",
                   "--index-url", "https://pypi.org/simple", "-r", LOCK],
            check=True,
        )
        subprocess.run(pip + ["check"], check=True)
        ready.write_text(key, encoding="ascii")
    return python


# Keep tool paths and Python configuration private to the child process.
def main(action, directory, runtime, language=""):
    cache = Path(directory)
    for key in ("PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV", "TCL_LIBRARY", "TK_LIBRARY"):
        os.environ.pop(key, None)
    os.environ["PIP_CONFIG_FILE"] = os.devnull
    python = environment(cache, runtime)
    ffmpeg = cache / ("ffmpeg-" + FFMPEG[3][:12]) / "ffmpeg.exe"
    rclone = cache / ("rclone-" + RCLONE[3][:12]) / "rclone.exe"
    fetch(FFMPEG, ffmpeg)
    fetch(RCLONE, rclone)
    target = ROOT / "components/rclone.exe"
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(rclone, target)
    check(target, RCLONE[3])
    os.environ["PATH"] = str(ffmpeg.parent) + os.pathsep + os.environ["PATH"]
    os.environ["PYINSTALLER_CONFIG_DIR"] = str(cache / "pyinstaller")
    print("Interpreter", python)
    if action == "run":
        args = ["application.py"] + (["--language", language] if language else [])
    else:
        args = ["-I", "tools/build.py", action]
    subprocess.run([python, "-B", "-s", "-X", "utf8", "-u", *args], cwd=ROOT, check=True)


if __name__ == "__main__":
    main(*sys.argv[1:])
