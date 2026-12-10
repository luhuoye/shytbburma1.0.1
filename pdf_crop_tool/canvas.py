from PyQt6.QtWidgets import QGraphicsView, QGraphicsScene, QGraphicsRectItem, QGraphicsEllipseItem, QGraphicsItem, QMenu
from PyQt6.QtGui import QPen, QColor, QBrush, QPainter
from PyQt6.QtCore import Qt, QRectF, QPointF, QLineF


class CropCanvas(QGraphicsView):
    """PDF裁剪画布。框线/控制点使用屏幕固定像素，不随PDF缩放。"""
    COMPLETED_COLORS = ("#ffd400", "#2687ff", "#9b59d0")  # 黄、蓝、紫；不含红/白
    DRAW_COLOR = "#ff3030"                              # 仅新框绘制状态
    CONNECTOR_COLOR = "#00b84a"                         # 仅框间连接线

    def __init__(self, on_boxes_changed=None, on_box_info=None):
        super().__init__()
        self.scene = QGraphicsScene(self)
        self.setScene(self.scene)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setBackgroundBrush(QBrush(QColor("#30343b")))
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self.pixmap_item = None
        self.boxes = []
        self.selected = None
        self.on_boxes_changed = on_boxes_changed
        self.on_box_info = on_box_info
        self.mode = "draw"
        self.start = None
        self.rubber = None
        self.drag_box = None
        self.drag_offset = QPointF()
        self.resize_index = None
        self.original_rect = None
        self.pan_start = None
        self.hand_pan = False
        self.handle_items = []
        self.connector_items = []
        self.right_moved = False
        self._last_mouse_pos = QPointF()

    def set_page(self, pixmap):
        self.scene.clear()
        self.boxes = []
        self.selected = None
        self.handle_items = []
        self.connector_items = []
        self.pixmap_item = self.scene.addPixmap(pixmap)
        self.pixmap_item.setZValue(-100)
        self.scene.setSceneRect(QRectF(pixmap.rect()))
        if not pixmap.isNull():
            self.resetTransform()
            self.fitInView(self.scene.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def _box_at(self, p):
        for box in reversed(self.boxes):
            item = box["item"]
            if item.rect().contains(item.mapFromScene(p)):
                return box
        return None

    def _rect_points(self, rect):
        return [
            rect.topLeft(), QPointF(rect.center().x(), rect.top()), rect.topRight(),
            QPointF(rect.right(), rect.center().y()), rect.bottomRight(),
            QPointF(rect.center().x(), rect.bottom()), rect.bottomLeft(),
            QPointF(rect.left(), rect.center().y()),
        ]

    def _make_cosmetic_pen(self, color, width=1.0, style=Qt.PenStyle.SolidLine):
        pen = QPen(QColor(color), width, style)
        pen.setCosmetic(True)
        return pen

    def add_box(self, rect):
        rect = rect.normalized().intersected(self.scene.sceneRect())
        if rect.width() < 3 or rect.height() < 3:
            return
        color = QColor(self.COMPLETED_COLORS[len(self.boxes) % len(self.COMPLETED_COLORS)])
        item = QGraphicsRectItem(rect)
        item.setPen(self._make_cosmetic_pen(color.name(), 1.0))
        item.setBrush(QBrush(Qt.BrushStyle.NoBrush))
        item.setZValue(5 + len(self.boxes))
        self.scene.addItem(item)
        self.boxes.append({"item": item, "color": color.name()})
        self.select_box(self.boxes[-1])
        self._changed()

    def _changed(self, notify=True):
        self._refresh_connectors()
        if notify and self.on_boxes_changed:
            self.on_boxes_changed()

    @staticmethod
    def _edge_point(rect, direction):
        """从矩形中心沿direction射线到矩形边缘的准确交点。"""
        c = rect.center()
        dx, dy = direction.x(), direction.y()
        if abs(dx) < 1e-9 and abs(dy) < 1e-9:
            return c
        tx = (rect.width() / 2) / abs(dx) if abs(dx) > 1e-9 else float("inf")
        ty = (rect.height() / 2) / abs(dy) if abs(dy) > 1e-9 else float("inf")
        t = min(tx, ty)
        return QPointF(c.x() + dx * t, c.y() + dy * t)

    def _refresh_connectors(self):
        for line in self.connector_items:
            if line.scene():
                self.scene.removeItem(line)
        self.connector_items = []
        if len(self.boxes) < 2:
            return
        zoom = abs(self.transform().m11())
        for first, second in zip(self.boxes, self.boxes[1:]):
            ra = first["item"].sceneBoundingRect()
            rb = second["item"].sceneBoundingRect()
            # 重叠框不画连接线，避免线段进入框内。
            if ra.intersects(rb):
                continue
            direction = rb.center() - ra.center()
            a = self._edge_point(ra, direction)
            b = self._edge_point(rb, QPointF(-direction.x(), -direction.y()))
            line = self.scene.addLine(QLineF(a, b), self._make_cosmetic_pen(self.CONNECTOR_COLOR, 1.0, Qt.PenStyle.DashLine))
            line.setZValue(3)
            line.setVisible(zoom >= 1.25)
            self.connector_items.append(line)

    def _clear_handles(self):
        for handle in self.handle_items:
            if handle.scene():
                self.scene.removeItem(handle)
        self.handle_items = []

    def select_box(self, box):
        self.selected = box
        self._clear_handles()
        if box:
            rect = box["item"].rect()
            color = QColor(box["color"])
            for point in self._rect_points(rect):
                # ItemIgnoresTransformations确保控制点始终约4屏幕像素。
                handle = QGraphicsEllipseItem(QRectF(point.x() - 2, point.y() - 2, 4, 4))
                handle.setPen(self._make_cosmetic_pen(color.darker(180).name(), 0.8))
                handle.setBrush(QBrush(color))
                handle.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations, True)
                handle.setZValue(100)
                self.scene.addItem(handle)
                self.handle_items.append(handle)
            if self.on_box_info:
                self.on_box_info(self.boxes.index(box) + 1, rect)
        self.viewport().update()

    def _snap_to_existing_handle(self, point):
        """吸附到页面上已有框的八个边缘控制点；容差按屏幕像素计算。"""
        if not self.boxes:
            return point
        mouse_vp = self.mapFromScene(point)
        best = point
        best_dist = 9.0
        for box in self.boxes:
            rect = box["item"].rect()
            for candidate in self._rect_points(rect):
                d = QLineF(mouse_vp, self.mapFromScene(candidate)).length()
                if d <= best_dist:
                    best, best_dist = candidate, d
        return best

    def get_rects(self):
        return [QRectF(box["item"].rect().translated(box["item"].pos())) for box in self.boxes]

    def delete_selected(self):
        if self.selected and self.selected in self.boxes:
            self.scene.removeItem(self.selected["item"])
            self.boxes.remove(self.selected)
            self.select_box(None)
            self._changed()

    def remove_last(self):
        if self.boxes:
            box = self.boxes.pop()
            self.scene.removeItem(box["item"])
            self.select_box(self.boxes[-1] if self.boxes else None)
            self._changed()

    def copy_selected(self):
        if self.selected:
            rect = self.selected["item"].rect().translated(self.selected["item"].pos())
            rect.translate(12, 12)
            self.add_box(rect)

    def reorder(self, old, new):
        if 0 <= old < len(self.boxes) and 0 <= new < len(self.boxes):
            box = self.boxes.pop(old)
            self.boxes.insert(new, box)
            for i, entry in enumerate(self.boxes):
                entry["item"].setZValue(5 + i)
            self._changed()

    def wheelEvent(self, event):
        factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
        self.scale(factor, factor)
        self._refresh_connectors()

    def mouseDoubleClickEvent(self, event):
        point = self.mapToScene(event.position().toPoint())
        if event.button() == Qt.MouseButton.RightButton:
            self.resetTransform()
            self.fitInView(self.scene.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)
            self._refresh_connectors()
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            box = self._box_at(point)
            if box:
                self.mode = "resize" if self.mode != "resize" else "draw"
                self.select_box(box)
                event.accept()
                return
        super().mouseDoubleClickEvent(event)

    def mousePressEvent(self, event):
        point = self.mapToScene(event.position().toPoint())
        buttons = event.buttons()
        left = bool(buttons & Qt.MouseButton.LeftButton)
        right = bool(buttons & Qt.MouseButton.RightButton)
        if left and right:
            if self.rubber and self.rubber.scene():
                self.scene.removeItem(self.rubber)
            self.rubber = None
            self.start = None
            self.drag_box = None
            self.hand_pan = True
            self.pan_start = event.position().toPoint()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        if event.button() == Qt.MouseButton.RightButton:
            box = self._box_at(point)
            if box:
                self.select_box(box)
                self.drag_box = box
                self.drag_offset = point - box["item"].pos() - box["item"].rect().topLeft()
                self.right_moved = False
                event.accept()
                return
        if event.button() == Qt.MouseButton.LeftButton:
            box = self._box_at(point)
            if box:
                self.select_box(box)
                if self.mode == "resize":
                    self.start = point
                    self.original_rect = QRectF(box["item"].rect())
                    handle_points = self._rect_points(self.original_rect)
                    vp = event.position().toPoint()
                    distances = [QLineF(QPointF(vp), self.mapFromScene(p)).length() for p in handle_points]
                    nearest = min(range(8), key=lambda i: distances[i])
                    self.resize_index = nearest if distances[nearest] <= 12 else 4
                    self.drag_box = box
                event.accept()
                return
            # 保留上一个选中框的控制点，作为新框起点/边缘的精确吸附参照。
            point = self._snap_to_existing_handle(point)
            self.start = point
            self.rubber = QGraphicsRectItem(QRectF(point, point))
            self.rubber.setPen(self._make_cosmetic_pen(self.DRAW_COLOR, 1.0, Qt.PenStyle.DashLine))
            self.rubber.setBrush(QBrush(Qt.BrushStyle.NoBrush))
            self.rubber.setZValue(200)
            self.scene.addItem(self.rubber)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        point = self.mapToScene(event.position().toPoint())
        if self.hand_pan and self.pan_start is not None:
            delta = event.position().toPoint() - self.pan_start
            self.pan_start = event.position().toPoint()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - delta.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - delta.y())
            event.accept()
            return
        if self.drag_box and self.start is None and (event.buttons() & Qt.MouseButton.RightButton):
            item = self.drag_box["item"]
            new_rect = item.rect().translated(item.pos())
            new_rect.moveTopLeft(point - self.drag_offset)
            new_rect = new_rect.intersected(self.scene.sceneRect())
            item.setRect(new_rect)
            item.setPos(0, 0)
            self.right_moved = True
            self.select_box(self.drag_box)
            self._changed(False)
            event.accept()
            return
        if self.start is not None and self.rubber:
            point = self._snap_to_existing_handle(point)
            self.rubber.setRect(QRectF(self.start, point).normalized())
            event.accept()
            return
        if self.start is not None and self.drag_box and self.mode == "resize":
            point = self._snap_to_existing_handle(point)
            rect = QRectF(self.original_rect)
            index = self.resize_index if self.resize_index is not None else 4
            if index in (0, 6, 7): rect.setLeft(point.x())
            if index in (2, 3, 4): rect.setRight(point.x())
            if index in (0, 1, 2): rect.setTop(point.y())
            if index in (4, 5, 6): rect.setBottom(point.y())
            self.drag_box["item"].setRect(rect.normalized())
            self.select_box(self.drag_box)
            self._changed(False)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self.hand_pan:
            self.hand_pan = False
            self.pan_start = None
            self.setCursor(Qt.CursorShape.ArrowCursor)
            event.accept()
            return
        if event.button() == Qt.MouseButton.RightButton and self.drag_box:
            if not self.right_moved:
                menu = QMenu(self)
                copy_action = menu.addAction("复制该框（形状和大小）")
                delete_action = menu.addAction("删除该框")
                chosen = menu.exec(event.globalPosition().toPoint())
                if chosen == copy_action:
                    self.copy_selected()
                elif chosen == delete_action:
                    self.delete_selected()
            self.drag_box = None
            self._changed()
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton and self.rubber:
            rect = self.rubber.rect()
            self.scene.removeItem(self.rubber)
            self.rubber = None
            self.start = None
            self.add_box(rect)
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton and self.start is not None:
            self.start = None
            self.drag_box = None
            self.resize_index = None
            self._changed()
            event.accept()
            return
        super().mouseReleaseEvent(event)
