# -*- coding: utf-8 -*-
"""step_style — گام ۳ «ظاهر»: گالری تم + کنترل‌های تم + پیش‌نمایش زنده.

پیش‌نمایش = از PDF واقعی (یک مسیر رندر) — با pypdfium2؛ اسکرین‌شات ممنوع.
هر تغییر کنترل → بازسازی پیش‌نمایش (debounce) در نخ پس‌زمینه.
"""

from __future__ import annotations

import os
import shutil
import hashlib
import copy
import time

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QFileDialog,
                                 QDoubleSpinBox, QFormLayout, QGroupBox,
                                QHBoxLayout, QLabel, QLineEdit, QListWidget,
                                QListWidgetItem, QPushButton, QScrollArea, QSpinBox,
                               QVBoxLayout, QWidget)

from catstudio.core.session import Session
from catstudio.core.theme_engine import (Control, T_BOOL, T_COLOR, T_IMAGE,
                                          T_NUMBER, T_TEXT, T_FONT, Theme,
                                          builtin_themes, load_theme,
                                          save_theme, save_values)
from catstudio.gui.preview import (PdfPreviewPanel, PreviewProcess, PreviewThread,
                                   appearance_samples, pixmaps_from_images,
                                   preview_session)
from catstudio.ui.softui import C_MUTED, NeuButton

THEMES_DIR = os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "themes")


class StepStyle(QWidget):
    name = "ظاهر"

    def __init__(self, session: Session, parent=None):
        super().__init__(parent)
        self.setLayoutDirection(Qt.RightToLeft)
        self.session = session
        self.theme: Theme | None = None
        self._thread: PreviewThread | None = None
        self._rebuild_pending = False
        self._preview_cache = {}
        self._control_defs = {}
        self._render_started = 0.0
        self._render_process = PreviewProcess()
        self.part_editor = None
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(200)
        self._debounce.timeout.connect(self.rebuild)
        self._build_ui()

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.combo = QComboBox()
        self.combo.setFixedWidth(180)
        self.combo.currentIndexChanged.connect(self._theme_selected)
        bar.addWidget(QLabel("تم:"))
        bar.addWidget(self.combo)
        self.btn_save_theme = NeuButton("💾 ذخیره تم جدید")
        self.btn_save_theme.clicked.connect(self._save_current)
        bar.addWidget(self.btn_save_theme)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setStyleSheet(f"color:{C_MUTED};background:transparent;")
        bar.addWidget(self.status, 1)
        self.btn_rebuild = NeuButton("🔄 پیش‌نمایش")
        self.btn_rebuild.clicked.connect(self.rebuild)
        bar.addWidget(self.btn_rebuild)
        self.btn_mouse_edit = NeuButton("طراحی تم / ویرایش با ماوس")
        self.btn_mouse_edit.clicked.connect(self.open_part_editor)
        bar.addWidget(self.btn_mouse_edit)
        root.addLayout(bar)

        imports = QHBoxLayout()
        self.btn_import_folder = NeuButton("ورود تم از پوشه")
        self.btn_import_package = NeuButton("ورود بستهٔ .tkt")
        self.btn_import_folder.clicked.connect(self._import_folder)
        self.btn_import_package.clicked.connect(self._import_package)
        imports.addWidget(self.btn_import_folder)
        imports.addWidget(self.btn_import_package)
        imports.addStretch(1)
        root.addLayout(imports)

        self.theme_gallery = QListWidget()
        self.theme_gallery.setViewMode(QListWidget.ViewMode.IconMode)
        self.theme_gallery.setFlow(QListWidget.Flow.LeftToRight)
        self.theme_gallery.setWrapping(False)
        self.theme_gallery.setIconSize(QSize(44, 58))
        self.theme_gallery.setFixedHeight(88)
        self.theme_gallery.currentRowChanged.connect(self.combo.setCurrentIndex)
        root.addWidget(self.theme_gallery)

        split = QHBoxLayout()
        split.setStretch(0, 1)
        root.addLayout(split, 1)

        self.preview_panel = PdfPreviewPanel()
        self.preview_panel.show_message(
            "پیش‌نمایش نمونه بارگذاری می‌شود؛ برای داده‌ی خودتان اکسل را در گام «داده» بارگذاری کنید.")
        split.addWidget(self.preview_panel, 1)

        # ------------------------------------------------------- کنترل‌ها
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setMinimumWidth(360)
        scroll.setMaximumWidth(390)
        panel = QWidget()
        panel.setMinimumWidth(340)
        pv = QVBoxLayout(panel)
        pv.setContentsMargins(0, 0, 0, 0)
        self._editors: dict[str, QWidget] = {}
        self.controls_panel = QWidget()
        self.controls_layout = QVBoxLayout(self.controls_panel)
        self.controls_layout.setContentsMargins(0, 0, 0, 0)
        pv.addWidget(self.controls_panel)
        content = QGroupBox("محتوای جلد و پابرگ")
        content_form = QFormLayout(content)
        self.e_cover_title = QLineEdit()
        self.e_brand_name = QLineEdit()
        self.e_cover_title.setToolTip("عنوان روی جلد کاتالوگ")
        self.e_cover_sub = QLineEdit()
        self.e_cover_sub.setToolTip("متن کوتاه زیر عنوان جلد")
        self.e_footer = QLineEdit()
        self.e_footer.setToolTip("نام یا متن پابرگ کاتالوگ")
        logo_row = QHBoxLayout()
        self.e_logo = QLineEdit()
        self.e_logo.setPlaceholderText("بدون لوگو")
        self.btn_logo = NeuButton("انتخاب تصویر")
        self.btn_logo.clicked.connect(self._pick_logo)
        logo_row.addWidget(self.e_logo, 1)
        logo_row.addWidget(self.btn_logo)
        for text, tip, field in (
                ("نام برند", "نام صریح متصل به جایگاه برند", self.e_brand_name),
                ("عنوان جلد", "عنوان روی جلد و پشت جلد", self.e_cover_title),
                ("زیرعنوان", "متن کوتاه زیر عنوان جلد", self.e_cover_sub),
                ("پابرگ", "متن پایین صفحات محصول و پشت جلد", self.e_footer),
                ("لوگو", "تصویر روی جلد؛ PNG یا JPG", logo_row)):
            label = QLabel(text + " ؟")
            label.setToolTip(tip)
            content_form.addRow(label, field)
        for editor in (self.e_brand_name,self.e_cover_title, self.e_cover_sub, self.e_footer,
                       self.e_logo):
            editor.textChanged.connect(self._meta_changed)
        self._logo_source = ""
        pv.addWidget(content)
        pv.addStretch(1)
        scroll.setWidget(panel)
        split.addWidget(scroll)

        self._fill_combo()

    # ------------------------------------------------------------- ادیتورها
    def _build_controls(self):
        while self.controls_layout.count():
            widget = self.controls_layout.takeAt(0).widget()
            widget.deleteLater()
        self._editors = {}
        self._control_defs = {}
        groups = {}
        for definition in self.theme.all_control_defs():
            if definition.get("part", "").startswith("layer-"):
                continue
            ctl = Control(
                id=definition["id"], label=definition["name"], type=definition["type"],
                value=definition["default"], group=definition["group"],
                css="--" + definition["id"], minimum=definition.get("min", 0),
                maximum=definition.get("max", 100), step=definition.get("step", 1),
                unit=definition.get("unit", "mm"), choices=definition.get("options", []),
                help=definition["help"], affects=definition["affects"])
            self._control_defs[ctl.id] = ctl
            if ctl.group not in groups or groups[ctl.group][1] == 8:
                box = QGroupBox(ctl.group)
                form = QFormLayout(box)
                self.controls_layout.addWidget(box)
                groups[ctl.group] = (form, 0)
            form, count = groups[ctl.group]
            label = QLabel(ctl.label + " ؟")
            label.setToolTip(ctl.help)
            form.addRow(label, self._make_editor(ctl.id, ctl))
            groups[ctl.group] = (form, count + 1)

    def _make_editor(self, cid: str, ctl) -> QWidget:
        if ctl.type == T_COLOR:
            btn = QPushButton("       ")
            btn.setStyleSheet("border-radius:10px;min-height:20px;")
            btn.setToolTip(ctl.help)

            def pick(_=None, cid=cid, b=btn):
                cur = QColor(self.theme.v(cid) if self.theme else "#ffffff")
                c = QColorDialog.getColor(cur, self, ctl.label)
                if c.isValid():
                    self._set(cid, c.name())
                    b.setStyleSheet(f"background:{c.name()};border-radius:10px;"
                                    "min-height:20px;border:1px solid #999;")
            btn.clicked.connect(pick)
            self._editors[cid] = btn
            return btn
        if ctl.type in (T_NUMBER, "integer"):
            sp = QDoubleSpinBox() if ctl.type == T_NUMBER else QSpinBox()
            sp.setToolTip(ctl.help)
            sp.setRange(ctl.minimum if ctl.type == T_NUMBER else int(ctl.minimum),
                        ctl.maximum if ctl.type == T_NUMBER else int(ctl.maximum))
            sp.setSingleStep(ctl.step if ctl.type == T_NUMBER else max(1, int(ctl.step)))
            if ctl.type == T_NUMBER:
                sp.setDecimals(1)
                sp.setSuffix(" " + ctl.unit.replace("mm", "میلی‌متر"))
            sp.valueChanged.connect(lambda v, cid=cid: self._set(cid, v))
            self._editors[cid] = sp
            return sp
        if ctl.type == T_BOOL:
            cb = QCheckBox("")
            cb.setToolTip(ctl.help)
            cb.toggled.connect(lambda v, cid=cid: self._set(cid, bool(v)))
            self._editors[cid] = cb
            return cb
        if ctl.type in (T_TEXT, T_IMAGE, T_FONT):
            editor = QLineEdit()
            editor.setToolTip(ctl.help)
            editor.textChanged.connect(lambda value, cid=cid: self._set(cid, value))
            self._editors[cid] = editor
            if ctl.type != T_IMAGE:
                return editor
            row = QWidget()
            layout = QHBoxLayout(row)
            layout.setContentsMargins(0, 0, 0, 0)
            button = NeuButton("انتخاب تصویر")
            def pick_image():
                path, _ = QFileDialog.getOpenFileName(
                    self, ctl.label, "", "تصاویر (*.png *.jpg *.jpeg)")
                if path:
                    editor.setText(path)
            button.clicked.connect(pick_image)
            layout.addWidget(editor, 1)
            layout.addWidget(button)
            return row
        # choice
        cb = QComboBox()
        font_names = {"IRANSans": "ایران‌سنس", "Tahoma": "تاهوما",
                      "Segoe UI": "سگو یوآی"}
        for value in ctl.choices:
            cb.addItem(font_names.get(value, value) if cid == "font_family" else value,
                       value)
        cb.setToolTip(ctl.help)
        cb.currentIndexChanged.connect(lambda _index, cid=cid, box=cb:
                                      self._set(cid, box.currentData()))
        self._editors[cid] = cb
        return cb

    def _sync_editors(self):
        if not self.theme:
            return
        expected = {definition["id"] for definition in self.theme.all_control_defs()
                    if not definition.get("part", "").startswith("layer-")}
        if expected != set(self._control_defs):
            self._build_controls()
        for cid, ctl in self._control_defs.items():
            w = self._editors.get(cid)
            if w is None:
                continue
            w.blockSignals(True)
            if ctl.type == T_COLOR:
                w.setStyleSheet(f"background:{self.theme.color(cid)};"
                                "border-radius:10px;min-height:20px;"
                                "border:1px solid #999;")
            elif ctl.type in (T_NUMBER, "integer"):
                value = self.theme.num(cid)
                w.setValue(int(value) if ctl.type == "integer" else value)
            elif ctl.type == T_BOOL:
                w.setChecked(bool(self.theme.v(cid)))
            elif isinstance(w, QLineEdit):
                w.setText(str(self.theme.v(cid) or ""))
            else:
                w.setCurrentIndex(w.findData(self.theme.v(cid)))
            w.blockSignals(False)
        for key, editor in (("name", self.e_brand_name),("cover_title", self.e_cover_title),
                            ("cover_sub", self.e_cover_sub),
                            ("footer", self.e_footer),
                            ("logo", self.e_logo)):
            editor.blockSignals(True)
            editor.setText(str(self.theme.meta.get(key) or ""))
            editor.blockSignals(False)
        self._logo_source = ""

    # ------------------------------------------------------------- تم‌ها
    def _import_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "انتخاب پوشه‌ی دارای theme.json")
        if folder:
            self.import_theme(folder)

    def _import_package(self):
        path, _ = QFileDialog.getOpenFileName(self, "ورود بسته‌ی تم", "", "بسته‌ی تم (*.tkt)")
        if path:
            self.import_theme(path)

    def import_theme(self, source):
        from catstudio.core.theme_package import import_theme_package
        try:
            imported, _ = import_theme_package(source, THEMES_DIR)
        except (OSError, ValueError) as exc:
            self._on_failed(str(exc))
            return None
        self._fill_combo()
        index = self.combo.findData("folder:" + imported.folder)
        self.combo.setCurrentIndex(index)
        self.status.setText(f"تم «{imported.name}» با شناسه‌ی تازه وارد شد؛ اندازه‌های پروژه حفظ شدند.")
        return self.theme

    def _scan_themes(self) -> list[tuple[str, str]]:
        """(نام نمایشی، منشأ) — داخلی + پوشه themes/."""
        builtins = builtin_themes()
        out = [(t.name, "builtin:" + t.id) for t in builtins]
        builtin_ids = {theme.id for theme in builtins}
        if os.path.isdir(THEMES_DIR):
            for d in sorted(os.listdir(THEMES_DIR)):
                p = os.path.join(THEMES_DIR, d)
                if d not in builtin_ids and os.path.isfile(os.path.join(p, "theme.json")):
                    try:
                        theme, _ = load_theme(p)
                        out.append((theme.name, "folder:" + p))
                    except (OSError, ValueError):
                        out.append((d.replace("_", " "), "folder:" + p))
        examples = os.path.join(os.path.dirname(os.path.dirname(THEMES_DIR)), "examples")
        for name in ("layered-red", "layered-green", "layered-blue"):
            folder = os.path.join(examples,name)
            if os.path.isfile(os.path.join(folder,"theme.json")):
                theme,_ = load_theme(folder)
                out.append((theme.name,"folder:"+folder))
        current = getattr(self,"theme",None)
        if current and current.folder and os.path.isfile(os.path.join(current.folder,"theme.json")):
            known = {os.path.normcase(os.path.abspath(t.folder)) for t in builtins}
            known.update(os.path.normcase(os.path.abspath(src.split(":",1)[1])) for _name,src in out
                         if src.startswith("folder:"))
            if os.path.normcase(os.path.abspath(current.folder)) not in known:
                out.append((current.name,"folder:"+current.folder))
        return out

    def _fill_combo(self):
        self.combo.blockSignals(True)
        self.theme_gallery.blockSignals(True)
        self.combo.clear()
        self.theme_gallery.clear()
        for name, src in self._scan_themes():
            self.combo.addItem(name, src)
            folder = (os.path.join(THEMES_DIR, src.split(":", 1)[1])
                      if src.startswith("builtin:") else src.split(":", 1)[1])
            item = QListWidgetItem(QIcon(os.path.join(folder, "preview.png")), name)
            item.setToolTip(name)
            self.theme_gallery.addItem(item)
        self.combo.blockSignals(False)
        self.theme_gallery.blockSignals(False)

    def _theme_selected(self, idx: int):
        src = self.combo.itemData(idx)
        if not src:
            return
        if src.startswith("builtin:"):
            for t in builtin_themes():
                if t.id == src.split(":", 1)[1]:
                    self.theme = t
                    break
        else:
            from catstudio.core.theme_engine import load_theme
            try:
                self.theme, warns = load_theme(src.split(":", 1)[1])
            except (OSError, ValueError) as exc:
                self.status.setText(f"تم نامعتبر است: {exc}")
                self.status.setStyleSheet("color:#C0392B;background:transparent;")
                return
            if warns:
                self.status.setText("؛ ".join(warns))
        self.session.theme = self.theme
        self._apply_saved_geometry()
        self.theme_gallery.blockSignals(True)
        self.theme_gallery.setCurrentRow(idx)
        self.theme_gallery.blockSignals(False)
        self._build_controls()
        self._sync_editors()
        self._debounce.start()

    def _meta_changed(self, *_args):
        if not self.theme:
            return
        self.theme.meta.update({
            "name": self.e_brand_name.text(),
            "cover_title": self.e_cover_title.text(),
            "cover_sub": self.e_cover_sub.text(),
            "footer": self.e_footer.text(),
            "logo": self.e_logo.text().strip(),
        })
        path = self.e_logo.text().strip()
        self._logo_source = path if os.path.isfile(path) else ""
        self._debounce.start()

    def _pick_logo(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "انتخاب لوگو", "", "تصاویر (*.png *.jpg *.jpeg)")
        if path:
            if self.theme and self.theme.design:
                from catstudio.core.layers import import_image
                try:
                    path = import_image(self.theme.folder,path)
                except (OSError,ValueError) as exc:
                    self._on_failed(str(exc))
                    return
            self._logo_source = path
            self.e_logo.setText(path)

    def _save_current(self):
        if not self.theme:
            return
        from PySide6.QtWidgets import QInputDialog
        name, ok = QInputDialog.getText(self, "ذخیره تم", "نام تم:")
        if not ok or not name.strip():
            return
        folder = os.path.join(THEMES_DIR, name.strip().replace(" ", "_"))
        if any(char in name for char in '<>:"/\\|?*') or name.strip() in (".", ".."):
            self._on_failed("نام تم دارای نویسه‌ی نامعتبر است.")
            return
        if os.path.exists(folder):
            self._on_failed("تمی با این نام وجود دارد؛ نام تازه‌ای انتخاب کنید.")
            return
        saved = copy.deepcopy(self.theme)
        saved.id = name.strip().replace(" ", "_")
        saved.name = name.strip()
        save_theme(saved, folder)
        if self._logo_source and os.path.isfile(self._logo_source):
            asset_dir = os.path.join(folder, "assets", "images")
            os.makedirs(asset_dir, exist_ok=True)
            extension = os.path.splitext(self._logo_source)[1].lower()
            logo_path = os.path.join(asset_dir, "logo" + extension)
            shutil.copy2(self._logo_source, logo_path)
            saved.folder = folder
            saved.meta["logo"] = os.path.relpath(logo_path, folder).replace(
                os.sep, "/")
            save_theme(saved, folder)
        self._fill_combo()
        for i in range(self.combo.count()):
            if self.combo.itemData(i) == "folder:" + folder:
                self.combo.setCurrentIndex(i)
                break
        self.status.setText(f"تم «{name.strip()}» ذخیره شد")

    # ------------------------------------------------------------- مقدار
    def _set(self, cid: str, val):
        if not self.theme:
            return
        self.theme.controls[cid] = val
        if self.part_editor and self.part_editor.isVisible():
            self.part_editor.external_changed()
            return
        self._debounce.start()

    def _apply_saved_geometry(self):
        declarative = self.theme.api == 2 and not os.path.exists(os.path.join(self.theme.folder, "templates"))
        for name,value in ({} if declarative else self.theme.layout_geometry).items():
            if name in ("page_header_h", "page_footer_h"):
                continue
            if hasattr(self.session.geom,name):
                setattr(self.session.geom,name,value)
        if self.session.data and getattr(self.session.data,"items",None):
            from catstudio.core.structure import build_page_plan
            self.session.plan = build_page_plan(self.session.data,self.session.struct,self.session.geom,
                                                self.session.statics,ov=self.session.overrides)

    def open_part_editor(self):
        if not self.theme:
            self.refresh()
        if not self.theme.editor_parts:
            self._on_failed("این تم بخش قابل‌ویرایش اعلام نکرده است.")
            return
        if self.part_editor and self.part_editor.isVisible():
            self.part_editor.raise_()
            return
        from catstudio.gui.part_editor import PartEditor
        self._debounce.stop()
        self.part_editor = PartEditor(self.session,self.theme,self)
        self.part_editor.valuesChanged.connect(self._sync_editors)
        self.part_editor.pdfReady.connect(lambda _result:self.rebuild())
        self.part_editor.finished.connect(self._editor_finished)
        self.part_editor.show()

    def _editor_finished(self, _code):
        self._fill_combo()
        index = self.combo.findData("folder:"+self.theme.folder)
        if index < 0:
            index = self.combo.findData("builtin:"+self.theme.id)
        self.combo.blockSignals(True)
        self.combo.setCurrentIndex(index)
        self.combo.blockSignals(False)
        self.rebuild()

    # ---------------------------------------------------------- پیش‌نمایش
    def refresh(self):
        """به‌روزرسانی با Session (MainWindow پیش از فراخوانی session را ست می‌کند)."""
        if self.theme is None:
            self.theme = builtin_themes()[0]
            from catstudio.core.settings import load_settings
            saved_folder=load_settings().get("cs_theme_folder", "")
            if saved_folder and os.path.isfile(os.path.join(saved_folder,"theme.json")):
                try:
                    self.theme=load_theme(saved_folder)[0]
                except (OSError,ValueError) as exc:
                    self._on_failed(str(exc))
            self.session.theme = self.theme
            self._apply_saved_geometry()
            idx = self.combo.findData("builtin:"+self.theme.id)
            if idx<0:
                idx=self.combo.findData("folder:"+self.theme.folder)
            if idx<0:
                self._fill_combo()
                idx=self.combo.findData("folder:"+self.theme.folder)
            if idx >= 0:
                self.combo.blockSignals(True)
                self.combo.setCurrentIndex(idx)
                self.combo.blockSignals(False)
            self._build_controls()
            self._sync_editors()
            self.theme_gallery.setCurrentRow(idx)
        self.rebuild()

    def rebuild(self):
        try:
            self._rebuild_preview()
        except Exception as exc:  # noqa: BLE001 — every preview failure stays visible
            self._on_failed(str(exc))

    def _rebuild_preview(self):
        if self._thread and self._thread.isRunning():
            self._rebuild_pending = True
            return
        if self.theme is None:                      # دفاع: تم هرگز None نمی‌ماند
            self.theme = builtin_themes()[0]
            self.session.theme = self.theme
        try:
            preview, is_sample = preview_session(self.session)
            page_indices, page_labels = appearance_samples(preview)
        except Exception as exc:  # noqa: BLE001 — خطا باید در رابط دیده شود
            self._on_failed(str(exc))
            return
        preview.theme = self.theme
        definitions = {definition["id"]: definition
                       for definition in self.theme.all_control_defs()}
        paths = list(getattr(preview.data, "image_map", {}).values())
        paths.extend(preview.statics.static_images or [])
        if self.theme.design:
            from catstudio.core.image_finder import scan_images
            for folder in (preview.struct.dim1_image_dir,preview.struct.dim2_image_dir):
                paths.extend(scan_images(folder).values())
        for root, _dirs, files in os.walk(self.theme.folder):
            paths.extend(os.path.join(root, filename) for filename in sorted(files)
                         if filename != "theme.json" and not filename.startswith("values-"))
        for value in self.theme.meta.values():
            if isinstance(value, str) and os.path.isfile(value):
                paths.append(value)
        versions = [(path, os.stat(path).st_mtime_ns, os.path.getsize(path))
                    for path in sorted(set(paths)) if os.path.isfile(path)]
        signature = hashlib.sha256(repr((
            vars(preview.data), preview.plan, preview.geom, preview.proj,
            preview.statics, preview.struct, self.theme.folder, versions, self.theme.parts, self.theme.control_defs, self.theme.design,
        )).encode("utf-8")).hexdigest()
        keys = {}
        for index in page_indices:
            kind = preview.plan.pages[index].kind
            values = {cid: value for cid, value in self.theme.controls.items()
                       if kind in definitions.get(cid, {}).get("affects", [])}
            if self.theme.design:
                values.update({cid: value for cid, value in self.theme.controls.items()
                               if cid.startswith(("layer-", "layout-"))})
            meta_affects = {"cover_title": ("cover", "back"), "cover_sub": ("cover",),
                            "logo": ("cover",), "footer": ("products", "back")}
            meta = {key: value for key, value in self.theme.meta.items()
                    if self.theme.design or kind in meta_affects.get(key, (kind,))}
            keys[index] = (signature, repr(values), repr(meta))
        missing = [index for index in page_indices
                   if index not in self._preview_cache
                   or self._preview_cache[index][0] != keys[index]]
        if not missing:
            self._show_cached_samples(page_indices, page_labels,
                                      len(preview.plan.pages), is_sample, [])
            return
        label = "نمونه" if is_sample else "داده‌ی شما"
        self.status.setText(f"در حال ساخت پیش‌نمایش {label}…")
        self.status.setStyleSheet(f"color:{C_MUTED};background:transparent;")
        self.btn_rebuild.setEnabled(False)
        if self._thread:
            self._thread.deleteLater()
        self._render_started = time.monotonic()
        self._thread = PreviewThread(
            preview, self.theme, page_indices=missing,
            thumbnail_scale=1.15, parent=self, renderer=self._render_process)
        self._thread.ready.connect(
            lambda _total, images, warnings, _labels:
            self._on_ready(images, warnings, missing, keys, page_indices,
                           page_labels, len(preview.plan.pages), is_sample))
        self._thread.failed.connect(self._on_failed)
        self._thread.retrying.connect(self.status.setText)
        self._thread.finished.connect(self._after_preview)
        self._thread.start()

    def _after_preview(self):
        if self._rebuild_pending:
            self._rebuild_pending = False
            QTimer.singleShot(0, self.rebuild)

    def _on_ready(self, images, warnings, rendered_indices, keys,
                  selected_indices, labels, total, is_sample):
        for index, pixmap in zip(rendered_indices, pixmaps_from_images(images)):
            self._preview_cache[index] = (keys[index], pixmap)
        self._show_cached_samples(selected_indices, labels, total, is_sample, warnings)
        self.status.setText(self.status.text() + f" | رندر: {time.monotonic() - self._render_started:.1f} ثانیه")
        if self.theme.parts:
            try:
                save_values(self.theme)
            except (OSError, ValueError) as exc:
                self._on_failed(f"ذخیره‌ی مقادیر ناموفق بود: {exc}")

    def _show_cached_samples(self, selected_indices, labels, total,
                             is_sample, warnings):
        self.btn_rebuild.setEnabled(True)
        current = max(0, self.preview_panel.gallery.currentRow())
        pixmaps = [self._preview_cache[index][1] for index in selected_indices]
        self.preview_panel.set_pages(pixmaps, labels)
        if current < len(pixmaps):
            self.preview_panel.gallery.setCurrentRow(current)
            self.preview_panel.page_view.set_page(pixmaps[current])
        from catstudio.core.textutils import to_persian_digits
        w = []
        if is_sample:
            w.append("پیش‌نمایش نمونه — با بارگذاری اکسل، داده‌ی شما نمایش داده می‌شود")
        if warnings:
            w.append("⚠ " + "؛ ".join(warnings[:3]))
        sample_count = to_persian_digits(str(len(pixmaps)))
        total_count = to_persian_digits(str(total))
        w.append(f"{sample_count} نمونه از {total_count} صفحه")
        self.status.setText(" | ".join(w))
        self.status.setStyleSheet(f"color:{C_MUTED};background:transparent;")

    def _on_failed(self, msg: str):
        self.btn_rebuild.setEnabled(True)
        self.status.setText(f"خطا در پیش‌نمایش: {msg}")
        self.status.setStyleSheet("color:#C0392B;background:transparent;")
