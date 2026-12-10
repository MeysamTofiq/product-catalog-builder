"""Shared direct editor for declared card and page parts."""

from __future__ import annotations

import copy
import os
import time
import uuid

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QUndoCommand, QUndoStack
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                               QDoubleSpinBox, QFormLayout, QGroupBox, QHBoxLayout,
                               QLabel, QPushButton, QScrollArea, QSlider,
                               QSplitter, QVBoxLayout, QWidget, QFileDialog,
                               QInputDialog, QListWidget, QListWidgetItem, QLineEdit,
                                QAbstractItemView, QMessageBox, QColorDialog)

from catstudio.core.parts import effective_values, fields, key, limits
from catstudio.core.structure import build_page_plan
from catstudio.core.theme_engine import save_values, save_theme
from catstudio.core.layers import (ordered_layers, layer_key, current,
                                    layer_values, convert_card, new_svg)
from catstudio.core.layers import (layout_layers, all_layers, layer_scope, scope_size,
                                  anchor_offset, content_kind, new_content, import_image,
                                  SCOPE_LABELS, BINDINGS, validate_design)
from catstudio.core.svg_assets import inspect_svg, import_svg
from catstudio.gui.editor_worker import EditorWorker
from catstudio.gui.part_canvas import PartCanvas
from catstudio.gui.live_parts import LiveParts
from catstudio.gui.preview import preview_session

GEOMETRY_FIELDS = ("card_h", "gap_x", "gap_y", "margin_left", "margin_right",
                   "margin_top", "margin_bottom", "cols", "page_w", "page_h", "header_h",
                   "page_header_h", "page_footer_h")


class _Change(QUndoCommand):
    def __init__(self, editor, before, after, title):
        super().__init__(title)
        self.editor, self.before, self.after = editor, before, after

    def undo(self):
        self.editor.apply_snapshot(self.before, commit=True)

    def redo(self):
        self.editor.apply_snapshot(self.after, commit=True)


class PartEditor(QDialog):
    valuesChanged = Signal()
    pdfReady = Signal(object)

    def __init__(self, session, theme, parent=None, persist=True):
        super().__init__(parent)
        self.setWindowTitle("طراحی تم — بخش‌ها و لایه‌های کارت")
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.resize(1180, 850)
        self.session, self.theme = session, theme
        self.persist = persist
        self.last_result = None
        self.live_times = []
        self.live_arrivals = []
        self._commit_revision = 0
        self._displayed_revision = 0
        self._before = None
        self._revision = 0
        self._changed = False
        self._closing = False
        self._syncing = False
        self._save_failed = False
        self._save_error = ""
        self._layer_panel_signature = None
        self.undo_stack = QUndoStack(self)
        self.live_timer = QTimer(self)
        self.live_timer.setSingleShot(True)
        self.live_timer.setInterval(30)
        self.live_timer.timeout.connect(self.request_live)
        self.theme.controls.update(effective_values(theme))
        self.preview, self.is_sample = preview_session(session)
        self._initial_design = copy.deepcopy(theme.design)
        self._initial_values = copy.deepcopy(theme.controls)
        self._build_ui()
        self.worker = EditorWorker(self.preview, theme, self)
        self.worker.committed.connect(self._committed)
        self.worker.failed.connect(self._failed)
        self.worker.status.connect(self.status.setText)
        self.live = LiveParts(self)
        self.live.frame.connect(self._frame)
        self.live.failed.connect(self._failed)
        self.worker.start()
        QTimer.singleShot(0, lambda: self.request_live(commit=True))

    def snapshot(self):
        return {"values":copy.deepcopy(self.theme.controls),
                "geometry":{name:getattr(self.session.geom,name) for name in GEOMETRY_FIELDS},
                "locked":list(self.theme.locked_parts), "design":copy.deepcopy(self.theme.design)}

    def _build_ui(self):
        layout = QVBoxLayout(self)
        toolbar = QHBoxLayout()
        self.scope = QComboBox()
        for value, title in SCOPE_LABELS.items():
            self.scope.addItem(title, value)
        self.scope.addItem("آغاز دسته‌بندی — زیرمرحله‌ی چهارم", "category_intro")
        self.scope.model().item(self.scope.count()-1).setEnabled(False)
        self.scope.currentIndexChanged.connect(self._scope_changed)
        toolbar.addWidget(self.scope)
        self.mode = QComboBox()
        for title, mode in (("ویرایش یک کارت", "card"), ("همه‌ی کارت‌ها", "all"), ("اجزای صفحه", "page")):
            self.mode.addItem(title,mode)
        self.mode.currentIndexChanged.connect(self._mode_changed)
        toolbar.addWidget(self.mode)
        self.page_combo = QComboBox()
        for page in self.preview.plan.pages:
            if self.theme.design or page.kind in ("products", "cover", "back") or any(part["page"] == page.kind for part in self.theme.parts):
                name = {"cover":"جلد","products":"کالاها","index":"فهرست","back":"پشت جلد"}.get(page.kind,page.kind)
                self.page_combo.addItem(f"{page.index+1} — {name}",page.index)
        first_product = next((page.index for page in self.preview.plan.pages if page.kind=="products"),0)
        self.page_combo.setCurrentIndex(self.page_combo.findData(first_product))
        self.page_combo.currentIndexChanged.connect(self._page_changed)
        toolbar.addWidget(self.page_combo)
        if self.theme.id == "rows":
            self.row_layout_button = QPushButton("چیدمان ردیفی تک‌ستونی")
            self.row_layout_button.setToolTip("یک ستون تمام‌عرض با تصویر بزرگ و اطلاعات افقی، مطابق مرجع")
            self.row_layout_button.clicked.connect(self.apply_row_layout)
            toolbar.addWidget(self.row_layout_button)
        toolbar.addWidget(QLabel("بزرگ‌نمایی:"))
        self.zoom = QSlider(Qt.Orientation.Horizontal)
        self.zoom.setRange(2,6)
        self.zoom.setValue(3)
        self.zoom.setMaximumWidth(120)
        toolbar.addWidget(self.zoom)
        undo = self.undo_stack.createUndoAction(self,"واگرد")
        undo.setShortcut(QKeySequence.StandardKey.Undo)
        redo = self.undo_stack.createRedoAction(self,"ازنو")
        redo.setShortcuts([QKeySequence("Ctrl+Y"),QKeySequence("Ctrl+Shift+Z")])
        self.addActions([undo,redo])
        for action in (undo,redo):
            button = QPushButton()
            button.setText(action.text())
            button.clicked.connect(action.trigger)
            toolbar.addWidget(button)
        layout.addLayout(toolbar)
        self.status = QLabel("در حال آماده‌کردن ویرایشگر؛ تغییر روی همه‌ی کارت‌ها اعمال می‌شود.")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        split = QSplitter()
        self.canvas = PartCanvas(self.theme.editor_parts)
        self.canvas.values = dict(self.theme.controls)
        self.canvas.geometry = self.snapshot()["geometry"]
        self.canvas.locked = set(self.theme.locked_parts)
        self.canvas.gestureStarted.connect(self.begin_gesture)
        self.canvas.valuesDragged.connect(self.drag_values)
        self.canvas.gestureFinished.connect(self.end_gesture)
        self.canvas.selectedChanged.connect(self._selection)
        self.canvas.warningChanged.connect(self._warnings)
        self.zoom.valueChanged.connect(self.canvas.set_zoom)
        split.addWidget(self.canvas)
        panel_scroll = QScrollArea()
        panel_scroll.setWidgetResizable(True)
        panel_scroll.setMinimumWidth(300)
        panel_scroll.setMaximumWidth(360)
        panel = QWidget()
        panel_layout = QVBoxLayout(panel)
        self.convert_button = QPushButton("ساخت نسخه‌ی قابل طراحی")
        self.convert_button.clicked.connect(self._convert_dialog)
        panel_layout.addWidget(self.convert_button)
        self.save_as_button = QPushButton("ذخیره به‌عنوان تم جدید")
        self.save_as_button.clicked.connect(self._save_as_dialog)
        panel_layout.addWidget(self.save_as_button)
        self.layer_box = QGroupBox("لایه‌های کارت")
        self.layer_box.setToolTip("فهرست از جلو به پشت است؛ ترتیب را با کشیدن یا دکمه‌ها تغییر دهید.")
        layer_layout = QVBoxLayout(self.layer_box)
        create_button = QPushButton("ساخت طرح این محدوده")
        create_button.setToolTip("جایگزینی قالب قبلی این محدوده با یک طرح خالی؛ قابل واگرد")
        create_button.clicked.connect(self._create_scope)
        layer_layout.addWidget(create_button)
        self.insert_button = QPushButton("درج SVG")
        self.insert_button.clicked.connect(self._insert_dialog)
        layer_layout.addWidget(self.insert_button)
        for label, callback in (("افزودن جایگاه داده",self._add_binding_dialog),
                                ("افزودن متن ثابت",self._add_text_dialog),
                                ("افزودن تصویر ثابت",self._add_image_dialog)):
            button = QPushButton(label)
            button.clicked.connect(callback)
            layer_layout.addWidget(button)
        self.overlap = QCheckBox("اجازه‌ی هم‌پوشانی با محتوا")
        self.overlap.toggled.connect(lambda value:self.change_layer("allow_overlap",value))
        layer_layout.addWidget(self.overlap)
        self.layer_list = QListWidget()
        self.layer_list.setMinimumWidth(100)
        self.layer_list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.layer_list.setMaximumHeight(170)
        self.layer_list.setMinimumHeight(130)
        self.layer_list.currentItemChanged.connect(lambda item, _old: self.canvas.select_part(item.data(Qt.ItemDataRole.UserRole)) if item and not self._syncing else None)
        self.layer_list.model().rowsMoved.connect(self._list_reordered)
        layer_layout.addWidget(self.layer_list)
        operations = QHBoxLayout()
        for label, callback in (("تکثیر",self.duplicate_layer),("حذف",self.delete_layer),
                                ("جایگزینی فایل",self._replace_dialog)):
            button = QPushButton(label)
            button.setFixedWidth(112 if label=="جایگزینی فایل" else 60)
            button.clicked.connect(callback)
            operations.addWidget(button)
        layer_layout.addLayout(operations)
        order_buttons = QHBoxLayout()
        for label, amount in (("جلو",1),("عقب",-1),("اول",100),("آخر",-100)):
            button = QPushButton(label)
            button.setFixedWidth(56)
            button.clicked.connect(lambda _checked=False, amount=amount:self.move_layer(amount))
            order_buttons.addWidget(button)
        layer_layout.addLayout(order_buttons)
        self.layer_name = QLineEdit()
        self.layer_name.editingFinished.connect(lambda:self.change_layer("name",self.layer_name.text().strip()) if self.layer_name.text().strip() else None)
        layer_layout.addWidget(self.layer_name)
        self.layer_visible = QCheckBox("نمایش در پیش‌نمایش و PDF")
        self.layer_visible.toggled.connect(lambda value:self.change_layer("visible",value))
        self.layer_ratio = QCheckBox("حفظ نسبت اندازه")
        self.layer_ratio.toggled.connect(lambda value:self.change_layer("keep_ratio",value))
        layer_layout.addWidget(self.layer_visible)
        layer_layout.addWidget(self.layer_ratio)
        layer_form = QFormLayout()
        layer_form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.layer_editors = {}
        for prop, title, low, high, suffix in (("x","افقی",-1000,1000," mm"),("y","عمودی",-1000,1000," mm"),
                ("w","عرض",.5,1000," mm"),("h","ارتفاع",.5,1000," mm"),
                ("rotation","چرخش",-360,360,"°"),("opacity","شفافیت",0,100,"٪"),
                ("font-size","اندازه نوشته",.5,1000," mm"),
                ("line-height","ارتفاع خط",.5,1000," mm"),
                ("pad-top","فاصله داخلی بالا",0,1000," mm"),
                ("pad-bottom","فاصله داخلی پایین",0,1000," mm")):
            widget = QDoubleSpinBox()
            widget.setRange(low,high)
            widget.setDecimals(2)
            widget.setSuffix(suffix)
            widget.setSingleStep(1 if prop in ("rotation","opacity") else .5)
            widget.valueChanged.connect(lambda value, prop=prop:self.change_layer(prop,value/100 if prop=="opacity" else value))
            layer_form.addRow(title,widget)
            self.layer_editors[prop] = widget
        self.layer_align = QComboBox()
        for label,value in (("راست","right"),("وسط","center"),("چپ","left")):
            self.layer_align.addItem(label,value)
        self.layer_align.currentIndexChanged.connect(lambda _index:self.change_layer("align",self.layer_align.currentData()))
        layer_form.addRow("تراز نوشته",self.layer_align)
        self.binding_combo = QComboBox()
        self.binding_combo.currentIndexChanged.connect(lambda _:self.change_layer("binding",self.binding_combo.currentData()))
        layer_form.addRow("اتصال داده",self.binding_combo)
        self.fixed_text = QLineEdit()
        self.fixed_text.editingFinished.connect(lambda:self.change_layer("text",self.fixed_text.text()))
        layer_form.addRow("متن ثابت",self.fixed_text)
        self.anchor_x, self.anchor_y = QComboBox(), QComboBox()
        for label,value in (("چپ","left"),("مرکز","center"),("راست","right")):
            self.anchor_x.addItem(label,value)
        for label,value in (("بالا","top"),("مرکز","center"),("پایین","bottom")):
            self.anchor_y.addItem(label,value)
        for widget in (self.anchor_x,self.anchor_y):
            widget.currentIndexChanged.connect(lambda _:self.change_layer("anchor",{"x":self.anchor_x.currentData(),"y":self.anchor_y.currentData()}))
        layer_form.addRow("اتصال افقی",self.anchor_x)
        layer_form.addRow("اتصال عمودی",self.anchor_y)
        self.fit_combo = QComboBox()
        self.fit_combo.addItem("نمایش کامل","contain")
        self.fit_combo.addItem("پرکردن و برش","cover")
        self.fit_combo.currentIndexChanged.connect(lambda _:self.change_layer("fit",self.fit_combo.currentData()))
        layer_form.addRow("قرارگیری در کادر",self.fit_combo)
        color_button = QPushButton("رنگ متن…")
        color_button.clicked.connect(self._color_dialog)
        layer_form.addRow(color_button)
        self.lines_spin = QDoubleSpinBox()
        self.lines_spin.setRange(1,100)
        self.lines_spin.setDecimals(0)
        self.lines_spin.valueChanged.connect(lambda value:self.change_layer("lines",int(value)))
        layer_form.addRow("حداکثر سطر",self.lines_spin)
        self.target_pages = {}
        for kind,label in (("products","محصولات"),("cover","جلد"),("back","پشت جلد"),("index","فهرست"),("static","صفحه تصویری")):
            widget = QCheckBox("اعمال روی "+label)
            widget.toggled.connect(self._targets_changed)
            self.target_pages[kind] = widget
            layer_form.addRow(widget)
        layer_layout.addLayout(layer_form)
        panel_layout.addWidget(self.layer_box)
        self.part_combo = QComboBox()
        for part in self.theme.editor_parts:
            self.part_combo.addItem(part["name"],part["id"])
        self.part_combo.currentIndexChanged.connect(lambda _index:self.canvas.select_part(self.part_combo.currentData()))
        panel_layout.addWidget(self.part_combo)
        self.lock_button = QCheckBox("قفل کردن بخش")
        self.lock_button.toggled.connect(self._lock)
        panel_layout.addWidget(self.lock_button)
        reset = QPushButton("بازنشانی این بخش")
        reset.clicked.connect(self.reset_part)
        panel_layout.addWidget(reset)
        reset_all = QPushButton("بازنشانی چیدمان محدوده‌ی انتخاب‌شده")
        reset_all.clicked.connect(self.reset_cards)
        panel_layout.addWidget(reset_all)
        restore = QPushButton("بازگردانی طرح اولیه‌ی نشست…")
        restore.clicked.connect(self._restore_design)
        panel_layout.addWidget(restore)
        self.editors = {}
        self.legacy_boxes = []
        groups = {}
        for definition in self.theme.all_control_defs():
            if not definition.get("part") or definition["part"].startswith("layer-"):
                continue
            group = definition["group"]
            if group not in groups or groups[group][1] == 8:
                box = QGroupBox(group)
                self.legacy_boxes.append(box)
                form = QFormLayout(box)
                panel_layout.addWidget(box)
                groups[group] = (form,0)
            form,count = groups[group]
            cid = definition["id"]
            if definition["type"] == "choice":
                editor = QComboBox()
                editor.addItems(definition["options"])
                editor.setCurrentText(str(self.theme.v(cid)))
                editor.currentTextChanged.connect(lambda value,cid=cid:self.panel_change(cid,value))
            else:
                editor = QDoubleSpinBox()
                editor.setDecimals(2)
                editor.setRange(definition["min"],definition["max"])
                editor.setSingleStep(.5)
                editor.setSuffix(" mm")
                editor.setValue(float(self.theme.v(cid)))
                editor.valueChanged.connect(lambda value,cid=cid:self.panel_change(cid,value))
            editor.setToolTip(definition["help"])
            self.editors[cid] = editor
            form.addRow(definition["name"],editor)
            groups[group] = (form,count+1)
        geometry_box = QGroupBox("هندسه‌ی کارت و صفحه")
        form = QFormLayout(geometry_box)
        for name in (*GEOMETRY_FIELDS[:7], "header_h", "page_header_h", "page_footer_h"):
            editor = QDoubleSpinBox()
            editor.setRange(15 if name=="card_h" else 0,500 if name=="card_h" else 70)
            editor.setDecimals(2)
            editor.setSuffix(" mm")
            editor.setValue(getattr(self.session.geom,name))
            editor.valueChanged.connect(lambda value,name=name:self.panel_change("engine:"+name,value))
            self.editors["engine:"+name] = editor
            form.addRow(self.canvas.geometry_labels[name],editor)
        panel_layout.addWidget(geometry_box)
        panel_layout.addStretch()
        panel_scroll.setWidget(panel)
        split.addWidget(panel_scroll)
        split.setStretchFactor(0,1)
        layout.addWidget(split,1)
        self.warning = QLabel("")
        self.warning.setStyleSheet("color:#C62828")
        self.warning.setWordWrap(True)
        layout.addWidget(self.warning)
        layout.addWidget(QLabel("جهت‌ها: ۰٫۵mm | Shift+جهت: ۲mm | Shift+کشیدن: قفل محور | Alt: بدون چسبیدن | Ctrl+Z / Ctrl+Y"))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.close)
        layout.addWidget(buttons)
        self._sync_layers()

    def _sync_layers(self):
        signature = repr((self.theme.parts,self.theme.design,self.theme.locked_parts,
            self.scope.currentData(), {k:v for k,v in self.theme.controls.items() if k.startswith("layout-")},
            [(layer["id"],current(self.theme,layer,"name"),current(self.theme,layer,"locked"),
              current(self.theme,layer,"visible"),current(self.theme,layer,"allow_overlap"),
              current(self.theme,layer,"binding"),current(self.theme,layer,"lines")) for layer in all_layers(self.theme)]))
        if signature == self._layer_panel_signature:
            return
        self._layer_panel_signature = signature
        parts = self.theme.editor_parts
        self.canvas.parts = {part["id"]:part for part in parts}
        self.canvas.names = {part["id"]:part["name"] for part in parts}
        self.canvas.boxes = [box for box in self.canvas.boxes if box["id"] in self.canvas.parts
                             and self.theme.controls.get(key(box["id"],"visible"),True)]
        self.canvas.locked = set(self.theme.locked_parts) | {
            "layer-"+layer["id"] for layer in all_layers(self.theme) if current(self.theme,layer,"locked")}
        self.canvas.active_scope = self.scope.currentData() if self.theme.design else None
        self.layer_box.setVisible(bool(self.theme.design))
        self.layer_box.setTitle("لایه‌ها — "+self.scope.currentText())
        targets = self.theme.controls.get(f"layout-{self.scope.currentData()}-page_types",
            self.theme.design.get("layouts",{}).get(self.scope.currentData(),{}).get("page_types",["products"]))
        for kind,widget in self.target_pages.items():
            widget.blockSignals(True)
            widget.setVisible(self.scope.currentData() in ("page_header","page_footer"))
            widget.setChecked(kind in targets)
            widget.blockSignals(False)
        self.convert_button.setVisible(not self.theme.design)
        self.part_combo.setVisible(not self.theme.design)
        for box in self.legacy_boxes:
            box.setVisible(not self.theme.design)
        if hasattr(self,"row_layout_button"):
            self.row_layout_button.setVisible(not self.theme.design)
        self.part_combo.blockSignals(True)
        self.part_combo.clear()
        for part in parts:
            self.part_combo.addItem(part["name"],part["id"])
        self.part_combo.setCurrentIndex(self.part_combo.findData(self.canvas.selected))
        self.part_combo.blockSignals(False)
        self.layer_list.blockSignals(True)
        self.layer_list.clear()
        for layer in reversed(ordered_layers(self.theme, self.scope.currentData())):
            title = current(self.theme,layer,"name")
            title += {"svg":" [SVG]","binding":" [داده]","text":" [متن]","image":" [تصویر]"}[layer["type"]]
            title += " [قفل]" if current(self.theme,layer,"locked") else ""
            title += " [مخفی]" if not current(self.theme,layer,"visible") else ""
            item = QListWidgetItem(title)
            item.setData(Qt.ItemDataRole.UserRole,"layer-"+layer["id"])
            self.layer_list.addItem(item)
        self.layer_list.blockSignals(False)

    def selected_layer(self):
        return next((layer for layer in all_layers(self.theme)
                      if "layer-"+layer["id"]==self.canvas.selected),None)

    def _ensure_scope(self):
        if not self.theme.design:
            raise ValueError("ابتدا نسخه‌ی قابل طراحی بسازید.")
        scope = self.scope.currentData()
        width,height = scope_size(self.session.geom,scope)
        if height <= 0:
            raise ValueError("ارتفاع این ناحیه صفر است؛ ابتدا ارتفاع سربرگ یا پابرگ را در هندسه تعیین کنید.")
        self.theme.design["layouts"].setdefault(scope, {
            "reference_size_mm":{"w":width,"h":height},"clip":"bounds","layers":[]})

    def _create_scope(self):
        if self.scope.currentData() in self.theme.design.get("layouts",{}):
            self.status.setText("طرح این محدوده وجود دارد؛ لایه اضافه یا ویرایش کنید.")
            return
        before = self.snapshot()
        try:
            self._ensure_scope()
            self._push_layer_change(before,"ساخت طرح محدوده")
        except ValueError as exc:
            self._failed(str(exc))

    def add_content(self, kind, *, binding="", text="", path="", name=None):
        scope = self.scope.currentData()
        if kind == "binding" and binding not in BINDINGS[scope]:
            raise ValueError("این داده در محدوده‌ی انتخاب‌شده مجاز نیست.")
        before = self.snapshot()
        asset = import_image(self.theme.folder,path) if kind == "image" else ""
        self._ensure_scope()
        if len(layout_layers(self.theme,scope)) >= 100:
            raise ValueError("سقف محدوده ۱۰۰ لایه است.")
        layer = new_content(kind,name or binding or ("متن ثابت" if kind=="text" else "تصویر ثابت"),
                            *scope_size(self.session.geom,scope),binding=binding,text=text,asset=asset)
        order = [entry["id"] for entry in ordered_layers(self.theme,scope)]
        layout_layers(self.theme,scope).append(layer)
        self.theme.controls[f"layout-{scope}-order"] = order+[layer["id"]]
        self.canvas.selected = "layer-"+layer["id"]
        self._push_layer_change(before,"افزودن جایگاه یا محتوای ثابت")
        return layer["id"]

    def _add_binding_dialog(self):
        choices = sorted(BINDINGS[self.scope.currentData()])
        labels = [self._binding_label(value) for value in choices]
        choice,ok = QInputDialog.getItem(self,"جایگاه داده","داده‌ی متصل به این محدوده:",labels,0,False)
        if ok:
            try:
                self.add_content("binding",binding=choices[labels.index(choice)],name=choice)
            except (OSError,ValueError) as exc:
                self._failed(str(exc))

    def _binding_label(self, value):
        labels = {"item.name":"نام کالا","item.code":"کد کالا","item.price":"قیمت کالا","item.image":"تصویر کالا",
                  "group.title":"عنوان گروه","group.path":"مسیر گروه","group.image":"تصویر گروه",
                  "page.number":"شماره صفحه","page.total":"تعداد کل صفحه‌ها",
                  "brand.name":"نام برند","brand.cover_title":"عنوان کاتالوگ","brand.cover_sub":"زیرعنوان کاتالوگ",
                  "brand.footer":"اطلاعات پابرگ","brand.logo":"نشان برند"}
        if value.startswith("item.extra."):
            field = value.split(".")[-1]
            return "مشخصات: "+self.session.extra_labels.get(field,field)
        return labels.get(value,value)

    def _add_text_dialog(self):
        text,ok = QInputDialog.getMultiLineText(self,"متن ثابت","متن:")
        if ok:
            try:
                self.add_content("text",text=text)
            except ValueError as exc:
                self._failed(str(exc))

    def _add_image_dialog(self):
        path,_ = QFileDialog.getOpenFileName(self,"تصویر ثابت محلی","","Images (*.png *.jpg *.jpeg)")
        if path:
            try:
                self.add_content("image",path=path)
            except (OSError,ValueError) as exc:
                self._failed(str(exc))

    def _color_dialog(self):
        layer = self.selected_layer()
        if layer and content_kind(self.theme,layer)=="text":
            color = QColorDialog.getColor(parent=self,title="رنگ متن")
            if color.isValid():
                self.change_layer("color",color.name())

    def _targets_changed(self):
        if self._syncing or self.scope.currentData() not in ("page_header","page_footer"):
            return
        scope = self.scope.currentData()
        if scope not in self.theme.design.get("layouts",{}):
            return
        targets = [kind for kind,widget in self.target_pages.items() if widget.isChecked()]
        if not targets:
            self._sync()
            return
        before = self.snapshot()
        self.theme.controls[f"layout-{scope}-page_types"] = targets
        self._push_layer_change(before,"صفحه‌های هدف محدوده")

    def _scope_changed(self):
        if not hasattr(self,"worker"):
            return
        scope = self.scope.currentData()
        self.canvas.selected = ""
        self._layer_panel_signature = None
        if scope in ("cover","back"):
            index = next((p.index for p in self.preview.plan.pages if p.kind==scope),None)
            if index is not None:
                self.page_combo.setCurrentIndex(self.page_combo.findData(index))
        else:
            index = next((p.index for p in self.preview.plan.pages if p.kind=="products"),None)
            if index is not None:
                self.page_combo.setCurrentIndex(self.page_combo.findData(index))
        self.mode.setCurrentIndex(self.mode.findData("card" if scope=="card" else "page"))
        self._sync()
        self.request_live(commit=True)

    def _restore_design(self):
        if QMessageBox.question(self,"بازگردانی طرح اولیه","لایه‌های افزوده و حذف‌شده و مقادیر به آغاز این نشست برمی‌گردند. ادامه؟") != QMessageBox.StandardButton.Yes:
            return
        before = self.snapshot()
        after = copy.deepcopy(before)
        after.update(design=copy.deepcopy(self._initial_design),values=copy.deepcopy(self._initial_values))
        self.undo_stack.push(_Change(self,before,after,"بازگردانی طرح اولیه"))

    def _push_layer_change(self, before, title):
        self.theme.controls = layer_values(self.theme)
        try:
            validate_design(self.theme.design,self.theme.controls,self.theme.folder)
        except (ValueError,OSError):
            self.theme.design = copy.deepcopy(before["design"])
            self.theme.controls = copy.deepcopy(before["values"])
            raise
        after = self.snapshot()
        if before != after:
            self.undo_stack.push(_Change(self,before,after,title))

    def change_layer(self, prop, value):
        if self._syncing:
            return
        layer = self.selected_layer()
        if not layer or (current(self.theme,layer,"locked") and prop != "locked"):
            return
        if prop == "binding" and value:
            old_image = content_kind(self.theme, layer) == "image"
            new_image = value in ("item.image","group.image","brand.logo")
            if old_image != new_image:
                self.status.setText("برای تغییر نوع متن/تصویر، جایگاه تازه اضافه کنید.")
                return
        if prop in ("x","y"):
            value -= anchor_offset(self.theme,layer,self.session.geom)[0 if prop=="x" else 1]
        if prop in self.layer_editors:
            bounded = self._bounded_changes({layer_key(layer["id"],prop):value})
            if not bounded:
                return
            value = bounded[layer_key(layer["id"],prop)]
        before = self.snapshot()
        if prop in ("w","h") and current(self.theme,layer,"keep_ratio") and (
                content_kind(self.theme,layer) != "text"):
            other = "h" if prop=="w" else "w"
            scaled = current(self.theme,layer,other)*value/current(self.theme,layer,prop)
            if not .5 <= scaled <= 1000:
                return
            self.theme.controls[layer_key(layer["id"],other)] = scaled
        self.theme.controls[layer_key(layer["id"],prop)] = value
        self._push_layer_change(before,"تغییر لایه")

    def insert_svg(self, path, name=None):
        if not self.theme.design:
            raise ValueError("ابتدا نسخه‌ی قابل طراحی بسازید.")
        before = self.snapshot()
        info = inspect_svg(path)
        scope = self.scope.currentData()
        if len(layout_layers(self.theme,scope)) >= 100:
            raise ValueError("سقف کارت ۱۰۰ لایه است.")
        asset = import_svg(self.theme.folder,info)
        layer = new_svg(info,asset,name or os.path.splitext(os.path.basename(path))[0],
                          *scope_size(self.session.geom,scope))
        self._ensure_scope()
        order = [entry["id"] for entry in ordered_layers(self.theme,scope)]
        layout_layers(self.theme,scope).append(layer)
        self.theme.controls[f"layout-{scope}-order"] = order + [layer["id"]]
        self.canvas.selected = "layer-"+layer["id"]
        self._push_layer_change(before,"درج SVG")
        if scope == "card" and self.mode.currentData() == "page":
            self.mode.setCurrentIndex(self.mode.findData("card"))
        self.status.setText(info.report+"؛ تثبیت PDF در حال انجام است.")
        return layer["id"]

    def replace_svg(self, path):
        layer = self.selected_layer()
        if not layer or layer["type"] != "svg" or current(self.theme,layer,"locked"):
            return
        info = inspect_svg(path)
        asset = import_svg(self.theme.folder,info)
        self.change_layer("asset",asset)
        self.status.setText(info.report)

    def duplicate_layer(self):
        layer = self.selected_layer()
        scope = self.scope.currentData()
        if not layer or current(self.theme,layer,"locked") or len(layout_layers(self.theme,scope)) >= 100:
            return
        before = self.snapshot()
        order = [entry["id"] for entry in ordered_layers(self.theme,scope)]
        duplicate = copy.deepcopy(layer)
        duplicate["id"] = "copy-"+uuid.uuid4().hex[:12]
        duplicate["name"] = current(self.theme,layer,"name")+" — کپی"
        for prop in ("asset","fit","binding","text","anchor","lines","allow_overlap","color"):
            if current(self.theme,layer,prop) is not None:
                duplicate[prop] = current(self.theme,layer,prop)
        duplicate["defaults"] = {prop:current(self.theme,layer,prop) for prop in layer["defaults"]}
        layout_layers(self.theme,scope).append(duplicate)
        order.insert(order.index(layer["id"])+1,duplicate["id"])
        self.theme.controls[f"layout-{scope}-order"] = order
        self.canvas.selected = "layer-"+duplicate["id"]
        self._push_layer_change(before,"تکثیر لایه")

    def delete_layer(self):
        layer = self.selected_layer()
        if not layer or current(self.theme,layer,"locked"):
            return
        before = self.snapshot()
        scope = layer_scope(self.theme,layer)
        order = [entry["id"] for entry in ordered_layers(self.theme,scope) if entry != layer]
        layout_layers(self.theme,scope).remove(layer)
        self.theme.controls = {cid:value for cid,value in self.theme.controls.items()
                               if not cid.startswith(layer_key(layer["id"],""))}
        self.theme.controls[f"layout-{scope}-order"] = order
        self.canvas.selected = ""
        self._push_layer_change(before,"حذف لایه")

    def move_layer(self, amount):
        layer = self.selected_layer()
        if not layer or current(self.theme,layer,"locked"):
            return
        scope = layer_scope(self.theme,layer)
        order = [entry["id"] for entry in ordered_layers(self.theme,scope)]
        index = order.index(layer["id"])
        order.pop(index)
        order.insert(max(0,min(len(order),index+amount)),layer["id"])
        before = self.snapshot()
        self.theme.controls[f"layout-{scope}-order"] = order
        self._push_layer_change(before,"ترتیب لایه‌ها")

    def _list_reordered(self, *_args):
        if self._syncing:
            return
        if self.selected_layer() and current(self.theme,self.selected_layer(),"locked"):
            QTimer.singleShot(0,self._sync)
            return
        before = self.snapshot()
        self.theme.controls[f"layout-{self.scope.currentData()}-order"] = [self.layer_list.item(i).data(Qt.ItemDataRole.UserRole)[6:]
                                                   for i in reversed(range(self.layer_list.count()))]
        # Defer rebuilding the list until Qt has finished its internal move.
        QTimer.singleShot(0,lambda:self._push_layer_change(before,"ترتیب لایه‌ها"))

    def _file_action(self, title, action):
        path,_ = QFileDialog.getOpenFileName(self,title,"","SVG (*.svg)")
        if path:
            try:
                action(path)
            except (OSError,ValueError) as exc:
                self._failed(str(exc))

    def _insert_dialog(self):
        self._file_action("درج SVG",self._prepare_insert)

    def _prepare_insert(self, path):
        info = inspect_svg(path)
        layer = new_svg(info,"",os.path.basename(path),*scope_size(self.session.geom,self.scope.currentData()))
        defaults = layer["defaults"]
        answer = QMessageBox.question(self,"اندازه‌ی اولیه‌ی SVG",info.report+
            f"\nاندازه‌ی درج: {defaults['w']:.2f} × {defaults['h']:.2f} mm؛ نسبت حفظ می‌شود.\nدرج شود؟")
        if answer == QMessageBox.StandardButton.Yes:
            self.insert_svg(path)

    def _replace_dialog(self):
        layer = self.selected_layer()
        if layer and layer["type"] == "image":
            path,_ = QFileDialog.getOpenFileName(self,"جایگزینی تصویر با حفظ جایگاه","","Images (*.png *.jpg *.jpeg)")
            if path:
                try:
                    self.change_layer("asset",import_image(self.theme.folder,path))
                except (OSError,ValueError) as exc:
                    self._failed(str(exc))
        else:
            self._file_action("جایگزینی SVG با حفظ جایگاه",self.replace_svg)

    def save_as(self, folder, name, convert=False):
        if os.path.exists(folder):
            raise ValueError("پوشه‌ی مقصد وجود دارد؛ نام تازه انتخاب کنید.")
        saved = convert_card(self.theme,self.session.geom.card_w,self.session.geom.card_h) if convert else copy.deepcopy(self.theme)
        saved.id = "design-"+uuid.uuid4().hex[:12]
        saved.name = name
        save_theme(saved,folder)
        saved.folder = os.path.abspath(folder)
        self.theme.__dict__.update(saved.__dict__)
        self.theme.controls = layer_values(self.theme)
        self.undo_stack.clear()
        self._initial_design = copy.deepcopy(self.theme.design)
        self._initial_values = copy.deepcopy(self.theme.controls)
        self.canvas.selected = ""
        if self.persist and self.parent() is not None and os.environ.get("CATSTUDIO_NO_AUTOSAVE") != "1":
            from catstudio.core.settings import update_settings
            update_settings(cs_theme_folder=self.theme.folder)
        self._sync()
        self.request_live(commit=True)

    def _save_as_dialog(self, _checked=False, convert=False):
        name,ok = QInputDialog.getText(self,"تم جدید","نام تم:")
        if not ok or not name.strip() or any(c in name for c in '<>:"/\\|?*') or name.strip() in (".",".."):
            return
        parent = QFileDialog.getExistingDirectory(self,"پوشه‌ی مادر تم جدید",os.path.dirname(self.theme.folder))
        if parent:
            try:
                self.save_as(os.path.join(parent,name.strip()),name.strip(),convert)
            except (OSError,ValueError) as exc:
                self._failed(str(exc))

    def _convert_dialog(self):
        self._save_as_dialog(convert=True)

    def begin_gesture(self):
        self._before = self.snapshot()
        self.live_times.clear()
        self.live_arrivals.clear()

    def _bounded_changes(self, changes):
        result = {}
        for cid,value in changes.items():
            definition = next((definition for definition in self.theme.all_control_defs()
                               if definition["id"]==cid),None)
            if definition and definition.get("part"):
                pid = definition["part"]
                if pid in self.canvas.locked:
                    continue
                part = next(part for part in self.theme.editor_parts if part["id"]==pid)
                field = definition["field"]
                constraints = part.get("constraints",{})
                if field in ("x","y") and constraints.get("locked_axis","") in (field,"both"):
                    continue
                if field in ("w","h") and not constraints.get("resizable",True):
                    continue
                if field != "align":
                    low,high = limits(part,field)
                    value = max(low,min(high,float(value)))
                elif value not in ("راست","وسط","چپ","right","center","left"):
                    continue
                result[cid]=value
            elif cid.startswith("engine:"):
                name = cid.split(":",1)[1]
                if name in GEOMETRY_FIELDS:
                    geom=self.session.geom
                    value=max(15 if name=="card_h" else 0,float(value))
                    if name=="card_h":
                        maximum=geom.usable_h-geom.header_h-geom.gap_y
                    elif name=="gap_x":
                        maximum=(geom.page_w-geom.margin_left-geom.margin_right-geom.cols*10)/max(1,geom.cols-1)
                    elif name=="gap_y":
                        maximum=(geom.usable_h-geom.header_h-geom.card_h)/2
                    elif name in ("margin_left","margin_right"):
                        opposite=geom.margin_right if name=="margin_left" else geom.margin_left
                        maximum=geom.page_w-opposite-geom.cols*10-(geom.cols-1)*geom.gap_x
                    elif name in ("margin_top","margin_bottom"):
                        opposite=geom.margin_bottom if name=="margin_top" else geom.margin_top
                        maximum=geom.page_h-opposite-geom.header_h-geom.gap_y-geom.card_h
                    else:
                        maximum=1000
                    result[cid]=min(value,max(15 if name=="card_h" else 0,maximum))
        return result

    def drag_values(self, changes):
        for cid,value in self._bounded_changes(changes).items():
            if cid.startswith("engine:"):
                setattr(self.session.geom,cid.split(":",1)[1],value)
            else:
                self.theme.controls[cid]=value
        self._sync()
        if not self.live_timer.isActive():
            self.live_timer.start()

    def end_gesture(self):
        self.live_timer.stop()
        before,self._before = self._before,None
        after = self.snapshot()
        if before is not None and before != after:
            self.undo_stack.push(_Change(self,before,after,"تغییر چیدمان"))
        else:
            self.request_live(commit=True)

    def panel_change(self, cid, value):
        if self._syncing:
            return
        self.begin_gesture()
        self.drag_values({cid:value})
        self.end_gesture()

    def external_changed(self):
        self._sync()
        self.request_live(commit=True)

    def apply_snapshot(self, state, commit=False):
        self.theme.controls = copy.deepcopy(state["values"])
        self.theme.design = copy.deepcopy(state["design"])
        for name,value in state["geometry"].items():
            setattr(self.session.geom,name,value)
        self.theme.locked_parts = list(state["locked"])
        self.theme.layout_geometry = dict(state["geometry"])
        if self.persist and self.parent() is not None and os.environ.get("CATSTUDIO_NO_AUTOSAVE") != "1":
            from catstudio.core.settings import update_settings
            update_settings(cs_theme_folder=self.theme.folder)
            update_settings(cs_page_regions={name:getattr(self.session.geom,name)
                            for name in ("page_header_h","page_footer_h")})
        if self.session.data and getattr(self.session.data,"items",None):
            self.session.plan = build_page_plan(self.session.data,self.session.struct,self.session.geom,
                                                 self.session.statics,ov=self.session.overrides)
        self.preview.geom = copy.deepcopy(self.session.geom)
        self.preview.plan = build_page_plan(self.preview.data,self.preview.struct,self.preview.geom,
                                            self.preview.statics,ov=self.preview.overrides)
        selected_index = self.page_combo.currentData()
        self.page_combo.blockSignals(True)
        self.page_combo.clear()
        for page in self.preview.plan.pages:
            if self.theme.design or page.kind in ("products", "cover", "back") or any(part["page"] == page.kind for part in self.theme.parts):
                name = {"cover":"جلد","products":"کالاها","index":"فهرست","back":"پشت جلد"}.get(page.kind,page.kind)
                self.page_combo.addItem(f"{page.index+1} — {name}",page.index)
        index = self.page_combo.findData(selected_index)
        self.page_combo.setCurrentIndex(max(0,index))
        self.page_combo.blockSignals(False)
        self._changed = True
        self._sync()
        if commit:
            self.live_timer.stop()
            self.request_live(commit=True)
            if self.persist:
                try:
                    save_values(self.theme)
                    self._save_failed = False
                    self._save_error = ""
                except (OSError,ValueError) as exc:
                    self._save_failed = True
                    self._save_error = str(exc)
                    self._failed(f"ذخیره‌ی چیدمان ناموفق بود: {exc}")

    def _capacity_text(self):
        geom = self.session.geom
        rows = max(0,int((geom.usable_h-geom.header_h+1e-9)//(geom.card_h+geom.gap_y)))
        source = "داده‌ی نمونه" if self.is_sample else "داده‌ی واقعی"
        scope = self.scope.currentData()
        hint = "؛ این نوع صفحه در پروژه خاموش است" if scope in ("cover","back") and not any(p.kind==scope for p in self.preview.plan.pages) else ""
        return f"{source} | تغییر روی همه‌ی نمونه‌های «{SCOPE_LABELS[scope]}» | ظرفیت: {rows} × {geom.cols}{hint}"

    def _sync(self):
        self._syncing = True
        try:
            state = self.snapshot()
            for cid,editor in self.editors.items():
                value = state["geometry"][cid.split(":",1)[1]] if cid.startswith("engine:") else self.theme.v(cid)
                if value is None:
                    editor.setEnabled(False)
                    continue
                editor.blockSignals(True)
                if isinstance(editor,QComboBox):
                    editor.setCurrentText(str(value))
                else:
                    editor.setValue(float(value))
                pid = next((part["id"] for part in self.theme.parts if cid.startswith("part-"+part["id"]+"-")),None)
                editor.setEnabled(pid not in self.theme.locked_parts)
                editor.blockSignals(False)
            self._sync_layers()
            self.canvas.update_values(self.theme.controls,state["geometry"])
            self._selection(self.canvas.selected)
            self.status.setText(self._capacity_text())
            self.valuesChanged.emit()
        finally:
            self._syncing = False

    def _selection(self, pid):
        self.part_combo.blockSignals(True)
        self.part_combo.setCurrentIndex(self.part_combo.findData(pid))
        self.part_combo.blockSignals(False)
        self.lock_button.blockSignals(True)
        self.lock_button.setChecked(pid in self.canvas.locked)
        self.lock_button.blockSignals(False)
        layer = self.selected_layer()
        for widget in (self.layer_name,self.layer_visible,self.layer_ratio,self.layer_align,self.overlap,
                       self.binding_combo,self.fixed_text,self.anchor_x,self.anchor_y,self.fit_combo,self.lines_spin,*self.layer_editors.values()):
            widget.setEnabled(layer is not None and pid not in self.canvas.locked)
        if layer:
            if self.scope.currentData() != layer_scope(self.theme,layer):
                self.scope.blockSignals(True)
                self.scope.setCurrentIndex(self.scope.findData(layer_scope(self.theme,layer)))
                self.scope.blockSignals(False)
                self._layer_panel_signature = None
                self._sync_layers()
            is_text = content_kind(self.theme,layer)=="text"
            offset = anchor_offset(self.theme,layer,self.session.geom)
            for prop, widget in self.layer_editors.items():
                widget.blockSignals(True)
                value = current(self.theme,layer,prop)
                if prop in ("x","y"):
                    value += offset[0 if prop=="x" else 1]
                widget.setValue(float(value if value is not None else widget.minimum())*(100 if prop=="opacity" else 1))
                if prop in ("font-size","line-height","pad-top","pad-bottom"):
                    widget.setEnabled(is_text and pid not in self.canvas.locked)
                widget.blockSignals(False)
            self.layer_align.blockSignals(True)
            self.layer_align.setCurrentIndex(self.layer_align.findData(current(self.theme,layer,"align")))
            self.layer_align.setEnabled(is_text and pid not in self.canvas.locked)
            self.layer_align.blockSignals(False)
            self.layer_ratio.setEnabled(not is_text and pid not in self.canvas.locked)
            self.fit_combo.setEnabled(layer["type"]=="svg" and pid not in self.canvas.locked)
            self.binding_combo.blockSignals(True)
            self.binding_combo.clear()
            for binding in sorted(BINDINGS[layer_scope(self.theme,layer)]):
                self.binding_combo.addItem(self._binding_label(binding),binding)
            self.binding_combo.setCurrentIndex(self.binding_combo.findData(current(self.theme,layer,"binding")))
            self.binding_combo.setEnabled(layer["type"]=="binding" and pid not in self.canvas.locked)
            self.binding_combo.blockSignals(False)
            self.fixed_text.setText(current(self.theme,layer,"text") or "")
            self.fixed_text.setEnabled(layer["type"]=="text" and pid not in self.canvas.locked)
            for widget,value in ((self.anchor_x,current(self.theme,layer,"anchor")["x"]),
                                 (self.anchor_y,current(self.theme,layer,"anchor")["y"]),
                                 (self.fit_combo,current(self.theme,layer,"fit"))):
                widget.blockSignals(True)
                widget.setCurrentIndex(widget.findData(value))
                widget.blockSignals(False)
            self.overlap.blockSignals(True)
            self.overlap.setChecked(current(self.theme,layer,"allow_overlap"))
            self.overlap.blockSignals(False)
            self.lines_spin.blockSignals(True)
            self.lines_spin.setValue(current(self.theme,layer,"lines") or 2)
            self.lines_spin.setEnabled(is_text and pid not in self.canvas.locked)
            self.lines_spin.blockSignals(False)
            for prop, widget in (("visible",self.layer_visible),("keep_ratio",self.layer_ratio)):
                widget.blockSignals(True)
                widget.setChecked(current(self.theme,layer,prop))
                widget.blockSignals(False)
            self.layer_name.setText(current(self.theme,layer,"name"))
            self.layer_list.blockSignals(True)
            for i in range(self.layer_list.count()):
                if self.layer_list.item(i).data(Qt.ItemDataRole.UserRole)==pid:
                    self.layer_list.setCurrentRow(i)
            self.layer_list.blockSignals(False)

    def _lock(self, locked):
        pid = self.canvas.selected
        if not pid:
            return
        if self.selected_layer():
            self.change_layer("locked",locked)
            return
        before = self.snapshot()
        after = copy.deepcopy(before)
        after["locked"] = sorted(set(before["locked"])|{pid}) if locked else [item for item in before["locked"] if item!=pid]
        self.undo_stack.push(_Change(self,before,after,"قفل بخش"))

    def reset_part(self):
        pid = self.canvas.selected
        part = next((part for part in self.theme.editor_parts if part["id"]==pid),None)
        if not part or pid in self.canvas.locked:
            return
        before = self.snapshot()
        after = copy.deepcopy(before)
        if part.get("layer_id"):
            after["values"] = {cid:value for cid,value in after["values"].items()
                               if not cid.startswith(pid+"-")}
            layer = self.selected_layer()
            after["values"].update({layer_key(layer["id"],prop):value for prop,value in layer["defaults"].items()})
            self.undo_stack.push(_Change(self,before,after,"بازنشانی لایه"))
            return
        after["values"].update({key(pid,field):part["defaults"][field] for field in fields(part)})
        self.undo_stack.push(_Change(self,before,after,"بازنشانی بخش"))

    def reset_cards(self):
        before = self.snapshot()
        after = copy.deepcopy(before)
        for part in self.theme.editor_parts:
            if ((part.get("scope")==self.scope.currentData()) or
                    (not part.get("layer_id") and part["page"]=="cards" and self.scope.currentData()=="card")) and part["id"] not in self.canvas.locked:
                if part.get("layer_id"):
                    after["values"] = {cid:value for cid,value in after["values"].items() if not cid.startswith(part["id"]+"-")}
                after["values"].update({key(part["id"],field):part["defaults"][field] for field in fields(part)})
        self.undo_stack.push(_Change(self,before,after,"بازنشانی چیدمان کارت"))

    def apply_row_layout(self):
        before = self.snapshot()
        after = copy.deepcopy(before)
        height = min(52, max(15, self.session.geom.usable_h-self.session.geom.header_h-self.session.geom.gap_y))
        after["geometry"].update(cols=1, card_h=height)
        width = self.session.geom.page_w-self.session.geom.margin_left-self.session.geom.margin_right
        image_width = min(48, width*.27)
        text_x = image_width+2+min(8,width*.08)
        text_width = max(.5,width-text_x-4)
        positions = {"image": (2, 12, image_width, 35), "name": (1.5, 1.5, max(.5,width-3), 9),
                     "code": (text_x, 18, text_width, 7), "price": (text_x, 29, text_width, 12)}
        for pid, rectangle in positions.items():
            if pid not in self.theme.locked_parts:
                after["values"].update(self._bounded_changes({key(pid, field): value
                                        for field, value in zip(("x", "y", "w", "h"), rectangle)}))
        self.undo_stack.push(_Change(self,before,after,"چیدمان ردیفی تک‌ستونی"))

    def _mode_changed(self):
        if hasattr(self,"worker"):
            if self.mode.currentData() in ("card","all"):
                index = self.page_combo.currentData()
                if index is None:
                    return
                if self.preview.plan.pages[index].kind != "products":
                    first = next((p.index for p in self.preview.plan.pages if p.kind=="products"),index)
                    self.page_combo.setCurrentIndex(self.page_combo.findData(first))
            self.request_live(commit=True)

    def _page_changed(self):
        if not hasattr(self,"worker"):
            return
        index = self.page_combo.currentData()
        if index is None:
            return
        if self.preview.plan.pages[index].kind != "products":
            self.mode.blockSignals(True)
            self.mode.setCurrentIndex(self.mode.findData("page"))
            self.mode.blockSignals(False)
        self.request_live(commit=True)

    def request_live(self, commit=False):
        if self._closing:
            return
        self._revision += 1
        if commit:
            self._commit_revision = self._revision
        state = self.snapshot()
        if commit:
            if self.page_combo.currentData() is None:
                return
            self.worker.submit(state["values"],state["geometry"],self.page_combo.currentData(),
                               self.mode.currentData(),True,self._revision,theme=self.theme)
        else:
            self.preview.geom = copy.deepcopy(self.session.geom)
            self.live.submit(self.preview,self.theme,self._revision)

    def _frame(self,result):
        if (self._closing or result["revision"] <= self._commit_revision
                or result["revision"] <= self._displayed_revision):
            return
        self._displayed_revision = result["revision"]
        self.last_result = result
        self.canvas.set_frame(result)
        self.live_times.append(result["seconds"])
        self.live_arrivals.append(time.perf_counter())

    def _committed(self,result):
        if self._closing or result["revision"] < self._revision:
            return
        self._displayed_revision = result["revision"]
        self.last_result = result
        self.canvas.set_frame(result)
        self.live.load(result,self.snapshot()["geometry"])
        self.status.setText(f"چیدمان با PDF تثبیت شد ({result['seconds']:.1f} ثانیه) | "+self._capacity_text())
        self.status.setText(self.status.text()+(" | ذخیره‌ی خودکار فعال" if self.persist else " | ویرایش موقت"))
        if self._save_failed:
            self.status.setText(self.status.text()+" | ذخیره ناموفق: "+self._save_error)
        if self._changed:
            self.pdfReady.emit(result)
        if len(self.live_arrivals)>1:
            fps=(len(self.live_arrivals)-1)/(self.live_arrivals[-1]-self.live_arrivals[0])
            self.status.setText(self.status.text()+f" | بازخورد: {fps:.1f} فریم/ثانیه")

    def _warnings(self,message):
        self.warning.setText(message)

    def _failed(self,message):
        self.status.setText("خطا در ویرایشگر: "+message)

    def closeEvent(self,event):  # noqa: N802
        if self._save_failed:
            answer = QMessageBox.question(self,"ذخیره ناموفق","تغییرات ذخیره نشده‌اند. با وجود این خارج شوید؟")
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        self.live_timer.stop()
        self._closing = True
        self.worker.shutdown()
        if not self.worker.wait(15000):
            self._closing = False
            self.status.setText("رندر در حال پایان است؛ پس از پایان دوباره ببندید.")
            event.ignore()
            return
        self.live.close()
        self.last_result = None
        super().closeEvent(event)
