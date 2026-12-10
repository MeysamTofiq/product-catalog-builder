# -*- coding: utf-8 -*-
"""Shared PDF preview session and worker for the appearance and build steps."""

from __future__ import annotations

import copy
import os
import json
import pickle
import subprocess
import sys
import tempfile
import queue
import threading
from collections import deque
from types import SimpleNamespace

from PySide6.QtCore import QSize, Qt, QThread, Signal
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QLabel, QListWidget,
                               QListWidgetItem, QSizePolicy, QVBoxLayout, QWidget)

from catstudio.core.session import Session
from catstudio.core.structure import build_page_plan


def preview_session(session: Session) -> tuple[Session, bool]:
    """Return the current catalog, or a clearly-marked fixture preview."""
    if session.data and getattr(session.data, "items", None):
        preview = copy.deepcopy(session)
        if not preview.plan or not preview.plan.pages:
            preview.plan = build_page_plan(
                preview.data, preview.struct, preview.geom, preview.statics,
                ov=preview.overrides)
        return preview, False

    from catstudio.core.excel_io import load_items
    from catstudio.core.overrides import Overrides

    root = os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))))
    fixture = os.path.join(root, "tests", "fixtures", "sample_two_dimensions.xlsx")
    sample = Session(
        struct=copy.deepcopy(session.struct),
        geom=copy.deepcopy(session.geom),
        statics=copy.deepcopy(session.statics),
        proj=copy.deepcopy(session.proj),
        overrides=Overrides(),
    )
    sample.data = load_items(fixture, "Sample", {
        "code": "کد کالا", "name": "شرح کالا", "price": "قیمت",
        "extra1": "رنگ", "dim1a": "دسته", "dim1b": "نوع",
        "dim2": "کاربری",
    })
    from dataclasses import replace
    repetitions = min(20, max(4, sample.geom.rows_capacity() * sample.geom.cols
                             // max(1, len(sample.data.items)) + 2))
    original_items = sample.data.items
    sample.data.items = [replace(item, code=f"{item.code}-{repeat + 1}")
                         for repeat in range(repetitions) for item in original_items]
    sample.struct.dim1_enabled = True
    sample.struct.dim1_two_levels = True
    sample.struct.dim2_enabled = True
    sample.struct.dim1_title = "دسته‌بندی نمونه"
    sample.struct.dim2_title = "کاربری نمونه"
    sample.statics.cover_enabled = True
    sample.statics.index_enabled = True
    sample.statics.back_cover_enabled = True
    sample.plan = build_page_plan(
        sample.data, sample.struct, sample.geom, sample.statics,
        ov=sample.overrides)
    sample.theme = getattr(session, "theme", None)
    return sample, True


def appearance_samples(session: Session) -> tuple[list[int], list[str]]:
    """Choose a handful of design examples, never the entire catalog."""
    plan = session.plan
    selected: dict[int, str] = {}
    if not plan:
        return [], []

    covers = [page for page in plan.pages if page.kind == "cover"]
    static = [page for page in plan.pages if page.kind == "static"]
    indexes = [page for page in plan.pages if page.kind == "index"]
    products = [page for page in plan.pages if page.kind == "products"]
    backs = [page for page in plan.pages if page.kind == "back"]
    blocks = {block.bid: block for block in plan.blocks}

    if covers:
        selected[covers[0].index] = "جلد"
    if static:
        selected[static[0].index] = "صفحه تصویری"
    for page in indexes[:1]:
        section = next((entry["title"] for entry in plan.sections
                        if entry["key"] == page.section), "بخش")
        selected[page.index] = "فهرست: " + section

    if products:
        fullest = max(products, key=lambda page: page.cards)
        block = next((blocks[bid] for bid in fullest.blocks if bid in blocks), None)
        title = block.title if block else "گروه"
        selected[fullest.index] = "پُرترین صفحه محصول: " + title
        remaining = [page for page in products if page.index != fullest.index]
        if remaining:
            sparse = min(remaining, key=lambda page: page.cards)
            selected[sparse.index] = "نمونه صفحه محصول دیگر" if sparse.cards == fullest.cards else "صفحه محصول کم‌کالا"
    if backs:
        selected[backs[0].index] = "پشت جلد"

    indexes = sorted(selected)
    return indexes, [selected[index] for index in indexes]


class PreviewProcess:
    """Keep one owned renderer warm; discard its process tree on timeout."""

    def __init__(self):
        self.process = None
        self.messages = None
        self.errors = deque(maxlen=12)

    def _start(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
        self.messages = queue.Queue()
        self.errors.clear()
        self.process = subprocess.Popen(
            [sys.executable, "-u", "-m", "catstudio.core.preview_worker", "--serve"],
            cwd=root, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, encoding="utf-8",
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        def read_messages(process, messages):
            for line in process.stdout:
                messages.put(line)
            messages.put(None)
        def read_errors(process, errors):
            for line in process.stderr:
                errors.append(line)
        threading.Thread(target=read_messages, args=(self.process, self.messages), daemon=True).start()
        threading.Thread(target=read_errors, args=(self.process, self.errors), daemon=True).start()

    def render(self, folder, timeout):
        if self.process is None or self.process.poll() is not None:
            self._start()
        self.process.stdin.write(json.dumps(folder) + "\n")
        self.process.stdin.flush()
        try:
            message = self.messages.get(timeout=timeout)
        except queue.Empty as exc:
            self.stop()
            raise TimeoutError("مهلت پردازش رندر تمام شد.") from exc
        if message is None:
            raise RuntimeError("پردازش رندر متوقف شد: " + "".join(self.errors)[-400:])
        if json.loads(message) != folder:
            self.stop()
            raise RuntimeError("پاسخ پردازش رندر معتبر نیست.")

    def stop(self):
        process = self.process
        if process and process.poll() is None:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                               capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
            else:
                process.kill()
            process.wait(timeout=5)
        self.process = None


class PreviewThread(QThread):
    """Build a temporary print PDF and render its first pages to thumbnails."""

    ready = Signal(int, list, list, list)
    failed = Signal(str)
    retrying = Signal(str)

    def __init__(self, session: Session, theme, page_indices=None,
                 page_labels=None, thumbnail_scale=0.7, lazy_pages=False,
                 parent=None, timeout_seconds=None, renderer=None):
        super().__init__(parent)
        self.session = session
        self.theme = copy.deepcopy(theme)
        self.page_indices = page_indices
        self.page_labels = page_labels or []
        self.thumbnail_scale = thumbnail_scale
        self.lazy_pages = lazy_pages
        self.pdf_path = ""
        self.timeout_seconds = timeout_seconds or (120 if lazy_pages else 30)
        self.renderer = renderer or PreviewProcess()
        self._owns_renderer = renderer is None

    def cancel(self):
        self.requestInterruption()
        self.renderer.stop()

    def run(self):
        if self.theme is None or self.session is None:
            self.failed.emit("تم یا داده برای پیش‌نمایش آماده نیست.")
            return
        try:
            from PIL import Image
            self._temp_dir = tempfile.TemporaryDirectory(prefix="cs_preview_")
            folder = self._temp_dir.name
            self.pdf_path = os.path.join(folder, "preview.pdf")
            snapshot = copy.copy(self.session)
            snapshot.data = SimpleNamespace(**vars(self.session.data))
            request = os.path.join(folder, "request.pkl")
            response = os.path.join(folder, "response.json")
            with open(request, "wb") as stream:
                pickle.dump((snapshot, self.theme, self.page_indices,
                             self.lazy_pages, self.thumbnail_scale), stream)
            for attempt in range(2):
                if self.isInterruptionRequested():
                    return
                try:
                    self.renderer.render(folder, self.timeout_seconds)
                    if not os.path.isfile(response):
                        raise RuntimeError("پاسخ پردازش رندر پیدا نشد.")
                    with open(response, encoding="utf-8") as stream:
                        result = json.load(stream)
                    if "error" in result:
                        raise RuntimeError(result["error"])
                    break
                except (TimeoutError, RuntimeError, BrokenPipeError, OSError):
                    self.renderer.stop()
                    if attempt:
                        raise
                    self.retrying.emit("تلاش دوباره با راه‌اندازی مجدد پردازش رندر…")
            if self.isInterruptionRequested():
                return
            images = []
            for filename in result["images"]:
                with Image.open(os.path.join(folder, filename)) as image:
                    images.append(image.copy())
            self.ready.emit(result["total"], images, result["warnings"], self.page_labels)
        except Exception as exc:  # noqa: BLE001 — نمایش خطا در رابط
            self.failed.emit(str(exc))
        finally:
            if self._owns_renderer:
                self.renderer.stop()
            if not self.lazy_pages and hasattr(self, "_temp_dir"):
                self._temp_dir.cleanup()


class PdfPageThread(QThread):
    ready = Signal(int, object)
    failed = Signal(str)

    def __init__(self, pdf_path: str, page_index: int, scale=1.15, parent=None):
        super().__init__(parent)
        self.pdf_path = pdf_path
        self.page_index = page_index
        self.scale = scale

    def run(self):
        try:
            from catstudio.core.pdf_tools import render_pdf_pages
            images = render_pdf_pages(
                self.pdf_path, page_indices=[self.page_index], scale=self.scale)
            if not images:
                raise ValueError("صفحه‌ی انتخاب‌شده از PDF رندر نشد.")
            self.ready.emit(self.page_index, images[0])
        except Exception as exc:  # noqa: BLE001 — نمایش خطا در رابط
            self.failed.emit(str(exc))


class _PageView(QLabel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._pixmap = QPixmap()
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumHeight(260)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.setText("پیش‌نمایش صفحه پس از بارگذاری آماده می‌شود")

    def set_page(self, pixmap: QPixmap):
        self._pixmap = pixmap
        self._scale_page()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._scale_page()

    def _scale_page(self):
        if not self._pixmap.isNull():
            self.setPixmap(self._pixmap.scaled(
                self.size(), Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation))


class PdfPreviewPanel(QWidget):
    """Large selected page with a row of PDF-rendered page thumbnails."""

    pageRequested = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self.page_view = _PageView()
        layout.addWidget(self.page_view, 1)
        self.gallery = QListWidget()
        self.gallery.setFlow(QListWidget.Flow.LeftToRight)
        self.gallery.setWrapping(False)
        self.gallery.setViewMode(QListWidget.ViewMode.IconMode)
        self.gallery.setIconSize(QSize(64, 82))
        self.gallery.setGridSize(QSize(82, 100))
        self.gallery.setFixedHeight(108)
        self.gallery.setHorizontalScrollMode(
            QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.gallery.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.gallery.itemClicked.connect(self._select_page)
        layout.addWidget(self.gallery)
        self._pages: list[QPixmap] = []
        self._lazy = False

    def show_message(self, message: str):
        self._pages.clear()
        self.gallery.clear()
        self.page_view._pixmap = QPixmap()
        self.page_view.setText(message)
        self._lazy = False

    def set_pages(self, pages: list[QPixmap], labels: list[str] | None = None):
        self._lazy = False
        self._pages = pages
        self.gallery.clear()
        for index, pixmap in enumerate(pages):
            label = labels[index] if labels and index < len(labels) else f"صفحه {index + 1}"
            item = QListWidgetItem(label)
            item.setIcon(QIcon(pixmap))
            item.setToolTip(label)
            self.gallery.addItem(item)
        if pages:
            self.gallery.setCurrentRow(0)
            self.page_view.set_page(pages[0])
        else:
            self.show_message("فایلی برای پیش‌نمایش ساخته نشد.")

    def _select_page(self, item):
        index = self.gallery.row(item)
        if self._lazy:
            self.pageRequested.emit(index)
            return
        if 0 <= index < len(self._pages):
            self.page_view.set_page(self._pages[index])

    def set_lazy_pages(self, total: int, labels: list[str]):
        self._lazy = True
        self._pages = []
        self.gallery.clear()
        for index in range(total):
            label = labels[index] if index < len(labels) else f"صفحه {index + 1}"
            self.gallery.addItem(QListWidgetItem(label))
        if total:
            self.gallery.setCurrentRow(0)
            self.page_view._pixmap = QPixmap()
            self.page_view.setText("برای نمایش صفحه، بندانگشتی آن را انتخاب کنید.")
        else:
            self.show_message("PDF پیش‌نمایش صفحه‌ای ندارد.")


def pixmaps_from_images(images) -> list[QPixmap]:
    pixmaps = []
    for image in images:
        rgb = image.convert("RGB")
        qimage = QImage(rgb.tobytes(), rgb.width, rgb.height,
                        rgb.width * 3, QImage.Format.Format_RGB888).copy()
        pixmaps.append(QPixmap.fromImage(qimage))
    return pixmaps
