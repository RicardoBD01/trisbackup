# Check translation coverage and live notification language switching in both directions.
import ast
import re
from pathlib import Path
from types import SimpleNamespace
from xml.etree.ElementTree import fromstring

from trisbackup import localization
from trisbackup.messages import LANGUAGES, SOURCE, catalog, message_text
from trisbackup.notifications import delivery, preferences, windows


# Every literal message key must exist and match its positional fields.
def check_sources():
    root = Path(__file__).resolve().parents[1]
    for folder in ("trisbackup", "installer"):
        for path in (root / folder).rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8-sig"))
            for node in ast.walk(tree):
                if (
                    not isinstance(node, ast.Call)
                    or getattr(node.func, "id", None) != "message_text"
                ):
                    continue
                key = ast.literal_eval(node.args[0])
                template = SOURCE[key]
                assert {int(v) for v in re.findall(r"\{(\d+)\}", template)} == set(
                    range(len(node.args) - 1)
                ), (path, key)
                for code in LANGUAGES.values():
                    assert catalog(code)[key].strip()


# Check the same event after switching languages without a window restart.
def switch(start):
    localization.install(SimpleNamespace(tk=None), start, {"cams": [dict(name="DemoCam")]})
    for code in ("en", "es", "en", "es"):
        localization.set_notice_language(code)
        english = code == "en"
        title = message_text("activity.backup_complete")
        body = "DemoCam → demo cloud · Video e índice verificados. Pulsa para abrir la Biblioteca."
        for label in [*preferences.EVENTS.values(), *preferences.TITLES.keys()]:
            assert (localization.notice(label) != label) == english
        xml = fromstring(windows.content(title, body))
        assert [n.text for n in xml.findall(".//text")] == (
            [
                "Backup complete",
                "DemoCam → demo cloud · Video and index verified. Click to open the Library.",
            ]
            if english
            else [title, body]
        )
        warning = delivery.describe("ERROR · DemoCam · Cámara sin conexión.")
        actual = localization.notice(warning)
        assert "DemoCam" in actual and ("Could not connect" in actual) == english
        assert localization.translate(actual) == actual
        assert localization.notice(
            message_text("activity.clips_without_backups_open_pending_to_choose", "DemoCam", "8")
        ).startswith("DemoCam · 8 " + ("clips" if english else "fragmentos"))
        sample = "DemoCam · Hueco en la tarjeta de 6 min 10 s · 10:10:00 → 10:16:10"
        assert ("SD card gap of 6 min" in localization.notice(sample)) == english
        assert (
            "One clip has no backup"
            in localization.notice(message_text("activity.pending_clip", "DemoCam"))
        ) == english
        assert (localization.translate(title) == "Backup complete") == (start == "en")


if __name__ == "__main__":
    check_sources()
    switch("en")
    switch("es")
