# Exercise startup behavior in an isolated test environment.
import ast
import subprocess
import sys
import tempfile
from pathlib import Path

entry = Path(__file__).resolve().parents[1] / "application.py"
with tempfile.TemporaryDirectory() as folder:
    result = subprocess.run(
        [sys.executable, "-s", "-B", "-X", "utf8", str(entry), "--prueba-inicio"],
        cwd=folder,
        capture_output=True,
        timeout=60,
    )
    root = Path(folder) / "test_profile"
    error = root / "startup_error.txt"
    assert not error.exists(), error.read_text(encoding="utf8")
    assert not result.returncode and not result.stderr, result.stderr.decode(
        "utf8", errors="replace"
    )
    tabs, records, mode = ast.literal_eval((root / "startup.ok").read_text(encoding="utf8"))
    assert tabs == 8 and records == 0 and mode == "Automática"
