# -*- coding: utf-8 -*-
"""step_build — گام ۴ «پیش‌نمایش و ساخت»: گزارش کیفیت + ساخت نهایی PDF + اکسل."""

from __future__ import annotations

import os
from datetime import date

from PySide6.QtCore import Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QComboBox, QFileDialog, QFormLayout, QGroupBox,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QProgressBar, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from catstudio.core.quality import (LEVEL_ERROR, LEVEL_INFO, LEVEL_OK, LEVEL_WARN,
                                    quality_report, worst_level)
from catstudio.core.theme_engine import builtin_themes
from catstudio.gui.preview import (PdfPreviewPanel, PreviewThread,
                                   PdfPageThread, pixmaps_from_images,
                                   preview_session)
from catstudio.ui.softui import C_MUTED, NeuButton

_LV_STYLE = {
    LEVEL_OK: ("#1E8E5A", "✅"),
    LEVEL_INFO: ("#1B6FA8", "ℹ"),
    LEVEL_WARN: ("#A8721B", "⚠"),
    LEVEL_ERROR: ("#C0392B", "⛔"),
}


def _fa(n) -> str:
    return str(n).translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))


class BuildThread(QThread):
    """ساخت PDF در پس‌زمینه با پیشرفت صفحه‌به‌صفحه."""

    progress = Signal(int, int)
    ready = Signal(str, int, list)     # مسیر، تعداد صفحه، هشدارها
    failed = Signal(str)

    def __init__(self, session, theme, out_path: str, dpi: int, parent=None):
        super().__init__(parent)
        self.session = session
        self.theme = theme
        self.out_path = out_path
        self.dpi = dpi

    def run(self):
        try:
            from catstudio.core.renderer import build_pdf
            warnings, _ = build_pdf(self.session, self.theme, self.out_path,
                                    dpi=self.dpi, progress_cb=self.progress.emit)
            import pypdfium2 as pdfium
            doc = pdfium.PdfDocument(self.out_path)
            n = len(doc)
            doc.close()
            self.ready.emit(self.out_path, n, warnings)
        except Exception as e:  # noqa: BLE001 — خطا به کاربر نشان داده شود
            self.failed.emit(str(e))


class StepBuild(QWidget):
    name = "پیش‌نمایش و ساخت"

    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.setLayoutDirection(Qt.RightToLeft)
        self.session = session
        self._thread: BuildThread | None = None
        self._preview_thread: PreviewThread | None = None
        self._page_thread: PdfPageThread | None = None
        self._pending_page: int | None = None
        self.part_editor = None
        self._build_ui()

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)
        content = QHBoxLayout()
        content.setSpacing(12)

        preview_column = QVBoxLayout()
        preview_head = QHBoxLayout()
        preview_title = QLabel("پیش‌نمایش PDF")
        preview_title.setStyleSheet("font-weight:700;background:transparent;")
        self.preview_status = QLabel("")
        self.preview_status.setStyleSheet(
            f"color:{C_MUTED};background:transparent;")
        self.btn_preview = NeuButton("🔄 ساخت پیش‌نمایش کاتالوگ کامل")
        self.btn_preview.clicked.connect(self._refresh_preview)
        preview_head.addWidget(preview_title)
        preview_head.addWidget(self.preview_status, 1)
        preview_head.addWidget(self.btn_preview)
        self.btn_mouse_edit = NeuButton("طراحی تم / ویرایش با ماوس")
        self.btn_mouse_edit.clicked.connect(self.open_part_editor)
        preview_head.addWidget(self.btn_mouse_edit)
        preview_column.addLayout(preview_head)
        self.preview_panel = PdfPreviewPanel()
        self.preview_panel.pageRequested.connect(self._render_preview_page)
        self.preview_panel.show_message("پیش‌نمایش صفحات PDF اینجا نمایش داده می‌شود.")
        preview_column.addWidget(self.preview_panel, 1)
        content.addLayout(preview_column, 3)

        controls_column = QVBoxLayout()
        content.addLayout(controls_column, 2)

        # --------------------------------------------------- گزارش کیفیت
        gq = QGroupBox("🧪 گزارش کیفیت")
        vq = QVBoxLayout(gq)
        head = QHBoxLayout()
        self.q_summary = QLabel("برای بررسی، دکمه را بزنید")
        self.q_summary.setStyleSheet(f"color:{C_MUTED};background:transparent;")
        self.btn_qc = NeuButton("🧪 بررسی کیفیت")
        self.btn_qc.clicked.connect(self._run_qc)
        head.addWidget(self.q_summary, 1)
        head.addWidget(self.btn_qc)
        vq.addLayout(head)
        self.q_table = QTableWidget(0, 3)
        self.q_table.setHorizontalHeaderLabels(["وضعیت", "موضوع", "جزئیات"])
        self.q_table.verticalHeader().setVisible(False)
        self.q_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.q_table.setColumnWidth(0, 70)
        self.q_table.setColumnWidth(1, 190)
        self.q_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.q_table.setMinimumHeight(150)
        vq.addWidget(self.q_table, 1)
        controls_column.addWidget(gq, 1)

        # --------------------------------------------------- ساخت PDF
        gb = QGroupBox("🖨 ساخت PDF نهایی")
        fb = QFormLayout(gb)
        row = QHBoxLayout()
        self.e_out_dir = QLineEdit(self._default_dir())
        self.e_out_dir.setPlaceholderText("پوشه‌ی خروجی")
        b_dir = NeuButton("📂")
        b_dir.setFixedWidth(34)
        b_dir.clicked.connect(self._pick_dir)
        row.addWidget(self.e_out_dir, 1)
        row.addWidget(b_dir)
        fb.addRow("پوشه‌ی خروجی:", row)
        self.e_name = QLineEdit(f"catalog-{date.today():%Y-%m-%d}")
        self.e_name.setPlaceholderText("نام فایل (بدون پسوند)")
        fb.addRow("نام فایل:", self.e_name)
        self.cb_dpi = QComboBox()
        for d, label in ((150, "۱۵۰ (پیش‌نمایش سریع)"), (200, "۲۰۰"),
                         (300, "۳۰۰ (کیفیت چاپ)"), (600, "۶۰۰ (آرشیو)")):
            self.cb_dpi.addItem(label, d)
        self.cb_dpi.setCurrentIndex(2)
        fb.addRow("کیفیت:", self.cb_dpi)
        bar = QHBoxLayout()
        self.btn_build = NeuButton("🖨 ساخت PDF", accent=True)
        self.btn_build.clicked.connect(self._build)
        bar.addWidget(self.btn_build)
        self.btn_open_dir = NeuButton("📁 باز کردن پوشه")
        self.btn_open_dir.clicked.connect(self._open_dir)
        bar.addWidget(self.btn_open_dir)
        self.btn_open_pdf = NeuButton("📄 باز کردن PDF")
        self.btn_open_pdf.setEnabled(False)
        self.btn_open_pdf.clicked.connect(self._open_pdf)
        bar.addWidget(self.btn_open_pdf)
        bar.addStretch(1)
        fb.addRow("", bar)
        self.progress = QProgressBar()
        self.progress.setVisible(False)
        fb.addRow("", self.progress)
        self.build_status = QLabel("")
        self.build_status.setWordWrap(True)
        self.build_status.setStyleSheet(f"color:{C_MUTED};background:transparent;")
        fb.addRow("", self.build_status)
        controls_column.addWidget(gb)

        # --------------------------------------------------- خروجی اکسل
        ge = QGroupBox("📊 خروجی اکسل فهرست")
        fe = QFormLayout(ge)
        self.btn_xlsx = NeuButton("📊 ذخیره فهرست کالاها (اکسل)")
        self.btn_xlsx.clicked.connect(self._export_xlsx)
        self.xlsx_status = QLabel("")
        self.xlsx_status.setStyleSheet(f"color:{C_MUTED};background:transparent;")
        erow = QHBoxLayout()
        erow.addWidget(self.btn_xlsx)
        erow.addWidget(self.xlsx_status, 1)
        fe.addRow("", erow)
        controls_column.addWidget(ge)
        controls_column.addStretch(0)
        root.addLayout(content, 1)

    # ------------------------------------------------------------ کمکی‌ها
    def _default_dir(self) -> str:
        # کنار آخرین اکسل باز‌شده؛ اگر نبود، اسناد کاربر
        base = getattr(getattr(self.session, "data", None), "excel_file", "") or ""
        if base and os.path.isdir(os.path.dirname(base)):
            return os.path.dirname(base)
        docs = os.path.join(os.path.expanduser("~"), "Documents")
        return docs if os.path.isdir(docs) else os.path.expanduser("~")

    def _pick_dir(self):
        d = QFileDialog.getExistingDirectory(self, "پوشه‌ی خروجی",
                                             self.e_out_dir.text() or self._default_dir())
        if d:
            self.e_out_dir.setText(d)

    def _dpi(self) -> int:
        return int(self.cb_dpi.currentData() or 300)

    def refresh(self):
        if self.session.theme is None:
            self.session.theme = builtin_themes()[0]
        self._run_qc()
        if not self.preview_panel.gallery.count():
            self.preview_panel.show_message(
                "برای ساخت پیش‌نمایش کامل، دکمه‌ی بالای این بخش را بزنید.")

    def open_part_editor(self):
        if self.session.theme is None:
            self.session.theme = builtin_themes()[0]
        if not self.session.theme.editor_parts:
            self.preview_status.setText("این تم بخش قابل‌ویرایش اعلام نکرده است.")
            return
        if self.part_editor and self.part_editor.isVisible():
            self.part_editor.raise_()
            return
        from catstudio.gui.part_editor import PartEditor
        self.part_editor = PartEditor(self.session,self.session.theme,self)
        self.part_editor.pdfReady.connect(lambda _result:self._edited_layout())
        self.part_editor.show()

    def _edited_layout(self):
        self._run_qc()
        self._refresh_preview()

    def _refresh_preview(self):
        if self._page_thread and self._page_thread.isRunning():
            self.preview_status.setText("نمایش صفحه در حال آماده‌شدن است؛ دوباره تلاش کنید.")
            return
        if self._preview_thread and self._preview_thread.isRunning():
            self.preview_status.setText("پیش‌نمایش قبلی هنوز در حال ساخت است")
            return
        if self.session.theme is None:
            self.session.theme = builtin_themes()[0]
        try:
            preview, is_sample = preview_session(self.session)
        except Exception as exc:  # noqa: BLE001 — نمایش خطا به کاربر
            self.preview_status.setText(f"خطا: {exc}")
            self.preview_panel.show_message("ساخت پیش‌نمایش ناموفق بود.")
            return
        preview.theme = self.session.theme
        label = "نمونه" if is_sample else "داده‌ی شما"
        self.preview_status.setText(f"در حال ساخت پیش‌نمایش {label}…")
        self.btn_preview.setEnabled(False)
        page_labels = [f"صفحه {_fa(index + 1)}"
                       for index in range(len(preview.plan.pages))]
        self._preview_thread = PreviewThread(
            preview, self.session.theme, page_labels=page_labels,
            lazy_pages=True, parent=self)
        self._preview_thread.ready.connect(
            lambda total, images, warnings, labels, sample=is_sample:
            self._preview_ready(total, images, warnings, labels, sample))
        self._preview_thread.failed.connect(self._preview_failed)
        self._preview_thread.retrying.connect(self.preview_status.setText)
        self._preview_thread.finished.connect(
            lambda: self.btn_preview.setEnabled(True))
        self._preview_thread.start()

    def _preview_ready(self, total: int, images: list, warnings: list,
                       labels: list, is_sample: bool):
        if self._preview_thread and self._preview_thread.lazy_pages:
            self.preview_panel.set_lazy_pages(total, labels)
        else:
            self.preview_panel.set_pages(pixmaps_from_images(images), labels)
        notes = ["نمونه" if is_sample else "داده‌ی شما",
                 f"پیش‌نمایش کامل: {_fa(total)} صفحه"]
        if warnings:
            notes.append("⚠ " + "؛ ".join(warnings[:2]))
        self.preview_status.setText(" | ".join(notes))
        if self._preview_thread and self._preview_thread.lazy_pages and total:
            self._render_preview_page(0)

    def _render_preview_page(self, page_index: int):
        if not self._preview_thread or not self._preview_thread.pdf_path:
            return
        if self._page_thread and self._page_thread.isRunning():
            self._pending_page = page_index
            return
        self._pending_page = None
        self._page_thread = PdfPageThread(
            self._preview_thread.pdf_path, page_index, parent=self)
        self._page_thread.ready.connect(self._preview_page_ready)
        self._page_thread.failed.connect(self._preview_failed)
        self._page_thread.finished.connect(self._render_pending_page)
        self._page_thread.start()

    def _preview_page_ready(self, page_index: int, image):
        if page_index == self.preview_panel.gallery.currentRow():
            self.preview_panel.page_view.set_page(pixmaps_from_images([image])[0])

    def _render_pending_page(self):
        if self._pending_page is not None:
            page_index = self._pending_page
            self._pending_page = None
            self._render_preview_page(page_index)

    def _preview_failed(self, message: str):
        self.preview_panel.show_message("ساخت پیش‌نمایش ناموفق بود.")
        self.preview_status.setText(f"خطا در پیش‌نمایش: {message}")

    # ------------------------------------------------------------ کیفیت
    def _run_qc(self):
        from PySide6.QtGui import QBrush, QColor
        rows = quality_report(self.session)
        self.q_table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            color, icon = _LV_STYLE.get(r["level"], (C_MUTED, "•"))
            it0 = QTableWidgetItem(icon)
            it0.setForeground(QBrush(QColor(color)))
            it0.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            it1 = QTableWidgetItem(r["title"])
            it2 = QTableWidgetItem(r["detail"])
            self.q_table.setItem(i, 0, it0)
            self.q_table.setItem(i, 1, it1)
            self.q_table.setItem(i, 2, it2)
        lv = worst_level(rows)
        label, color = {"ok": ("همه‌چیز آماده است", "#1E8E5A"),
                        "info": ("آماده — چند نکته‌ی اطلاعی", "#1B6FA8"),
                        "warn": ("آماده — با هشدار؛ تصمیم با شما", "#A8721B"),
                        "error": ("ساخت مسدود است", "#C0392B")}[lv]
        self.q_summary.setText(f"{label} — {_fa(len(rows))} یافته")
        self.q_summary.setStyleSheet(f"color:{color};font-weight:700;"
                                     "background:transparent;")
        self._worst = lv

    # ------------------------------------------------------------ ساخت
    def _build(self):
        if getattr(self, "_worst", None) == LEVEL_ERROR or not (
                self.session.plan and self.session.plan.pages):
            self._run_qc()
            self.build_status.setText(
                "⛔ ابتدا ایراد قرمز گزارش کیفیت را برطرف کنید.")
            self.build_status.setStyleSheet("color:#C0392B;background:transparent;")
            return
        out = os.path.join(self.e_out_dir.text() or ".",
                           (self.e_name.text().strip() or "catalog") + ".pdf")
        self.btn_build.setEnabled(False)
        self.progress.setVisible(True)
        self.progress.setRange(0, len(self.session.plan.pages))
        self.progress.setValue(0)
        self.build_status.setText("در حال ساخت…")
        self._thread = BuildThread(self.session, self.session.theme,
                                   out, self._dpi())
        self._thread.progress.connect(lambda v, t: self.progress.setValue(v))
        self._thread.ready.connect(self._on_ready)
        self._thread.failed.connect(self._on_failed)
        self._thread.start()

    def _on_ready(self, path: str, n: int, warnings: list):
        self.btn_build.setEnabled(True)
        self.progress.setVisible(False)
        size_mb = os.path.getsize(path) / 1048576
        msg = (f"✅ ساخته شد: {path}\n"
               f"{_fa(n)} صفحه | {_fa(round(size_mb, 1))} مگابایت")
        if warnings:
            msg += "\n⚠ " + "؛ ".join(warnings[:3])
        self.build_status.setText(msg)
        self.build_status.setStyleSheet("color:#1E8E5A;background:transparent;")
        self.btn_open_pdf.setEnabled(True)
        self._last_pdf = path

    def _on_failed(self, msg: str):
        self.btn_build.setEnabled(True)
        self.progress.setVisible(False)
        self.build_status.setText(f"⛔ خطا در ساخت: {msg}")
        self.build_status.setStyleSheet("color:#C0392B;background:transparent;")

    def _open_dir(self):
        d = self.e_out_dir.text() or "."
        QDesktopServices.openUrl(QUrl.fromLocalFile(d))

    def _open_pdf(self):
        if getattr(self, "_last_pdf", None) and os.path.isfile(self._last_pdf):
            QDesktopServices.openUrl(QUrl.fromLocalFile(self._last_pdf))

    # ------------------------------------------------------------ اکسل
    def _export_xlsx(self):
        if not (self.session.data and self.session.data.items):
            self.xlsx_status.setText("ابتدا داده بارگذاری کنید.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "خروجی اکسل فهرست", os.path.join(
                self.e_out_dir.text() or self._default_dir(),
                (self.e_name.text().strip() or "catalog") + "-فهرست.xlsx"),
            "Excel (*.xlsx)")
        if not path:
            return
        from catstudio.core.excel_out import export_items_xlsx
        try:
            export_items_xlsx(self.session, path)
            self.xlsx_status.setText(f"✅ ذخیره شد: {path}")
        except Exception as e:  # noqa: BLE001
            self.xlsx_status.setText(f"⛔ خطا: {e}")
