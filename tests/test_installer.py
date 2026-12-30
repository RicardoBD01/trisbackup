# Exercise installer behavior in an isolated test environment.

import msilib
import tempfile
from msilib import schema
from pathlib import Path

from installer import dialogs as dialogs_module
from installer.validate_msi import verify


# Generates a temporary MSI with texts to be checked.
def generate(path, version, ui_version):
    db = msilib.init_database(
        str(path), schema, "Tris Backup", msilib.gen_uuid(), version, "Tris Backup"
    )

    # Incorporates an item into the installer test register.
    def add(table, *rows):
        msilib.add_data(db, table, list(rows))

    dialogs_module.configure(msilib, db, add, ui_version)
    dialogs_module.register_language(add, version.removesuffix(".0").removesuffix(".0"))
    db.Commit()


with tempfile.TemporaryDirectory() as temp:
    folder = Path(temp)
    for name, number in [
        ("57", "57.0.0"),
        ("58", "58.0.0"),
        ("58.1", "58.1.0"),
        ("58.0.2", "58.0.2"),
    ]:
        path = folder / (name + ".msi")
        generate(path, number, number)
        assert verify(path, name) >= 1

    for index, (number, ui_version) in enumerate([("57.0.0", "51.0.0"), ("56.0.0", "56.0.0")]):
        path = folder / f"bad{index}.msi"
        generate(path, number, ui_version)
        try:
            verify(path, "57")
        except ValueError as exc:
            assert "MSI incoherente" in str(exc)
        else:
            raise AssertionError("Se aceptó una versión incorrecta")
print("OK versiones de los diálogos MSI")
