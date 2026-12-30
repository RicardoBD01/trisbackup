# Check the generated installer without launching it.


import msilib
import sys
from pathlib import Path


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
    parts = expected.split(".")
    check("ProductVersion", prop.get("ProductVersion"), ".".join(parts + ["0"] * (3 - len(parts))))
    while len(parts) > 1 and parts[-1] == "0":
        parts.pop()
    release = ".".join(parts)
    titles = rows("SELECT Dialog, Title FROM Dialog")
    if not titles:
        raise ValueError("MSI sin ventanas del asistente.")
    for key, caption in titles.items():
        check(key, caption, f"Tris Backup {release}")
    headings = rows("SELECT Dialog_, Text FROM Control WHERE Control='Heading'")
    check(
        "UpgradePrompt",
        headings.get("UpgradePrompt"),
        r"{\Title}Actualizar Tris Backup a la versión " + release,
    )
    check("Location", headings.get("Location"), r"{\Title}Instalar Tris Backup " + release)
    notes = rows("SELECT Action, Target FROM CustomAction WHERE Action='SetDoneNote'")
    check(
        "SetDoneNote",
        notes.get("SetDoneNote"),
        f"Tris Backup se actualizó a la versión {release}. Tus cuentas, cámaras y preferencias se conservan.",
    )
    message = rows("SELECT Dialog_, Text FROM Control WHERE Control='Message'")
    check("Complete", message.get("Complete"), "[DoneNote]")
    return len(titles)


if __name__ == "__main__":
    count = verify(sys.argv[1], sys.argv[2])
    print("MSI verificado", sys.argv[2], "· ventanas", count)
