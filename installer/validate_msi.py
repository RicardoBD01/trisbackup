# Check the generated installer without launching it.


import msilib
import re
import sys
from pathlib import Path

from trisbackup.version import display_version, installer_version


# Contrasts the MSI's identity and text with the requested delivery.
def verify(path, expected):
    db = msilib.OpenDatabase(str(Path(path).resolve()), msilib.MSIDBOPEN_READONLY)

    # Reforms the requested rows in the order indicated.
    def rows(query):
        view = db.OpenView(query)
        view.Execute(None)
        result = {}
        while record := view.Fetch():
            result[record.GetString(1)] = record.GetString(2)
        view.Close()
        return result

    # Check the necessary conditions for installer validation.
    def check(field, value, correct):
        if value != correct:
            raise ValueError(
                f"MSI incoherente en {field}. Se esperaba {correct!r} y se obtuvo {value!r}."
            )

    prop = rows("SELECT Property, Value FROM Property")
    release = display_version(expected)
    version = installer_version(expected)
    check("ProductVersion", prop.get("ProductVersion"), version)
    check("ProductName", prop.get("ProductName"), "Tris Backup " + release)
    if prop.get("UpgradeCode"):
        bounds = rows("SELECT ActionProperty, VersionMax FROM Upgrade")
        check("Previous versions", bounds.get("PREVIOUS"), version)
        lower = rows("SELECT ActionProperty, VersionMin FROM Upgrade")
        check("Newer versions", lower.get("NEWER"), version)
    titles = rows("SELECT Dialog, Title FROM Dialog")
    if not titles:
        raise ValueError("MSI sin ventanas del asistente.")
    for key, caption in titles.items():
        check(key, caption, f"Tris Backup {release}")
    headings = rows("SELECT Dialog_, Text FROM Control WHERE Control='Heading'")
    check("Language dialog", "Language" in titles, True)
    default = rows("SELECT Dialog, Control_Default FROM Dialog")
    check("Default language", default["Language"], "English")
    buttons = rows("SELECT Control_, Argument FROM ControlEvent WHERE Event='[SETUPLANG]'")
    check("Language choices", buttons, {"English": "en", "Spanish": "es"})
    registry = rows("SELECT Registry, Value FROM Registry")
    check("Saved language", registry["SetupLanguage"], expected + ":[SETUPLANG]")
    targets = rows("SELECT Action, Target FROM CustomAction")
    conditions = rows("SELECT Action, Condition FROM InstallUISequence")
    english = {k: v for k, v in prop.items() if k.startswith("TBSTRING")}
    spanish = {}
    for name in english:
        action = "Translate" + name
        check(action, conditions.get(action), 'SETUPLANG = "es"')
        spanish[name] = targets[action]
    for labels, update, install, done in (
        (
            english,
            "Update Tris Backup to version ",
            "Install Tris Backup ",
            "was updated to version ",
        ),
        (
            spanish,
            "Actualizar Tris Backup a la versión ",
            "Instalar Tris Backup ",
            "se actualizó a la versión ",
        ),
    ):
        # Resolve the same formatted references used by Windows Installer.
        def render(source):
            return re.sub(r"\[(TBSTRING\d+)\]", lambda m: labels[m[1]], source)

        check("UpgradePrompt", render(headings["UpgradePrompt"]), r"{\Title}" + update + release)
        check("Location", render(headings["Location"]), r"{\Title}" + install + release)
        check("SetDoneNote", done + release in render(targets["SetDoneNote"]), True)
        for name in ("DoneTitle", "StepTitle", "DoneNote", "StepLabel", "EndLabel"):
            for prefix in ("Init", "Set"):
                value = render(targets[prefix + name])
                check(name, bool(value) and "[" not in value, True)
    message = rows("SELECT Dialog_, Text FROM Control WHERE Control='Message'")
    check("Complete", message.get("Complete"), "[DoneNote]")
    return len(titles)


if __name__ == "__main__":
    count = verify(sys.argv[1], sys.argv[2])
    print("MSI verificado", sys.argv[2], "· ventanas", count)
