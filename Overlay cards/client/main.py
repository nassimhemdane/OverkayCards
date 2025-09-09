import sys
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QGuiApplication
from PySide6.QtCore import Qt, QRect

try:
    # When run as a package/module
    from .overlay_window import OverlayWindow
except Exception:
    # When frozen or executed as a loose script
    from client.overlay_window import OverlayWindow


def main():
    app = QApplication(sys.argv)

    w = OverlayWindow()

    # Size and position: borderless, avoiding taskbar (availableGeometry)
    screen = QGuiApplication.primaryScreen()
    geometry = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)
    w.setGeometry(geometry.x(), geometry.y(), geometry.width(), geometry.height())

    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
