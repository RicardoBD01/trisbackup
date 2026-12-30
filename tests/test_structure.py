# Exercise structure behavior in an isolated test environment.
import ast
import re
from pathlib import Path

source = Path(__file__).resolve().parents[1]
total = 0
for path in source.rglob("*"):
    if (
        "dist" in path.relative_to(source).parts
        or not path.is_file()
        or any(d.startswith((".", "__")) for d in path.parts if d != path.name)
    ):
        continue
    if path.suffix in {".png", ".ico", ".svg", ".html", ".jpg", ".gif"}:
        assert path.is_relative_to(source / "assets"), path
    if path.suffix not in {".py", ".spec"}:
        continue
    assert re.fullmatch(r"[a-z_]+", path.stem), path
    content = path.read_text(encoding="utf8")
    lines = content.splitlines()
    assert lines[0].startswith("# "), path
    for node in ast.walk(ast.parse(content)):
        if isinstance(node, ast.ImportFrom):
            assert all(name.name != "*" for name in node.names), path
        if not isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        start = min([node.lineno] + [d.lineno for d in node.decorator_list])
        assert start > 1 and lines[start - 2].strip().startswith("# "), (path, node.name)
        total += 1
assert total > 0
print("Declaraciones documentadas", total)
