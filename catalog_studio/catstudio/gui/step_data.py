# -*- coding: utf-8 -*-
"""step_data — گام ۱ «داده»: اکسل، پوشه‌ها، نگاشت ستون‌ها، گزارش تصویر گمشده."""

from __future__ import annotations

import os

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QComboBox, QFileDialog, QGridLayout,
                               QGroupBox, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QMessageBox, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from catstudio.core import excel_io
from catstudio.core.excel_io import EXTRA_KEYS
from catstudio.ui.softui import C_MUTED, C_PRIMARY_DARK, NeuButton

FIELD_ROWS = [
    ("code", "کد کالا (اجباری)"),
    ("name", "نام کالا"),
    ("price", "قیمت"),
    ("extra1", "ستون اضافه ۱"),
    ("extra2", "ستون اضافه ۲"),
    ("extra3", "ستون اضافه ۳"),
    ("dim1a", "دسته‌بندی — سطح ۱"),
    ("dim1b", "دسته‌بندی — سطح ۲ (اختیاری)"),
    ("dim2", "گروه‌بندی (چندمقداری)"),
]

GUESS = {
    "code": [r"کد\s*کالا", r"کد\s*محصول", r"^کد$", r"بارکد", r"part\s*no", r"code", r"sku"],
    "name": [r"شرح", r"نام\s*کالا", r"نام\s*محصول", r"عنوان", r"description", r"name", r"title"],
    "price": [r"قیمت", r"مبلغ", r"بها", r"فی", r"price", r"amount", r"cost"],
    "dim1a": [r"دسته", r"گروه", r"طبقه", r"category", r"group", r"برند", r"brand"],
    "dim1b": [r"نوع", r"زیر\s*گروه", r"sub\s*type", r"type"],
    "dim2": [r"گروه", r"خودرو", r"مدل", r"کاربرد", r"model", r"car", r"tag"],
}


class DataStep(QWidget):
    """گام ۱ — انتخاب اکسل و پوشه‌ها، نگاشت، بارگذاری، گزارش."""

    def __init__(self, session, on_data_changed=None, parent=None):
        super().__init__(parent)
        self.setLayoutDirection(Qt.RightToLeft)
        self.session = session
        self.on_data_changed = on_data_changed or (lambda: None)
        self._headers: list[str] = []
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        # ------------------------------------------------ فایل‌ها
        g_files = QGroupBox("فایل‌ها و پوشه‌ها")
        f1 = QGridLayout(g_files)
        self.excel_edit = QLineEdit()
        self.btn_excel = NeuButton("📂")
        self.btn_excel.setFixedWidth(34)
        self.btn_excel.clicked.connect(self._pick_excel)
        self.sheet_combo = QComboBox()
        self.sheet_combo.currentTextChanged.connect(self._on_sheet)
        f1.addWidget(QLabel("اکسل قیمت:"), 0, 0)
        f1.addWidget(self.excel_edit, 0, 1)
        f1.addWidget(self.btn_excel, 0, 2)
        f1.addWidget(QLabel("شیت:"), 0, 3)
        f1.addWidget(self.sheet_combo, 0, 4)
        self.img_edit = QLineEdit()
        self.btn_img = NeuButton("📂")
        self.btn_img.setFixedWidth(34)
        self.btn_img.clicked.connect(self._pick_imgdir)
        f1.addWidget(QLabel("پوشه تصاویر کالاها (نام فایل = کد):"), 1, 0)
        f1.addWidget(self.img_edit, 1, 1)
        f1.addWidget(self.btn_img, 1, 2)
        f1.setColumnStretch(1, 1)
        root.addWidget(g_files)

        # ------------------------------------------------ نگاشت ستون‌ها
        g_map = QGroupBox("نگاشت ستون‌ها")
        v = QVBoxLayout(g_map)
        self.map_table = QTableWidget(len(FIELD_ROWS), 3)
        self.map_table.setHorizontalHeaderLabels(["فیلد", "ستون اکسل", "برچسب دلخواه"])
        self.map_table.verticalHeader().setVisible(False)
        self.map_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.map_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.map_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.map_table.setColumnWidth(0, 190)
        for i, (key, label) in enumerate(FIELD_ROWS):
            it = QTableWidgetItem(label)
            it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.map_table.setItem(i, 0, it)
            cb = QComboBox()
            cb.addItem("—")
            self.map_table.setCellWidget(i, 1, cb)
            if key in EXTRA_KEYS:
                e = QLineEdit()
                e.setPlaceholderText("برچسب نمایشی (اختیاری)")
                self.map_table.setCellWidget(i, 2, e)
        v.addWidget(self.map_table, 1)
        self.btn_load = NeuButton("📊 بارگذاری و بررسی", accent=True)
        self.btn_load.clicked.connect(self._load)
        v.addWidget(self.btn_load, 0, Qt.AlignmentFlag.AlignRight)
        root.addWidget(g_map, 1)

        # ------------------------------------------------ نتیجه
        self.result_label = QLabel("")
        self.result_label.setWordWrap(True)
        self.result_label.setStyleSheet(f"color:{C_PRIMARY_DARK};background:transparent;")
        root.addWidget(self.result_label)
        self.warn_label = QLabel("")
        self.warn_label.setWordWrap(True)
        self.warn_label.setStyleSheet(f"color:{C_MUTED};background:transparent;")
        root.addWidget(self.warn_label)

        g_miss = QGroupBox("تصویرهای گمشده")
        v2 = QVBoxLayout(g_miss)
        row = QHBoxLayout()
        self.miss_label = QLabel("—")
        self.btn_copy = NeuButton("📋 کپی فهرست فایل‌های مورد انتظار")
        self.btn_copy.setToolTip("نام فایل‌های مورد انتظار کپی می‌شود تا در پوشه عکس همان‌طور ذخیره کنید")
        self.btn_copy.clicked.connect(self._copy_missing)
        self.btn_view = NeuButton("👁 نمایش")
        self.btn_view.setToolTip("پنجره‌ی جدا: کالاهای با عکس (بندانگشتی) و بدون عکس")
        self.btn_view.clicked.connect(self._image_report)
        row.addWidget(self.miss_label, 1)
        row.addWidget(self.btn_view)
        row.addWidget(self.btn_copy)
        v2.addLayout(row)
        self.miss_table = QTableWidget(0, 3)
        self.miss_table.setHorizontalHeaderLabels(["نوع", "نام (کد/گروه)", "فایل مورد انتظار"])
        self.miss_table.verticalHeader().setVisible(False)
        self.miss_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.miss_table.setMinimumHeight(110)
        v2.addWidget(self.miss_table, 1)
        root.addWidget(g_miss, 1)
        root.addStretch(0)

        # بازیابی تنظیمات قبلی
        from catstudio.core.settings import load_settings
        s = load_settings()
        if s.get("cs_excel"):
            self.excel_edit.setText(s["cs_excel"])
        if s.get("cs_imgdir"):
            self.img_edit.setText(s["cs_imgdir"])
        if s.get("cs_mapping"):
            self.session.mapping = dict(s["cs_mapping"])

    # ------------------------------------------------------------- انتخاب
    def _pick_excel(self):
        path, _ = QFileDialog.getOpenFileName(self, "اکسل قیمت", self.excel_edit.text() or "",
                                              "اکسل (*.xlsx *.xlsm)")
        if not path:
            return
        self.excel_edit.setText(path)
        self._load_sheets()

    def _pick_imgdir(self):
        d = QFileDialog.getExistingDirectory(self, "پوشه تصاویر کالاها",
                                             self.img_edit.text() or "")
        if d:
            self.img_edit.setText(d)

    def _load_sheets(self):
        path = self.excel_edit.text().strip()
        if not path or not os.path.isfile(path):
            return
        try:
            sheets = excel_io.sheet_names(path)
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, "خطا", f"خواندن اکسل ممکن نشد:\n{e}")
            return
        self.sheet_combo.blockSignals(True)
        self.sheet_combo.clear()
        self.sheet_combo.addItems(sheets)
        from catstudio.core.settings import load_settings
        last = (load_settings().get("cs_sheet") or "")
        if last in sheets:
            self.sheet_combo.setCurrentText(last)
        self.sheet_combo.blockSignals(False)
        self._on_sheet(self.sheet_combo.currentText())

    def _on_sheet(self, _sheet: str):
        path = self.excel_edit.text().strip()
        if not path or not os.path.isfile(path):
            return
        try:
            self._headers, _ = excel_io.read_rows(path, self.sheet_combo.currentText())
        except Exception:  # noqa: BLE001 — شیت عوض نشده؛ صرف‌نظر
            return
        self._fill_mapping()

    def _fill_mapping(self):
        """کمبوهای ستون + حدس هوشمند هدر."""
        saved = dict(self.session.mapping)
        for i, (key, _label) in enumerate(FIELD_ROWS):
            cb = self.map_table.cellWidget(i, 1)
            cb.blockSignals(True)
            cb.clear()
            cb.addItem("—")
            cb.addItems([h for h in self._headers if h])
            pick = saved.get(key) or ""
            if not pick:
                hits = [h for h in self._headers
                        if any(__import__("re").search(p, h, __import__("re").IGNORECASE)
                               for p in GUESS.get(key, []))]
                pick = hits[0] if hits else ""
            if pick:
                j = cb.findText(pick)
                if j >= 0:
                    cb.setCurrentIndex(j)
            cb.blockSignals(False)

    def _collect_mapping(self) -> dict[str, str | None]:
        out: dict[str, str | None] = {}
        for i, (key, _label) in enumerate(FIELD_ROWS):
            cb = self.map_table.cellWidget(i, 1)
            val = cb.currentText() if cb else "—"
            out[key] = None if val == "—" else val
            if key in EXTRA_KEYS:
                e = self.map_table.cellWidget(i, 2)
                self.session.extra_labels[key] = (e.text().strip() if e else "") or key
        self.session.mapping = dict(out)
        return out

    # ------------------------------------------------------------- بارگذاری
    def _load(self):
        path = self.excel_edit.text().strip()
        img_dir = self.img_edit.text().strip()
        if not path or not os.path.isfile(path):
            QMessageBox.information(self, "داده", "ابتدا فایل اکسل را انتخاب کنید.")
            return
        mapping = self._collect_mapping()
        if not mapping.get("code"):
            QMessageBox.information(self, "داده", "ستون «کد کالا» نگاشت نشده است.")
            return
        try:
            data = excel_io.load_items(path, self.sheet_combo.currentText(),
                                       mapping, img_dir or None)
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, "خطا", f"بارگذاری ممکن نشد:\n{e}")
            return
        self.session.data = data
        from catstudio.core.settings import update_settings
        update_settings(cs_excel=path, cs_sheet=self.sheet_combo.currentText(),
                        cs_imgdir=img_dir, cs_mapping={k: (v or "") for k, v in mapping.items()})
        self.result_label.setText("✅ " + data.summary())
        self.warn_label.setText("\n".join("⚠ " + w for w in data.warnings) or "")
        self._fill_missing(data, img_dir)
        self.on_data_changed()

    def _fill_missing(self, data, img_dir: str):
        from catstudio.core.image_finder import _file_key, scan_images
        rows: list[tuple[str, str, str]] = []
        # کالاها
        if img_dir and os.path.isdir(img_dir):
            for it in data.items:
                if it.code not in data.image_map:
                    rows.append(("کالا", it.code, f"{it.code}.jpg"))
        elif img_dir:
            rows.append(("کالا", "—", f"پوشه پیدا نشد: {img_dir}"))
        # گروه‌ها (دو بُعد) از تنظیمات ساختار
        s = self.session.struct
        for dim_key, enabled, values, folder in (
                ("دسته‌بندی", s.dim1_enabled, data.dim1_values, s.dim1_image_dir),
                ("گروه‌بندی", s.dim2_enabled, data.dim2_values, s.dim2_image_dir)):
            if not enabled or not folder:
                continue
            files = scan_images(folder)
            have = set(files.keys())
            for v in values:
                if _file_key(v) not in have:
                    rows.append((f"تصویر {dim_key}", v, f"{v}.jpg"))
        self._missing_rows = rows
        self.miss_table.setRowCount(len(rows))
        for r, (kind, name, expected) in enumerate(rows):
            for c, val in enumerate((kind, name, expected)):
                it = QTableWidgetItem(val)
                it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.miss_table.setItem(r, c, it)
        self.miss_label.setText(f"تصویر گمشده: {len(rows)}"
                                if rows else "همه‌ی تصویرها پیدا شد ✅")

    def _image_report(self) -> None:
        """پنجره‌ی جدا: گزارش تصاویر کالاها (با عکس / بدون عکس)."""
        if not (self.session.data and self.session.data.items):
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.information(self, "گزارش تصاویر", "ابتدا اکسل را بارگذاری کنید.")
            return
        from catstudio.gui.image_report import product_report
        product_report(self.window(), self.session.data)

    def _copy_missing(self):
        rows = getattr(self, "_missing_rows", [])
        if not rows:
            return
        text = "\n".join(f"{name}\t{expected}" for _k, name, expected in rows)
        QGuiApplication.clipboard().setText(text)
        self.miss_label.setText("فهرست کپی شد 📋")
        QTimer.singleShot(2500, lambda: self.miss_label.setText(
            f"تصویر گمشده: {len(rows)}"))
