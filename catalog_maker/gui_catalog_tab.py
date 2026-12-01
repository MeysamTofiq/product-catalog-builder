# -*- coding: utf-8 -*-
"""
gui_catalog_tab — تب «ساخت کاتالوگ».

ورودی‌ها (اکسل قیمت، پوشه عکس، خروجی قبلی)، نگاشت ستون‌ها، گزینه‌های ساخت،
پنجره‌ی خلاصه‌ی تم قبل از ساخت، ساخت در thread جدا با نوار پیشرفت و لاگ زنده.
تم فعال از تب «ساخت تم» (بسته‌ی تم) خوانده می‌شود.
"""

from __future__ import annotations

import os

from PySide6.QtCore import QObject, Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QFileDialog,
                               QFormLayout, QGroupBox, QHBoxLayout, QLabel,
                               QLineEdit, QMessageBox, QProgressBar, QPushButton,
                               QRadioButton, QPlainTextEdit, QVBoxLayout, QWidget)

from catalog_maker import data_loader
from catalog_maker.catalog_worker import BuildSignals
from catalog_maker.data_loader import FIELD_LABELS, guess_mapping
from catalog_maker.engine.migration import load_active_theme as load_active_theme_pkg
from catalog_maker.settings_store import load_settings, update_settings


class _LoadWorker(QObject):
    finished = Signal(object, list)   # CatalogData، warnings
    failed = Signal(str)

    def __init__(self, path, sheet, mapping, image_dir):
        super().__init__()
        self.args = (path, sheet, mapping, image_dir)

    def run(self):
        try:
            data = data_loader.load_items(*self.args)
            self.finished.emit(data, list(data.warnings))
        except Exception as e:  # noqa: BLE001
            self.failed.emit(str(e))


class CatalogTab(QWidget):
    def __init__(self, theme_tab=None, parent=None):
        super().__init__(parent)
        self.setLayoutDirection(Qt.RightToLeft)
        self.theme_tab = theme_tab
        self._headers: list[str] = []
        self._data = None
        self._build_thread = None
        self._build_worker = None
        self._last_pdf = None
        self._last_out_dir = None

        self.signals = BuildSignals()
        self.signals.log.connect(self._append_log)
        self.signals.progress.connect(self._on_progress)
        self.signals.done.connect(self._on_done)
        self.signals.error.connect(self._on_error)

        self._build_ui()
        self._restore_settings()

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        root = QVBoxLayout(self)

        # ---------------------------------------------------------- ورودی‌ها
        inputs = QGroupBox("ورودی‌ها")
        form = QFormLayout(inputs)
        self.excel_edit = self._path_row(form, "اکسل قیمت (.xlsx):", "file",
                                         "اکسل (*.xlsx *.xlsm)", self._on_excel_picked)
        self.images_edit = self._path_row(form, "پوشه تصاویر:", "dir", None, None)
        # تم فعال: از تب «ساخت تم» (بسته‌ی تم) — فایل جداگانه‌ای اینجا انتخاب نمی‌شود
        theme_row = QHBoxLayout()
        self.theme_label = QLabel("")
        self.theme_label.setStyleSheet("font-weight:bold;color:#1AA5BE;")
        theme_row.addWidget(self.theme_label, 1)
        form.addRow("تم فعال:", theme_row)
        self.out_edit = self._path_row(form, "پوشه خروجی:", "dir", None, None)
        self.prev_edit = self._path_row(form, "اکسل خروجی قبلی (اختیاری، برای «قیمت جدید»):",
                                        "file", "اکسل (*.xlsx)", None)
        root.addWidget(inputs)

        # --------------------------------------------- شیت و نگاشت ستون‌ها
        mapping_box = QGroupBox("شیت و نگاشت ستون‌ها")
        mf = QFormLayout(mapping_box)
        self.sheet_combo = QComboBox()
        self.sheet_combo.currentTextChanged.connect(self._on_sheet_changed)
        mf.addRow("شیت اکسل:", self.sheet_combo)
        self.field_combos: dict[str, QComboBox] = {}
        for key, label in FIELD_LABELS.items():
            combo = QComboBox()
            combo.addItem("— انتخاب نشده —", None)
            mf.addRow(label + ":", combo)
            self.field_combos[key] = combo
        load_btn = QPushButton("بارگذاری و بررسی ساختار")
        load_btn.clicked.connect(self._load_structure)
        mf.addRow("", load_btn)
        root.addWidget(mapping_box)

        self.summary_label = QLabel("ابتدا فایل اکسل را انتخاب و سپس «بارگذاری و بررسی ساختار» را بزنید.")
        self.summary_label.setWordWrap(True)
        self.summary_label.setStyleSheet("color:#1AA5BE;font-weight:bold;")
        root.addWidget(self.summary_label)

        # ---------------------------------------------------------- گزینه‌ها
        opts = QGroupBox("گزینه‌های ساخت")
        of = QFormLayout(opts)
        mode_row = QHBoxLayout()
        self.rb_both = QRadioButton("هر دو بخش")
        self.rb_a = QRadioButton("فقط الف (بر اساس خودرو)")
        self.rb_b = QRadioButton("فقط ب (بر اساس دسته)")
        self.rb_both.setChecked(True)
        grp = QButtonGroup(self)
        for rb in (self.rb_both, self.rb_a, self.rb_b):
            grp.addButton(rb)
            mode_row.addWidget(rb)
        of.addRow("ساختار کاتالوگ:", mode_row)
        self.cover_title_edit = QLineEdit()
        self.cover_subtitle_edit = QLineEdit()
        of.addRow("متن جلد:", self.cover_title_edit)
        of.addRow("زیرعنوان جلد:", self.cover_subtitle_edit)
        self.html_check = QCheckBox("تولید نسخه HTML تعاملی هم ذخیره شود")
        of.addRow("", self.html_check)
        root.addWidget(opts)

        # ------------------------------------------------------- ساخت/نوارها
        build_row = QHBoxLayout()
        self.build_btn = QPushButton("🚀 ساخت کاتالوگ")
        self.build_btn.setStyleSheet("font-weight:bold;padding:6px 18px;")
        self.build_btn.clicked.connect(self._start_build)
        self.cancel_btn = QPushButton("لغو")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self._cancel_build)
        self.open_pdf_btn = QPushButton("باز کردن PDF")
        self.open_pdf_btn.setEnabled(False)
        self.open_pdf_btn.clicked.connect(lambda: self._open_path(self._last_pdf))
        self.open_dir_btn = QPushButton("باز کردن پوشه خروجی")
        self.open_dir_btn.setEnabled(False)
        self.open_dir_btn.clicked.connect(lambda: self._open_path(self._last_out_dir))
        build_row.addWidget(self.build_btn)
        build_row.addWidget(self.cancel_btn)
        build_row.addWidget(self.open_pdf_btn)
        build_row.addWidget(self.open_dir_btn)
        build_row.addStretch(1)
        root.addLayout(build_row)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress_text = QLabel("")
        root.addWidget(self.progress)
        root.addWidget(self.progress_text)

        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumHeight(180)
        self.log_view.setPlaceholderText("لاگ عملیات اینجا نمایش داده می‌شود…")
        root.addWidget(self.log_view, 1)

    def _path_row(self, form: QFormLayout, label: str, kind: str, filt: str | None,
                  on_picked) -> QLineEdit:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        edit = QLineEdit()
        lay.addWidget(edit, 1)
        btn = QPushButton("انتخاب…")

        def browse():
            if kind == "dir":
                path = QFileDialog.getExistingDirectory(self, label, edit.text())
            else:
                path, _ = QFileDialog.getOpenFileName(self, label, edit.text(),
                                                      filt or "همه فایل‌ها (*)")
            if path:
                edit.setText(path)
                if on_picked:
                    on_picked(path)
        btn.clicked.connect(browse)
        lay.addWidget(btn)
        form.addRow(label, w)
        return edit

    # ------------------------------------------------------------ نگاشت ستون
    def _on_excel_picked(self, path: str):
        try:
            names = data_loader.sheet_names(path)
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, "خطا", str(e))
            return
        self.sheet_combo.blockSignals(True)
        self.sheet_combo.clear()
        self.sheet_combo.addItems(names)
        self.sheet_combo.blockSignals(False)
        if names:
            self._on_sheet_changed(names[0])

    def _on_sheet_changed(self, sheet: str):
        path = self.excel_edit.text().strip()
        if not path or not sheet:
            return
        try:
            self._headers = data_loader.read_headers(path, sheet)
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, "خطا", str(e))
            return
        mapping = guess_mapping(self._headers)
        for key, combo in self.field_combos.items():
            combo.blockSignals(True)
            combo.clear()
            combo.addItem("— انتخاب نشده —", None)
            for h in self._headers:
                if h:
                    combo.addItem(h, h)
            guess = mapping.get(key)
            idx = max(0, combo.findData(guess))
            combo.setCurrentIndex(idx)
            combo.blockSignals(False)

    def _current_mapping(self) -> dict:
        return {k: combo.currentData() for k, combo in self.field_combos.items()}

    # ------------------------------------------------- بارگذاری ساختار داده
    def _load_structure(self):
        path = self.excel_edit.text().strip()
        if not path or not os.path.isfile(path):
            QMessageBox.warning(self, "فایل اکسل", "ابتدا فایل اکسل قیمت را انتخاب کنید.")
            return
        sheet = self.sheet_combo.currentText().strip()
        if not sheet:
            QMessageBox.warning(self, "شیت", "شیت اکسل را انتخاب کنید.")
            return
        mapping = self._current_mapping()
        if not mapping.get("code"):
            QMessageBox.warning(self, "نگاشت ستون‌ها",
                                "ستون «کد کالا» نگاشت نشده است؛ آن را از فهرست انتخاب کنید.")
            return
        image_dir = self.images_edit.text().strip() or None
        self._append_log("در حال خواندن اکسل…")
        self._thread = QThread(self)
        self._load_worker = _LoadWorker(path, sheet, mapping, image_dir)
        self._load_worker.moveToThread(self._thread)
        self._thread.started.connect(self._load_worker.run)
        self._load_worker.finished.connect(self._on_data_loaded)
        self._load_worker.failed.connect(lambda msg: (self._append_log("❌ " + msg),
                                                      QMessageBox.critical(self, "خطا", msg)))
        self._thread.start()
        self._thread.finished.connect(lambda: self._thread.deleteLater())

    def _inputs_key(self) -> tuple:
        """اثر انگشت ورودی‌ها برای تشخیص تغییر بعد از آخرین بارگذاری."""
        return (self.excel_edit.text().strip(), self.sheet_combo.currentText().strip(),
                self.images_edit.text().strip(), tuple(sorted((self._current_mapping() or {}).items())))

    def _confirm_theme_summary(self, summary: dict, mode: str) -> bool:
        """پنجره‌ی خلاصه‌ی تم (فاز ۱ بند ۹) — تأیید یا لغو ساخت."""
        from catalog_maker.engine.render import check_template_syntax
        issues = check_template_syntax(self._active_pkg)
        rows_cols = f"{summary['rows']} سطر × {summary['cols']} ستون"
        text = (f"<b>تم فعال:</b> {summary['name']}" +
                (f" <span style='color:#888;'>(بر پایه‌ی {summary['parent']})</span>"
                 if summary['parent'] else "") +
                f"<br><b>قالب:</b> {summary['template']} | <b>شبکه:</b> {rows_cols} | "
                f"<b>کاغذ:</b> {summary['page_size']}<br>"
                f"<b>فونت:</b> {summary['font']} | کلیدهای تنظیم‌شده: {summary['values_count']}")
        if summary.get("sky_ok"):
            text += "<br><span style='color:#0FA37F;'>✔ عکس آسمان برای صفحات ورودی پیدا شد</span>"
        else:
            text += "<br><span style='color:#B03A2E;'>⚠ عکس آسمان (SKY.jpg) پیدا نشد؛ "
            "صفحه‌ی ورودی با گرادیان ساخته می‌شود</span>"
        if not summary.get("car_logo_dir"):
            text += "<br><span style='color:#888;'>پوشه‌ی لوگوی خودروها تنظیم نشده؛ "
            "کارت‌های «انتخاب خودرو» بدون لوگو می‌شوند</span>"
        err_issues = [i for i in issues if i.get("level") == "error"]
        if err_issues:
            text += ("<br><span style='color:#B03A2E;'><b>⚠ ایراد تم:</b></span><br>" +
                     "<br>".join(f"• {i['file']}: {i['message']}" for i in err_issues[:6]))
        box = QMessageBox(self)
        box.setWindowTitle("خلاصه‌ی تم — تأیید ساخت")
        box.setLayoutDirection(Qt.RightToLeft)
        box.setText(text)
        box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        box.button(QMessageBox.Yes).setText("ساخت کاتالوگ")
        box.button(QMessageBox.No).setText("انصراف")
        return box.exec() == QMessageBox.Yes

    def _on_data_loaded(self, data, warnings):
        self._data = data
        self._loaded_key = self._inputs_key()   # ورودی‌های لحظه‌ی بارگذاری
        for w in warnings:
            self._append_log("هشدار: " + w)
        self.summary_label.setText("✔ " + data.summary())
        self._append_log("ساختار تشخیص‌داده‌شده: " + data.summary())
        self._append_log(f"تصاویر پیدا شده: {len(data.image_map)} | بدون عکس: {len(data.missing_images)}")
        if data.missing_images:
            self._append_log(f"نمونه کالای بدون عکس: {', '.join(data.missing_images[:8])}"
                             + (" و …" if len(data.missing_images) > 8 else ""))
        # ذخیره تنظیمات
        self._save_settings()
        # اگر این بارگذاری برای به‌روزرسانی خودکار قبل از ساخت بود، ساخت را ادامه بده
        if getattr(self, "_auto_build_after_load", False):
            self._auto_build_after_load = False
            QTimer.singleShot(0, self._start_build)

    # ------------------------------------------------------------- ساخت
    def _start_build(self):
        if self._build_thread is not None and self._build_thread.isRunning():
            return
        if self._data is None:
            QMessageBox.warning(self, "بارگذاری داده",
                                "ابتدا «بارگذاری و بررسی ساختار» را بزنید تا داده اکسل خوانده شود.")
            return
        # اگر اکسل/شیت/پوشه تصاویر/نگاشت بعد از آخرین بارگذاری عوض شده،
        # اول دوباره ساختار خوانده شود (وگرنه عکس‌ها/داده‌های قدیمی در ساخت می‌رود)
        if self._inputs_key() != getattr(self, "_loaded_key", None) \
                and not getattr(self, "_auto_build_after_load", False):
            reply = QMessageBox.question(
                self, "ورودی‌ها تغییر کرده",
                "اکسل، شیت، پوشه تصاویر یا نگاشت ستون‌ها بعد از آخرین بارگذاری تغییر کرده است.\n"
                "برای اینکه تصاویر و داده‌های جدید در ساخت استفاده شوند، ابتدا دوباره خوانده می‌شود.\n\n"
                "بارگذاری دوباره و ادامه ساخت؟",
                QMessageBox.Yes | QMessageBox.No)
            if reply != QMessageBox.Yes:
                self._append_log("⚠ ساخت متوقف شد؛ ابتدا «بارگذاری و بررسی ساختار» را بزنید.")
                return
            self._auto_build_after_load = True
            self._load_structure()
            return
        # تم فعال را تازه بخوان (اگر کاربر در تب تم عوضش کرده باشد)
        try:
            from catalog_maker import engine as _engine
            from catalog_maker.engine.packages import ThemeError
            pkg, vals = _engine.load_active_theme()
            self._active_pkg = pkg
        except ThemeError as e:
            QMessageBox.critical(self, "تم فعال", str(e))
            return
        mode = "both"
        if self.rb_a.isChecked():
            mode = "A"
        elif self.rb_b.isChecked():
            mode = "B"

        # ---------- پنجره‌ی خلاصه‌ی تم قبل از ساخت (فاز ۱ بند ۹)
        summary = _engine.theme_summary(pkg, vals)
        if not self._confirm_theme_summary(summary, mode):
            self._append_log("ساخت لغو شد (پنجره‌ی خلاصه‌ی تم).")
            return

        paths = dict(
            excel=self.excel_edit.text().strip(),
            images_dir=self.images_edit.text().strip(),
            out_dir=self.out_edit.text().strip(),
            prev_output=self.prev_edit.text().strip() or None,
        )
        options = dict(
            sheet=self.sheet_combo.currentText().strip(),
            mapping=self._current_mapping(),
            mode=mode,
            cover_title=self.cover_title_edit.text().strip() or None,
            cover_subtitle=self.cover_subtitle_edit.text().strip() or None,
            make_html=self.html_check.isChecked(),
        )
        self._save_settings()
        self.log_view.clear()
        self.progress.setValue(0)
        self.build_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self._append_log("شروع ساخت کاتالوگ…")

        from catalog_maker.catalog_worker import CatalogBuilder, build_in_background
        self._build_worker = CatalogBuilder(paths, options, self.signals,
                                            theme_package=self._active_pkg,
                                            theme_values=vals)
        self._build_thread = build_in_background(paths, options, self.signals,
                                                 theme_package=self._active_pkg,
                                                 theme_values=vals)

    def _cancel_build(self):
        if self._build_worker is not None and hasattr(self._build_worker, "builder"):
            self._build_worker.cancel()
            self._append_log("…درخواست لغو ثبت شد")

    def _on_progress(self, value: int, total: int, msg: str):
        self.progress.setRange(0, total)
        self.progress.setValue(value)
        self.progress_text.setText(msg)

    def _on_done(self, result: dict):
        self.build_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        if result.get("cancelled"):
            self.progress_text.setText("لغو شد.")
            return
        if result.get("error"):
            self.progress_text.setText("ساخت با خطا متوقف شد.")
            return
        self._last_pdf = result.get("pdf")
        self._last_out_dir = os.path.dirname(self._last_pdf) if self._last_pdf else None
        self.open_pdf_btn.setEnabled(bool(self._last_pdf))
        self.open_dir_btn.setEnabled(bool(self._last_out_dir))
        self.progress.setValue(100)
        self.progress_text.setText("کاتالوگ با موفقیت ساخته شد ✔")
        self._append_log("🎉 ساخت کامل شد.")

    def _on_error(self, msg: str):
        self.build_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self.progress_text.setText("خطا!")
        self._append_log("❌ " + msg)

    # ------------------------------------------------------------ ابزارها
    def shutdown(self):
        """توقف امن ساخت هنگام بستن برنامه."""
        if self._build_worker is not None:
            self._build_worker.cancel()
        t = self._build_thread
        if t is not None and t.is_alive():
            t.join(15.0)  # تا پایان مرحله‌ی جاری (لغو در مرزهای مرحله اعمال می‌شود)

    def _open_path(self, path: str):
        if not path or not os.path.exists(path):
            return
        if os.path.isdir(path):
            os.startfile(path)
        else:
            os.startfile(path)

    def _append_log(self, msg: str):
        self.log_view.appendPlainText(msg)

    # ------------------------------------------------------ تنظیمات ذخیره
    def _save_settings(self):
        update_settings(
            excel_file=self.excel_edit.text().strip(),
            images_dir=self.images_edit.text().strip(),
            output_dir=self.out_edit.text().strip(),
            prev_output=self.prev_edit.text().strip(),
            mode="both" if self.rb_both.isChecked() else ("A" if self.rb_a.isChecked() else "B"),
            cover_title=self.cover_title_edit.text().strip(),
            cover_subtitle=self.cover_subtitle_edit.text().strip(),
            make_html=self.html_check.isChecked(),
            mapping=self._current_mapping(),
        )

    def _restore_settings(self):
        s = load_settings()
        self.excel_edit.setText(s.get("excel_file", ""))
        self.images_edit.setText(s.get("images_dir", ""))
        # نام تم فعال برای نمایش (تنظیم در تب تم)
        try:
            pkg = load_active_theme_pkg()
            self.theme_label.setText(f"{pkg.fa_name} (شناسه: {pkg.id})")
        except Exception:  # noqa: BLE001
            self.theme_label.setText("— تنظیم نشده (از تب «ساخت تم» فعال کنید) —")
        self.out_edit.setText(s.get("output_dir", ""))
        self.prev_edit.setText(s.get("prev_output", ""))
        self.cover_title_edit.setText(s.get("cover_title", ""))
        self.cover_subtitle_edit.setText(s.get("cover_subtitle", ""))
        self.html_check.setChecked(bool(s.get("make_html", False)))
        mode = s.get("mode", "both")
        {"both": self.rb_both, "A": self.rb_a, "B": self.rb_b}.get(mode, self.rb_both).setChecked(True)
        saved_mapping = s.get("mapping", {})
        if self.excel_edit.text() and os.path.isfile(self.excel_edit.text()):
            self._on_excel_picked(self.excel_edit.text())
            # بازگرداندن نگاشت ذخیره‌شده در صورت وجود ستون‌ها
            for key, combo in self.field_combos.items():
                val = saved_mapping.get(key)
                if val:
                    idx = combo.findData(val)
                    if idx >= 0:
                        combo.setCurrentIndex(idx)
