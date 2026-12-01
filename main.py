# -*- coding: utf-8 -*-
"""
main.py — نقطه شروع برنامه دسکتاپ catalog Catalog Builder.

پنجره اصلی با دو تب «ساخت تم» و «ساخت کاتالوگ»، کاملاً فارسی و راست‌به‌چپ.
اجرا:  python main.py
"""

import sys

from PySide6.QtCore import Qt, QObject, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QMainWindow, QStatusBar, QTabWidget

from catalog_maker import APP_NAME, __version__


class _StreamBridge(QObject):
    write_sig = Signal(str)


class _ThreadSafeStream:
    """جایگزین امن stdout/stderr.

    نوشتن از thread های غیر اصلی (Playwright، openpyxl، logging و…) مستقیماً
    انجام نمی‌شود؛ به main thread صف می‌شود. این کار از کرش در محیط‌هایی مثل
    IDLE (که خروجی آن Tk غیر thread-safe است) جلوگیری می‌کند.
    """

    def __init__(self, original, main_tid: int):
        self._original = original
        self._main_tid = main_tid
        self._bridge = _StreamBridge()
        self._pending: list[str] = []
        self._bridge.write_sig.connect(self._flush_from_main)

    def _flush_from_main(self, s: str):
        try:
            self._original.write(s)
        except Exception:  # noqa: BLE001
            pass

    def write(self, s):
        if not s:
            return len(s) if hasattr(s, "__len__") else 0
        import threading
        if threading.get_ident() == self._main_tid:
            self._original.write(s)
            return len(s)
        # از thread دیگر: ارسال صف‌شده به main thread
        self._bridge.write_sig.emit(s)
        return len(s)

    def flush(self):
        pass

    def isatty(self):
        return False

    def __getattr__(self, name):
        return getattr(self._original, name)


def _install_safe_streams():
    import threading
    main_tid = threading.get_ident()
    sys.stdout = _ThreadSafeStream(sys.stdout, main_tid)
    sys.stderr = _ThreadSafeStream(sys.stderr, main_tid)


def _install_native_log():
    """اگر کرش بومی رخ داد، ردپای همه‌ی thread ها در crash_native.log ثبت شود."""
    try:
        import faulthandler
        log_path = __import__("os").path.join(
            __import__("os").path.dirname(os.path.abspath(__file__)), "crash_native.log")
        f = open(log_path, "a", encoding="utf-8", buffering=1)
        faulthandler.enable(file=f, all_threads=True)
    except Exception:  # noqa: BLE001
        pass
    # پیام‌های Qt (هشدار/خطای داخلی) هم در فایل جدا ثبت شوند
    try:
        from PySide6.QtCore import qInstallMessageHandler
        qt_log_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "qt_log.txt")

        def _qt_handler(mode, ctx, message):
            try:
                with open(qt_log_path, "a", encoding="utf-8") as lf:
                    lf.write(f"{ctx.category}: {message}\n")
            except Exception:  # noqa: BLE001
                pass

        qInstallMessageHandler(_qt_handler)
    except Exception:  # noqa: BLE001
        pass
from catalog_maker.gui_catalog_tab import CatalogTab
from catalog_maker.gui_theme_tab import ThemeTab


def _migrate_settings_on_start():
    """مهاجرت یک‌باره‌ی settings.json به قرارداد «تم فعال» (فاز ۱)."""
    try:
        from catalog_maker.engine.migration import migrate_settings
        res = migrate_settings()
        if res.get("changed"):
            print(f"[تم] تم فعال از تنظیمات قدیمی منتقل شد: {res.get('active_theme')}")
            for w in res.get("warnings", []):
                print("[تم] هشدار:", w)
    except Exception as e:  # noqa: BLE001 — مهاجرت نباید برنامه را بترکاند
        try:
            print(f"[تم] مهاجرت تنظیمات ناقص ماند: {e}", file=sys.stderr)
        except Exception:  # noqa: BLE001
            pass


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} — نسخه {__version__}")
        self.setLayoutDirection(Qt.RightToLeft)
        self.resize(1180, 760)
        self.setMinimumSize(960, 620)

        tabs = QTabWidget()
        tabs.setDocumentMode(True)
        self.theme_tab = ThemeTab()
        self.catalog_tab = CatalogTab(theme_tab=self.theme_tab)
        tabs.addTab(self.catalog_tab, "📄 ساخت کاتالوگ")
        tabs.addTab(self.theme_tab, "🎨 ساخت تم")
        self.setCentralWidget(tabs)

        status = QStatusBar()
        status.showMessage("catalog | Touch the Blue Sky")
        self.setStatusBar(status)

    def closeEvent(self, event):
        try:
            self.catalog_tab.shutdown()
        except Exception:  # noqa: BLE001
            pass
        try:
            self.theme_tab.shutdown()
        except Exception:  # noqa: BLE001
            pass
        super().closeEvent(event)


def _install_excepthook():
    """خطاهای پیش‌بینی‌نشده به جای بستن بی‌صدا، با پیام فارسی نمایش و ثبت می‌شوند."""
    import os
    import traceback

    def hook(etype, value, tb):
        txt = "".join(traceback.format_exception(etype, value, tb))
        try:
            log_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "crash.log")
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(txt + "\n" + "-" * 60 + "\n")
        except Exception:  # noqa: BLE001
            pass
        try:
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.critical(None, "خطای غیرمنتظره",
                                 "برنامه با خطا متوقف شد. جزئیات در فایل crash.log کنار برنامه ثبت شد:\n\n"
                                 + txt[-1500:])
        except Exception:  # noqa: BLE001
            print(txt, file=sys.stderr)

    sys.excepthook = hook


def main():
    app = QApplication(sys.argv)
    app.setLayoutDirection(Qt.RightToLeft)
    app.setApplicationName(APP_NAME)
    font = QFont("Vazirmatn")
    if not font.exactMatch():
        font = QFont("Segoe UI")
    font.setPointSize(10)
    app.setFont(font)
    _install_excepthook()
    _install_safe_streams()
    _install_native_log()
    _migrate_settings_on_start()

    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
