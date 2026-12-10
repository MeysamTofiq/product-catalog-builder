"""QtWebEngine clips for transient drag feedback; committed frames remain print PDFs."""

from __future__ import annotations

import json
import math
import os
import time

if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
    os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu")

from PySide6.QtCore import QByteArray, QBuffer, QIODevice, QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtWebEngineCore import QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView

from catstudio.core.renderer import _css_theme_values, _engine_css


class LiveParts(QObject):
    frame = Signal(object)
    failed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.view = QWebEngineView()
        self.view.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        self.view.settings().setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
        self.view.loadFinished.connect(self._loaded)
        self.ready = False
        self.busy = False
        self.pending = None
        self.base = None
        self.closed = False
        self.generation = 0
        self.view.show()

    def load(self, result, geometry):
        self.generation += 1
        self.ready = False
        self.busy = False
        self.pending = None
        self.base = result
        self.geometry = dict(geometry)
        self.scale = 1.0 if result["mode"] == "card" else .6
        self.view.setZoomFactor(self.scale)
        self.view.resize(max(1, math.ceil(result["clip"]["w"]*96/25.4*self.scale)),
                         max(1, math.ceil(result["clip"]["h"]*96/25.4*self.scale)))
        self.view.setHtml(result["html"], QUrl.fromLocalFile(result["html_folder"]+os.sep))

    def _loaded(self, ok):
        if self.closed:
            return
        if not ok:
            self.failed.emit("بارگذاری تصویر زنده ناموفق بود.")
            return
        clip = self.base["clip"]
        script = """(() => {
          window.__editorGeometry = GEOMETRY;
          window.__editorAppliedGeometry = JSON.stringify(window.__editorGeometry);
          window.__editorCss = {};
          window.__editorProbe = document.createElement('span').style;
          window.__editorCards = [...document.querySelectorAll('.card')].map(e=>({x:e.offsetLeft,y:e.offsetTop}));
          document.body.style.transformOrigin='0 0';
          document.body.style.position='absolute';
          document.body.style.left='0'; document.body.style.top='0';
          document.body.style.width=window.__editorGeometry.page_w+'mm';
          document.body.style.transform='translate(-Xpx,-Ypx)';
          document.documentElement.style.overflow='hidden';
          return document.fonts.ready.then(()=>true);
        })()""".replace("GEOMETRY", json.dumps(self.geometry)).replace(
            "X", str((clip["x"]-self.base["metrics"]["page"]["x"])*96/25.4)).replace(
            "Y", str((clip["y"]-self.base["metrics"]["page"]["y"])*96/25.4))
        self.view.page().runJavaScript(script, self._prepared)

    def _prepared(self, _result):
        if self.closed:
            return
        self.ready = True
        if self.pending:
            self._submit_pending()

    def submit(self, session, theme, revision):
        if self.closed or not self.base:
            return
        self.pending = (_engine_css(session, theme)+_css_theme_values(theme),
                        dict(vars(session.geom)), revision)
        if self.ready and not self.busy:
            self._submit_pending()

    def _submit_pending(self):
        if self.closed or self.busy or not self.pending:
            return
        css, geometry, revision = self.pending
        self.pending = None
        self.busy = True
        generation = self.generation
        started = time.perf_counter()
        clip = dict(self.base["clip"])
        if self.base["mode"] == "card":
            clip.update(w=(geometry["page_w"]-geometry["margin_left"]-geometry["margin_right"]
                           -(geometry["cols"]-1)*geometry["gap_x"])/geometry["cols"], h=geometry["card_h"])
            self.view.resize(max(1, math.ceil(clip["w"]*96/25.4)), max(1, math.ceil(clip["h"]*96/25.4)))
        payload = json.dumps({"css": css, "g": geometry})
        script = """(() => {
          const {css,g} = PAYLOAD;
          const root=document.documentElement, probe=window.__editorProbe, cache=window.__editorCss;
          probe.cssText=css;
          const computed=getComputedStyle(root);
          for (const property of probe) {
            const value=probe.getPropertyValue(property).trim();
            const previous=cache[property]===undefined?computed.getPropertyValue(property).trim():cache[property];
            if (previous!==value) {
              const layer=property.match(/^--(layer-.+)-(?:x|y|w|h|rotation|opacity|font-size|line-height|align|pad-top|pad-bottom)$/);
              if (layer) document.querySelectorAll('[data-part="'+layer[1]+'"]').forEach(el=>el.style.setProperty(property,value));
              else root.style.setProperty(property,value);
            }
            cache[property]=value;
          }
          const signature=JSON.stringify(g);
          if (signature===window.__editorAppliedGeometry) return true;
          window.__editorAppliedGeometry=signature;
          const old=window.__editorGeometry, base=window.__editorCards;
          const oldWidth=(old.page_w-old.margin_left-old.margin_right-(old.cols-1)*old.gap_x)/old.cols;
          const width=(g.page_w-g.margin_left-g.margin_right-(g.cols-1)*g.gap_x)/g.cols;
          const firstY=base.length?base[0].y/(96/25.4):old.margin_top;
          document.querySelectorAll('.card').forEach((e,i)=>{
            e.style.height=g.card_h+'mm'; e.style.width=width+'mm';
            const x=base[i].x/(96/25.4), y=base[i].y/(96/25.4);
            e.style.left=(g.margin_left+(x-old.margin_left)*(width+g.gap_x)/(oldWidth+old.gap_x))+'mm';
            e.style.top=(firstY+g.margin_top-old.margin_top+(y-firstY)*(g.card_h+g.gap_y)/(old.card_h+old.gap_y))+'mm';
          });
          return true;
        })()""".replace("PAYLOAD", payload)
        self.view.page().runJavaScript(script, lambda _: QTimer.singleShot(
            20, lambda: self._capture(revision, started, clip, generation)))

    def _capture(self, revision, started, clip, generation):
        if self.closed or generation != self.generation:
            return
        image = QByteArray()
        buffer = QBuffer(image)
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        self.view.grab().save(buffer, "PNG")
        result = {"image":bytes(image), "metrics":self.base["metrics"], "clip":clip,
                  "revision":revision, "seconds":time.perf_counter()-started,
                  "mode":self.base["mode"], "pdf":""}
        self.busy = False
        self.frame.emit(result)
        if self.pending:
            self._submit_pending()

    def close(self):
        self.closed = True
        self.pending = None
        self.base = None
        self.view.close()
        self.view.deleteLater()
