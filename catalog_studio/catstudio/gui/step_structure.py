# -*- coding: utf-8 -*-
"""step_structure — گام ۲ «ساختار»: دو بُعد، ادغام، صفحه‌های ثابت، تنظیمات پروژه،
هندسه‌ی کارت و درخت برنامه‌ی صفحه (به‌روزرسانی زنده، بدون رندر)."""

from __future__ import annotations

import os

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFormLayout,
                               QGridLayout,
                               QGroupBox, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QMessageBox, QDoubleSpinBox,
                               QSpinBox, QSplitter, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout, QWidget)

from catstudio.core.structure import build_page_plan, merged_subgroup_report
from catstudio.core.overrides import (Overrides, load as load_ov,
                                       save as save_ov, sort_blocks)
_OVERRIDES_PATH = os.path.abspath(os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "overrides.json"))
from catstudio.core.textutils import to_persian_digits
from catstudio.ui.softui import C_MUTED, C_PRIMARY_DARK, NeuButton

PAPERS = {"A4": (210.0, 297.0), "A5": (148.0, 210.0)}


class StructureStep(QWidget):
    """گام ۲ — ساختار کاتالوگ و برنامه‌ی صفحه."""

    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.setLayoutDirection(Qt.RightToLeft)
        self.session = session
        if os.environ.get("CATSTUDIO_NO_AUTOSAVE") != "1":
            from catstudio.core.settings import load_settings
            saved_regions = load_settings().get("cs_page_regions",{})
            if isinstance(saved_regions,dict):
                for name in ("page_header_h","page_footer_h"):
                    value = saved_regions.get(name)
                    if isinstance(value,(int,float)) and not isinstance(value,bool) and 0<=value<=70:
                        setattr(session.geom,name,value)
        self._loading = False
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(300)
        self._debounce.timeout.connect(self._rebuild_plan)
        self._build_ui()

    # ------------------------------------------------------------- UI
    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)
        root.addWidget(split, 1)

        # -------------------------------------------------- ستون راست: تنظیم‌ها
        # داخل ScrollArea تا در ارتفاع کم هم بدون برخورد دیده شود
        from PySide6.QtWidgets import QScrollArea
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setMinimumWidth(418)          # اسپلیتر هرگز این ستون را له نمی‌کند
        left = QWidget()
        # کمتر از ناحیه‌ی دید اسکرول (با اسکرول‌بار) تا هیچ لبه‌ای بریده نشود
        left.setMinimumWidth(370)
        scroll.setWidget(left)
        lv = QVBoxLayout(left)
        lv.setContentsMargins(4, 4, 10, 4)
        lv.setSpacing(8)

        # --- بُعد ۱
        g1 = QGroupBox("بُعد ۱ (بخش اول کاتالوگ)")
        f1 = QFormLayout(g1)
        self.cb_dim1 = QCheckBox("فعال")
        self.cb_dim1.setChecked(True)
        self.cb_dim1.toggled.connect(self._changed)
        f1.addRow(self.cb_dim1)
        self.e_dim1_title = QLineEdit(self.session.struct.dim1_title)
        self.e_dim1_title.setPlaceholderText("نام نمایشی بُعد (مثلاً: برند)")
        self.e_dim1_title.textChanged.connect(self._changed)
        f1.addRow("نام بُعد:", self.e_dim1_title)
        self.cb_two = QCheckBox("دو سطح (مثلاً برند ← نوع محصول)")
        self.cb_two.setChecked(False)
        self.cb_two.toggled.connect(self._changed)
        f1.addRow(self.cb_two)
        self.e_l1 = QLineEdit()
        self.e_l1.setPlaceholderText("نام نمایشی سطح ۱")
        self.e_l1.textChanged.connect(self._changed)
        f1.addRow("نام سطح ۱:", self.e_l1)
        self.e_l2 = QLineEdit()
        self.e_l2.setPlaceholderText("نام نمایشی سطح ۲")
        self.e_l2.textChanged.connect(self._changed)
        f1.addRow("نام سطح ۲:", self.e_l2)
        row = QHBoxLayout()
        self.e_dim1_dir = QLineEdit()
        self.e_dim1_dir.setPlaceholderText("پوشه تصویر گروه‌ها (نام فایل = نام مقدار)")
        self.e_dim1_dir.textChanged.connect(self._changed_soft)
        b1 = NeuButton("📂")
        b1.setFixedWidth(34)
        b1.clicked.connect(lambda: self._pick_dir(self.e_dim1_dir))
        btn_r1 = NeuButton("👁 نمایش")
        btn_r1.clicked.connect(lambda: self._dim_report(1))
        row.addWidget(self.e_dim1_dir, 1)
        row.addWidget(b1)
        row.addWidget(btn_r1)
        f1.addRow("تصویر گروه‌ها:", row)
        self.cb_dim1_index = QCheckBox("صفحه‌ی کاشی انتخاب بخش")
        self.cb_dim1_index.setChecked(True)
        self.cb_dim1_index.toggled.connect(self._changed)
        f1.addRow("", self.cb_dim1_index)
        self.lbl_miss1 = QLabel("عکس گمشده گروه: —")
        self.lbl_miss1.setStyleSheet(f"color:{C_MUTED};background:transparent;")
        f1.addRow("", self.lbl_miss1)
        lv.addWidget(g1)

        # --- بُعد ۲
        g2 = QGroupBox("بُعد ۲ (بخش دوم کاتالوگ — کالا می‌تواند در چند گروه باشد)")
        f2 = QFormLayout(g2)
        self.cb_dim2 = QCheckBox("فعال")
        self.cb_dim2.toggled.connect(self._changed)
        f2.addRow(self.cb_dim2)
        self.e_dim2_title = QLineEdit(self.session.struct.dim2_title)
        self.e_dim2_title.setPlaceholderText("نام نمایشی بُعد (مثلاً: کاربرد)")
        self.e_dim2_title.textChanged.connect(self._changed)
        f2.addRow("نام بُعد:", self.e_dim2_title)
        row = QHBoxLayout()
        self.e_dim2_dir = QLineEdit()
        self.e_dim2_dir.setPlaceholderText("پوشه تصویر گروه‌ها")
        self.e_dim2_dir.textChanged.connect(self._changed_soft)
        b2 = NeuButton("📂")
        b2.setFixedWidth(34)
        b2.clicked.connect(lambda: self._pick_dir(self.e_dim2_dir))
        btn_r2 = NeuButton("👁 نمایش")
        btn_r2.clicked.connect(lambda: self._dim_report(2))
        row.addWidget(self.e_dim2_dir, 1)
        row.addWidget(b2)
        row.addWidget(btn_r2)
        f2.addRow("تصویر گروه‌ها:", row)
        self.cb_dim2_index = QCheckBox("صفحه‌ی کاشی انتخاب بخش")
        self.cb_dim2_index.setChecked(True)
        self.cb_dim2_index.toggled.connect(self._changed)
        f2.addRow("", self.cb_dim2_index)
        self.lbl_miss2 = QLabel("عکس گمشده گروه: —")
        self.lbl_miss2.setStyleSheet(f"color:{C_MUTED};background:transparent;")
        f2.addRow("", self.lbl_miss2)
        lv.addWidget(g2)

        # --- ادغام
        g3 = QGroupBox("آستانه‌ی ادغام (زیرگروه‌های کم‌کالا در بلوک مشترک)")
        f3 = QFormLayout(g3)
        self.sp_merge = QSpinBox()
        self.sp_merge.setRange(1, 500)
        self.sp_merge.setValue(self.session.struct.merge_threshold)
        self.sp_merge.valueChanged.connect(self._changed)
        f3.addRow("آستانه‌ی ادغام (n):", self.sp_merge)
        self.merge_list = QListWidget()
        self.merge_list.setMaximumHeight(90)
        f3.addRow("ادغام‌شده‌ها:", self.merge_list)
        lv.addWidget(g3)

        # --- صفحه‌های ثابت
        g4 = QGroupBox("صفحه‌های ثابت")
        f4 = QFormLayout(g4)
        self.cb_cover = QCheckBox("جلد (طراحی تم)")
        self.cb_cover.setChecked(True)
        self.cb_cover.toggled.connect(self._changed)
        f4.addRow(self.cb_cover)
        row = QHBoxLayout()
        self.static_list = QListWidget()
        self.static_list.setMaximumHeight(70)
        self.btn_add_static = NeuButton("+ تصویر تمام‌صفحه")
        self.btn_add_static.clicked.connect(self._add_static)
        self.btn_del_static = NeuButton("−")
        self.btn_del_static.setFixedWidth(34)
        self.btn_del_static.clicked.connect(self._del_static)
        row.addWidget(self.static_list, 1)
        vbtn = QVBoxLayout()
        vbtn.addWidget(self.btn_add_static)
        vbtn.addWidget(self.btn_del_static)
        row.addLayout(vbtn)
        f4.addRow("تصویرهای ثابت:", row)
        self.cb_static_fit = QComboBox()
        self.cb_static_fit.addItem("نمایش کامل (contain)", "contain")
        self.cb_static_fit.addItem("پرکردن صفحه (cover)", "cover")
        self.cb_static_fit.currentIndexChanged.connect(self._changed)
        f4.addRow("جای‌گیری تصویر:", self.cb_static_fit)
        self.cb_back = QCheckBox("پشت جلد")
        self.cb_back.toggled.connect(self._changed)
        f4.addRow(self.cb_back)
        lv.addWidget(g4)

        # --- تنظیمات پروژه
        g5 = QGroupBox("تنظیمات پروژه (نه تم)")
        f5 = QFormLayout(g5)
        self.cb_rtl = QComboBox()
        self.cb_rtl.addItem("راست‌به‌چپ (فارسی)", True)
        self.cb_rtl.addItem("چپ‌به‌راست (لاتین)", False)
        self.cb_rtl.currentIndexChanged.connect(self._changed)
        f5.addRow("جهت:", self.cb_rtl)
        self.cb_digits = QComboBox()
        self.cb_digits.addItem("ارقام فارسی (۱۲۳)", True)
        self.cb_digits.addItem("ارقام لاتین (123)", False)
        self.cb_digits.currentIndexChanged.connect(self._changed)
        f5.addRow("ارقام:", self.cb_digits)
        self.e_currency = QLineEdit("تومان")
        self.e_currency.textChanged.connect(self._changed_soft)
        f5.addRow("نماد پول:", self.e_currency)
        self.cb_cur_pos = QComboBox()
        self.cb_cur_pos.addItem("بعد از عدد", "after")
        self.cb_cur_pos.addItem("قبل از عدد", "before")
        self.cb_cur_pos.currentIndexChanged.connect(self._changed)
        f5.addRow("محل نماد:", self.cb_cur_pos)
        self.cb_paper = QComboBox()
        self.cb_paper.addItem("A4 (۲۱۰×۲۹۷)", "A4")
        self.cb_paper.addItem("A5 (۱۴۸×۲۱۰)", "A5")
        self.cb_paper.addItem("دلخواه", "custom")
        self.cb_paper.currentIndexChanged.connect(self._on_paper)
        f5.addRow("کاغذ:", self.cb_paper)
        gsize = QHBoxLayout()
        self.sp_pw = QDoubleSpinBox()
        self.sp_ph = QDoubleSpinBox()
        for sp in (self.sp_pw, self.sp_ph):
            sp.setRange(50, 800)
            sp.setSuffix(" mm")
            sp.valueChanged.connect(self._changed_soft)
        gsize.addWidget(QLabel("عرض:"))
        gsize.addWidget(self.sp_pw)
        gsize.addWidget(QLabel("ارتفاع:"))
        gsize.addWidget(self.sp_ph)
        f5.addRow("", gsize)
        self.sp_mt = QDoubleSpinBox()
        self.sp_mb = QDoubleSpinBox()
        self.sp_ml = QDoubleSpinBox()
        self.sp_mr = QDoubleSpinBox()
        marg = QGridLayout()
        marg.setHorizontalSpacing(6)
        marg.setVerticalSpacing(3)
        for i, (name, sp) in enumerate((("بالا", self.sp_mt), ("پایین", self.sp_mb),
                                        ("چپ", self.sp_ml), ("راست", self.sp_mr))):
            sp.setRange(0, 60)
            sp.setValue(12.0)
            sp.setSuffix(" mm")
            sp.valueChanged.connect(self._changed_soft)
            marg.addWidget(QLabel(name), i // 2, (i % 2) * 2)
            marg.addWidget(sp, i // 2, (i % 2) * 2 + 1)
        f5.addRow("حاشیه‌ها:", marg)
        lv.addWidget(g5)

        # --- هندسه‌ی کارت
        g6 = QGroupBox("هندسه‌ی کارت (موتور — یکسان در همه‌ی تم‌ها)")
        f6 = QFormLayout(g6)
        self.sp_cols = QSpinBox()
        self.sp_cols.setRange(1, 12)
        self.sp_cols.setValue(4)
        self.sp_cols.valueChanged.connect(self._changed)
        f6.addRow("تعداد ستون:", self.sp_cols)
        self.sp_cardh = QDoubleSpinBox()
        self.sp_cardh.setRange(15, 250)
        self.sp_cardh.setValue(52.0)
        self.sp_cardh.setSuffix(" mm")
        self.sp_cardh.valueChanged.connect(self._changed)
        f6.addRow("ارتفاع کارت (ثابت):", self.sp_cardh)
        gaps = QHBoxLayout()
        self.sp_gx = QDoubleSpinBox()
        self.sp_gy = QDoubleSpinBox()
        for sp in (self.sp_gx, self.sp_gy):
            sp.setRange(0, 40)
            sp.setValue(3.0)
            sp.setSuffix(" mm")
            sp.valueChanged.connect(self._changed)
        gaps.addWidget(QLabel("افقی:"))
        gaps.addWidget(self.sp_gx)
        gaps.addWidget(QLabel("عمودی:"))
        gaps.addWidget(self.sp_gy)
        f6.addRow("فاصله‌ها:", gaps)
        self.sp_headh = QDoubleSpinBox()
        self.sp_headh.setRange(4, 40)
        self.sp_headh.setValue(9.0)
        self.sp_headh.setSuffix(" mm")
        self.sp_headh.valueChanged.connect(self._changed)
        f6.addRow("ارتفاع سرگروه:", self.sp_headh)
        self.sp_page_header = QDoubleSpinBox()
        self.sp_page_footer = QDoubleSpinBox()
        for label, widget in (("ارتفاع سربرگ صفحه:", self.sp_page_header),
                              ("ارتفاع پابرگ صفحه:", self.sp_page_footer)):
            widget.setRange(0, 70)
            widget.setSuffix(" mm")
            widget.setToolTip("فضای رزروشده از محل محصولات کم می‌شود؛ انتخاب تم این عدد را تغییر نمی‌دهد.")
            widget.valueChanged.connect(self._changed)
            f6.addRow(label, widget)
        intro = QCheckBox("آغاز دسته‌بندی — در زیرمرحله‌ی ۳٫۶ـ۴ فعال می‌شود")
        intro.setEnabled(False)
        f6.addRow(intro)
        self.cb_fill = QComboBox()
        self.cb_fill.addItem("بالا‌چین", "top")
        self.cb_fill.addItem("پخش بین ردیف‌ها (فقط فاصله‌ها)", "spread")
        self.cb_fill.currentIndexChanged.connect(self._changed)
        f6.addRow("فضای باقی‌مانده:", self.cb_fill)
        info = QLabel("")
        info.setStyleSheet(f"color:{C_PRIMARY_DARK};background:transparent;")
        self.lbl_geom = info
        f6.addRow("", info)
        fitrow = QHBoxLayout()
        self.sp_fit = QSpinBox()
        self.sp_fit.setRange(1, 20)
        self.sp_fit.setValue(3)
        self.btn_fit = NeuButton("📐 جا بده N سطر")
        self.btn_fit.setToolTip("ارتفاع کارت را یک‌بار برای N سطر حساب و ذخیره می‌کند (عدد ثابت می‌شود)")
        self.btn_fit.clicked.connect(self._fit_rows)
        fitrow.addWidget(QLabel("N سطر:"))
        fitrow.addWidget(self.sp_fit)
        fitrow.addWidget(self.btn_fit)
        fitrow.addStretch(1)
        f6.addRow("", fitrow)
        lv.addWidget(g6)
        lv.addStretch(1)
        # فیلدها حداقل عرض کوچک → برچسب‌ها در عرض کم هم کامل دیده شوند
        from PySide6.QtWidgets import QLineEdit as _LE, QSpinBox as _SP
        from PySide6.QtWidgets import QDoubleSpinBox as _DS, QComboBox as _CB
        for _w in left.findChildren(_LE) + left.findChildren(_SP) \
                + left.findChildren(_DS) + left.findChildren(_CB):
            _w.setMinimumWidth(64)
        # اسکرول به اسپلیتر (تنظیم‌ها در کانتینر اسکرول)
        split.addWidget(scroll)

        # -------------------------------------------------- ستون چپ: درخت
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.addWidget(QLabel("برنامه‌ی صفحه (با هر تغییر فوراً به‌روز می‌شود)"))
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["بخش / بلوک", "کالا", "صفحه"])
        self.tree.setColumnWidth(0, 260)
        self.tree.setSelectionMode(QTreeWidget.SelectionMode.SingleSelection)
        rv.addWidget(self.tree, 1)
        # ------------------------------------------------ ویرایش دستی
        edit_row = QHBoxLayout()
        edit_row.setSpacing(6)
        self.btn_rename = NeuButton("✏ عنوان…")
        self.btn_rename.setToolTip("تغییر دستی عنوان سرگروه این بلوک")
        self.btn_rename.clicked.connect(self._ov_rename)
        self.btn_up = NeuButton("⬆")
        self.btn_up.setFixedWidth(34)
        self.btn_up.setToolTip("انتقال بلوک یک پله بالا در ترتیب")
        self.btn_up.clicked.connect(lambda: self._ov_move(-1))
        self.btn_down = NeuButton("⬇")
        self.btn_down.setFixedWidth(34)
        self.btn_down.setToolTip("انتقال بلوک یک پله پایین در ترتیب")
        self.btn_down.clicked.connect(lambda: self._ov_move(+1))
        self.btn_exclude = NeuButton("🚫 بلوک")
        self.btn_exclude.setToolTip("این بلوک از خروجی حذف می‌شود (قابل بازگرداندن)")
        self.btn_exclude.clicked.connect(self._ov_exclude)
        self.btn_break_before = NeuButton("↳│")
        self.btn_break_before.setFixedWidth(38)
        self.btn_break_before.setToolTip("شروع این بلوک از صفحه‌ی تازه")
        self.btn_break_before.clicked.connect(lambda: self._ov_break("before"))
        self.btn_break_after = NeuButton("│↳")
        self.btn_break_after.setFixedWidth(38)
        self.btn_break_after.setToolTip("شروع بلوک بعدی از صفحه‌ی تازه")
        self.btn_break_after.clicked.connect(lambda: self._ov_break("after"))
        self.btn_clear_ov = NeuButton("🧹 پاک‌کردن")
        self.btn_clear_ov.setToolTip("برگرداندن کامل برنامه‌ی خودکار")
        self.btn_clear_ov.clicked.connect(self._ov_clear)
        for b in (self.btn_rename, self.btn_up, self.btn_down,
                  self.btn_exclude, self.btn_clear_ov):
            edit_row.addWidget(b)
        edit_row.addStretch(1)
        rv.addLayout(edit_row)
        break_row = QHBoxLayout()
        break_row.addWidget(self.btn_break_before)
        break_row.addWidget(self.btn_break_after)
        break_row.addStretch(1)
        rv.addLayout(break_row)
        self.btn_products = NeuButton("🧺 ویرایش کالاها / صفحه‌ها…")
        self.btn_products.clicked.connect(self._ov_products)
        rv.addWidget(self.btn_products)
        self.ov_label = QLabel("")
        self.ov_label.setStyleSheet(f"color:{C_MUTED};background:transparent;")
        rv.addWidget(self.ov_label)
        self.stats_label = QLabel("—")
        self.stats_label.setStyleSheet(f"color:{C_PRIMARY_DARK};background:transparent;")
        rv.addWidget(self.stats_label)

        split.addWidget(right)
        split.setSizes([430, 470])

        self._load_from_session()
        self._rebuild_plan()

    # ------------------------------------------------------------- رویدادها
    def _changed(self, *_a):
        if self._loading:
            return
        self._collect()
        self._debounce.start()

    def _changed_soft(self, *_a):
        if self._loading:
            return
        # تغییرهای متنی نرم: فقط فرم به session، درخت با تاخیر کوتاه
        self._collect()
        self._debounce.start()

    def _on_paper(self, *_a):
        if self._loading:
            return
        key = self.cb_paper.currentData()
        if key in PAPERS:
            w, h = PAPERS[key]
            self.sp_pw.setValue(w)
            self.sp_ph.setValue(h)
        self._collect()
        self._debounce.start()

    def _dim_report(self, which: int) -> None:
        """پنجره‌ی گزارش تصاویر گروه برای بُعد ۱ یا ۲ — جدا از صفحه."""
        if which == 1:
            values, folder, title = self.dim1_values, self.e_dim1_dir.text(), self.e_dim1_title.text() or "بُعد ۱"
        else:
            values, folder, title = self.dim2_values, self.e_dim2_dir.text(), self.e_dim2_title.text() or "بُعد ۲"
        if not values:
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.information(self, "گزارش تصاویر", "ابتدا داده را در گام «داده» بارگذاری کنید.")
            return
        from catstudio.gui.image_report import group_report
        group_report(self.window(), title, values, folder)

    def _pick_dir(self, edit: QLineEdit):
        d = QFileDialog.getExistingDirectory(self, "پوشه تصاویر گروه", edit.text() or "")
        if d:
            edit.setText(d)

    def _add_static(self):
        if self.static_list.count() >= 5:
            QMessageBox.information(self, "صفحه ثابت", "حداکثر ۵ تصویر ثابت.")
            return
        p, _ = QFileDialog.getOpenFileName(self, "تصویر تمام‌صفحه", "",
                                           "تصاویر (*.png *.jpg *.jpeg)")
        if p:
            self.static_list.addItem(p)
            self._changed()

    def _del_static(self):
        r = self.static_list.currentRow()
        if r >= 0:
            self.static_list.takeItem(r)
            self._changed()

    def _fit_rows(self):
        """«جا بده N سطر» — محاسبه‌ی یک‌باره؛ عدد ثابت می‌شود، نه حالت پویا."""
        h = self.session.geom.fit_rows(self.sp_fit.value())
        if h is None:
            QMessageBox.information(
                self, "جا دادن سطر",
                f"برای {self.sp_fit.value()} سطر با این کاغذ و فاصله‌ها جا نیست؛ "
                "ارتفاع کارت خیلی کم می‌شد (حداقل ۱۵mm).")
            return
        self.sp_cardh.setValue(h)
        self.lbl_geom.setText(self.lbl_geom.text() +
                              f" — ارتفاع برای {self.sp_fit.value()} سطر ذخیره شد")

    # ------------------------------------------------------------- جمع/پخش
    def _collect(self):
        s, g, st, pr = (self.session.struct, self.session.geom,
                        self.session.statics, self.session.proj)
        s.dim1_enabled = self.cb_dim1.isChecked()
        s.dim1_title = self.e_dim1_title.text().strip() or "دسته‌بندی"
        s.dim1_two_levels = self.cb_two.isChecked()
        s.dim1_label1 = self.e_l1.text().strip()
        s.dim1_label2 = self.e_l2.text().strip()
        s.dim1_image_dir = self.e_dim1_dir.text().strip()
        s.dim1_index = self.cb_dim1_index.isChecked()
        s.dim2_enabled = self.cb_dim2.isChecked()
        s.dim2_title = self.e_dim2_title.text().strip() or "گروه‌بندی"
        s.dim2_label = self.e_dim2_title.text().strip()
        s.dim2_image_dir = self.e_dim2_dir.text().strip()
        s.dim2_index = self.cb_dim2_index.isChecked()
        s.merge_threshold = self.sp_merge.value()

        st.cover_enabled = self.cb_cover.isChecked()
        st.static_images = [self.static_list.item(i).text()
                            for i in range(self.static_list.count())]
        st.static_fit = self.cb_static_fit.currentData()
        st.back_cover_enabled = self.cb_back.isChecked()
        st.index_enabled = self.cb_dim1_index.isChecked() or self.cb_dim2_index.isChecked()

        pr.rtl = self.cb_rtl.currentData() is True
        pr.persian_digits = self.cb_digits.currentData() is True
        pr.currency_symbol = self.e_currency.text().strip()
        pr.currency_position = self.cb_cur_pos.currentData()
        pr.paper = self.cb_paper.currentData()
        pr.custom_w = self.sp_pw.value()
        pr.custom_h = self.sp_ph.value()
        g.page_w = self.sp_pw.value()
        g.page_h = self.sp_ph.value()
        g.margin_top = self.sp_mt.value()
        g.margin_bottom = self.sp_mb.value()
        g.margin_left = self.sp_ml.value()
        g.margin_right = self.sp_mr.value()

        g.cols = self.sp_cols.value()
        g.card_h = self.sp_cardh.value()
        g.gap_x = self.sp_gx.value()
        g.gap_y = self.sp_gy.value()
        g.header_h = self.sp_headh.value()
        g.page_header_h = self.sp_page_header.value()
        g.page_footer_h = self.sp_page_footer.value()
        if os.environ.get("CATSTUDIO_NO_AUTOSAVE") != "1":
            from catstudio.core.settings import update_settings
            update_settings(cs_page_regions={"page_header_h":g.page_header_h,"page_footer_h":g.page_footer_h})
        g.fill_mode = self.cb_fill.currentData()

    def _load_from_session(self):
        self._loading = True
        s, g, st = (self.session.struct, self.session.geom,
                    self.session.statics)
        self.cb_dim1.setChecked(s.dim1_enabled)
        self.cb_two.setChecked(s.dim1_two_levels)
        self.e_dim1_dir.setText(s.dim1_image_dir)
        self.cb_dim2.setChecked(s.dim2_enabled)
        self.e_dim2_dir.setText(s.dim2_image_dir)
        self.sp_merge.setValue(s.merge_threshold)
        self.cb_cover.setChecked(st.cover_enabled)
        self.cb_static_fit.setCurrentIndex(max(
            0, self.cb_static_fit.findData(st.static_fit)))
        self.cb_back.setChecked(st.back_cover_enabled)
        self.sp_cols.setValue(g.cols)
        self.sp_cardh.setValue(g.card_h)
        self.sp_gx.setValue(g.gap_x)
        self.sp_gy.setValue(g.gap_y)
        self.sp_headh.setValue(g.header_h)
        self.sp_page_header.setValue(g.page_header_h)
        self.sp_page_footer.setValue(g.page_footer_h)
        self.sp_mt.setValue(g.margin_top)
        self.sp_mb.setValue(g.margin_bottom)
        self.sp_ml.setValue(g.margin_left)
        self.sp_mr.setValue(g.margin_right)
        self.sp_pw.setValue(g.page_w)
        self.sp_ph.setValue(g.page_h)
        self._loading = False

    # ------------------------------------------------------------- برنامه
    def refresh(self):
        """پس از بارگذاری داده (گام ۱) — فهرست ادغام و درخت به‌روز."""
        self._rebuild_plan()

    def _rebuild_plan(self):
        self._collect()
        session = self.session
        if not session.ready():
            self.tree.clear()
            top = QTreeWidgetItem(["ابتدا در گام ۱ اکسل را بارگذاری کنید", "", ""])
            self.tree.addTopLevelItem(top)
            self.stats_label.setText("—")
            self.lbl_geom.setText("—")
            return
        try:
            if session.overrides is None:
                session.overrides = load_ov(_OVERRIDES_PATH)
            session.plan = build_page_plan(session.data, session.struct,
                                           session.geom, session.statics,
                                           ov=session.overrides)
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, "خطا", f"ساخت برنامه‌ی صفحه ممکن نشد:\n{e}")
            return
        plan = session.plan
        self._fill_tree(plan)
        self._fill_merge_list()
        self._update_labels()

    def _fill_tree(self, plan):
        self.tree.clear()
        fa = lambda n: to_persian_digits(str(n))
        sec_pages = {}
        cur_sec = None
        for p in plan.pages:
            if p.kind in ("cover", "static", "back"):
                kind_fa = {"cover": "جلد", "static": "تصویر ثابت",
                           "back": "پشت جلد"}[p.kind]
                self.tree.addTopLevelItem(QTreeWidgetItem([f"🖼 {kind_fa}", "", fa(p.index + 1)]))
            elif p.kind == "index":
                t = next((s["title"] for s in plan.sections if s["key"] == p.section),
                         p.section)
                self.tree.addTopLevelItem(QTreeWidgetItem([f"🗂 فهرست بخش: {t}", "", fa(p.index + 1)]))
            else:
                blk_ids = set(p.blocks)
                for b in plan.blocks:
                    if b.bid in blk_ids and b.section != cur_sec:
                        cur_sec = b.section
                sec_pages.setdefault(p.section, []).append(p.index + 1)
        ov = self.session.overrides
        for s in plan.sections:
            node = QTreeWidgetItem([f"📄 بخش: {s['title']}", "",
                                    fa(s["page_start"] + 1)])
            self.tree.addTopLevelItem(node)
            for b in plan.blocks:
                if b.section != s["key"]:
                    continue
                pp = ", ".join(fa(i + 1) for i in b.pages)
                mark = " (ادغام‌شده)" if b.merged else ""
                if ov and b.bid in ov.titles:
                    mark += " (دستی)"
                if ov and b.bid in ov.break_before:
                    mark += " (صفحه‌ی تازه پیش از بلوک)"
                if ov and b.bid in ov.break_after:
                    mark += " (صفحه‌ی تازه پس از بلوک)"
                child = QTreeWidgetItem([f"▪ {b.title}{mark}", fa(len(b.items)), pp])
                child.setData(0, Qt.ItemDataRole.UserRole, b.bid)
                child.setData(0, Qt.ItemDataRole.UserRole + 1, "block")
                node.addChild(child)

        raw_plan = build_page_plan(self.session.data, self.session.struct,
                                   self.session.geom, self.session.statics)
        raw_blocks = {b.bid: b for b in raw_plan.blocks}
        excluded = [b for b in raw_plan.blocks if ov and b.bid in ov.excluded]
        if excluded:
            group = QTreeWidgetItem([f"🚫 بلوک‌های حذف‌شده: {fa(len(excluded))}", "", ""])
            self.tree.addTopLevelItem(group)
            for block in excluded:
                child = QTreeWidgetItem([f"▪ {block.title}", fa(len(block.items)), "—"])
                child.setData(0, Qt.ItemDataRole.UserRole, block.bid)
                child.setData(0, Qt.ItemDataRole.UserRole + 1, "block")
                group.addChild(child)

        hidden = sorted(ov.hidden_codes) if ov else []
        if hidden:
            group = QTreeWidgetItem([f"🙈 کالاهای مخفی: {fa(len(hidden))}", "", ""])
            self.tree.addTopLevelItem(group)
            names = {it.code: it.name for it in self.session.data.items}
            for code in hidden:
                child = QTreeWidgetItem(
                    [f"{code} — {names.get(code, 'کالای ناموجود')}", "", ""])
                child.setData(0, Qt.ItemDataRole.UserRole, code)
                child.setData(0, Qt.ItemDataRole.UserRole + 1, "item")
                group.addChild(child)

        unused = []
        if ov:
            items_by_block = {bid: {it.code for it in block.items}
                              for bid, block in raw_blocks.items()}
            for block in plan.blocks:
                items_by_block.setdefault(block.bid, set()).update(
                    it.code for it in block.items)
            unused = ov.unused_entries(set(raw_blocks), items_by_block,
                                       {it.code for it in self.session.data.items})
        if unused:
            group = QTreeWidgetItem(
                [f"⚠ ویرایش‌های بی‌استفاده: {fa(len(unused))}", "", ""])
            self.tree.addTopLevelItem(group)
            for entry in unused:
                group.addChild(QTreeWidgetItem([entry, "", ""]))

        if ov and not ov.is_empty():
            self.ov_label.setText(
                f"✏ عنوان {fa(len(ov.titles))} | ترتیب {fa(len(ov.order))} | "
                f"حذف بلوک {fa(len(ov.excluded))} | مخفی کالا {fa(len(ov.hidden_codes))} | "
                f"ویرایش بی‌استفاده {fa(len(unused))} | ذخیره در overrides.json")
        else:
            self.ov_label.setText("")
        # صفحه‌های محصول خالی از سرگروه (ادامه‌ها) هم شمرده شوند
        for p in plan.pages:
            if p.kind == "products" and not p.blocks:
                self.tree.addTopLevelItem(QTreeWidgetItem(
                    ["📄 صفحه (ادامه‌ی بلوک‌ها)", fa(p.cards), fa(p.index + 1)]))

    # ------------------------------------------------------ ویرایش دستی
    def _selected_bid(self) -> str:
        """Return the stable ID stored on the selected block row."""
        it = self.tree.currentItem()
        if not it or it.data(0, Qt.ItemDataRole.UserRole + 1) != "block":
            return ""
        return str(it.data(0, Qt.ItemDataRole.UserRole) or "")

    def _save_ov(self) -> bool:
        session = self.session
        try:
            save_ov(session.overrides, _OVERRIDES_PATH)
        except OSError as exc:
            QMessageBox.critical(self, "ذخیره‌ی ویرایش‌ها ناموفق بود", str(exc))
            return False
        self._rebuild_plan()
        return True

    def _ov_rename(self) -> None:
        session = self.session
        if not (session.plan and session.overrides):
            return
        bid = self._selected_bid()
        if not bid:
            self.ov_label.setText("ابتدا یک سرگروه (▪) را در درخت انتخاب کنید.")
            return
        blk = next((b for b in session.plan.blocks if b.bid == bid), None)
        if blk is None:
            self.ov_label.setText("برای تغییر عنوان، ابتدا بلوک حذف‌شده را بازگردانید.")
            return
        from PySide6.QtWidgets import QInputDialog
        text, ok = QInputDialog.getText(self, "عنوان دستی سرگروه",
                                        "عنوان جدید:", text=blk.title)
        if not ok:
            return
        text = text.strip()
        if text and text != blk.title:
            session.overrides.titles[bid] = text
        else:
            session.overrides.titles.pop(bid, None)
        self._save_ov()

    def _ov_move(self, delta: int) -> None:
        session = self.session
        if not (session.plan and session.overrides):
            return
        bid = self._selected_bid()
        if not bid:
            self.ov_label.setText("ابتدا یک سرگروه (▪) را در درخت انتخاب کنید.")
            return
        ov = session.overrides
        selected = next((b for b in session.plan.blocks if b.bid == bid), None)
        if selected is None:
            return
        section_blocks = [b for b in session.plan.blocks
                          if b.section == selected.section]
        section_ids = {b.bid for b in section_blocks}
        seq = [b.bid for b in sort_blocks(section_blocks, ov)]
        i = seq.index(bid)
        j = i + delta
        if 0 <= j < len(seq):
            seq[i], seq[j] = seq[j], seq[i]
            ov.order = [entry for entry in ov.order if entry not in section_ids] + seq
            self._save_ov()

    def _ov_exclude(self) -> None:
        session = self.session
        if not (session.plan and session.overrides):
            return
        bid = self._selected_bid()
        if not bid:
            self.ov_label.setText("ابتدا یک سرگروه (▪) را در درخت انتخاب کنید.")
            return
        ov = session.overrides
        if bid in ov.excluded:
            ov.excluded.discard(bid)
        else:
            ov.excluded.add(bid)
        self._save_ov()

    def _ov_break(self, direction: str) -> None:
        session = self.session
        if not (session.plan and session.overrides):
            return
        bid = self._selected_bid()
        if not bid:
            self.ov_label.setText("ابتدا یک بلوک را در درخت انتخاب کنید.")
            return
        target = (session.overrides.break_before if direction == "before"
                  else session.overrides.break_after)
        if bid in target:
            target.discard(bid)
        else:
            target.add(bid)
        self._save_ov()

    def _ov_products(self) -> None:
        if not self.session.ready():
            self.ov_label.setText("ابتدا داده را در گام «داده» بارگذاری کنید.")
            return
        from catstudio.gui.manual_edit import ManualEditsDialog
        ManualEditsDialog(self.session, self._save_ov, self).exec()

    def _ov_clear(self) -> None:
        self.session.overrides = Overrides()
        self._save_ov()

    def _fill_merge_list(self):
        session = self.session
        self.merge_list.clear()
        rep = merged_subgroup_report(session.data, session.struct)
        for r in rep:
            parent = f" › {r['parent']}" if r["parent"] else ""
            self.merge_list.addItem(
                f"{r['section']}{parent}: " + "، ".join(r["subgroups"]))
        if not rep:
            self.merge_list.addItem("— چیزی برای ادغام نیست —")

    def _update_labels(self):
        session = self.session
        g = session.geom
        plan = session.plan
        rows = g.rows_capacity()
        self.lbl_geom.setText(
            f"عرض کارت: {to_persian_digits(f'{g.card_w:.1f}')}mm — "
            f"{to_persian_digits(rows)} سطر × {to_persian_digits(g.cols)} ستون "
            f"= {to_persian_digits(rows * g.cols)} کالا در صفحه")
        if plan:
            warn = " ⚠ " + " | ".join(plan.warnings) if plan.warnings else ""
            self.stats_label.setText(
                f"تعداد صفحه: {to_persian_digits(plan.page_count)} | "
                f"بلوک: {to_persian_digits(len(plan.blocks))} | "
                f"صفحه‌ی کم‌کالا: {to_persian_digits(len(plan.sparse_pages()))}"
                + warn)
        # شمار عکس گمشده گروه‌ها
        for lbl, folder, values, enabled in (
                (self.lbl_miss1, session.struct.dim1_image_dir,
                 (session.data.dim1_values if session.data else []), session.struct.dim1_enabled),
                (self.lbl_miss2, session.struct.dim2_image_dir,
                 (session.data.dim2_values if session.data else []), session.struct.dim2_enabled)):
            if not enabled or not folder or not os.path.isdir(folder):
                lbl.setText("عکس گمشده گروه: — (پوشه تنظیم نشده)")
                continue
            from catstudio.core.image_finder import _file_key, scan_images
            have = set(scan_images(folder).keys())
            miss = [v for v in values if _file_key(v) not in have]
            lbl.setText(f"عکس گمشده گروه: {to_persian_digits(len(miss))}"
                        + (f" ← {miss[0]}" if miss else " ✅"))
