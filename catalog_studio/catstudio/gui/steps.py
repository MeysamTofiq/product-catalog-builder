# -*- coding: utf-8 -*-
"""steps — چهار گام ویزارد (فاز ۰: پوسته‌ی خالیِ بدون خطا).

فازهای بعد هر گام را پر می‌کنند:
۱ داده  ۲ ساختار  ۳ ظاهر  ۴ پیش‌نمایش و ساخت
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QFrame, QLabel, QVBoxLayout, QWidget)

from catstudio.ui.softui import C_MUTED, C_PRIMARY_DARK, NeuPanel


class StepPlaceholder(NeuPanel):
    """صفحه‌ی خالی یک گام — عنوان + توضیح؛ در فازهای بعد پر می‌شود."""

    def __init__(self, title: str, desc: str, parent=None):
        super().__init__(parent, variant="raised", radius=16)
        self.setLayoutDirection(Qt.RightToLeft)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 26, 28, 26)
        lay.setSpacing(10)
        head = QLabel(title)
        head.setStyleSheet(f"font-size:17px;font-weight:800;color:{C_PRIMARY_DARK};"
                           "background:transparent;")
        lay.addWidget(head)
        line = QFrame()
        line.setFixedHeight(2)
        line.setStyleSheet(f"background:{C_PRIMARY_DARK};border-radius:1px;"
                           "max-width:120px;")
        lay.addWidget(line)
        lay.addSpacing(6)
        d = QLabel(desc)
        d.setWordWrap(True)
        d.setStyleSheet(f"color:{C_MUTED};font-size:10pt;background:transparent;")
        lay.addWidget(d)
        lay.addStretch(1)


def make_steps() -> dict[str, QWidget]:
    """چهار گام خالی — کلیدها: data / structure / style / build."""
    return {
        "data": StepPlaceholder(
            "۱ — داده",
            "انتخاب اکسل و پوشه‌ی تصاویر، نگاشت ستون‌ها، ستون‌های اضافه‌ی دلخواه "
            "(فاز ۱ ساخته می‌شود)."),
        "structure": StepPlaceholder(
            "۲ — ساختار",
            "دو بُعد گروه‌بندی، آستانه‌ی ادغام، صفحه‌های ثابت و «برنامه‌ی صفحه» "
            "(فاز ۱ ساخته می‌شود)."),
        "style": StepPlaceholder(
            "۳ — ظاهر",
            "گالری تم و تنظیم کنترل‌های تم با پیش‌نمایش زنده (فاز ۳ ساخته می‌شود)."),
        "build": StepPlaceholder(
            "۴ — پیش‌نمایش و ساخت",
            "پیش‌نمایش کاتالوگ، گزارش کیفیت و ساخت PDF/اکسل (فاز ۴ ساخته می‌شود)."),
    }
