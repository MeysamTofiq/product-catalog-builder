# -*- coding: utf-8 -*-
"""
main.py — نقطه‌ی شروع Catalog Studio.

اجرا:  python main.py
(از داخل IDLE اجرا نکنید — رابط گرافیکی/Thread‌دار در IDLE ناپایدار است.)
"""

import faulthandler
import os
import sys

# crash.log کنار پروژه — ردپای کرش‌های بومی
_APP_DIR = os.path.dirname(os.path.abspath(__file__))
_CRASH_LOG = os.path.join(_APP_DIR, "crash.log")
try:
    _f = open(_CRASH_LOG, "a", encoding="utf-8")
    faulthandler.enable(_f)
except Exception:  # noqa: BLE001
    _f = None


class _ThreadSafeStream:
    """stdout/stderr امن برای thread‌های غیر اصلی (Playwright/openpyxl)."""

    def __init__(self, original):
        self._original = original

    def write(self, s):
        try:
            return self._original.write(s)
        except Exception:  # noqa: BLE001
            return len(s) if hasattr(s, "__len__") else 0

    def flush(self):
        try:
            self._original.flush()
        except Exception:  # noqa: BLE001
            pass

    def isatty(self):
        return False

    def __getattr__(self, name):
        return getattr(self._original, name)


def _install_safe_streams():
    sys.stdout = _ThreadSafeStream(sys.stdout)
    sys.stderr = _ThreadSafeStream(sys.stderr)


def main() -> int:
    _install_safe_streams()
    os.environ.setdefault("QT_LOGGING_RULES", "*.debug=false")
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import Qt

    from catstudio import APP_NAME, __version__
    from catstudio.ui.softui import apply_app

    QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    apply_app(app)

    from catstudio.gui.main_window import MainWindow
    w = MainWindow()
    w.show()
    rc = app.exec()
    if _f:
        try:
            _f.close()
        except Exception:  # noqa: BLE001
            pass
    return rc


if __name__ == "__main__":
    sys.exit(main())
