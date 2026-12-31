# Exercise installer behavior in an isolated test environment.

import msilib
import tempfile
from msilib import schema
from pathlib import Path

from installer import dialogs as dialogs_module
from installer.validate_msi import verify
from trisbackup.version import display_version, installer_version


# Generates a temporary MSI with texts to be checked.
def generate(path, version, ui_version):
    db = msilib.init_database(
        str(path),
        schema,
        "Tris Backup " + display_version(version),
        msilib.gen_uuid(),
        installer_version(version),
        "Tris Backup",
    )

    # Incorporates an item into the installer test register.
    def add(table, *rows):
        msilib.add_data(db, table, list(rows))

    dialogs_module.configure(msilib, db, add, ui_version)
    dialogs_module.register_language(add, version)
    db.Commit()


with tempfile.TemporaryDirectory() as temp:
    folder = Path(temp)
    assert installer_version("1.0") == "66.0.0"
    assert installer_version("1.0.0") == "66.0.1"
    assert installer_version("1.0.1") == "66.0.2"
    for name in ["1.0", "1.0.0", "1.0.1", "1.1", "2.0"]:
        path = folder / (name + ".msi")
        generate(path, name, display_version(name))
        assert verify(path, name) >= 1

    for index, (number, ui_version) in enumerate([("1.0", "66"), ("1.1", "1.1")]):
        path = folder / f"bad{index}.msi"
        generate(path, number, ui_version)
        try:
            verify(path, "1.0")
        except ValueError as exc:
            assert "MSI incoherente" in str(exc)
        else:
            raise AssertionError("Se aceptó una versión incorrecta")
print("OK versiones de los diálogos MSI")
