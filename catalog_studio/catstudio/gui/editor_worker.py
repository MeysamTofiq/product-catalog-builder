"""Owned, disposable print process for committed editor PDF frames."""

from __future__ import annotations

import copy
import json
import os
import pickle
import queue
import tempfile
import time
import traceback
from types import SimpleNamespace

from PIL import Image
from PySide6.QtCore import QThread, Signal

from catstudio.core.renderer import _render_html
from catstudio.core.structure import build_page_plan
from catstudio.gui.preview import PreviewProcess


class EditorWorker(QThread):
    committed = Signal(object)
    failed = Signal(str)
    status = Signal(str)

    def __init__(self, session, theme, parent=None):
        super().__init__(parent)
        self.session = copy.deepcopy(session)
        self.theme = copy.deepcopy(theme)
        self.commands = queue.Queue()
        self.renderer = PreviewProcess()
        self._closing = False

    def submit(self, values, geometry, page_index, mode, commit=False, revision=0, theme=None):
        self.commands.put({"values":dict(values), "geometry":dict(geometry),
                           "index":page_index, "mode":mode, "revision":revision,
                           "theme":copy.deepcopy(theme) if theme is not None else None})

    def shutdown(self):
        self._closing = True
        self.commands.put(None)
        self.renderer.stop()

    def _print(self, folder):
        for attempt in range(2):
            if self._closing:
                return None
            try:
                self.renderer.render(folder, 30)
                with open(os.path.join(folder,"response.json"),encoding="utf-8") as stream:
                    result = json.load(stream)
                if "error" in result:
                    raise RuntimeError(result["error"])
                return result
            except (TimeoutError, RuntimeError, BrokenPipeError, OSError):
                self.renderer.stop()
                if self._closing:
                    return None
                if attempt:
                    raise
                self.status.emit("راه‌اندازی دوباره‌ی چاپ PDF؛ یک تلاش دیگر…")

    def run(self):
        try:
            with tempfile.TemporaryDirectory(prefix="cs_editor_") as folder:
                while not self._closing:
                    command = self.commands.get()
                    if command is None:
                        break
                    while not self.commands.empty():
                        command = self.commands.get_nowait()
                        if command is None:
                            return
                    started = time.perf_counter()
                    if command["theme"] is not None:
                        self.theme = command["theme"]
                    self.theme.controls = command["values"]
                    for name,value in command["geometry"].items():
                        setattr(self.session.geom,name,value)
                    self.session.plan = build_page_plan(self.session.data,self.session.struct,self.session.geom,
                                                        self.session.statics,ov=self.session.overrides)
                    if not self.session.plan.pages:
                        self.failed.emit("صفحه‌ای برای پیش‌نمایش موجود نیست.")
                        continue
                    index = max(0,min(command["index"] or 0,len(self.session.plan.pages)-1))
                    html = _render_html(self.session,self.theme,folder,[index])
                    print_folder = os.path.join(folder,f"commit-{command['revision']}")
                    os.makedirs(print_folder)
                    snapshot = copy.copy(self.session)
                    snapshot.data = SimpleNamespace(**vars(self.session.data))
                    mode = command["mode"]
                    with open(os.path.join(print_folder,"request.pkl"),"wb") as stream:
                        pickle.dump((snapshot,self.theme,[index],False,4.5 if mode=="card" else 1.5,True),stream)
                    self.status.emit("تثبیت چیدمان از PDF چاپی…")
                    printed = self._print(print_folder)
                    if printed is None:
                        return
                    metrics = printed["metrics"]
                    clip = metrics["cards"][0] if mode=="card" and metrics["cards"] else metrics["page"]
                    with Image.open(os.path.join(print_folder,printed["images"][0])) as image:
                        pdf_image = image.copy()
                    self.committed.emit({"image":b"", "metrics":metrics, "clip":clip,
                                         "revision":command["revision"], "seconds":time.perf_counter()-started,
                                         "mode":mode, "pdf_image":pdf_image,
                                         "pdf":os.path.join(print_folder,"preview.pdf"),
                                         "pdf_pages":printed["total"], "warnings":printed["warnings"],
                                         "html":html, "html_folder":folder})
        except Exception as exc:  # noqa: BLE001 — parent displays render failures
            if not self._closing:
                traceback.print_exc()
                self.failed.emit(f"{type(exc).__name__}: {exc}")
        finally:
            self.renderer.stop()
