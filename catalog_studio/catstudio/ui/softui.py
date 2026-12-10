# -*- coding: utf-8 -*-
"""
softui — کتابخانه‌ی رابط نئومورفیک Soft UI (منتقل و تمیزشده از برنامه‌ی قدیمی — مستقل).

اصول:
- هیچ کتابخانه‌ی UI آماده استفاده نشده؛ همه‌چیز QPainter/QSS بومی Qt است.
- پنل‌ها و دکمه‌ها سایه‌ی دوطرفه (روشن بالا-چپ، تیره پایین-راست) دارند و
  بدون هیچ تصویر بیت‌مپی (جز گلیف‌های کوچک تولیدیِ همین ماژول) رسم می‌شوند.
- رنگ‌ها از برند TESKA (فیلی فیروزه‌ای/سرمه‌ای) گرفته شده است.
- استفاده: softui.apply_app(app) در شروع برنامه؛ سپس NeuButton/NeuPanel/NeuCombo…
"""

from __future__ import annotations

import os

from PySide6.QtCore import Property, QEasingCurve, QPointF, QRectF, QPropertyAnimation, Qt
from PySide6.QtGui import QFont, QPalette
from PySide6.QtGui import (QColor, QLinearGradient, QPainter, QPainterPath,
                           QPen, QPixmap, QPolygonF)
from PySide6.QtWidgets import (QApplication, QComboBox, QFrame,
                               QProgressBar, QPushButton, QSlider)

from .font_support import preferred_font_family

# ----------------------------------------------------------------- توکن‌ها
C_BG = "#E6EDF5"          # پس‌زمینه پنجره
C_PANEL = "#ECF1F8"       # پنل
C_INSET = "#DFE7F1"       # فیلد فرورفته
C_TEXT = "#212A3A"
C_MUTED = "#6B7686"
C_PRIMARY = "#1AA5BE"
C_PRIMARY_DARK = "#12839B"
C_ACCENT = "#22F0E0"
C_SECONDARY = "#212A3A"
C_DANGER = "#D06A6A"
C_SUCCESS = "#2FA97C"
C_SHAD_DARK = "#C2CCDA"   # سایه تیره
C_SHAD_LIGHT = "#FFFFFF"  # سایه روشن
RADIUS = 12

_FA_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


def fa_num(n) -> str:
    return str(n).translate(_FA_DIGITS)


# ------------------------------------------------- گلیف‌های کوچک تولیدی
def _glyph_dir() -> str:
    d = os.path.join(os.path.expanduser("~"), ".catalog_studio_cache", "ui")
    os.makedirs(d, exist_ok=True)
    return d


def _make_glyphs() -> dict[str, str]:
    """ساخت PNGهای کوچک (تیک، نقطه رادیو، فلش کمبو) در حافظه‌ی نهان."""
    d = _glyph_dir()
    out = {}

    def render(name, painter_fn, w=16, h=16):
        path = os.path.join(d, name)
        pm = QPixmap(w, h)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        painter_fn(p, w, h)
        p.end()
        pm.save(path, "PNG")
        out[name] = path.replace("\\", "/")

    def draw_check(p, w, h):
        pen = QPen(QColor("#FFFFFF"), 2.4)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        path = QPainterPath()
        path.moveTo(w * 0.18, h * 0.55)
        path.lineTo(w * 0.42, h * 0.78)
        path.lineTo(w * 0.85, h * 0.22)
        p.drawPath(path)

    def draw_dot(p, w, h):
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#FFFFFF"))
        p.drawEllipse(QRectF(w * 0.28, h * 0.28, w * 0.44, h * 0.44))

    def draw_arrow(p, w, h):
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(C_MUTED))
        tri = QPolygonF([QPointF(w * 0.25, h * 0.4), QPointF(w * 0.75, h * 0.4),
                         QPointF(w * 0.5, h * 0.62)])
        p.drawPolygon(tri)

    def draw_up(p, w, h):
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(C_MUTED))
        tri = QPolygonF([QPointF(w * 0.25, h * 0.6), QPointF(w * 0.75, h * 0.6),
                         QPointF(w * 0.5, h * 0.38)])
        p.drawPolygon(tri)

    def draw_dn(p, w, h):
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(C_MUTED))
        tri = QPolygonF([QPointF(w * 0.25, h * 0.4), QPointF(w * 0.75, h * 0.4),
                         QPointF(w * 0.5, h * 0.62)])
        p.drawPolygon(tri)

    render("check.png", draw_check)
    render("dot.png", draw_dot)
    render("arrow.png", draw_arrow)
    render("spin_up.png", draw_up)
    render("spin_dn.png", draw_dn)
    return out


_GLYPHS: dict[str, str] = {}


def _glyphs() -> dict[str, str]:
    """ساخت تنبل گلیف‌ها — باید بعد از ساخت QApplication صدا زده شود."""
    global _GLYPHS
    if not _GLYPHS:
        _GLYPHS = _make_glyphs()
    return _GLYPHS


# ----------------------------------------------------------------- QSS سراسری
def build_qss() -> str:
    gl = _glyphs()
    g, ch, dt = gl["arrow.png"], gl["check.png"], gl["dot.png"]
    gu, gd = gl["spin_up.png"], gl["spin_dn.png"]
    return f"""
 * {{ font-family: '{preferred_font_family() or "Tahoma"}'; font-size: 9pt; font-weight: 500; color: {C_TEXT}; }}
/* پنجره‌های سطح بالا باید پس‌زمینه‌ی پُر داشته باشند؛ شفاف = پنجره‌ی مشکی در ویندوز */
QWidget {{ background: transparent; }}
QMainWindow, QDialog, QMessageBox, QFileDialog {{ background: {C_BG}; }}
QStackedWidget, QStackedWidget > QWidget {{ background: {C_BG}; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QToolTip {{ background: {C_SECONDARY}; color: #fff; border: none; padding: 5px 9px;
  border-radius: 6px; font-size: 9pt; }}

/* ---- فیلدهای فرورفته ---- */
QLineEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox {{
  background: {C_INSET}; border: 1px solid #C9D3E1; border-radius: 9px;
  border-top-color: #BECADB; border-left-color: #BECADB;
  border-bottom-color: #FFFFFF; border-right-color: #FFFFFF;
  padding: 4px 9px; selection-background-color: {C_PRIMARY};
}}
QPlainTextEdit {{ padding: 6px; }}
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus {{
  border: 1px solid {C_PRIMARY};
}}
QLineEdit:disabled {{ color: {C_MUTED}; }}

/* ---- دکمه‌های کم/زیاد اسپین‌باکس (فاز ۶: ظاهر مرتب) ---- */
QSpinBox::up-button, QDoubleSpinBox::up-button,
QSpinBox::down-button, QDoubleSpinBox::down-button {{
  background: {C_PANEL}; border: none; width: 17px;
}}
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {{
  background: {C_PRIMARY};
}}
QSpinBox::up-button {{ subcontrol-position: top right; border-radius: 0 9px 0 0; }}
QSpinBox::down-button {{ subcontrol-position: bottom right; border-radius: 0 0 9px 0; }}
QSpinBox::up-arrow {{ image: url({gu}); width: 11px; height: 11px; }}
QSpinBox::down-arrow {{ image: url({gd}); width: 11px; height: 11px; }}

/* ---- کمبو ---- */
QComboBox {{ background: {C_INSET}; border: 1px solid #C9D3E1; border-radius: 9px;
  border-top-color: #BECADB; border-left-color: #BECADB;
  border-bottom-color: #FFFFFF; border-right-color: #FFFFFF;
  padding: 4px 10px 4px 26px; min-height: 20px; }}
QComboBox:focus {{ border: 1px solid {C_PRIMARY}; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox::down-arrow {{ image: url({g}); width: 16px; height: 16px; }}
QComboBox QAbstractItemView {{ background: {C_PANEL}; border: 1px solid #C9D3E1;
  border-radius: 9px; padding: 4px; selection-background-color: {C_PRIMARY};
  selection-color: #fff; outline: none; }}

/* ---- چک/رادیو ---- */
QCheckBox, QRadioButton {{ spacing: 7px; }}
QCheckBox::indicator, QRadioButton::indicator {{
  width: 17px; height: 17px; background: {C_INSET};
  border: 1px solid #BECADB; border-radius: 5px;
}}
QRadioButton::indicator {{ border-radius: 9px; }}
QCheckBox::indicator:checked {{ image: url({ch});
  background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 {C_PRIMARY}, stop:1 {C_PRIMARY_DARK});
  border-color: {C_PRIMARY_DARK}; }}
QRadioButton::indicator:checked {{ image: url({dt});
  background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 {C_PRIMARY}, stop:1 {C_PRIMARY_DARK});
  border-color: {C_PRIMARY_DARK}; }}
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {{ background: #D8DFE9; }}

/* ---- اسلایدر ---- */
QSlider::groove:horizontal {{ height: 6px; background: {C_INSET}; border-radius: 3px;
  border: 1px solid #C9D3E1; }}
QSlider::sub-page:horizontal {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
  stop:0 {C_PRIMARY_DARK}, stop:1 {C_PRIMARY}); border-radius: 3px; }}
QSlider::handle:horizontal {{ width: 18px; height: 18px; margin: -7px 0;
  border-radius: 9px; background: {C_PANEL};
  border: 1px solid #B7C3D4; }}

/* ---- اسکرول‌بار ---- */
QScrollBar:vertical {{ background: transparent; width: 11px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #C4D0E0; border-radius: 4px; min-height: 34px; }}
QScrollBar::handle:vertical:hover {{ background: {C_PRIMARY}; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 11px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: #C4D0E0; border-radius: 4px; min-width: 34px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

/* ---- گروه‌ها (کارت با عنوان) ---- */
QGroupBox {{ border: none; margin-top: 10px; padding: 6px 2px 2px; font-weight: bold; }}
QGroupBox::title {{ subcontrol-origin: margin; subcontrol-position: top right;
  right: 8px; padding: 0 4px; color: {C_PRIMARY_DARK}; font-weight: 800; }}

/* ---- منو و دکمه‌های پیش‌فرض (دیاگرام‌ها) ---- */
QMenuBar {{ background: {C_PANEL}; }}
QMenu {{ background: {C_PANEL}; border: 1px solid #C9D3E1; border-radius: 9px; padding: 4px; }}
QMenu::item {{ padding: 5px 22px; border-radius: 6px; }}
QMenu::item:selected {{ background: {C_PRIMARY}; color: #fff; }}

/* ---- لیبل‌ها ---- */
QLabel {{ background: transparent; }}
QStatusBar {{ background: {C_PANEL}; border-top: 1px solid #D3DCE8; }}
QStatusBar QLabel {{ color: {C_MUTED}; font-size: 8pt; }}
"""


# ============================================================ پنل نئومورفیک
class NeuPanel(QFrame):
    """پنل نرم با سایه‌ی دوطرفه؛ رسم کامل با QPainter (بدون تصویر).

    variant: 'raised' (برجسته) | 'sunken' (فرورفته) | 'flat'
    """

    def __init__(self, parent=None, variant="raised", radius=RADIUS):
        super().__init__(parent)
        self._variant = variant
        self._radius = radius
        self.setAttribute(Qt.WA_StyledBackground, False)

    def set_variant(self, v: str):
        self._variant = v
        self.update()

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self._radius
        rect = QRectF(self.rect()).adjusted(3, 3, -3, -3)
        base = QColor(C_INSET if self._variant == "sunken" else C_PANEL)
        # سایه‌ی بیرونی (فقط برجسته): لایه‌ی تیره و لایه‌ی روشن
        if self._variant == "raised":
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(178, 190, 208, 110))
            p.drawRoundedRect(rect.translated(1.5, 2), r, r)
            p.setBrush(QColor(255, 255, 255, 130))
            p.drawRoundedRect(rect.translated(-1.5, -2), r, r)
        # بدنه
        grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        if self._variant == "sunken":
            grad.setColorAt(0, QColor("#D5DEEA"))
            grad.setColorAt(1, QColor("#E7EEF6"))
        else:
            grad.setColorAt(0, QColor("#F3F7FC"))
            grad.setColorAt(0.5, base)
            grad.setColorAt(1, QColor("#E4EBF4"))
        p.setPen(Qt.NoPen)
        p.setBrush(grad)
        p.drawRoundedRect(rect, r, r)
        # لبه‌ی نرم: روشن بالا-چپ، تیره پایین-راست
        edge = QLinearGradient(rect.topLeft(), rect.bottomRight())
        if self._variant == "sunken":
            edge.setColorAt(0, QColor(170, 184, 205, 200))
            edge.setColorAt(0.35, QColor(170, 184, 205, 30))
            edge.setColorAt(1, QColor(255, 255, 255, 230))
        else:
            edge.setColorAt(0, QColor(255, 255, 255, 235))
            edge.setColorAt(0.35, QColor(255, 255, 255, 40))
            edge.setColorAt(1, QColor(178, 190, 208, 190))
        p.setPen(QPen(edge, 1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), r, r)
        p.end()


# ============================================================ دکمه‌ی نئومورفیک
class NeuButton(QPushButton):
    """دکمه‌ی نئومورفیک: برجسته؛ فشرده/فعال (checkable) فرورفته.

    ویژگی‌ها:
      accent=True → دکمه‌ی اصلی (فیلی فیروزه‌ای، متن سفید)
      danger=True → قرمز ملایم
      checkable=True → حالت فعال فرورفته (برای ناوبری)
    """

    def __init__(self, text="", parent=None, accent=False, danger=False):
        super().__init__(text, parent)
        self._accent = accent
        self._danger = danger
        self._hover = False
        self._press = 0.0
        self.setCursor(Qt.PointingHandCursor)
        self.setCheckable(False)
        self.setMinimumHeight(30)
        self._anim = QPropertyAnimation(self, b"press")
        self._anim.setDuration(110)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

    # عمق فشردگی 0..1 (انیمیشن‌پذیر)
    def get_press(self) -> float:
        return self._press

    def set_press(self, v: float):
        self._press = v
        self.update()

    press = Property(float, get_press, set_press)

    def enterEvent(self, ev):
        self._hover = True
        self.update()
        super().enterEvent(ev)

    def leaveEvent(self, ev):
        self._hover = False
        self.update()
        super().leaveEvent(ev)

    def mousePressEvent(self, ev):
        self._anim.stop()
        self._anim.setStartValue(self._press)
        self._anim.setEndValue(1.0)
        self._anim.start()
        super().mousePressEvent(ev)

    def mouseReleaseEvent(self, ev):
        self._anim.stop()
        self._anim.setStartValue(self._press)
        self._anim.setEndValue(0.0)
        self._anim.start()
        super().mouseReleaseEvent(ev)

    def _text_color(self) -> QColor:
        if self._accent or self._danger or self.isChecked():
            return QColor("#FFFFFF")
        return QColor(C_TEXT)

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        r = min(rect.width(), rect.height()) / 2 * 0.55 + 6
        depth = self._press if not self.isChecked() else 1.0
        flat = self.isEnabled() is False
        accent = self._accent or self._danger
        if accent or (self.isCheckable() and self.isChecked()):
            # دکمه‌ی رنگی/فعال: بدنه گرادیان برند، سایه فقط تیره
            g1, g2 = (("#E08484", "#C25454") if self._danger else (C_PRIMARY, C_PRIMARY_DARK))
            grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
            grad.setColorAt(0, QColor(g1))
            grad.setColorAt(1, QColor(g2))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(140, 90, 90, 60) if self._danger else QColor(16, 108, 126, 110))
            p.drawRoundedRect(rect.translated(1.5, 2), r, r)
            p.setBrush(grad)
            p.drawRoundedRect(rect, r, r)
            # هایلایت داخلی بالای دکمه
            hi = QLinearGradient(rect.topLeft(), QPointF(rect.left(), rect.center().y()))
            hi.setColorAt(0, QColor(255, 255, 255, 70))
            hi.setColorAt(1, QColor(255, 255, 255, 0))
            p.setBrush(hi)
            p.drawRoundedRect(rect.adjusted(1, 1, -1, -1), r, r)
        else:
            inset = QColor("#D9E1EC")
            base_top = QColor("#F1F5FB") if not self._hover else QColor("#F6F9FD")
            base_bot = QColor("#E1E9F2") if not self._hover else QColor("#EAF0F8")
            if flat:
                base_top, base_bot = QColor("#E4EAF2"), QColor("#DDE4EE")
            grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
            grad.setColorAt(0, base_top)
            grad.setColorAt(1, base_bot)
            # سایه‌ی دوطرفه با عمق متغیر
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(178, 190, 208, int(40 + 70 * (1 - depth))))
            p.drawRoundedRect(rect.translated(1.5 * (1 - depth) + 1, 2 * (1 - depth) + 1), r, r)
            p.setBrush(QColor(255, 255, 255, int(40 + 90 * (1 - depth))))
            p.drawRoundedRect(rect.translated(-(1.5 * (1 - depth) + 1), -(2 * (1 - depth) + 1)), r, r)
            p.setBrush(grad)
            p.drawRoundedRect(rect, r, r)
            edge = QLinearGradient(rect.topLeft(), rect.bottomRight())
            edge.setColorAt(0, QColor(255, 255, 255, int(220 * (1 - depth) + 30)))
            edge.setColorAt(1, QColor(178, 190, 208, int(190 * (1 - depth) + 20)))
            p.setPen(QPen(edge, 1))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), r, r)
            if depth > 0.02:
                # فرورفتگی: لبه‌ی معکوس + تیرگی ملایم داخل
                inv = QLinearGradient(rect.topLeft(), rect.bottomRight())
                inv.setColorAt(0, QColor(150, 165, 188, int(160 * depth)))
                inv.setColorAt(1, QColor(255, 255, 255, int(170 * depth)))
                p.setPen(QPen(inv, 1))
                p.setBrush(inset)
                p.drawRoundedRect(rect.adjusted(1, 1, -1, -1), r - 1, r - 1)
        # متن
        p.setPen(self._text_color())
        f: QFont = self.font()
        f.setBold(self._accent or self.isCheckable() and self.isChecked())
        p.setFont(f)
        p.drawText(rect, Qt.AlignCenter, self.text())
        p.end()


# ============================================================ کمبو نئومورفیک
class NeuCombo(QComboBox):
    """کمبو با بدنه‌ی فرورفته و پاپ‌آپ styled (QSS سراسری)."""

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        r = min(rect.width(), rect.height()) / 2 * 0.6 + 4
        grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        grad.setColorAt(0, QColor("#D6DEE9"))
        grad.setColorAt(1, QColor("#E8EFF7"))
        p.setPen(QPen(QColor(255, 255, 255, 200), 1))
        p.setBrush(grad)
        p.drawRoundedRect(rect, r, r)
        p.setPen(QPen(QColor(160, 174, 196, 180), 1))
        p.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), r, r)
        # فلش
        aw = 10
        ax = rect.right() - aw - 8
        ay = rect.center().y()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(C_MUTED))
        p.drawPolygon(QPolygonF([QPointF(ax, ay - 2.6), QPointF(ax + aw, ay - 2.6),
                                 QPointF(ax + aw / 2, ay + 3.2)]))
        # متن
        p.setPen(QColor(C_TEXT))
        p.setFont(self.font())
        txt = self.currentText()
        avail = QRectF(rect.left() + 9, rect.top(), rect.width() - aw - 24, rect.height())
        p.drawText(avail, Qt.AlignVCenter | Qt.AlignRight,
                   self.fontMetrics().elidedText(txt, Qt.ElideRight, int(avail.width())))
        p.end()


# ============================================================ پیشرفت نئومورفیک
class NeuProgress(QProgressBar):
    """نوار پیشرفت: شیار فرورفته + پرشدگی گرادیان برند."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setTextVisible(False)
        self.setFixedHeight(14)

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        r = rect.height() / 2
        grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        grad.setColorAt(0, QColor("#D3DCE8"))
        grad.setColorAt(1, QColor("#E9F0F7"))
        p.setPen(QPen(QColor(160, 174, 196, 190), 1))
        p.setBrush(grad)
        p.drawRoundedRect(rect, r, r)
        frac = (self.value() - self.minimum()) / max(1, self.maximum() - self.minimum())
        if frac > 0:
            fill = QRectF(rect).adjusted(2, 2, -(rect.width() - 4) * (1 - frac) - 2, -2)
            if fill.width() >= r:
                g2 = QLinearGradient(fill.topLeft(), fill.bottomRight())
                g2.setColorAt(0, QColor(C_PRIMARY))
                g2.setColorAt(1, QColor(C_ACCENT))
                p.setPen(Qt.NoPen)
                p.setBrush(g2)
                p.drawRoundedRect(fill, r, r)
        p.end()


# ============================================================ اسلایدر نئومورفیک
class NeuSlider(QSlider):
    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.orientation() == Qt.Horizontal:
            rect = QRectF(self.rect()).adjusted(0, self.height() / 2 - 4, 0, -self.height() / 2 + 4)
            rect = QRectF(rect.left(), self.height() / 2 - 3, rect.width(), 6)
            r = 3
            frac = (self.value() - self.minimum()) / max(1, self.maximum() - self.minimum())
            p.setPen(QPen(QColor("#C9D3E1"), 1))
            p.setBrush(QColor(C_INSET))
            p.drawRoundedRect(rect, r, r)
            fill = QRectF(rect.left(), rect.top(), max(r * 2, rect.width() * frac), rect.height())
            p.setPen(Qt.NoPen)
            g = QLinearGradient(fill.topLeft(), fill.topRight())
            g.setColorAt(0, QColor(C_PRIMARY_DARK))
            g.setColorAt(1, QColor(C_PRIMARY))
            p.setBrush(g)
            p.drawRoundedRect(fill, r, r)
            cx = fill.right() - r
            p.setPen(QPen(QColor("#B7C3D4"), 1))
            p.setBrush(QColor("#F2F6FB"))
            p.drawEllipse(QRectF(cx - 9, self.height() / 2 - 9, 18, 18))
        p.end()


# ============================================================ اعمال سراسری
def apply_app(app: QApplication):
    """فونت، پس‌زمینه و QSS سراسری رابط Soft UI."""
    family = preferred_font_family()
    if family:
        app.setFont(QFont(family, 9, QFont.Weight.Medium))
    app.setStyleSheet(build_qss())
    pal = app.palette()
    pal.setColor(QPalette.Window, QColor(C_BG))
    pal.setColor(QPalette.WindowText, QColor(C_TEXT))
    pal.setColor(QPalette.Base, QColor(C_INSET))
    pal.setColor(QPalette.Text, QColor(C_TEXT))
    pal.setColor(QPalette.Button, QColor(C_PANEL))
    pal.setColor(QPalette.ButtonText, QColor(C_TEXT))
    pal.setColor(QPalette.Highlight, QColor(C_PRIMARY))
    pal.setColor(QPalette.HighlightedText, QColor("#FFFFFF"))
    app.setPalette(pal)


def styled_scrollarea(sa, panel: bool = True):
    """نمای اسکرول بدون قاب با پس‌زمینه‌ی پنل."""
    sa.setFrameShape(QFrame.NoFrame)
    if panel:
        sa.viewport().setAutoFillBackground(False)
        sa.setStyleSheet(
            "QScrollArea{background:transparent;} QScrollArea>QWidget>QWidget{background:transparent;}")
    return sa
