# -*- coding: utf-8 -*-
"""
gui_theme_tab — تب «ساخت تم».

فرم گرافیکی کامل همه کلیدهای تم (ساخته‌شده از schema.json بسته‌ی تم فعال)، پیش‌نمایش زنده
با موتور HTML نهایی (مرورگر Edge که باز می‌ماند)، پریست‌ها، استخراج رنگ از لوگو
و اعتبارسنجی چیدمان.
"""

from __future__ import annotations


import os
import queue
import threading

from PySide6.QtCore import QFileSystemWatcher, QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QSlider
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDialog,
                               QDialogButtonBox, QDoubleSpinBox, QFileDialog,
                               QFormLayout, QGridLayout, QGroupBox, QHBoxLayout,
                               QLabel, QLineEdit, QMessageBox, QPushButton,
                               QScrollArea, QSpinBox, QVBoxLayout, QWidget)

from catalog_maker import engine
from catalog_maker.engine.packages import ThemeError


# ------------------------------------------------------------------
#  تبدیل schema.json بسته به specs فرم (همان ساختار قبلی META)
# ------------------------------------------------------------------
# ------------------------------------------------------------------
def _fa_for(values: dict, t):
    from catalog_maker.engine.context import fa_digits
    return fa_digits(t, values)


def schema_to_specs(pkg) -> tuple[list, dict]:
    """(groups, specs) از schema.json بسته؛ groups=[(id, fa)] و specs[key]=spec.

    spec شامل: group، type، default، fa، desc، min/max/unit، options (لیست تاپل)،
    slider، gradient_pair، gradient_angle_key.
    """
    schema = pkg.schema
    defaults = schema.get("defaults") or {}
    groups, specs = [], {}
    for g in schema.get("groups", []):
        groups.append((g["id"], g.get("fa_name") or g["id"]))
        for k in g.get("keys", []):
            spec = dict(specs.get(k["id"]) or {})
            spec["group"] = g["id"]
            spec["fa"] = k.get("fa_name") or k["id"]
            spec["desc"] = k.get("desc", "")
            t = k.get("type", "text")
            spec["type"] = "float" if t == "number" else t
            spec["default"] = defaults.get(k["id"], "")
            if "min" in k:
                spec["min"] = k["min"]
                spec["max"] = k["max"]
            if k.get("unit"):
                spec["unit"] = k["unit"]
            if k.get("options"):
                spec["options"] = [(o["value"], o["label"]) for o in k["options"]]
            if k.get("slider"):
                spec["slider"] = True
            if k.get("gradient_pair"):
                spec["gradient_pair"] = k["gradient_pair"]
                spec["gradient_angle_key"] = k.get("gradient_angle_key")
            specs[k["id"]] = spec
    return groups, specs


# ===========================================================================
#  کارگر پیش‌نمایش (Playwright فقط در همین thread استفاده می‌شود)
# ===========================================================================
class PreviewRunner(QObject):
    """اجرای پیش‌نمایش در thread معمولی پایتون (نه QThread!).

    نکته‌ی حیاتی: Playwright همگام مبتنی بر greenlet است و استفاده‌ی دوم از آن
    داخل QThread باعث خرابی پشته و کرش بی‌صدا می‌شود (فقط رندر اول کار می‌کند).
    در thread معمولی مشکلی وجود ندارد؛ نتایج با سیگنال‌های این QObject (که در
    thread اصلی زندگی می‌کند) به‌صورت صف‌شده به GUI می‌رسد.
    """

    ready = Signal(list)   # لیست مسیر فایل‌های PNG
    failed = Signal(str)

    def __init__(self):
        super().__init__()
        self._q: queue.Queue = queue.Queue()
        self._thread = None
        self._engine = None
        self._out_dir = None

    def _next_dir(self) -> str:
        import shutil
        import tempfile
        if self._out_dir and os.path.isdir(self._out_dir):
            shutil.rmtree(self._out_dir, ignore_errors=True)
        self._out_dir = tempfile.mkdtemp(prefix="catalog_preview_")
        return self._out_dir

    def _loop(self):
        while True:
            item = self._q.get()
            if item is None:
                break
            try:
                pkg, values, mode = item["pkg"], item["values"], item.get("mode", "normal")
                from catalog_maker import engine
                from catalog_maker.preview_engine import PreviewEngine
                if self._engine is None:
                    self._engine = PreviewEngine()
                if mode == "styleguide":
                    # فقط صفحه‌ی استایل‌گاید با داده‌ی نمونه‌ی بسته
                    from catalog_maker.engine.render import (
                        build_css_vars, create_env, payload_styleguide, _read_css, _wrap_preview)
                    env = create_env(pkg)
                    css_vars = build_css_vars(values, pkg)
                    css_body = "\n".join(_read_css(pkg))
                    payload = payload_styleguide(pkg, values)
                    payload["values"] = values
                    payload["page"] = dict(kind="styleguide", number=0, total=1, id="styleguide",
                                           breadcrumb="", prev=None, next=None)
                    tpl = env.get_template("styleguide.html")
                    html_page = tpl.render(
                        fa_digits=lambda t: _fa_for(values, t),
                        money=lambda v: v, p=lambda t: _fa_for(values, t),
                        **payload)
                    pages = [_wrap_preview(html_page, css_vars, css_body)]
                else:
                    pages = engine.build_preview_pages(pkg, values)
                self.ready.emit(self._engine.render_pages(pages, self._next_dir()))
            except Exception as e:  # noqa: BLE001
                try:
                    self.failed.emit(str(e))
                except Exception:  # noqa: BLE001
                    pass
        # پایان thread: توقف مرورگر در همین thread (امن برای Playwright)
        if self._engine is not None:
            self._engine.stop()
            self._engine = None

    def submit(self, pkg, values: dict, mode: str = "normal"):
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._loop, daemon=True)
            self._thread.start()
        self._q.put(dict(pkg=pkg, values=dict(values), mode=mode))

    def stop(self):
        self._q.put(None)

    def join(self, timeout_ms: int = 30000):
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout_ms / 1000.0)


class ThemeTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setLayoutDirection(Qt.RightToLeft)
        self.pkg = None            # بسته‌ی تم فعال
        self.values: dict = {}
        self._widgets: dict[str, dict] = {}
        self._updating = False
        self._last_preview_ok = True

        self._build_ui()
        self._start_preview_worker()

        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(450)
        self._debounce.timeout.connect(self._refresh_preview)

        # بارگذاری تم فعال (مهاجرت settings.json در شروع برنامه انجام شده است)
        try:
            self._load_active_theme(quiet=True)
        except ThemeError as e:
            QMessageBox.critical(self, "تم فعال", str(e))
            try:
                engine.set_active_theme("catalog-base")
                self._load_active_theme(quiet=True)
            except Exception:  # noqa: BLE001
                pass

        # ---------------- Hot reload: زیر نظر گرفتن پوشه‌ی تم فعال
        self._watcher = QFileSystemWatcher(self)
        self._watch_timer = QTimer(self)
        self._watch_timer.setSingleShot(True)
        self._watch_timer.setInterval(300)   # جمع‌کردن چند تغییر پشت‌سرهم
        self._watch_timer.timeout.connect(self._on_watched_changed)
        self._watcher.directoryChanged.connect(lambda _: self._watch_timer.start())
        self._watcher.fileChanged.connect(lambda _: self._watch_timer.start())
        self._watch_paths()

    def _load_active_theme(self, quiet: bool = False):
        """بارگذاری تم فعال از settings.json (بدون راه‌اندازی مجدد برنامه)."""
        pkg, values = engine.load_active_theme()
        self.pkg = pkg
        self.values = values
        self._build_form()
        self._watch_paths()
        if not quiet:
            QMessageBox.information(self, "تم فعال شد", f"تم «{pkg.fa_name}» فعال شد.")
        self._debounce.start()

    def _watch_paths(self):
        """به‌روزرسانی فهرست مسیرهای زیر نظر برای hot reload."""
        if self.pkg is None:
            return
        paths = [self.pkg.path]
        for sub in ("templates", os.path.join("assets", "css")):
            p = os.path.join(self.pkg.path, sub)
            if os.path.isdir(p):
                paths.append(p)
        for fn in ("schema.json", "layout.json"):
            p = os.path.join(self.pkg.path, fn)
            if os.path.isfile(p):
                paths.append(p)
        import catalog_maker.engine.values as _V
        p = _V._values_path(self.pkg.id)
        if os.path.isfile(p):
            paths.append(p)
        try:
            cur = set(self._watcher.directories()) | set(self._watcher.files())
            if cur != set(paths):
                old = list(self._watcher.directories()) + list(self._watcher.files())
                if old:
                    self._watcher.removePaths(old)
                self._watcher.addPaths(paths)
        except Exception:  # noqa: BLE001
            pass

    def _on_watched_changed(self):
        """تغییر فایل تم → بازسازی فرم و پیش‌نمایش؛ خطای قالب برنامه را نمی‌ترکاند."""
        try:
            pkg, values = engine.load_active_theme()
            if pkg.id != (self.pkg.id if self.pkg else ""):
                self.pkg = pkg
                self.values = values
                self._build_form()
            else:
                self.values = values
                self._set_all_values()
            self._debounce.start()
        except ThemeError as e:
            # آخرین رندر سالم می‌ماند؛ پیام خطا زیر پیش‌نمایش
            self.preview_status.setText("خطای تم (تغییر فایل‌ها): " + str(e))
        finally:
            self._watch_paths()

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        root = QVBoxLayout(self)

        # دکمه‌های بالای تب
        bar = QHBoxLayout()
        self.theme_combo = QComboBox()
        self.theme_combo.setToolTip("انتخاب تم فعال")
        self.btn_save = QPushButton("💾 ذخیره تم")
        self.btn_load = QPushButton("📂 بارگذاری تم موجود")
        self.btn_import = QPushButton("➕ افزودن تم (.tkt/پوشه)")
        self.btn_export_xlsx = QPushButton("⬇ خروجی تنظیمات (xlsx)")
        self.btn_import_xlsx = QPushButton("⬆ ورودی تنظیمات (xlsx)")
        self.btn_styleguide = QPushButton("📐 استایل‌گاید")
        self.btn_reset = QPushButton("↺ بازنشانی به پیش‌فرض")
        self.btn_preset_dense = QPushButton("پریست: فشرده (۱۲ کالا، ۳×۴)")
        self.btn_preset_big = QPushButton("پریست: درشت (۶ کالا، ۲×۳)")
        self.btn_logo_colors = QPushButton("🎨 استخراج رنگ از لوگو")
        self.btn_validate = QPushButton("⚠️ اعتبارسنجی چیدمان")
        bar.addWidget(QLabel("تم فعال:"))
        bar.addWidget(self.theme_combo)
        for b in (self.btn_save, self.btn_load, self.btn_import, self.btn_export_xlsx,
                  self.btn_import_xlsx, self.btn_styleguide, self.btn_reset,
                  self.btn_preset_dense, self.btn_preset_big, self.btn_logo_colors,
                  self.btn_validate):
            bar.addWidget(b)
        bar.addStretch(1)
        root.addLayout(bar)

        body = QHBoxLayout()
        root.addLayout(body, 1)

        # --- ستون فرم
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        form_holder = QWidget()
        self.form_layout = QVBoxLayout(form_holder)
        self.form_layout.setSpacing(8)
        self.scroll.setWidget(form_holder)
        body.addWidget(self.scroll, 55)

        # --- ستون پیش‌نمایش
        preview_box = QGroupBox("پیش‌نمایش زنده (صفحه کالا و صفحه انتخاب خودرو)")
        pv = QVBoxLayout(preview_box)
        self.preview_scroll = QScrollArea()
        self.preview_scroll.setWidgetResizable(True)
        self.preview_label = QLabel("در حال آماده‌سازی پیش‌نمایش…")
        self.preview_label.setAlignment(Qt.AlignCenter)
        self.preview_scroll.setWidget(self.preview_label)
        pv.addWidget(self.preview_scroll)
        self.preview_status = QLabel("")
        self.preview_status.setWordWrap(True)
        pv.addWidget(self.preview_status)
        body.addWidget(preview_box, 45)

        # اتصال دکمه‌ها
        self.btn_save.clicked.connect(self._save_theme)
        self.btn_load.clicked.connect(self._load_theme_dialog)
        self.btn_import.clicked.connect(self._import_theme_dialog)
        self.btn_export_xlsx.clicked.connect(self._export_values_xlsx)
        self.btn_import_xlsx.clicked.connect(self._import_values_xlsx)
        self.btn_styleguide.clicked.connect(self._show_styleguide)
        self.btn_reset.clicked.connect(self._reset_to_defaults)
        self.btn_preset_dense.clicked.connect(lambda: self._apply_preset("dense"))
        self.btn_preset_big.clicked.connect(lambda: self._apply_preset("big"))
        self.btn_logo_colors.clicked.connect(self._extract_logo_colors)
        self.btn_validate.clicked.connect(self._validate_layout)
        self.theme_combo.currentIndexChanged.connect(self._on_theme_combo)

    def _reload_theme_combo(self):
        """پرکردن لیست تم‌های نصب‌شده در کمبو (تم فعال انتخاب می‌شود)."""
        self.theme_combo.blockSignals(True)
        self.theme_combo.clear()
        for pkg in engine.list_packages():
            self.theme_combo.addItem(pkg.fa_name, pkg.id)
        if self.pkg is not None:
            idx = self.theme_combo.findData(self.pkg.id)
            if idx >= 0:
                self.theme_combo.setCurrentIndex(idx)
        self.theme_combo.blockSignals(False)

    def _on_theme_combo(self, _idx: int):
        tid = self.theme_combo.currentData()
        if not tid or (self.pkg and tid == self.pkg.id):
            return
        try:
            engine.set_active_theme(tid)
            self._load_active_theme(quiet=True)
        except ThemeError as e:
            QMessageBox.critical(self, "خطا", str(e))

    # ------------------------------------------------- ساخت فرم از schema بسته
    def _build_form(self):
        while self.form_layout.count():
            item = self.form_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._widgets.clear()
        self._specs: dict = {}
        groups, specs = schema_to_specs(self.pkg)
        self._specs = specs
        for gid, gname in groups:
            keys = [k for k in specs if specs[k]["group"] == gid]
            if not keys:
                continue
            box = QGroupBox(gname)
            grid = QGridLayout(box)
            grid.setVerticalSpacing(4)
            row = 0
            consumed = set()
            for key in keys:
                if key in consumed:
                    continue
                spec = specs[key]
                label = QLabel(spec["fa"])
                label.setToolTip(spec["desc"])
                grid.addWidget(label, row, 0, 1, 2)
                if spec.get("gradient_pair"):
                    editor = self._make_gradient_editor(key, spec)
                    consumed.add(spec["gradient_pair"])
                else:
                    editor = self._make_editor(key, spec)
                grid.addWidget(editor, row, 2, 1, 2)
                self._widgets[key] = editor
                row += 1
            self.form_layout.addWidget(box)
        self.form_layout.addStretch(1)
        self._set_all_values()
        self._reload_theme_combo()

    # ------------------------------------------------------------- گرادیان
    @staticmethod
    def _parse_css_color(s: str) -> QColor:
        s = (s or "").strip()
        if len(s) == 9 and s.startswith("#"):
            try:
                return QColor(int(s[1:3], 16), int(s[3:5], 16), int(s[5:7], 16), int(s[7:9], 16))
            except ValueError:
                return QColor()
        return QColor(s)

    @staticmethod
    def _css_color(c: QColor) -> str:
        if not c.isValid():
            return ""
        hex6 = c.name()[1:].upper()  # RRGGBB
        if c.alpha() < 255:
            return f"#{hex6}{c.alpha():02X}"
        return f"#{hex6}"

    def _make_gradient_editor(self, key: str, spec: dict) -> QWidget:
        """دو انتخابگر رنگ + نوار پیش‌نمایش گرادیان؛ هر دو کلید را کنترل می‌کند."""
        other = spec["gradient_pair"]
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        sw1, sw2 = QPushButton(), QPushButton()
        for b in (sw1, sw2):
            b.setFixedSize(40, 22)
        e1, e2 = QLineEdit(), QLineEdit()
        for e in (e1, e2):
            e.setMaximumWidth(92)
            e.setPlaceholderText("#1AA5BE")
        preview = QLabel()
        preview.setFixedHeight(22)
        preview.setMinimumWidth(80)

        def _swatch(btn, css):
            c = self._parse_css_color(css)
            btn.setStyleSheet(f"background:{css or 'transparent'};border:1px solid #999;border-radius:3px;")
            btn.setToolTip(css)

        def upd(*_):
            v1, v2 = e1.text().strip(), e2.text().strip()
            self._set_value(key, v1)
            self._set_value(other, v2)
            angle_key = spec.get("gradient_angle_key")
            try:
                angle = int(float(self.values.get(angle_key, 0) or 0))
            except (TypeError, ValueError):
                angle = 0
            preview.setStyleSheet(f"background:linear-gradient({angle}deg,{v1 or '#ccc'},{v2 or '#ccc'});"
                                  "border:1px solid #999;border-radius:3px;")
            _swatch(sw1, v1)
            _swatch(sw2, v2)

        def pick(edit):
            cur = self._parse_css_color(edit.text())
            cur.setAlpha(255 if not cur.isValid() else cur.alpha())
            chosen = QColorDialog.getColor(cur, self, "انتخاب رنگ",
                                           QColorDialog.ShowAlphaChannel | QColorDialog.DontUseNativeDialog)
            if chosen.isValid():
                edit.setText(self._css_color(chosen))

        sw1.clicked.connect(lambda: pick(e1))
        sw2.clicked.connect(lambda: pick(e2))
        e1.textEdited.connect(upd)
        e2.textEdited.connect(upd)
        for x in (sw1, e1, sw2, e2, preview):
            lay.addWidget(x)
        lay.addStretch(1)

        def reflect_all(vals: dict):
            e1.blockSignals(True)
            e2.blockSignals(True)
            e1.setText(str(vals.get(key) or ""))
            e2.setText(str(vals.get(other) or ""))
            e1.blockSignals(False)
            e2.blockSignals(False)
            upd()

        w.reflect_all = reflect_all
        w.collect = lambda: {key: e1.text().strip(), other: e2.text().strip()}
        return w

    def _make_editor(self, key: str, spec: dict) -> QWidget:
        t = spec["type"]
        if t == "color":
            w = QWidget()
            lay = QHBoxLayout(w)
            lay.setContentsMargins(0, 0, 0, 0)
            swatch = QPushButton()
            swatch.setFixedSize(46, 22)
            swatch.setToolTip("انتخاب رنگ (کلیک کنید)")
            hex_edit = QLineEdit()
            hex_edit.setMaximumWidth(90)
            hex_edit.setPlaceholderText("#1AA5BE")
            lay.addWidget(swatch)
            lay.addWidget(hex_edit)
            lay.addStretch(1)

            def pick_color():
                c = self._parse_css_color(hex_edit.text().strip() or spec["default"])
                if not c.isValid():
                    c = QColor(spec["default"])
                chosen = QColorDialog.getColor(c, self, "انتخاب رنگ",
                                               QColorDialog.ShowAlphaChannel | QColorDialog.DontUseNativeDialog)
                if chosen.isValid():
                    self._set_value(key, self._css_color(chosen))
            swatch.clicked.connect(pick_color)

            def hex_changed():
                text = hex_edit.text().strip()
                if text.startswith("#") and len(text) in (4, 7):
                    c = QColor(text)
                    if c.isValid():
                        self._set_value(key, c.name().upper())
                        return
                self._set_value(key, text)
            hex_edit.textEdited.connect(hex_changed)

            def reflect(v):
                hex_edit.blockSignals(True)
                hex_edit.setText(str(v))
                hex_edit.blockSignals(False)
                c = QColor(str(v))
                swatch.setStyleSheet(f"background:{str(v)};border:1px solid #999;border-radius:3px;"
                                     + ("color:#fff;" if c.isValid() and c.lightness() < 130 else "color:#222;"))
                swatch.setText("")
            w.reflect = reflect
            w.collect = lambda: hex_edit.text().strip()
            return w
        if t in ("int", "float"):
            is_float = t == "float"
            factor = 100 if is_float else 1
            lo, hi = spec.get("min", 0), spec.get("max", 9999)
            if spec.get("slider"):
                # اسلایدر + اسپین همگام برای مقادیر پیوسته (شفافیت، فاصله و…)
                w = QWidget()
                lay = QHBoxLayout(w)
                lay.setContentsMargins(0, 0, 0, 0)
                lay.setSpacing(6)
                slider = QSlider(Qt.Horizontal)
                slider.setRange(int(float(lo) * factor), int(float(hi) * factor))
                slider.setMaximumWidth(150)
                if is_float:
                    spin = QDoubleSpinBox()
                    spin.setDecimals(2)
                    spin.setSingleStep((float(hi) - float(lo)) / 100.0)
                else:
                    spin = QSpinBox()
                spin.setRange(float(lo), float(hi))
                if spec.get("unit"):
                    spin.setSuffix(f" {spec['unit']}")

                def on_slider(v, sp=spin, f=factor):
                    sp.blockSignals(True)
                    sp.setValue(v / f)
                    sp.blockSignals(False)
                    self._set_value(key, round(v / f, 2))

                def on_spin(v, sl=slider, f=factor):
                    sl.blockSignals(True)
                    sl.setValue(int(round(v * f)))
                    sl.blockSignals(False)
                    self._set_value(key, round(float(v), 2))

                slider.valueChanged.connect(on_slider)
                spin.valueChanged.connect(on_spin)
                lay.addWidget(slider, 1)
                lay.addWidget(spin)

                def reflect(v, sl=slider, sp=spin, f=factor):
                    sl.blockSignals(True)
                    sp.blockSignals(True)
                    sl.setValue(int(round(float(v or 0) * f)))
                    sp.setValue(float(v or 0))
                    sl.blockSignals(False)
                    sp.blockSignals(False)

                def collect(sp=spin):
                    return round(float(sp.value()), 2) if is_float else int(sp.value())

                w.reflect = reflect
                w.collect = collect
                return w
            if is_float:
                sb = QDoubleSpinBox()
                sb.setRange(float(lo), float(hi))
                sb.setDecimals(1)
                sb.setSingleStep(0.5)
                if spec.get("unit"):
                    sb.setSuffix(f" {spec['unit']}")
                sb.valueChanged.connect(lambda v: self._set_value(key, float(v)))
                sb.reflect = lambda v: (sb.blockSignals(True), sb.setValue(float(v or 0)), sb.blockSignals(False))
                sb.collect = sb.value
                return sb
            sb = QSpinBox()
            sb.setRange(int(lo), int(hi))
            if spec.get("unit"):
                sb.setSuffix(f" {spec['unit']}")
            sb.valueChanged.connect(lambda v: self._set_value(key, int(v)))
            sb.reflect = lambda v: (sb.blockSignals(True), sb.setValue(int(v or 0)), sb.blockSignals(False))
            sb.collect = sb.value
            return sb
        if t == "bool":
            cb = QCheckBox("بله")
            cb.toggled.connect(lambda on: self._set_value(key, bool(on)))
            cb.reflect = lambda v: (cb.blockSignals(True), cb.setChecked(bool(v)), cb.blockSignals(False))
            cb.collect = cb.isChecked
            return cb
        if t == "enum":
            combo = QComboBox()
            for val, label in spec["options"]:
                combo.addItem(label, val)
            combo.currentIndexChanged.connect(
                lambda: self._set_value(key, combo.currentData()))
            combo.reflect = lambda v: (combo.blockSignals(True),
                                       combo.setCurrentIndex(max(0, combo.findData(v))),
                                       combo.blockSignals(False))
            combo.collect = lambda: combo.currentData()
            return combo
        if t in ("text", "file", "dir", "font_file"):
            w = QWidget()
            lay = QHBoxLayout(w)
            lay.setContentsMargins(0, 0, 0, 0)
            edit = QLineEdit()
            edit.setClearButtonEnabled(True)
            lay.addWidget(edit, 1)
            if t in ("file", "dir", "font_file"):
                btn = QPushButton("انتخاب…")
                lay.addWidget(btn)

                def browse():
                    if t == "dir":
                        path = QFileDialog.getExistingDirectory(self, "انتخاب پوشه", edit.text())
                    else:
                        filt = "تصاویر (*.png *.jpg *.jpeg *.webp)" if t == "file" \
                            else "فونت (*.ttf *.otf)" if t == "font_file" else "همه فایل‌ها (*)"
                        path, _ = QFileDialog.getOpenFileName(self, "انتخاب فایل", edit.text(), filt)
                    if path:
                        edit.setText(path)
                btn.clicked.connect(browse)
            edit.textEdited.connect(lambda s: self._set_value(key, s.strip()))
            edit.reflect = lambda v: (edit.blockSignals(True), edit.setText(str(v or "")), edit.blockSignals(False))
            edit.collect = lambda: edit.text().strip()
            w.reflect = edit.reflect
            w.collect = edit.collect
            return w
        # fallback
        edit = QLineEdit()
        edit.textEdited.connect(lambda s: self._set_value(key, s.strip()))
        edit.reflect = lambda v: (edit.blockSignals(True), edit.setText(str(v or "")), edit.blockSignals(False))
        edit.collect = lambda: edit.text().strip()
        return edit

    # ------------------------------------------------------------ مقدارها
    def _set_value(self, key: str, value):
        if self._updating:
            return
        self.values[key] = value
        self._debounce.start()  # به‌روزرسانی با تاخیر کوتاه بعد از هر تغییر

    def _collect(self) -> dict:
        for key, w in self._widgets.items():
            try:
                out = w.collect()
                if isinstance(out, dict):
                    self.values.update(out)
                else:
                    self.values[key] = out
            except Exception:  # noqa: BLE001
                pass
        return self.values

    def _set_all_values(self):
        self._updating = True
        try:
            for key, w in self._widgets.items():
                if hasattr(w, "reflect_all"):
                    w.reflect_all(self.values)
                else:
                    w.reflect(self.values.get(key, self._specs[key]["default"]))
        finally:
            self._updating = False

    # --------------------------------------------------------------- تم
    def _save_theme(self):
        """ذخیره سفارشی‌سازی در values.json تم فعال (پیش‌فرض ظاهر در schema.json است)."""
        self._collect()
        try:
            engine.save_values(self.pkg.id, dict(self.values))
            QMessageBox.information(self, "ذخیره شد",
                                    f"تنظیمات تم «{self.pkg.fa_name}» ذخیره شد (values.json).")
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, "خطا", f"ذخیره تنظیمات ممکن نشد:\n{e}")

    def _load_theme_dialog(self):
        """بارگذاری تم: بسته‌ی جدید (.tkt) یا تم قدیمی xlsx (انتقال به تم فعال)."""
        path, _ = QFileDialog.getOpenFileName(
            self, "بارگذاری تم", "",
            "بسته‌ی تم (.tkt) یا تم قدیمی (xlsx) (*.tkt *.xlsx);;همه فایل‌ها (*)")
        if not path:
            return
        if path.lower().endswith(".tkt"):
            try:
                pkg = engine.import_package(path)
                self._reload_theme_combo()
                QMessageBox.information(self, "افزوده شد",
                                        f"تم «{pkg.fa_name}» نصب شد؛ آن را از لیست انتخاب کنید.")
            except ThemeError as e:
                QMessageBox.critical(self, "خطا", str(e))
            return
        # تم قدیمی xlsx: انتقال مقادیر سازگار به تم فعال
        self._collect()
        from catalog_maker.engine.migration import import_legacy_theme
        try:
            vals, warns = import_legacy_theme(self.pkg, path)
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, "خطا", f"خواندن تم قدیمی ممکن نشد:\n{e}")
            return
        if not vals:
            QMessageBox.warning(self, "هیچ مقداری نیامد",
                                "از این فایل کلیدی منطبق با تم فعال پیدا نشد.")
            return
        self.values.update(vals)
        engine.save_values(self.pkg.id, dict(self.values))
        self._build_form()
        self._debounce.start()
        msg = f"تم قدیمی به تم «{self.pkg.fa_name}» منتقل شد."
        if warns:
            msg += "\n\nهشدارها:\n" + "\n".join("• " + w for w in warns[:15])
        QMessageBox.information(self, "بارگذاری شد", msg)

    def _import_theme_dialog(self):
        """افزودن بسته‌ی تم جدید (.tkt یا پوشه‌ی حاوی theme.json)."""
        path, _ = QFileDialog.getOpenFileName(self, "افزودن بسته‌ی تم", "",
                                              "بسته‌ی تم (*.tkt);;همه فایل‌ها (*)")
        if not path:
            return
        try:
            pkg = engine.import_package(path)
            self._reload_theme_combo()
            engine.set_active_theme(pkg.id)
            self._load_active_theme(quiet=True)
            QMessageBox.information(self, "تم نصب شد",
                                    f"تم «{pkg.fa_name}» نصب و فعال شد.")
        except ThemeError as e:
            QMessageBox.critical(self, "خطا", str(e))

    def _export_values_xlsx(self):
        self._collect()
        path, _ = QFileDialog.getSaveFileName(self, "خروجی تنظیمات تم",
                                              f"theme-values-{self.pkg.id}.xlsx", "اکسل (*.xlsx)")
        if not path:
            return
        try:
            engine.export_values_xlsx(self.pkg, dict(self.values), path)
            QMessageBox.information(self, "ذخیره شد", f"خروجی ذخیره شد:\n{path}")
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, "خطا", f"ذخیره ممکن نشد:\n{e}")

    def _import_values_xlsx(self):
        path, _ = QFileDialog.getOpenFileName(self, "ورودی تنظیمات تم", "",
                                              "اکسل (*.xlsx)")
        if not path:
            return
        try:
            vals, warns = engine.import_values_xlsx(self.pkg, path)
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, "خطا", str(e))
            return
        self.values.update(vals)
        engine.save_values(self.pkg.id, dict(self.values))
        self._build_form()
        self._debounce.start()
        msg = "تنظیمات بارگذاری شد."
        if warns:
            msg += "\n\nهشدارها:\n" + "\n".join("• " + w for w in warns[:15])
        QMessageBox.information(self, "بارگذاری شد", msg)

    def _show_styleguide(self):
        """رندر صفحه‌ی استایل‌گاید تم فعال و نمایش آن در پیش‌نمایش."""
        self._collect()
        self._refresh_preview(mode="styleguide")

    def _reset_to_defaults(self):
        """حذف سفارشی‌سازی کاربر و برگشت به پیش‌فرض بسته‌ی تم."""
        confirm = QMessageBox.question(
            self, "بازنشانی", "همه‌ی تغییرات شما روی تم فعال حذف و به پیش‌فرض بسته برگردد؟")
        if confirm != QMessageBox.Yes:
            return
        engine.save_values(self.pkg.id, {})
        self.values = engine.merge_values(self.pkg)
        self._build_form()
        self._debounce.start()

    def _apply_preset(self, which: str):
        self._collect()
        if which == "dense":   # فشرده: ۱۲ کالا، ۳×۴
            updates = dict(rows_per_page=4, cols_per_page=3, image_height=24.0,
                           card_gap_x=3.0, card_gap_y=3.0, desc_max_lines=2,
                           font_size_text=7.5, font_size_code=7.0, font_size_price=9.0)
        else:                  # درشت: ۶ کالا، ۲×۳
            updates = dict(rows_per_page=2, cols_per_page=3, image_height=46.0,
                           card_gap_x=5.0, card_gap_y=5.0, desc_max_lines=3,
                           font_size_text=10.0, font_size_code=8.5, font_size_price=12.0)
        keymap = {
            "rows_per_page": "layout.rows_per_page", "cols_per_page": "layout.cols_per_page",
            "image_height": "card.image_height", "card_gap_x": "layout.card_gap_x",
            "card_gap_y": "layout.card_gap_y", "desc_max_lines": "card.desc_max_lines",
            "font_size_text": "font.size_text", "font_size_code": "font.size_code",
            "font_size_price": "font.size_price",
        }
        for k, v in updates.items():
            self.values[keymap[k]] = v
        self._set_all_values()
        self._debounce.start()

    # ------------------------------------------------ استخراج رنگ از لوگو
    def _extract_logo_colors(self):
        path = self.values.get("logo.path", "")
        if not path or not os.path.isfile(path):
            QMessageBox.warning(self, "لوگو انتخاب نشده",
                                "ابتدا مسیر لوگو را در گروه «لوگو و تصاویر» انتخاب کنید.")
            return
        try:
            from PIL import Image
            img = Image.open(path).convert("RGB")
            img.thumbnail((120, 120))
            quant = img.quantize(colors=8)
            palette = quant.getpalette()
            counts = sorted(quant.getcolors(), reverse=True)
            colors = []
            for count, idx in counts[:8]:
                r, g, b = palette[idx * 3: idx * 3 + 3]
                colors.append("#%02X%02X%02X" % (r, g, b))
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, "خطا", f"خواندن لوگو ممکن نشد:\n{e}")
            return
        dlg = _LogoColorsDialog(colors, self.values, self)
        dlg.exec()

    # --------------------------------------------------- اعتبارسنجی چیدمان
    def _validate_layout(self):
        self._collect()
        warnings = engine.validate_layout(self.values)
        if not warnings:
            QMessageBox.information(self, "چیدمان سالم است",
                                    "همه سطرها و ستون‌ها با این اندازه‌ها در صفحه جا می‌شوند. ✔")
        else:
            QMessageBox.warning(self, "هشدار چیدمان",
                                "\n\n".join("⚠ " + w for w in warnings))

    # ------------------------------------------------------------ پیش‌نمایش
    def _start_preview_worker(self):
        self._worker = PreviewRunner()
        self._worker.ready.connect(self._preview_ready)
        self._worker.failed.connect(self._preview_failed)
        self._in_flight = False

    def _settle(self):
        """بستن امن پیش‌نمایش: پایان درخواست رندر، توقف مرورگر در همان thread، join."""
        try:
            self._debounce.stop()
        except Exception:  # noqa: BLE001
            pass
        try:
            if self._worker is not None:
                self._worker.stop()
                self._worker.join(30000)
        except Exception:  # noqa: BLE001
            pass

    def _refresh_preview(self, mode: str = "normal"):
        self._collect()
        if self._in_flight:
            self._pending_refresh = True   # آخرین حالت بعد از اتمام رندر جاری اعمال شود
            self._pending_mode = mode
            return
        self._in_flight = True
        # ساخت HTML (PIL و …) هم در thread کارگر انجام می‌شود؛ GUI فقط مقدارها را می‌فرستد
        self._worker.submit(self.pkg, dict(self.values), mode=mode)

    def _preview_ready(self, paths: list):
        self._in_flight = False
        if getattr(self, "_pending_refresh", False):
            self._pending_refresh = False
            QTimer.singleShot(0, self._refresh_preview)
        try:
            if not paths:
                return
            # چیدن همه‌ی صفحات نمونه زیر هم در یک QLabel (از فایل، بدون عبور داده سنگین)
            images = [QImage(p) for p in paths]
            if any(img.isNull() for img in images):
                raise RuntimeError("تصویر پیش‌نمایش خوانده نشد")
            height = sum(img.height() for img in images) + 12 * (len(images) - 1)
            width = max(img.width() for img in images)
            combined = QImage(width, height, QImage.Format_ARGB32)
            combined.fill(0)
            painter = QPainter(combined)
            y = 0
            for img in images:
                painter.drawImage((width - img.width()) // 2, y, img)
                y += img.height() + 12
            painter.end()
            pix = QPixmap.fromImage(combined)
            scaled = pix.scaled(self.preview_scroll.viewport().width() - 30, 100000,
                                Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self.preview_label.setPixmap(scaled)
            self.preview_status.setText("")
            self._last_preview_ok = True
        except Exception as e:  # noqa: BLE001
            self.preview_status.setText(f"خطا در نمایش پیش‌نمایش: {e}")

    def _preview_failed(self, msg: str):
        self._in_flight = False
        self._pending_refresh = False
        if self._last_preview_ok:
            # فقط یک بار خطای بزرگ نمایش داده شود تا رابط شلوغ نشود
            self.preview_status.setText(
                "پیش‌نمایش در دسترس نیست: " + msg.splitlines()[0])
            self._last_preview_ok = False
        else:
            self.preview_status.setText("پیش‌نمایش در دسترس نیست (Edge/Chrome نصب نیست؟)")

    def shutdown(self):
        """بستن امن: توقف مرورگر در thread کارگر، بعد پایان thread."""
        self._settle()


# ===========================================================================
class _LogoColorsDialog(QDialog):
    """پیشنهاد رنگ‌های اصلی لوگو + اعمال روی یکی از رنگ‌های تم."""

    COLOR_KEYS = [
        ("colors.primary", "رنگ اصلی"),
        ("colors.secondary", "رنگ ثانویه"),
        ("colors.accent", "رنگ تأکیدی"),
        ("colors.light", "رنگ روشن"),
        ("colors.price", "رنگ قیمت"),
        ("colors.new_price_text", "متن قیمت جدید"),
    ]

    def __init__(self, colors: list[str], values: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle("رنگ‌های پیشنهادی از لوگو")
        self.setLayoutDirection(Qt.RightToLeft)
        self.values = values
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("این رنگ‌ها از لوگوی شما استخراج شدند:"))

        grid = QGridLayout()
        self._picked = colors[0] if colors else "#1AA5BE"
        for i, c in enumerate(colors):
            btn = QPushButton(c)
            btn.setFixedHeight(30)
            fg = "#fff" if QColor(c).lightness() < 140 else "#222"
            btn.setStyleSheet(f"background:{c};color:{fg};border-radius:4px;")
            btn.clicked.connect(lambda _=False, cc=c: self._pick(cc))
            grid.addWidget(btn, i // 4, i % 4)
        lay.addLayout(grid)

        row = QHBoxLayout()
        row.addWidget(QLabel("اعمال این رنگ روی:"))
        self.combo = QComboBox()
        for k, label in self.COLOR_KEYS:
            self.combo.addItem(label, k)
        row.addWidget(self.combo, 1)
        apply_btn = QPushButton("اعمال")
        apply_btn.clicked.connect(self._apply)
        row.addWidget(apply_btn)
        lay.addLayout(row)

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def _pick(self, c):
        self._picked = c

    def _apply(self):
        key = self.combo.currentData()
        self.values[key] = self._picked
        # بازتاب در فرم اصلی
        tab = self.parent()
        if isinstance(tab, ThemeTab) and key in tab._widgets:
            tab._widgets[key].reflect(self._picked)
        tab._debounce.start()
        self.accept()
