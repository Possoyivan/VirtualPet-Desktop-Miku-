"""MikuPet — mascota de escritorio. Ejecuta:  python main.py"""
import os
import sys


def main() -> int:
    # En Wayland, Qt no puede colocar ventanas libremente: forzamos XWayland (xcb).
    if sys.platform.startswith("linux") and os.environ.get("XDG_SESSION_TYPE") == "wayland":
        os.environ.setdefault("QT_QPA_PLATFORM", "xcb")

    from PySide6.QtWidgets import QApplication
    from mikupet.app import PetController
    from mikupet.settings import Settings

    app = QApplication(sys.argv)
    app.setApplicationName("MikuPet")
    app.setQuitOnLastWindowClosed(False)
    controller = PetController(Settings())   # noqa: F841  (mantiene vivas las ventanas)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
