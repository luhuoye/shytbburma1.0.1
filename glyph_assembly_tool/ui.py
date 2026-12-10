"""1.0.3 字库工作室。

设计方向参考 AutoCAD 的精确绘图/捕捉/几何清理思路，以及 FontCreator 的
字库覆盖、单字编辑、图层、参考图、组件复用、遮罩和字体校验工作流。
本模块是项目专用的轻量实现，不声称等同于完整商业 CAD/字体编辑器。
"""
from __future__ import annotations

import csv
import json
import math
import re
import traceback
import xml.etree.ElementTree as ET
from pathlib import Path

from PyQt6.QtCore import Qt, QPointF, QRectF, QLineF
from PyQt6.QtGui import (
    QColor, QBrush, QPen, QPainter, QPainterPath, QPixmap, QImage,
    QKeySequence, QShortcut, QTransform, QFont,
)
from PyQt6.QtWidgets import (
    QWidget, QMainWindow, QHBoxLayout, QVBoxLayout, QGridLayout,
    QPushButton, QListWidget, QListWidgetItem, QLabel, QFileDialog,
    QMessageBox, QLineEdit, QFormLayout, QSplitter, QGraphicsView,
    QGraphicsScene, QGraphicsPathItem, QGraphicsPixmapItem, QGraphicsItem,
    QComboBox, QDoubleSpinBox, QSpinBox, QInputDialog, QCheckBox,
    QTabWidget, QTableWidget, QTableWidgetItem, QHeaderView, QGroupBox,
    QDialog, QDialogButtonBox, QPlainTextEdit, QSlider, QToolButton,
)
from PyQt6.QtSvg import QSvgRenderer

APP_VERSION = "1.0.3"
PROJECT_SCHEMA = 2


def _safe_stem(text: str) -> str:
    value = re.sub(r"[^\w.-]+", "_", text.strip(), flags=re.UNICODE)
    return value[:80] or "glyph"


def _path_to_data(path: QPainterPath) -> dict:
    """保留 Move/Line/Cubic Bézier 命令，避免保存时把曲线降成折线。"""
    commands=[]
    i=0
    start=None
    last=None
    while i < path.elementCount():
        e=path.elementAt(i)
        if e.type == QPainterPath.ElementType.MoveToElement:
            if start is not None and last is not None and math.dist(start,last)<0.001:
                commands.append(["Z"])
            commands.append(["M",round(e.x,5),round(e.y,5)])
            start=(e.x,e.y); last=start; i+=1
        elif e.type == QPainterPath.ElementType.LineToElement:
            commands.append(["L",round(e.x,5),round(e.y,5)])
            last=(e.x,e.y); i+=1
        elif e.type == QPainterPath.ElementType.CurveToElement and i+2 < path.elementCount():
            e2=path.elementAt(i+1); e3=path.elementAt(i+2)
            commands.append(["C",round(e.x,5),round(e.y,5),round(e2.x,5),round(e2.y,5),round(e3.x,5),round(e3.y,5)])
            last=(e3.x,e3.y); i+=3
        else:
            commands.append(["L",round(e.x,5),round(e.y,5)])
            last=(e.x,e.y); i+=1
    if start is not None and last is not None and math.dist(start,last)<0.001:
        if not commands or commands[-1][0] != "Z": commands.append(["Z"])
    return {"commands":commands}


def _data_to_path(data) -> QPainterPath:
    """读取 1.0.3 曲线命令，同时兼容旧版折线数组。"""
    result=QPainterPath()
    if isinstance(data,dict):
        for cmd in data.get("commands",[]):
            if not cmd: continue
            op=cmd[0]
            if op=="M" and len(cmd)>=3: result.moveTo(float(cmd[1]),float(cmd[2]))
            elif op=="L" and len(cmd)>=3: result.lineTo(float(cmd[1]),float(cmd[2]))
            elif op=="C" and len(cmd)>=7: result.cubicTo(*[float(v) for v in cmd[1:7]])
            elif op=="Z": result.closeSubpath()
        return result
    # 兼容 1.0.2 及更早版本保存的点集
    for poly in data or []:
        if len(poly)<2: continue
        result.moveTo(float(poly[0][0]),float(poly[0][1]))
        for x,y in poly[1:]: result.lineTo(float(x),float(y))
        if len(poly)>2 and math.dist(poly[0],poly[-1])<0.01: result.closeSubpath()
    return result


class GlyphCanvas(QGraphicsView):
    """单字轮廓编辑器。坐标约定：1000×1000，基线 y=800，字形向上为负。"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.scene = QGraphicsScene(self)
        self.setScene(self.scene)
        self.setSceneRect(0, 0, 1000, 1000)
        self.setBackgroundBrush(QBrush(QColor("#f7f8fa")))
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.tool = "select"
        self.start = None
        self.preview = None
        self.poly_points = []
        self.grid_enabled = True
        self.snap_enabled = True
        self.ortho_enabled = False
        self.grid_step = 25
        self.snap_tolerance = 10
        self.stroke_width = 18.0
        self.stroke_color = QColor("#171717")
        self.current_layer = "outline"
        self.reference_item = None
        self.reference_path = None
        self.layer_visibility = {"outline": True, "reference": True, "helper": True}
        self.anchor_points: list[QPointF] = []
        self._pan_point = None
        self._guides = []
        self._draw_guides()
        QShortcut(QKeySequence("Escape"), self, activated=self.cancel_tool)
        QShortcut(QKeySequence("Delete"), self, activated=self.delete_selected)
        QShortcut(QKeySequence("Ctrl+A"), self, activated=self.select_all)

    def _draw_guides(self):
        for item in self._guides:
            if item.scene():
                self.scene.removeItem(item)
        self._guides = []
        guide_pen = QPen(QColor("#aab4c0"), 0, Qt.PenStyle.DashLine)
        guide_pen.setCosmetic(True)
        for y, color in [(100, "#c6ccd4"), (200, "#c6ccd4"), (800, "#768391"), (900, "#c6ccd4")]:
            pen = QPen(QColor(color), 0, Qt.PenStyle.DashLine if y != 800 else Qt.PenStyle.SolidLine)
            pen.setCosmetic(True)
            item = self.scene.addLine(0, y, 1000, y, pen)
            item.setZValue(-80)
            item.setData(0, "guide")
            self._guides.append(item)
        self.viewport().update()

    def drawBackground(self, painter, rect):
        super().drawBackground(painter, rect)
        if not self.grid_enabled:
            return
        pen = QPen(QColor("#e8ebef"), 0)
        pen.setCosmetic(True)
        painter.setPen(pen)
        x = math.floor(rect.left() / self.grid_step) * self.grid_step
        while x <= rect.right():
            painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
            x += self.grid_step
        y = math.floor(rect.top() / self.grid_step) * self.grid_step
        while y <= rect.bottom():
            painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
            y += self.grid_step

    def set_tool(self, tool):
        self.cancel_tool()
        self.tool = tool
        self.setDragMode(QGraphicsView.DragMode.RubberBandDrag if tool == "select" else QGraphicsView.DragMode.NoDrag)
        self.setCursor(Qt.CursorShape.ArrowCursor if tool == "select" else Qt.CursorShape.CrossCursor)

    def cancel_tool(self):
        self.start = None
        self.poly_points = []
        if self.preview and self.preview.scene():
            self.scene.removeItem(self.preview)
        self.preview = None
        self.viewport().update()

    def set_layer(self, layer):
        self.current_layer = layer

    def set_layer_visible(self, layer, visible):
        self.layer_visibility[layer] = bool(visible)
        for item in self.scene.items():
            if item.data(1) == layer:
                item.setVisible(bool(visible))
        if layer == "reference" and self.reference_item:
            self.reference_item.setVisible(bool(visible))

    def load_reference(self, path):
        pix = QPixmap(path)
        if pix.isNull():
            raise ValueError("无法读取参考图片")
        if self.reference_item and self.reference_item.scene():
            self.scene.removeItem(self.reference_item)
        pix = pix.scaled(700, 700, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        self.reference_item = QGraphicsPixmapItem(pix)
        self.reference_path = str(path)
        self.reference_item.setOpacity(0.28)
        self.reference_item.setPos((1000 - pix.width()) / 2, 100)
        self.reference_item.setZValue(-50)
        self.reference_item.setData(1, "reference")
        self.reference_item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
        self.scene.addItem(self.reference_item)

    def _snap(self, point):
        if not self.snap_enabled:
            return point
        candidates = [QPointF(round(point.x() / self.grid_step) * self.grid_step,
                              round(point.y() / self.grid_step) * self.grid_step)]
        candidates.extend(self.anchor_points)
        for item in self.scene.items():
            if isinstance(item, QGraphicsPathItem) and item.data(0) != "guide":
                for poly in item.path().toSubpathPolygons():
                    candidates.extend(item.mapToScene(q) for q in poly)
        mouse = self.mapFromScene(point)
        best, best_d = point, float(self.snap_tolerance)
        for candidate in candidates:
            d = QLineF(QPointF(mouse), QPointF(self.mapFromScene(candidate))).length()
            if d <= best_d:
                best, best_d = candidate, d
        return best

    def _constrain(self, point):
        if not self.ortho_enabled or self.start is None:
            return point
        dx, dy = point.x() - self.start.x(), point.y() - self.start.y()
        if abs(dx) >= abs(dy):
            return QPointF(point.x(), self.start.y())
        return QPointF(self.start.x(), point.y())

    def _shape_path(self, tool, rect):
        r = rect.normalized()
        p = QPainterPath()
        if tool in ("rect", "letter_rect"):
            p.addRect(r)
        elif tool in ("ellipse", "letter_circle"):
            p.addEllipse(r)
        elif tool == "circle":
            side = max(1.0, min(r.width(), r.height()))
            p.addEllipse(QRectF(r.left(), r.top(), side, side))
        elif tool == "square":
            side = max(1.0, min(r.width(), r.height()))
            p.addRect(QRectF(r.left(), r.top(), side, side))
        elif tool == "line":
            p.moveTo(r.topLeft()); p.lineTo(r.bottomRight())
        elif tool == "hline":
            p.moveTo(r.left(), r.center().y()); p.lineTo(r.right(), r.center().y())
        elif tool == "vline":
            p.moveTo(r.center().x(), r.top()); p.lineTo(r.center().x(), r.bottom())
        elif tool == "triangle":
            p.moveTo(r.center().x(), r.top()); p.lineTo(r.right(), r.bottom()); p.lineTo(r.left(), r.bottom()); p.closeSubpath()
        elif tool in ("pentagon", "hexagon", "polygon"):
            n = 5 if tool == "pentagon" else 6 if tool == "hexagon" else 8
            for i in range(n):
                a = -math.pi / 2 + 2 * math.pi * i / n
                q = QPointF(r.center().x() + r.width() / 2 * math.cos(a), r.center().y() + r.height() / 2 * math.sin(a))
                p.moveTo(q) if i == 0 else p.lineTo(q)
            p.closeSubpath()
        elif tool == "arc":
            p.arcMoveTo(r, 0); p.arcTo(r, 0, 180)
        elif tool == "spline":
            p.moveTo(r.topLeft()); p.cubicTo(r.right(), r.top(), r.left(), r.bottom(), r.bottomRight())
        return p

    def _add_path(self, path, layer=None, role="outline", mask=False):
        layer = layer or self.current_layer
        item = QGraphicsPathItem(path)
        pen = QPen(self.stroke_color, self.stroke_width)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        item.setPen(pen)
        if role == "letter-frame":
            item.setPen(QPen(QColor("#d0008f"), max(2.0, self.stroke_width * .45), Qt.PenStyle.DashLine))
            item.setBrush(QBrush(QColor(208, 0, 143, 16)))
        else:
            item.setBrush(QBrush(Qt.BrushStyle.NoBrush))
        item.setFlags(QGraphicsItem.GraphicsItemFlag.ItemIsMovable | QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        item.setData(0, role)
        item.setData(1, layer)
        item.setData(2, bool(mask))
        item.setZValue({"reference": -50, "helper": 0, "outline": 10}.get(layer, 10))
        item.setVisible(self.layer_visibility.get(layer, True))
        self.scene.addItem(item)
        return item

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.MiddleButton:
            self._pan_point = event.position().toPoint()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept(); return
        if event.button() == Qt.MouseButton.LeftButton and self.tool != "select":
            point = self._snap(self.mapToScene(event.position().toPoint()))
            if self.tool in ("polyline", "letter_free"):
                if self.tool == "letter_free" and len(self.poly_points) >= 3 and QLineF(point, self.poly_points[0]).length() < 12:
                    self._finish_poly(True)
                else:
                    self.poly_points.append(point)
                event.accept(); return
            self.start = point
            event.accept(); return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._pan_point is not None:
            delta = event.position().toPoint() - self._pan_point
            self._pan_point = event.position().toPoint()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - delta.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - delta.y())
            event.accept(); return
        if self.start is not None:
            point = self._constrain(self._snap(self.mapToScene(event.position().toPoint())))
            path = self._shape_path(self.tool, QRectF(self.start, point))
            if self.preview and self.preview.scene():
                self.scene.removeItem(self.preview)
            self.preview = QGraphicsPathItem(path)
            pen = QPen(QColor("#1686d9"), 0, Qt.PenStyle.DashLine); pen.setCosmetic(True)
            self.preview.setPen(pen); self.preview.setZValue(1000); self.scene.addItem(self.preview)
            event.accept(); return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.MiddleButton and self._pan_point is not None:
            self._pan_point = None; self.setCursor(Qt.CursorShape.CrossCursor if self.tool != "select" else Qt.CursorShape.ArrowCursor)
            event.accept(); return
        if event.button() == Qt.MouseButton.LeftButton and self.start is not None:
            point = self._constrain(self._snap(self.mapToScene(event.position().toPoint())))
            path = self._shape_path(self.tool, QRectF(self.start, point))
            if self.preview and self.preview.scene(): self.scene.removeItem(self.preview)
            self.preview = None
            if not path.isEmpty() and path.boundingRect().width() + path.boundingRect().height() > 1:
                self._add_path(path, role="letter-frame" if self.tool.startswith("letter_") else "outline")
            self.start = None
            event.accept(); return
        super().mouseReleaseEvent(event)

    def _finish_poly(self, close=False):
        if len(self.poly_points) < 2:
            self.poly_points = []; return
        path = QPainterPath(self.poly_points[0])
        for point in self.poly_points[1:]: path.lineTo(point)
        if close: path.closeSubpath()
        self._add_path(path, role="letter-frame" if close else "outline")
        self.poly_points = []

    def mouseDoubleClickEvent(self, event):
        if self.tool in ("polyline", "letter_free"):
            self._finish_poly(self.tool == "letter_free")
            event.accept(); return
        super().mouseDoubleClickEvent(event)

    def wheelEvent(self, event):
        factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
        self.scale(factor, factor); event.accept()

    def selected_paths(self):
        return [i for i in self.scene.selectedItems() if isinstance(i, QGraphicsPathItem) and i.data(0) != "guide"]

    def delete_selected(self):
        for item in self.scene.selectedItems():
            if item.data(0) != "guide": self.scene.removeItem(item)

    def select_all(self):
        for item in self.scene.items():
            if item.data(0) != "guide" and item.flags() & QGraphicsItem.GraphicsItemFlag.ItemIsSelectable:
                item.setSelected(True)

    def transform_selected(self, scale=1.0, rotate=0.0, mirror=False):
        for item in self.selected_paths():
            item.setTransformOriginPoint(item.boundingRect().center())
            item.setScale(item.scale() * scale)
            item.setRotation(item.rotation() + rotate)
            if mirror:
                t = item.transform(); t.scale(-1, 1); item.setTransform(t)

    def set_stroke_width(self, value):
        self.stroke_width = float(value)
        for item in self.selected_paths():
            pen = item.pen(); pen.setWidthF(float(value)); item.setPen(pen)

    def mark_component(self):
        for item in self.selected_paths(): item.setData(0, "component")

    def mark_mask(self):
        for item in self.selected_paths(): item.setData(2, True)

    def compose_outline(self):
        """合并普通轮廓，再按遮罩轮廓做非破坏性扣除。"""
        result = QPainterPath()
        masks = QPainterPath()
        for item in self.scene.items():
            if not isinstance(item, QGraphicsPathItem) or item.data(0) == "guide": continue
            if item.data(1) != "outline" or item.data(0) == "letter-frame": continue
            p = item.mapToScene(item.path())
            if item.data(2): masks = masks.united(p)
            else: result = result.united(p)
        return result.subtracted(masks) if not masks.isEmpty() else result

    def array_copy(self, rows=2, columns=2, dx=80.0, dy=80.0):
        source=self.selected_paths()
        if not source:return 0
        created=0
        for row in range(rows):
            for col in range(columns):
                if row==0 and col==0:continue
                for original in source:
                    clone=QGraphicsPathItem(original.path())
                    clone.setPen(original.pen()); clone.setBrush(original.brush())
                    clone.setPos(original.pos()+QPointF(col*dx,row*dy))
                    clone.setScale(original.scale()); clone.setRotation(original.rotation())
                    clone.setTransform(original.transform())
                    clone.setData(0,original.data(0)); clone.setData(1,original.data(1)); clone.setData(2,original.data(2))
                    clone.setFlags(QGraphicsItem.GraphicsItemFlag.ItemIsMovable|QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
                    self.scene.addItem(clone); created+=1
        return created

    def measure_selected(self):
        values=[]
        for item in self.selected_paths():
            rect=item.mapRectToScene(item.boundingRect())
            values.append((rect.width(),rect.height()))
        return values

    def clean_geometry(self):
        """基础几何清理：移除空路径和极小路径，合并完全重复路径。"""
        seen = set(); removed = 0
        for item in list(self.scene.items()):
            if not isinstance(item, QGraphicsPathItem) or item.data(0) == "guide": continue
            p = item.path()
            if p.isEmpty() or p.boundingRect().width() < .01 or p.boundingRect().height() < .01:
                self.scene.removeItem(item); removed += 1; continue
            key = tuple(tuple((round(q.x(), 3), round(q.y(), 3)) for q in poly) for poly in p.toSubpathPolygons())
            if key in seen:
                self.scene.removeItem(item); removed += 1
            else: seen.add(key)
        return removed

    def add_anchor(self, point):
        self.anchor_points.append(QPointF(point))
        marker = self.scene.addEllipse(QRectF(point.x()-4, point.y()-4, 8, 8), QPen(QColor("#e28b00"), 1), QBrush(QColor("#ffbf47")))
        marker.setZValue(500); marker.setData(0, "anchor"); marker.setData(1, "helper")
        return marker

    def export_svg(self, path):
        root = ET.Element("svg", {"xmlns":"http://www.w3.org/2000/svg", "width":"1000", "height":"1000", "viewBox":"0 0 1000 1000"})
        composed = self.compose_outline()
        data=_path_to_data(composed)
        parts=[]
        for cmd in data.get("commands",[]):
            if cmd[0]=="M": parts.append(f"M {cmd[1]} {cmd[2]}")
            elif cmd[0]=="L": parts.append(f"L {cmd[1]} {cmd[2]}")
            elif cmd[0]=="C": parts.append(f"C {cmd[1]} {cmd[2]} {cmd[3]} {cmd[4]} {cmd[5]} {cmd[6]}")
            elif cmd[0]=="Z": parts.append("Z")
        if parts: ET.SubElement(root, "path", {"d":" ".join(parts), "fill":"#000000", "fill-rule":"evenodd"})
        ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)

    def export_png(self, path):
        image = QImage(1000, 1000, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        composed = self.compose_outline()
        painter.setPen(Qt.PenStyle.NoPen); painter.setBrush(QBrush(QColor("#000000")))
        painter.drawPath(composed); painter.end()
        if not image.save(path): raise OSError("PNG 保存失败")

    def save_glyph_data(self):
        records = []
        for item in self.scene.items():
            if not isinstance(item, QGraphicsPathItem) or item.data(0) == "guide": continue
            records.append({"role": item.data(0) or "outline", "layer": item.data(1) or "outline",
                            "mask": bool(item.data(2)), "path": _path_to_data(item.path()),
                            "x": item.pos().x(), "y": item.pos().y(), "scale": item.scale(), "rotation": item.rotation(),
                            "stroke": item.pen().color().name(), "width": item.pen().widthF()})
        return records

    def load_glyph_data(self, records):
        for item in list(self.scene.items()):
            if item.data(0) != "guide": self.scene.removeItem(item)
        self.anchor_points = []
        self.reference_item = None
        self.reference_path = None
        for rec in records or []:
            path = _data_to_path(rec.get("path", []))
            item = self._add_path(path, rec.get("layer", "outline"), rec.get("role", "outline"), rec.get("mask", False))
            item.setPos(float(rec.get("x", 0)), float(rec.get("y", 0)))
            item.setScale(float(rec.get("scale", 1)))
            item.setRotation(float(rec.get("rotation", 0)))
            pen = item.pen(); pen.setColor(QColor(rec.get("stroke", "#171717"))); pen.setWidthF(float(rec.get("width", 18))); item.setPen(pen)


class GlyphTool(QWidget):
    def __init__(self):
        super().__init__()
        self.project_path: Path | None = None
        self.project = {"schema": PROJECT_SCHEMA, "name": "未命名字库", "glyphs": [], "glyph_sets": []}
        self.active_glyph_id = None
        self.parts_dir = Path.cwd() / "glyph_components"
        self.parts_dir.mkdir(parents=True, exist_ok=True)
        self._loading_glyph = False
        self._build_ui()
        self._refresh_glyph_list()

    def _build_ui(self):
        root = QHBoxLayout(self)
        split = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget(); ll = QVBoxLayout(left)
        ll.addWidget(QLabel("字库 / 字形集"))
        self.project_label = QLabel("未保存项目"); self.project_label.setWordWrap(True); ll.addWidget(self.project_label)
        for title, fn in [("新建字形", self.add_glyph), ("导入字形 SVG", self.import_svg_glyph), ("导入参考 PNG", self.import_reference), ("保存字库项目", self.save_project), ("打开字库项目", self.open_project)]:
            b = QPushButton(title); b.clicked.connect(fn); ll.addWidget(b)
        self.glyph_list = QListWidget(); self.glyph_list.currentItemChanged.connect(self.select_glyph); ll.addWidget(self.glyph_list, 1)
        self.coverage_button = QPushButton("检查字形集缺字"); self.coverage_button.clicked.connect(self.check_missing); ll.addWidget(self.coverage_button)
        self.missing_label = QLabel("字形数：0"); ll.addWidget(self.missing_label)
        split.addWidget(left)

        center = QWidget(); cl = QVBoxLayout(center)
        top = QHBoxLayout(); self.glyph_title = QLabel("单字轮廓编辑器"); self.glyph_title.setStyleSheet("font-weight:600;font-size:15px")
        top.addWidget(self.glyph_title); top.addStretch()
        self.layer_select = QComboBox(); self.layer_select.addItem("轮廓层", "outline"); self.layer_select.addItem("辅助层", "helper"); self.layer_select.currentIndexChanged.connect(lambda i: self.canvas.set_layer(self.layer_select.currentData()) if hasattr(self, "canvas") else None); top.addWidget(self.layer_select)
        cl.addLayout(top)
        self.canvas = GlyphCanvas(); cl.addWidget(self.canvas, 1)
        toolrow = QHBoxLayout()
        self.tool_select = QComboBox(); self.tool_select.addItems(["选择/移动", "直线", "横线", "竖线", "圆", "椭圆", "矩形", "正方形", "三角形", "弧线", "曲线草图", "多段线", "字框矩形", "字框圆形", "字框自由闭合"])
        self.tool_select.currentIndexChanged.connect(self._change_tool); toolrow.addWidget(self.tool_select)
        for title, scale, angle, mirror in [("放大对象",1.1,0,False),("缩小对象",.9,0,False),("左转",1,-5,False),("右转",1,5,False),("镜像",1,0,True)]:
            b=QPushButton(title); b.clicked.connect(lambda checked=False,s=scale,a=angle,m=mirror:self.canvas.transform_selected(s,a,m)); toolrow.addWidget(b)
        cl.addLayout(toolrow)
        ops = QHBoxLayout()
        for title, fn in [("设为组件",self.canvas.mark_component),("设为遮罩",self.canvas.mark_mask),("删除",self.canvas.delete_selected),("几何清理",self.clean_geometry),("添加锚点",self.add_anchor),("组合并集",self.merge_selected),("导出 SVG",self.export_svg),("导出 PNG",self.export_png),("测量尺寸",self.measure_selected_ui),("阵列复制",self.array_copy_ui)]:
            b=QPushButton(title); b.clicked.connect(fn); ops.addWidget(b)
        cl.addLayout(ops)
        toggles = QHBoxLayout()
        self.grid_check=QCheckBox("网格"); self.grid_check.setChecked(True); self.grid_check.toggled.connect(lambda v:(setattr(self.canvas,"grid_enabled",v),self.canvas.viewport().update()))
        self.snap_check=QCheckBox("对象/网格捕捉"); self.snap_check.setChecked(True); self.snap_check.toggled.connect(lambda v:setattr(self.canvas,"snap_enabled",v))
        self.ortho_check=QCheckBox("正交约束"); self.ortho_check.toggled.connect(lambda v:setattr(self.canvas,"ortho_enabled",v))
        for w in (self.grid_check,self.snap_check,self.ortho_check): toggles.addWidget(w)
        toggles.addStretch(); cl.addLayout(toggles)
        split.addWidget(center)

        right = QWidget(); rl=QVBoxLayout(right); tabs=QTabWidget()
        info=QWidget(); il=QVBoxLayout(info); form=QFormLayout()
        self.char_id=QLineEdit(); self.glyph_name=QLineEdit(); self.codepoint=QLineEdit(); self.variant=QLineEdit()
        self.advance=QSpinBox(); self.advance.setRange(100,3000); self.advance.setValue(1000)
        self.left_bearing=QSpinBox(); self.left_bearing.setRange(-1000,1000); self.left_bearing.setValue(0)
        form.addRow("字集编号",self.char_id); form.addRow("字形名称",self.glyph_name); form.addRow("Unicode / PUA",self.codepoint); form.addRow("异体字组",self.variant); form.addRow("字宽",self.advance); form.addRow("左边距",self.left_bearing); il.addLayout(form)
        self.stroke_width=QDoubleSpinBox(); self.stroke_width.setRange(1,150); self.stroke_width.setValue(18); self.stroke_width.valueChanged.connect(self.canvas.set_stroke_width); il.addWidget(QLabel("默认轮廓笔画宽度")); il.addWidget(self.stroke_width)
        for title, layer in [("轮廓层显示", "outline"),("参考图层显示", "reference"),("辅助层显示", "helper")]:
            cb=QCheckBox(title); cb.setChecked(True); cb.toggled.connect(lambda v,l=layer:self.canvas.set_layer_visible(l,v)); il.addWidget(cb)
        b=QPushButton("导出字形映射 CSV"); b.clicked.connect(self.export_glyph_map); il.addWidget(b)
        tabs.addTab(info,"字形属性")

        components=QWidget(); pl=QVBoxLayout(components); pl.addWidget(QLabel("可复用组件（SVG）")); self.component_list=QListWidget(); pl.addWidget(self.component_list)
        for title,fn in [("导入组件 SVG",self.import_component),("保存所选为组件 SVG",self.save_component),("插入所选组件",self.insert_component)]:
            b=QPushButton(title); b.clicked.connect(fn); pl.addWidget(b)
        tabs.addTab(components,"组件库")

        preview=QWidget(); vl=QVBoxLayout(preview); vl.addWidget(QLabel("字体试排（用于检查字形间距和缺字，不代替系统级字体测试）"))
        self.preview_text=QPlainTextEdit(); self.preview_text.setPlaceholderText("在此输入要试排的文字"); self.preview_text.textChanged.connect(self.update_preview); vl.addWidget(self.preview_text)
        self.preview_label=QLabel("试排预览"); self.preview_label.setMinimumHeight(110); self.preview_label.setWordWrap(True); vl.addWidget(self.preview_label)
        b=QPushButton("生成 TTF 草稿"); b.clicked.connect(self.build_ttf); vl.addWidget(b)
        tabs.addTab(preview,"试排与导出")
        rl.addWidget(tabs); split.addWidget(right); split.setSizes([230,900,310]); root.addWidget(split)
        self.component_list.itemDoubleClicked.connect(lambda _: self.insert_component())

    def _change_tool(self, index):
        mapping=["select","line","hline","vline","circle","ellipse","rect","square","triangle","arc","spline","polyline","letter_rect","letter_circle","letter_free"]
        self.canvas.set_tool(mapping[index])

    def _active_record(self):
        for rec in self.project.get("glyphs", []):
            if rec.get("id") == self.active_glyph_id: return rec
        return None

    def _sync_editor_to_record(self):
        rec=self._active_record()
        if not rec or self._loading_glyph: return
        rec["char_id"]=self.char_id.text().strip(); rec["name"]=self.glyph_name.text().strip(); rec["codepoint"]=self.codepoint.text().strip(); rec["variant_group"]=self.variant.text().strip(); rec["advance"]=self.advance.value(); rec["left_bearing"]=self.left_bearing.value(); rec["objects"]=self.canvas.save_glyph_data(); rec["anchors"]=[[p.x(),p.y()] for p in self.canvas.anchor_points]; rec["reference_image"]=self.canvas.reference_path

    def _refresh_glyph_list(self, select_id=None):
        self.glyph_list.blockSignals(True); self.glyph_list.clear(); chosen=None
        for rec in self.project.get("glyphs", []):
            cp=rec.get("codepoint") or "未编码"; name=rec.get("name") or rec.get("char_id") or "未命名"
            item=QListWidgetItem(f"{name}  |  {cp}"); item.setData(Qt.ItemDataRole.UserRole,rec.get("id")); self.glyph_list.addItem(item)
            if rec.get("id")== (select_id or self.active_glyph_id): chosen=item
        if chosen: self.glyph_list.setCurrentItem(chosen)
        self.glyph_list.blockSignals(False)
        self.missing_label.setText(f"字形数：{len(self.project.get('glyphs', []))}")

    def add_glyph(self):
        cid,ok=QInputDialog.getText(self,"新建字形","字集编号（例如 0001）")
        if not ok or not cid.strip(): return
        name,ok=QInputDialog.getText(self,"新建字形","字形名称或字符")
        if not ok: name=cid
        cp,ok=QInputDialog.getText(self,"新建字形","Unicode/PUA（可留空，例 U+E000）")
        if not ok: cp=""
        rec={"id":f"g{len(self.project['glyphs'])+1:06d}","char_id":cid.strip(),"name":name.strip() or cid.strip(),"codepoint":cp.strip(),"variant_group":"","advance":1000,"left_bearing":0,"objects":[]}
        self.project["glyphs"].append(rec); self._refresh_glyph_list(rec["id"]); self.active_glyph_id=rec["id"]; self._load_record(rec)

    def select_glyph(self, current, previous=None):
        if not current: return
        self._sync_editor_to_record()
        rec=next((r for r in self.project.get("glyphs",[]) if r.get("id")==current.data(Qt.ItemDataRole.UserRole)),None)
        if rec: self.active_glyph_id=rec["id"]; self._load_record(rec)

    def _load_record(self, rec):
        self._loading_glyph=True
        self.char_id.setText(rec.get("char_id","")); self.glyph_name.setText(rec.get("name","")); self.codepoint.setText(rec.get("codepoint","")); self.variant.setText(rec.get("variant_group","")); self.advance.setValue(int(rec.get("advance",1000))); self.left_bearing.setValue(int(rec.get("left_bearing",0)))
        self.canvas.load_glyph_data(rec.get("objects",[]))
        for anchor in rec.get("anchors",[]):
            try:self.canvas.add_anchor(QPointF(float(anchor[0]),float(anchor[1])))
            except Exception:pass
        reference=rec.get("reference_image")
        if reference and Path(reference).exists():
            try:self.canvas.load_reference(reference)
            except Exception:pass
        self.glyph_title.setText(f"字形编辑：{rec.get('name') or rec.get('char_id')}")
        self._loading_glyph=False
        self.update_preview()

    def import_svg_glyph(self):
        path,_=QFileDialog.getOpenFileName(self,"导入 SVG 字形轮廓","","SVG (*.svg)")
        if not path:return
        try:
            from fontTools.svgLib.path import parse_path
            from fontTools.pens.basePen import BasePen
            class QtPathPen(BasePen):
                def __init__(self):
                    super().__init__(None); self.path=QPainterPath()
                def _moveTo(self,p): self.path.moveTo(float(p[0]),float(p[1]))
                def _lineTo(self,p): self.path.lineTo(float(p[0]),float(p[1]))
                def _curveToOne(self,p1,p2,p3): self.path.cubicTo(float(p1[0]),float(p1[1]),float(p2[0]),float(p2[1]),float(p3[0]),float(p3[1]))
                def _closePath(self): self.path.closeSubpath()
                def _endPath(self): pass
            root=ET.fromstring(Path(path).read_text(encoding="utf-8"))
            view=root.attrib.get("viewBox","0 0 1000 1000").replace(","," ").split()
            vx,vy,vw,vh=map(float,view[:4]) if len(view)>=4 else (0,0,1000,1000)
            scale=min(1000/max(vw,1),1000/max(vh,1))
            transform=QTransform(); transform.translate((1000-vw*scale)/2-vx*scale,(1000-vh*scale)/2-vy*scale); transform.scale(scale,scale)
            imported=0
            for node in root.iter():
                if node.tag.endswith("path") and node.attrib.get("d"):
                    pen=QtPathPen(); parse_path(node.attrib["d"],pen)
                    if not pen.path.isEmpty(): self.canvas._add_path(transform.map(pen.path),role="outline"); imported+=1
            if imported==0: raise ValueError("SVG 中没有可导入的 path 路径。请先将文字或图形转换为路径再导入。")
            QMessageBox.information(self,"导入完成",f"已导入 {imported} 条 SVG 轮廓路径。")
        except Exception as e:
            QMessageBox.critical(self,"SVG 导入失败",f"无法将该 SVG 转换为可编辑轮廓：\n{e}")

    def import_reference_file(self,path):
        # SVG/PNG 参考图使用 Qt 渲染，不伪装成可编辑节点。
        if str(path).lower().endswith(".svg"):
            renderer=QSvgRenderer(str(path)); image=QImage(700,700,QImage.Format.Format_ARGB32); image.fill(Qt.GlobalColor.transparent); p=QPainter(image); renderer.render(p); p.end(); pix=QPixmap.fromImage(image)
            if pix.isNull(): raise ValueError("SVG 参考图读取失败")
            if self.canvas.reference_item and self.canvas.reference_item.scene(): self.canvas.scene.removeItem(self.canvas.reference_item)
            self.canvas.reference_item=QGraphicsPixmapItem(pix); self.canvas.reference_path=str(path); self.canvas.reference_item.setOpacity(.28); self.canvas.reference_item.setPos(150,100); self.canvas.reference_item.setZValue(-50); self.canvas.reference_item.setData(1,"reference"); self.canvas.scene.addItem(self.canvas.reference_item)
        else: self.canvas.load_reference(str(path))

    def import_reference(self):
        path,_=QFileDialog.getOpenFileName(self,"导入参考图像","","图像 (*.png *.jpg *.jpeg *.bmp *.svg)")
        if path:
            try:self.import_reference_file(path)
            except Exception as e:QMessageBox.critical(self,"导入失败",str(e))

    def add_anchor(self):
        point,ok=QInputDialog.getText(self,"添加锚点","输入坐标 x,y（例如 500,200）")
        if not ok:return
        try:x,y=[float(v.strip()) for v in point.split(",",1)]; self.canvas.add_anchor(QPointF(x,y))
        except Exception:QMessageBox.warning(self,"坐标错误","请输入 x,y 格式的数字。")

    def merge_selected(self):
        items=self.canvas.selected_paths()
        if len(items)<2:return
        merged=QPainterPath()
        for item in items: merged=merged.united(item.mapToScene(item.path()))
        for item in items:self.canvas.scene.removeItem(item)
        self.canvas._add_path(merged,role="outline")

    def measure_selected_ui(self):
        values=self.canvas.measure_selected()
        if not values:
            QMessageBox.information(self,"尺寸测量","请先选择一个或多个轮廓。")
            return
        lines=[f"对象 {i+1}：宽 {w:.2f}，高 {h:.2f}" for i,(w,h) in enumerate(values)]
        QMessageBox.information(self,"所选对象尺寸","\n".join(lines))

    def array_copy_ui(self):
        rows,ok=QInputDialog.getInt(self,"阵列复制","行数",2,1,30)
        if not ok:return
        cols,ok=QInputDialog.getInt(self,"阵列复制","列数",2,1,30)
        if not ok:return
        dx,ok=QInputDialog.getDouble(self,"阵列复制","列间距",100,-5000,5000,2)
        if not ok:return
        dy,ok=QInputDialog.getDouble(self,"阵列复制","行间距",100,-5000,5000,2)
        if not ok:return
        count=self.canvas.array_copy(rows,cols,dx,dy)
        QMessageBox.information(self,"阵列复制",f"已创建 {count} 个副本。")

    def clean_geometry(self):
        count=self.canvas.clean_geometry(); QMessageBox.information(self,"几何清理",f"已清理 {count} 个空路径或重复路径。")

    def save_component(self):
        items=self.canvas.selected_paths()
        if not items: QMessageBox.information(self,"提示","请先选择一个或多个轮廓。"); return
        name,ok=QInputDialog.getText(self,"保存组件","组件名称")
        if not ok or not name.strip():return
        path=self.parts_dir/f"{_safe_stem(name)}.json"
        records=[]
        for item in items: records.append({"path":_path_to_data(item.path()),"x":item.pos().x(),"y":item.pos().y(),"scale":item.scale(),"rotation":item.rotation(),"mask":bool(item.data(2))})
        path.write_text(json.dumps({"name":name.strip(),"objects":records},ensure_ascii=False,indent=2),encoding="utf-8")
        self.refresh_components()

    def import_component(self):
        paths,_=QFileDialog.getOpenFileNames(self,"导入组件定义","","组件 JSON (*.json)")
        for src in paths:
            try:
                data=json.loads(Path(src).read_text(encoding="utf-8")); dest=self.parts_dir/f"{_safe_stem(data.get('name',Path(src).stem))}.json"; dest.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")
            except Exception as e: QMessageBox.warning(self,"组件导入失败",f"{src}\n{e}")
        self.refresh_components()

    def refresh_components(self):
        self.component_list.clear()
        for path in sorted(self.parts_dir.glob("*.json")):
            try:data=json.loads(path.read_text(encoding="utf-8")); name=data.get("name",path.stem)
            except Exception:name=path.stem
            item=QListWidgetItem(name); item.setData(Qt.ItemDataRole.UserRole,str(path)); self.component_list.addItem(item)

    def insert_component(self):
        item=self.component_list.currentItem()
        if not item:return
        try:
            data=json.loads(Path(item.data(Qt.ItemDataRole.UserRole)).read_text(encoding="utf-8"))
            for rec in data.get("objects",[]):
                p=_data_to_path(rec.get("path",[])); obj=self.canvas._add_path(p,role="component",mask=rec.get("mask",False)); obj.setPos(float(rec.get("x",0))+30,float(rec.get("y",0))+30); obj.setScale(float(rec.get("scale",1))); obj.setRotation(float(rec.get("rotation",0)))
        except Exception as e: QMessageBox.critical(self,"插入组件失败",str(e))

    def export_svg(self):
        rec=self._active_record(); name=_safe_stem((rec or {}).get("char_id") or "glyph")
        path,_=QFileDialog.getSaveFileName(self,"导出字形 SVG",name+".svg","SVG (*.svg)")
        if path:
            try:self.canvas.export_svg(path); QMessageBox.information(self,"导出完成",f"已保存：{path}")
            except Exception as e:QMessageBox.critical(self,"导出失败",str(e))

    def export_png(self):
        rec=self._active_record(); name=_safe_stem((rec or {}).get("char_id") or "glyph")
        path,_=QFileDialog.getSaveFileName(self,"导出字形 PNG",name+".png","PNG (*.png)")
        if path:
            try:self.canvas.export_png(path); QMessageBox.information(self,"导出完成",f"已保存：{path}")
            except Exception as e:QMessageBox.critical(self,"导出失败",str(e))

    def export_glyph_map(self):
        self._sync_editor_to_record()
        path,_=QFileDialog.getSaveFileName(self,"导出字形映射表","glyph_map.csv","CSV (*.csv)")
        if not path:return
        out_dir=Path(path).parent; svg_dir=out_dir/"glyph_svg"; svg_dir.mkdir(parents=True,exist_ok=True)
        fields=["char_id","variant_group","unicode_or_pua","svg_file","parts_formula"]
        with open(path,"w",newline="",encoding="utf-8-sig") as f:
            writer=csv.DictWriter(f,fieldnames=fields); writer.writeheader()
            for rec in self.project.get("glyphs",[]):
                old=self.active_glyph_id; self.active_glyph_id=rec["id"]
                if rec["id"]==old: self._sync_editor_to_record()
                filename=_safe_stem(rec.get("char_id") or rec.get("name") or rec["id"])+".svg"
                # 通过记录临时载入画布会破坏当前选择，故直接从数据生成路径文件。
                root=ET.Element("svg",{"xmlns":"http://www.w3.org/2000/svg","width":"1000","height":"1000","viewBox":"0 0 1000 1000"})
                composed=QPainterPath(); masks=QPainterPath()
                for obj in rec.get("objects",[]):
                    p=_data_to_path(obj.get("path",[])); t=QTransform(); t.translate(float(obj.get("x",0)),float(obj.get("y",0))); t.rotate(float(obj.get("rotation",0))); t.scale(float(obj.get("scale",1)),float(obj.get("scale",1))); p=t.map(p)
                    if obj.get("mask"):masks=masks.united(p)
                    else:composed=composed.united(p)
                if not masks.isEmpty():composed=composed.subtracted(masks)
                data=_path_to_data(composed); parts=[]
                for cmd in data.get("commands",[]):
                    if cmd[0]=="M":parts.append(f"M {cmd[1]} {cmd[2]}")
                    elif cmd[0]=="L":parts.append(f"L {cmd[1]} {cmd[2]}")
                    elif cmd[0]=="C":parts.append(f"C {cmd[1]} {cmd[2]} {cmd[3]} {cmd[4]} {cmd[5]} {cmd[6]}")
                    elif cmd[0]=="Z":parts.append("Z")
                if parts:ET.SubElement(root,"path",{"d":" ".join(parts),"fill":"#000","fill-rule":"evenodd"})
                ET.ElementTree(root).write(svg_dir/filename,encoding="utf-8",xml_declaration=True)
                writer.writerow({"char_id":rec.get("char_id",""),"variant_group":rec.get("variant_group",""),"unicode_or_pua":rec.get("codepoint",""),"svg_file":f"glyph_svg/{filename}","parts_formula":""})
            self.active_glyph_id=old
        QMessageBox.information(self,"导出完成",f"映射表和 SVG 已导出到：\n{out_dir}")

    def check_missing(self):
        text,ok=QInputDialog.getMultiLineText(self,"检查字形集覆盖","输入应有的字集编号，每行一个：")
        if not ok:return
        expected={x.strip() for x in text.splitlines() if x.strip()}
        existing={str(r.get("char_id","")) for r in self.project.get("glyphs",[])}
        missing=sorted(expected-existing)
        QMessageBox.information(self,"字形集检查",f"应有：{len(expected)}\n已有：{len(expected & existing)}\n缺少：{len(missing)}\n\n"+"\n".join(missing[:200]))

    def update_preview(self):
        if not hasattr(self,"preview_label"):return
        text=self.preview_text.toPlainText() if hasattr(self,"preview_text") else ""
        self.preview_label.setText(text or "试排预览")
        self.preview_label.setFont(QFont("Noto Sans",18))

    def build_ttf(self):
        self._sync_editor_to_record()
        self.export_glyph_map_to_temp_and_build()

    def export_glyph_map_to_temp_and_build(self):
        # 使用现有 fontTools 生成器，所有码位冲突/无效码位由生成器明确报错。
        import tempfile, subprocess, sys
        base=Path.cwd()/"yi_project_data"; base.mkdir(parents=True,exist_ok=True)
        map_path=base/"glyph_map.csv"; svg_dir=base/"glyph_svg"; svg_dir.mkdir(parents=True,exist_ok=True)
        fields=["char_id","variant_group","unicode_or_pua","svg_file","parts_formula"]
        rows=[]
        for rec in self.project.get("glyphs",[]):
            if not rec.get("codepoint"):continue
            filename=_safe_stem(rec.get("char_id") or rec["id"])+".svg"
            root=ET.Element("svg",{"xmlns":"http://www.w3.org/2000/svg","width":"1000","height":"1000","viewBox":"0 0 1000 1000"})
            composed=QPainterPath(); masks=QPainterPath()
            for obj in rec.get("objects",[]):
                p=_data_to_path(obj.get("path",[])); t=QTransform(); t.translate(float(obj.get("x",0)),float(obj.get("y",0))); t.rotate(float(obj.get("rotation",0))); t.scale(float(obj.get("scale",1)),float(obj.get("scale",1))); p=t.map(p)
                if obj.get("mask"):masks=masks.united(p)
                else:composed=composed.united(p)
            if not masks.isEmpty():composed=composed.subtracted(masks)
            data=_path_to_data(composed); parts=[]
            for cmd in data.get("commands",[]):
                if cmd[0]=="M":parts.append(f"M {cmd[1]} {cmd[2]}")
                elif cmd[0]=="L":parts.append(f"L {cmd[1]} {cmd[2]}")
                elif cmd[0]=="C":parts.append(f"C {cmd[1]} {cmd[2]} {cmd[3]} {cmd[4]} {cmd[5]} {cmd[6]}")
                elif cmd[0]=="Z":parts.append("Z")
            if parts:ET.SubElement(root,"path",{"d":" ".join(parts),"fill":"#000","fill-rule":"evenodd"})
            ET.ElementTree(root).write(svg_dir/filename,encoding="utf-8",xml_declaration=True)
            rows.append({"char_id":rec.get("char_id",""),"variant_group":rec.get("variant_group",""),"unicode_or_pua":rec.get("codepoint",""),"svg_file":f"glyph_svg/{filename}","parts_formula":""})
        with map_path.open("w",newline="",encoding="utf-8-sig") as f:
            writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader();writer.writerows(rows)
        output,_=QFileDialog.getSaveFileName(self,"保存 TTF 草稿", "yi_glyph_draft.ttf", "TrueType (*.ttf)")
        if not output:return
        try:
            from build_font import build
            build(str(map_path),output)
            QMessageBox.information(self,"字体生成完成",f"TTF 草稿已保存：\n{output}\n请安装到测试环境检查字形、编码和轮廓。")
        except Exception as e: QMessageBox.critical(self,"字体生成失败",f"{e}\n\n请检查码位格式、重复码位和 SVG 轮廓。")

    def save_project(self):
        self._sync_editor_to_record()
        path,_=QFileDialog.getSaveFileName(self,"保存字库项目",str(self.project_path or Path.cwd()/"yi_font_project.json"),"字库项目 (*.json)")
        if not path:return
        try:
            self.project["schema"]=PROJECT_SCHEMA
            Path(path).write_text(json.dumps(self.project,ensure_ascii=False,indent=2),encoding="utf-8")
            self.project_path=Path(path);self.project_label.setText(str(self.project_path));QMessageBox.information(self,"保存完成","字库项目已保存。")
        except Exception as e:QMessageBox.critical(self,"保存失败",str(e))

    def open_project(self):
        path,_=QFileDialog.getOpenFileName(self,"打开字库项目","","字库项目 (*.json)")
        if not path:return
        try:
            data=json.loads(Path(path).read_text(encoding="utf-8"))
            if not isinstance(data.get("glyphs"),list):raise ValueError("项目文件缺少 glyphs 字形列表")
            self.project=data;self.project.setdefault("schema",PROJECT_SCHEMA);self.project_path=Path(path);self.active_glyph_id=None
            self.project_label.setText(str(self.project_path));self._refresh_glyph_list()
            if self.glyph_list.count():self.glyph_list.setCurrentRow(0)
            else:self._load_record({"objects":[]})
        except Exception as e:QMessageBox.critical(self,"打开项目失败",f"项目文件可能损坏或格式不受支持：\n{e}")

    def refresh_components_on_start(self):
        self.refresh_components()
