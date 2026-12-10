"""Millimetre overlay on rendered parts; gestures never draw new artwork."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen, QPixmap, QTransform, QPolygonF
from PySide6.QtWidgets import QGraphicsItem, QGraphicsScene, QGraphicsView

from catstudio.core.parts import key, limits

HANDLE_POINTS = ((0, 0), (.5, 0), (1, 0), (1, .5), (1, 1), (.5, 1), (0, 1), (0, .5))


def rectangle(data):
    return QRectF(data["x"], data["y"], data["w"], data["h"])


class _Overlay(QGraphicsItem):
    def __init__(self, canvas):
        super().__init__()
        self.canvas = canvas
        self.setZValue(2)

    def boundingRect(self):
        return QRectF(-20,-20,1100,1100)

    def paint(self, painter, option, widget=None):
        canvas = self.canvas
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        font = QFont("Tahoma")
        font.setPixelSize(2)
        font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
        painter.setFont(font)
        for part in canvas.boxes:
            selected = part["id"] == canvas.selected
            color = QColor("#D32F2F" if part["id"] in canvas.collisions else
                           "#607D8B" if part["id"] in canvas.locked else "#087F9A")
            pen = QPen(color, .25 if selected else .12)
            if part["id"] in canvas.locked:
                pen.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPolygon(canvas.polygon(part))
            if part.get("clipped"):
                painter.fillRect(QRectF(part["box"].right()-4, part["box"].top(), 4, 3), QColor("#FFEBB5"))
                painter.drawText(part["box"].topRight() + QPointF(-3.5, 2.5), "…")
            if selected:
                painter.drawText(part["box"].topLeft() + QPointF(0, -1), canvas.names.get(part["id"], part["id"]))
                if canvas.resizable(part["id"]) and part["id"] not in canvas.locked:
                    painter.setBrush(QColor("white"))
                    for handle in canvas.handles(part["box"], part["id"]):
                        painter.drawRect(handle)
        painter.setPen(QPen(QColor("#53687C"), .18, Qt.PenStyle.DashLine))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for card in canvas.card_boxes:
            painter.drawRect(card)
        painter.setPen(QPen(QColor("#D08113"), .18))
        for name, rect in canvas.geometry_edges.items():
            painter.drawRect(rect)
            painter.drawText(rect.topLeft()+QPointF(1, 3), canvas.geometry_labels.get(name, name))
        painter.setPen(QPen(QColor("#DF2D83"), .15, Qt.PenStyle.DashLine))
        for axis, position in canvas.guides:
            if axis == "x":
                painter.drawLine(QPointF(position, 0), QPointF(position, canvas.sceneRect().height()))
            else:
                painter.drawLine(QPointF(0, position), QPointF(canvas.sceneRect().width(), position))
        painter.setPen(QPen(QColor("#855CAA"), .12))
        for distance in canvas.distances:
            painter.drawLine(distance["start"], distance["end"])
            painter.fillRect(distance["label"], QColor("#FFF8E5"))
            painter.drawText(distance["label"], Qt.AlignmentFlag.AlignCenter, f"{distance['value']:.1f} mm")


class PartCanvas(QGraphicsView):
    selectedChanged = Signal(str)
    gestureStarted = Signal()
    valuesDragged = Signal(dict)
    gestureFinished = Signal()
    warningChanged = Signal(str)

    def __init__(self, parts, parent=None):
        super().__init__(parent)
        self.parts = {part["id"]: part for part in parts}
        self.names = {part["id"]: part["name"] for part in parts}
        self.locked = set()
        self.boxes = []
        self.card_boxes = []
        self.collisions = set()
        self.guides = []
        self.distances = []
        self.geometry_edges = {}
        self.geometry_labels = {"card_h": "ارتفاع کارت", "gap_x": "فاصله افقی",
                                "gap_y": "فاصله عمودی", "margin_left": "حاشیه چپ",
                                "margin_right": "حاشیه راست", "margin_top": "حاشیه بالا",
                                "margin_bottom": "حاشیه پایین", "header_h":"ارتفاع سرگروه",
                                "page_header_h":"ارتفاع سربرگ", "page_footer_h":"ارتفاع پابرگ"}
        self.active_scope = None
        self.selected = ""
        self.values = {}
        self.geometry = {}
        self._drag = None
        self.mode = "card"
        self.zoom = 3
        scene = QGraphicsScene(self)
        self.setScene(scene)
        self.background = scene.addPixmap(QPixmap())
        self.overlay = _Overlay(self)
        scene.addItem(self.overlay)
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setMinimumSize(380, 360)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setBackgroundBrush(QColor("#DCE4EC"))

    def set_zoom(self, value):
        self.zoom = value
        self.resetTransform()
        if self.mode == "card":
            self.scale(96/25.4 * value, 96/25.4 * value)
        else:
            self.fitInView(self.sceneRect().adjusted(-3, -3, 3, 3), Qt.AspectRatioMode.KeepAspectRatio)
            self.scale(value/3,value/3)

    def set_frame(self, result):
        self.mode = result["mode"]
        clip = result["clip"]
        metrics = result["metrics"]
        image = QImage.fromData(result["image"])
        if result.get("pdf_image") is not None:
            pil = result["pdf_image"].convert("RGB")
            if self.mode == "card" and metrics["cards"]:
                crop = metrics["cards"][0]
                factor = pil.width / metrics["page"]["w"]
                pil = pil.crop((round((crop["x"]-metrics["page"]["x"])*factor),
                                round((crop["y"]-metrics["page"]["y"])*factor),
                                round((crop["x"]-metrics["page"]["x"]+crop["w"])*factor),
                                round((crop["y"]-metrics["page"]["y"]+crop["h"])*factor)))
            image = QImage(pil.tobytes(), pil.width, pil.height, pil.width*3,
                           QImage.Format.Format_RGB888).copy()
        pixmap = QPixmap.fromImage(image)
        self.background.setPixmap(pixmap)
        from PySide6.QtGui import QTransform
        self.background.setTransform(QTransform.fromScale(clip["w"]/max(1, pixmap.width()),
                                                          clip["h"]/max(1, pixmap.height())))
        if self._drag:
            return
        self.setSceneRect(-3, -5, clip["w"]+6, clip["h"]+10)
        self.scene().setSceneRect(self.sceneRect())
        origin = QPointF(clip["x"], clip["y"])
        self.boxes = []
        for part in metrics["parts"]:
            if part["id"] not in self.parts:
                continue
            if self.active_scope and self.parts[part["id"]].get("scope") != self.active_scope:
                continue
            if self.mode == "card" and part["card"] != 0:
                continue
            self.boxes.append({**part, "box": rectangle(part["rect"]).translated(-origin),
                               "parent_box": rectangle(part["parent"]).translated(-origin)})
        self.card_boxes = [rectangle(card).translated(-origin) for card in metrics["cards"]]
        if self.mode == "card":
            self.card_boxes = self.card_boxes[:1]
        elif self.mode == "page":
            self.boxes = [part for part in self.boxes if part["card"] < 0]
        self._geometry_targets(clip)
        self.set_zoom(self.zoom)
        self.update_collisions()

    def _geometry_targets(self, clip):
        self.geometry_edges = {}
        if self.card_boxes:
            card = self.card_boxes[0]
            self.geometry_edges["card_h"] = QRectF(card.left(), card.bottom()-.5, card.width(), 1)
        if self.mode != "card":
            cards = sorted(self.card_boxes, key=lambda rect: (round(rect.y(), 1), rect.x()))
            if cards:
                first = cards[0]
                horizontal = next((rect for rect in cards[1:] if abs(rect.y()-first.y()) < .2), None)
                vertical = next((rect for rect in cards[1:] if rect.y() > first.bottom()), None)
                if horizontal:
                    self.geometry_edges["gap_x"] = QRectF(first.right(), first.top(), horizontal.left()-first.right(), first.height())
                if vertical:
                    self.geometry_edges["gap_y"] = QRectF(first.left(), first.bottom(), first.width(), vertical.top()-first.bottom())
            width, height = clip["w"], clip["h"]
            for side, rect in (
                    ("left", QRectF(self.geometry.get("margin_left", 12)-.5, 0, 1, height)),
                    ("right", QRectF(width-self.geometry.get("margin_right", 12)-.5, 0, 1, height)),
                    ("top", QRectF(0, self.geometry.get("margin_top", 12)-.5, width, 1)),
                    ("bottom", QRectF(0, height-self.geometry.get("margin_bottom", 12)-.5, width, 1))):
                self.geometry_edges["margin_"+side] = rect

    def resizable(self, pid):
        return self.parts[pid].get("constraints", {}).get("resizable", True)

    def rotation(self, pid):
        return float(self.values.get(key(pid, "rotation"), 0)) if pid.startswith("layer-") else 0

    def transform(self, rect, pid):
        center = rect.center()
        transform = QTransform()
        transform.translate(center.x(), center.y())
        transform.rotate(self.rotation(pid))
        transform.translate(-center.x(), -center.y())
        return transform

    def polygon(self, part):
        return self.transform(part["box"], part["id"]).map(QPolygonF(part["box"]))

    def handles(self, rect, pid=None):
        radius = .8
        transform = self.transform(rect, pid or self.selected)
        centers = [transform.map(QPointF(rect.x()+x*rect.width(), rect.y()+y*rect.height())) for x, y in HANDLE_POINTS]
        return [QRectF(center.x()-radius, center.y()-radius, radius*2, radius*2) for center in centers]

    def update_values(self, values, geometry):
        old = self.values
        self.values = dict(values)
        self.geometry = dict(geometry)
        for part in self.boxes:
            pid = part["id"]
            for field in ("x", "y", "w", "h"):
                cid = key(pid, field)
                if cid not in old or values.get(cid) == old.get(cid):
                    continue
                delta = values[cid] - old[cid]
                rect = part["box"]
                if field == "x":
                    rect.translate(delta, 0)
                elif field == "y":
                    rect.translate(0, delta)
                elif field == "w":
                    rect.setWidth(values[cid])
                else:
                    rect.setHeight(values[cid])
        self.update_collisions()

    def update_collisions(self):
        self.collisions = set()
        containers = {}
        for part in self.boxes:
            parent = part["parent_box"]
            container = (parent.x(),parent.y(),parent.width(),parent.height())
            containers.setdefault(container,[]).append(part)
        for siblings in containers.values():
            for index, first in enumerate(siblings):
                for second in siblings[index+1:]:
                    a,b = self.parts[first["id"]],self.parts[second["id"]]
                    a_text,b_text = a["type"]=="text",b["type"]=="text"
                    if not a_text and not b_text:
                        continue
                    if a_text and b_text:
                        if a.get("allow_overlap") or b.get("allow_overlap"):
                            continue
                    else:
                        front,back = second,first
                        if self.parts[back["id"]]["type"] != "text" or self.parts[front["id"]].get("allow_overlap"):
                            continue
                    intersection = self.polygon(first).boundingRect().intersected(self.polygon(second).boundingRect())
                    if intersection.width() > .1 and intersection.height() > .1:
                        self.collisions.update((first["id"], second["id"]))
        self._distances()
        message = ""
        if self.collisions:
            message = "برخورد بخش‌ها: " + "، ".join(self.names[pid] for pid in sorted(self.collisions))
        outside = [part for part in self.boxes if self.parts[part["id"]].get("role") != "decoration"
                   and not part["parent_box"].adjusted(-.2,-.2,.2,.2).contains(self.polygon(part).boundingRect())]
        if outside:
            message += " | بخش از ظرف خود بیرون است؛ اندازه‌ی کارت خودکار عوض نمی‌شود."
        self.warningChanged.emit(message)
        self.viewport().update()

    def _distances(self):
        self.distances = []
        part = next((part for part in self.boxes if part["id"] == self.selected), None)
        if not part:
            return
        rect = part["box"]
        candidates = []
        for other in self.boxes:
            if other["id"] == part["id"] or other["parent_box"] != part["parent_box"]:
                continue
            target = other["box"]
            if target.top() >= rect.bottom() and min(target.right(),rect.right()) > max(target.left(),rect.left()):
                center = (max(target.left(),rect.left())+min(target.right(),rect.right()))/2
                candidates.append((target.top()-rect.bottom(), "y", QPointF(center,rect.bottom()), QPointF(center,target.top()), other["id"]))
            if target.left() >= rect.right() and min(target.bottom(),rect.bottom()) > max(target.top(),rect.top()):
                center = (max(target.top(),rect.top())+min(target.bottom(),rect.bottom()))/2
                candidates.append((target.left()-rect.right(), "x", QPointF(rect.right(),center), QPointF(target.left(),center), other["id"]))
        for value, axis, start, end, target_id in sorted(candidates, key=lambda row: row[0])[:2]:
            midpoint = (start+end)/2
            self.distances.append({"value":value,"axis":axis,"start":start,"end":end,
                                    "target":target_id,"label":QRectF(midpoint.x()-5,midpoint.y()-1.6,10,3.2)})
        parent = part["parent_box"]
        for value, axis, start, end, sign in (
                (rect.left()-parent.left(), "x", QPointF(parent.left(),rect.center().y()), rect.center()-QPointF(rect.width()/2,0), 1),
                (rect.top()-parent.top(), "y", QPointF(rect.center().x(),parent.top()), rect.center()-QPointF(0,rect.height()/2), 1)):
            if value < 0:
                continue
            midpoint = (start+end)/2
            self.distances.append({"value":value,"axis":axis,"start":start,"end":end,
                                   "target":part["id"], "sign":sign,
                                   "label":QRectF(midpoint.x()-5,midpoint.y()-1.6,10,3.2)})

    def select_part(self, pid):
        self.selected = pid
        self.selectedChanged.emit(pid)
        self.update_collisions()

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return super().mousePressEvent(event)
        self.setFocus()
        position = self.mapToScene(event.position().toPoint())
        for distance in self.distances:
            if distance["label"].contains(position) and distance["target"] not in self.locked:
                self._drag = {"kind":"distance","distance":distance,"start":position,"values":dict(self.values)}
                self.gestureStarted.emit()
                return
        selected = next((part for part in self.boxes if part["id"] == self.selected), None)
        if selected and self.selected not in self.locked and self.resizable(self.selected):
            for index, handle in enumerate(self.handles(selected["box"], self.selected)):
                if handle.contains(position):
                    self._begin_part(selected, position, index)
                    return
        for name, rect in self.geometry_edges.items():
            if rect.contains(position):
                self._drag = {"kind":"geometry","name":name,"start":position,"geometry":dict(self.geometry)}
                self.gestureStarted.emit()
                return
        for part in reversed(self.boxes):
            if self.polygon(part).containsPoint(position, Qt.FillRule.OddEvenFill):
                self.select_part(part["id"])
                if part["id"] not in self.locked:
                    self._begin_part(part, position)
                return
        super().mousePressEvent(event)

    def _begin_part(self, part, position, handle=None):
        self._drag = {"kind":"part","part":part,"start":position,"rect":QRectF(part["box"]),
                      "values":dict(self.values),"handle":handle}
        self.gestureStarted.emit()

    def _snap(self, rect, part, resize=False):
        self.guides = []
        parent = part["parent_box"]
        targets = [parent] + [other["box"] for other in self.boxes
                              if other["id"] != part["id"] and other["parent_box"] == parent]
        offsets = {}
        for axis in ("x", "y"):
            edges = lambda r: (r.left(),r.center().x(),r.right()) if axis == "x" else (r.top(),r.center().y(),r.bottom())
            current_edges = edges(rect)
            if resize and self._drag and self._drag.get("handle") is not None:
                coordinate = HANDLE_POINTS[self._drag["handle"]][0 if axis == "x" else 1]
                current_edges = () if coordinate == .5 else (current_edges[0 if coordinate == 0 else 2],)
            choices = [(abs(target-current), target-current, target) for other in targets
                       for target in edges(other) for current in current_edges]
            if choices:
                distance, delta, position = min(choices)
                if distance < .7:
                    offsets[axis] = delta
                    self.guides.append((axis,position))
        if resize:
            result = QRectF(rect)
            drag = self._drag
            if drag and drag.get("handle") is not None:
                hx,hy = HANDLE_POINTS[drag["handle"]]
                if hx==0:
                    result.setLeft(min(result.right()-.5,result.left()+offsets.get("x",0)))
                elif hx==1:
                    result.setRight(max(result.left()+.5,result.right()+offsets.get("x",0)))
                if hy==0:
                    result.setTop(min(result.bottom()-.5,result.top()+offsets.get("y",0)))
                elif hy==1:
                    result.setBottom(max(result.top()+.5,result.bottom()+offsets.get("y",0)))
            return result
        return rect.translated(offsets.get("x",0),offsets.get("y",0))

    def mouseMoveEvent(self, event):
        if not self._drag:
            return super().mouseMoveEvent(event)
        drag = self._drag
        delta = self.mapToScene(event.position().toPoint()) - drag["start"]
        shift = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        alt = bool(event.modifiers() & Qt.KeyboardModifier.AltModifier)
        if shift:
            delta = QPointF(delta.x(),0) if abs(delta.x()) >= abs(delta.y()) else QPointF(0,delta.y())
        if drag["kind"] == "geometry":
            name = drag["name"]
            amount = delta.x() if name in ("gap_x","margin_left","margin_right") else delta.y()
            if name in ("margin_right","margin_bottom"):
                amount *= -1
            value = max(15 if name=="card_h" else 0, drag["geometry"][name]+amount)
            maximum = self.geometry.get("page_h",297)-self.geometry.get("margin_top",12)-self.geometry.get("margin_bottom",12)-self.geometry.get("header_h",9)-self.geometry.get("gap_y",3)
            value = min(value, maximum if name=="card_h" else 70)
            self.valuesDragged.emit({"engine:"+name:round(value,2)})
            return
        if drag["kind"] == "distance":
            distance = drag["distance"]
            field = distance["axis"]
            cid = key(distance["target"], field)
            amount = delta.x() if field=="x" else delta.y()
            self.valuesDragged.emit({cid:round(drag["values"][cid]+amount,2)})
            return
        part = drag["part"]
        pid = part["id"]
        constraints = self.parts[pid].get("constraints",{})
        locked_axis = constraints.get("locked_axis","")
        if locked_axis in ("x","both"):
            delta.setX(0)
        if locked_axis in ("y","both"):
            delta.setY(0)
        rect = QRectF(drag["rect"])
        if drag["handle"] is None:
            rect.translate(delta)
            if not alt:
                snapped = self._snap(rect, part)
                if locked_axis not in ("x","both") and (not shift or delta.x()):
                    rect.moveLeft(snapped.left())
                if locked_axis not in ("y","both") and (not shift or delta.y()):
                    rect.moveTop(snapped.top())
        else:
            rotation = self.rotation(pid)
            if rotation:
                delta = QTransform().rotate(-rotation).map(delta)
            hx, hy = HANDLE_POINTS[drag["handle"]]
            if hx == 0:
                rect.setLeft(min(rect.right()-.5,rect.left()+delta.x()))
            elif hx == 1:
                rect.setRight(max(rect.left()+.5,rect.right()+delta.x()))
            if hy == 0:
                rect.setTop(min(rect.bottom()-.5,rect.top()+delta.y()))
            elif hy == 1:
                rect.setBottom(max(rect.top()+.5,rect.bottom()+delta.y()))
            if not alt:
                rect=self._snap(rect,part,True)
            if pid.startswith("layer-") and self.parts[pid]["type"] != "text" and self.values.get(key(pid, "keep_ratio"), True):
                ratio = drag["rect"].width()/drag["rect"].height()
                if hx == .5:
                    rect.setWidth(rect.height()*ratio)
                elif hy == .5:
                    rect.setHeight(rect.width()/ratio)
                elif abs(delta.x()) >= abs(delta.y()*ratio):
                    rect.setHeight(rect.width()/ratio)
                else:
                    rect.setWidth(rect.height()*ratio)
                anchor = drag["rect"]
                rect.moveLeft(anchor.right()-rect.width() if hx == 0 else anchor.center().x()-rect.width()/2 if hx == .5 else anchor.left())
                rect.moveTop(anchor.bottom()-rect.height() if hy == 0 else anchor.center().y()-rect.height()/2 if hy == .5 else anchor.top())
            if rotation:
                shift_center = rect.center()-drag["rect"].center()
                rect.moveCenter(drag["rect"].center()+QTransform().rotate(rotation).map(shift_center))
        changes = {}
        for field, value in (("x",drag["values"][key(pid,"x")]+rect.x()-drag["rect"].x()),
                             ("y",drag["values"][key(pid,"y")]+rect.y()-drag["rect"].y()),
                             ("w",rect.width()),("h",rect.height())):
            low, high = limits(self.parts[pid],field)
            changes[key(pid,field)] = round(max(low,min(high,value)),2)
        self.valuesDragged.emit(changes)

    def mouseReleaseEvent(self, event):
        if self._drag:
            self._drag = None
            self.guides = []
            self.gestureFinished.emit()
            self.viewport().update()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        arrows = {Qt.Key.Key_Left:(-1,0),Qt.Key.Key_Right:(1,0),Qt.Key.Key_Up:(0,-1),Qt.Key.Key_Down:(0,1)}
        if self.selected and self.selected not in self.locked and event.key() in arrows:
            dx,dy = arrows[event.key()]
            axis = self.parts[self.selected].get("constraints",{}).get("locked_axis","")
            if axis in ("x","both"):
                dx = 0
            if axis in ("y","both"):
                dy = 0
            step = 2 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else .5
            self.gestureStarted.emit()
            changes = {}
            for field,delta in (("x",dx*step),("y",dy*step)):
                cid = key(self.selected,field)
                low,high = limits(self.parts[self.selected],field)
                changes[cid] = max(low,min(high,self.values[cid]+delta))
            self.valuesDragged.emit(changes)
            self.gestureFinished.emit()
            return
        super().keyPressEvent(event)
