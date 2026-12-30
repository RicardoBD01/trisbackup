# Start the desktop application or the isolated camera diagnostic.


import multiprocessing
import sys


# Begins the application.
def main():
    multiprocessing.freeze_support()
    if "--enlace48" in sys.argv:
        from trisbackup.cameras.diagnostics import main as diagnose_delivery

        diagnose_delivery()
        return
    from trisbackup.controllers.application import Application

    Application().launch()


if __name__ == "__main__":
    main()
