# -*- coding: utf-8 -*-
"""image_report — پنجره‌ی گزارش تصاویر (با عکس / بدون عکس) — جدا از صفحه‌ی اصلی.

گام ۱ (کالاها) و گام ۲ (گروه‌های هر بُعد) با همین یک پنجره گزارش می‌دهند:
- «با عکس»: شبکه‌ی بندانگشتی با نام
- «بدون عکس»: جدول نام + فایل مورد انتظار + کپی فهرست
- جست‌وجو هر دو طرف را فیلتر می‌کند
"""

from __future__ import annotations

import os

from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (QDialog, QGroupBox, QHBoxLayout, QHeaderView,
                               QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QPushButton, QSplitter, QTableWidget,
                               QTableWidgetItem, QVBoxLayout)


def _fa(n) -> str:
    return str(n).translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))


class ImageReportDialog(QDialog):
    """گزارش تصاویر: found = {نام: مسیر} — missing = [(نام، فایل مورد انتظار)]."""

    def __init__(self, title: str, found: dict[str, str],
                 missing: list[tuple[str, str]], parent=None):
        super().__init__(parent)
        self.setLayoutDirection(Qt.RightToLeft)
        self.setWindowTitle(title)
        self.resize(760, 620)
        self._found_all = dict(found or {})
        self._missing_all = list(missing or [])

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)

        # سرصفحه + جست‌وجو
        head = QHBoxLayout()
        n_ok, n_miss = len(self._found_all), len(self._missing_all)
        self.head_lbl = QLabel(
            f"✅ با عکس: {_fa(n_ok)}     ⚠ بدون عکس: {_fa(n_miss)}")
        self.head_lbl.setStyleSheet("font-size:11pt;font-weight:800;"
                                    "color:#12839B;background:transparent;")
        head.addWidget(self.head_lbl, 1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("🔍 جست‌وجو در نام‌ها…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._apply_filter)
        self.search.setFixedWidth(240)
        head.addWidget(self.search)
        root.addLayout(head)

        split = QSplitter(Qt.Orientation.Vertical)
        split.setChildrenCollapsible(False)
        root.addWidget(split, 1)

        # ---------------------------------------------------- با عکس (شبکه)
        g_ok = QGroupBox("با عکس")
        v_ok = QVBoxLayout(g_ok)
        self.list_found = QListWidget()
        self.list_found.setViewMode(QListWidget.ViewMode.IconMode)
        self.list_found.setIconSize(QSize(92, 92))
        self.list_found.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.list_found.setMovement(QListWidget.Movement.Static)
        self.list_found.setWordWrap(True)
        self.list_found.setSpacing(8)
        v_ok.addWidget(self.list_found)
        split.addWidget(g_ok)

        # ---------------------------------------------------- بدون عکس (جدول)
        g_miss = QGroupBox("بدون عکس")
        v_miss = QVBoxLayout(g_miss)
        self.miss_table = QTableWidget(0, 2)
        self.miss_table.setHorizontalHeaderLabels(["نام", "فایل مورد انتظار"])
        self.miss_table.verticalHeader().setVisible(False)
        self.miss_table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.Stretch)
        self.miss_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        v_miss.addWidget(self.miss_table, 1)
        row = QHBoxLayout()
        self.miss_count = QLabel("")
        self.miss_count.setStyleSheet("color:#6B7686;background:transparent;")
        btn_copy = QPushButton("📋 کپی فهرست فایل‌های مورد انتظار")
        btn_copy.clicked.connect(self._copy_missing)
        row.addWidget(self.miss_count, 1)
        row.addWidget(btn_copy)
        v_miss.addLayout(row)
        split.addWidget(g_miss)
        split.setSizes([320, 240])

        self._fill()
        self._apply_filter()

    # ------------------------------------------------------------- پرکردن
    def _fill(self):
        self.list_found.clear()
        for name, path in self._found_all.items():
            it = QListWidgetItem(name)
            pm = QPixmap(path)
            if not pm.isNull():
                it.setIcon(QIcon(pm))
            it.setToolTip(path)
            self.list_found.addItem(it)
        self.miss_table.setRowCount(len(self._missing_all))
        for r, (name, expected) in enumerate(self._missing_all):
            self.miss_table.setItem(r, 0, QTableWidgetItem(name))
            self.miss_table.setItem(r, 1, QTableWidgetItem(expected))

    def _apply_filter(self):
        q = (self.search.text() or "").strip().lower()
        n_ok = n_miss = 0
        for i in range(self.list_found.count()):
            it = self.list_found.item(i)
            hit = (not q) or (q in it.text().lower())
            it.setHidden(not hit)
            n_ok += hit
        for r in range(self.miss_table.rowCount()):
            name = self.miss_table.item(r, 0).text() if self.miss_table.item(r, 0) else ""
            hit = (not q) or (q in name.lower())
            self.miss_table.setRowHidden(r, not hit)
            n_miss += hit
        self.miss_count.setText(f"نمایش: {_fa(n_ok)} با عکس | {_fa(n_miss)} بدون عکس")

    def _copy_missing(self):
        from PySide6.QtGui import QGuiApplication
        q = (self.search.text() or "").strip().lower()
        lines = [f"{name}\t{expected}" for name, expected in self._missing_all
                 if (not q) or (q in name.lower())]
        if lines:
            QGuiApplication.clipboard().setText("\n".join(lines))
            self.miss_count.setText("فهرست کپی شد 📋")


# ---------------------------------------------------------------- سازنده‌ها
def group_report(parent, dim_title: str, values: list[str], folder: str) -> None:
    """گزارش تصاویر یک بُعد گروه‌بندی (نام فایل = نام مقدار)."""
    from catstudio.core.image_finder import _file_key, scan_images
    if not folder or not os.path.isdir(folder):
        files: dict[str, str] = {}
    else:
        files = scan_images(folder)
    have = set(files.keys())
    found = {v: files[_file_key(v)] for v in values
             if _file_key(v) in have and files.get(_file_key(v))}
    missing = [(v, f"{v}.jpg") for v in values if _file_key(v) not in have]
    dlg = ImageReportDialog(f"گزارش تصاویر گروه — {dim_title}", found, missing, parent)
    dlg.exec()


def product_report(parent, data) -> None:
    """گزارش تصاویر کالاها از CatalogData (image_map و missing)."""
    found = dict(getattr(data, "image_map", {}) or {})
    missing = [(it.code, f"{it.code}.jpg")
               for it in getattr(data, "items", []) if it.code not in found]
    dlg = ImageReportDialog("گزارش تصاویر کالاها", found, missing, parent)
    dlg.exec()
