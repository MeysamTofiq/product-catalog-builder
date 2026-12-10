# -*- coding: utf-8 -*-
"""main_window — پنجره‌ی اصلی Catalog Studio (ویزارد ۴ مرحله‌ای، نئومورفیک)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QButtonGroup, QHBoxLayout, QLabel, QMainWindow,
                               QSizePolicy, QStackedWidget, QStatusBar,
                               QVBoxLayout, QWidget)

from catstudio import APP_NAME, __version__
from catstudio.core.brand import load_brand
from catstudio.core.session import Session
from catstudio.ui.softui import C_MUTED, C_PRIMARY_DARK, NeuButton, NeuPanel
from .step_data import DataStep
from .step_structure import StructureStep
from .step_style import StepStyle
from .step_build import StepBuild

STEP_TITLES = {
    "data": "🗂 داده",
    "structure": "🧭 ساختار",
    "style": "🎨 ظاهر",
    "build": "🖨 پیش‌نمایش و ساخت",
}


class MainWindow(QMainWindow):
    """پنجره‌ی اصلی: نوار کناری + ۴ گام."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} — نسخه {__version__}")
        self.setLayoutDirection(Qt.RightToLeft)
        self.resize(1240, 800)
        self.setMinimumSize(1000, 660)

        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # -------------------------------------------------- نوار کناری
        self.sidebar = NeuPanel(variant="raised", radius=16)
        self.sidebar.setFixedWidth(210)
        sb = QVBoxLayout(self.sidebar)
        sb.setContentsMargins(14, 18, 14, 14)
        sb.setSpacing(10)

        brand = QLabel(f"📘 {APP_NAME}")
        brand.setAlignment(Qt.AlignmentFlag.AlignCenter)
        brand.setStyleSheet(f"font-size:17px;font-weight:800;letter-spacing:1px;"
                            f"color:{C_PRIMARY_DARK};background:transparent;")
        _b = load_brand()
        tagline = QLabel((_b.get("name") or "").strip() or "کاتالوگ‌ساز پویا")
        tagline.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tagline.setStyleSheet(f"font-size:8px;letter-spacing:1px;color:{C_MUTED};"
                              "background:transparent;")
        sb.addWidget(brand)
        sb.addWidget(tagline)
        sb.addSpacing(12)

        self.step_keys = list(STEP_TITLES.keys())
        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)
        self.nav_buttons: dict[str, NeuButton] = {}
        first = self.step_keys[0]
        for key in self.step_keys:
            b = NeuButton(STEP_TITLES[key], accent=True)
            b.setCheckable(True)
            b.setChecked(key == first)
            self._nav_group.addButton(b)
            self.nav_buttons[key] = b
            sb.addWidget(b)
            b.clicked.connect(lambda _=False, k=key: self.goto(k))

        sb.addStretch(1)
        ver = QLabel(f"نسخه {__version__}")
        ver.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ver.setStyleSheet(f"font-size:8pt;color:{C_MUTED};background:transparent;")
        sb.addWidget(ver)
        root.addWidget(self.sidebar)

        # -------------------------------------------------- گام‌ها
        self.stack = QStackedWidget()
        self.stack.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.session = Session()
        # هر ۴ گام واقعی
        self.steps = {
            "data": DataStep(self.session, on_data_changed=self._data_changed),
            "structure": StructureStep(self.session),
            "style": StepStyle(self.session),
            "build": StepBuild(self.session),
        }
        self._index_of: dict[str, int] = {}
        for i, key in enumerate(self.step_keys):
            self._index_of[key] = i
            self.stack.addWidget(self.steps[key])
        root.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        status = QStatusBar()
        status.showMessage((_b.get("slogan") or "").strip() or "")
        self.setStatusBar(status)
        self.goto(first)

    # ------------------------------------------------------------- داده
    def _data_changed(self):
        """پس از بارگذاری اکسل در گام ۱ — درخت گام ۲ به‌روز شود."""
        try:
            self.steps["structure"].refresh()
        except Exception:  # noqa: BLE001 — رفرش نباید برنامه را بترکاند
            pass

    # ------------------------------------------------------------- ناوبری
    def goto(self, key: str):
        """رفتن به یک گام (کلید: data/structure/style/build)."""
        if key not in self._index_of:
            return
        self.stack.setCurrentIndex(self._index_of[key])
        for k, b in self.nav_buttons.items():
            active = (k == key)
            b.setChecked(active)
            b.setProperty("accent", active)
            b._accent = active
            b.update()
        self.current_step = key
        # گام‌هایی که به Session وابسته‌اند، هنگام ورود سینک و رفرش شوند
        if key in ("style", "build"):
            try:
                self.steps[key].session = self.session
                if key == "style":
                    self.steps["style"].refresh()
                else:
                    self.steps["build"].refresh()
            except Exception:  # noqa: BLE001
                pass

    # ------------------------------------------------------------- بستن
    def closeEvent(self, event):  # noqa: N802 (Qt نام‌گذاری)
        for step in self.steps.values():
            editor = getattr(step,"part_editor",None)
            if editor and editor.isVisible():
                if not editor.close():
                    event.ignore()
                    return
            if hasattr(step, "_rebuild_pending"):
                step._rebuild_pending = False
            if hasattr(step, "_pending_page"):
                step._pending_page = None
            timer = getattr(step, "_debounce", None)
            if timer:
                timer.stop()
            for name in ("_thread", "_preview_thread", "_page_thread"):
                worker = getattr(step, name, None)
                if worker and worker.isRunning():
                    if hasattr(worker, "cancel"):
                        worker.cancel()
                    if not worker.wait(5000):
                        self.statusBar().showMessage("بستن برنامه پس از پایان رندر ممکن است.")
                        event.ignore()
                        return
            renderer = getattr(step, "_render_process", None)
            if renderer:
                renderer.stop()
        super().closeEvent(event)
