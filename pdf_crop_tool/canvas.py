from PyQt6.QtWidgets import QGraphicsView, QGraphicsScene, QGraphicsPixmapItem, QGraphicsRectItem, QGraphicsEllipseItem, QMenu
from PyQt6.QtGui import QPen, QColor, QBrush, QPainter
from PyQt6.QtCore import Qt, QRectF, QPointF

class CropCanvas(QGraphicsView):
    """PDF裁剪画布：左键画框；右键拖框；左键双击切换尺寸编辑。"""
    def __init__(self, on_boxes_changed=None, on_box_info=None):
        super().__init__()
        self.scene = QGraphicsScene(self); self.setScene(self.scene)
        self.setMouseTracking(True); self.viewport().setMouseTracking(True)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setBackgroundBrush(QBrush(QColor('#30343b')))
        self.pixmap_item = None; self.boxes=[]; self.selected=None
        self.on_boxes_changed=on_boxes_changed; self.on_box_info=on_box_info
        self.mode='draw'; self.start=None; self.rubber=None; self.drag_box=None
        self.drag_offset=QPointF(); self.resize_handle=None; self.original_rect=None
        self.pan_start=None; self.hand_pan=False; self.handle_items=[]; self.connector_items=[]; self.right_candidate=None; self.right_origin=None; self.right_moved=False; self.resize_index=None
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)

    def set_page(self,pixmap):
        self.scene.clear(); self.boxes=[]; self.selected=None; self.handle_items=[]; self.connector_items=[]
        self.pixmap_item=self.scene.addPixmap(pixmap); self.pixmap_item.setZValue(-100)
        self.scene.setSceneRect(QRectF(pixmap.rect())); self.fitInView(self.scene.sceneRect(),Qt.AspectRatioMode.KeepAspectRatio)

    def _box_at(self,p):
        for b in reversed(self.boxes):
            if b['item'].rect().contains(b['item'].mapFromScene(p)): return b
        return None

    def _pen_color(self,index):
        colors=['#ff4d4f','#00c2ff','#ffd166','#a78bfa','#45d483','#ff8fab']
        return QColor(colors[index%len(colors)])

    def add_box(self,rect):
        rect=rect.normalized().intersected(self.scene.sceneRect())
        if rect.width()<3 or rect.height()<3:return
        idx=len(self.boxes); color=self._pen_color(idx)
        item=QGraphicsRectItem(rect); item.setPen(QPen(color,2)); item.setBrush(QBrush(QColor(color.red(),color.green(),color.blue(),24))); item.setZValue(5+idx)
        self.scene.addItem(item); self.boxes.append({'item':item,'color':color})
        self.select_box(self.boxes[-1]); self._sync(); self._changed()

    def _sync(self): pass
    def _changed(self,notify=True):
        self._refresh_connectors()
        if notify and self.on_boxes_changed:self.on_boxes_changed()

    def _refresh_connectors(self):
        for line in self.connector_items:
            if line.scene(): self.scene.removeItem(line)
        self.connector_items=[]
        for a,b in zip(self.boxes,self.boxes[1:]):
            ra=a['item'].sceneBoundingRect(); rb=b['item'].sceneBoundingRect(); line=self.scene.addLine(ra.center().x(),ra.center().y(),rb.center().x(),rb.center().y(),QPen(QColor('#e8e8e8'),1,Qt.PenStyle.DashLine)); line.setZValue(3); line.setVisible(self.transform().m11()>1.3); self.connector_items.append(line)

    def _clear_handles(self):
        for h in self.handle_items:
            if h.scene():self.scene.removeItem(h)
        self.handle_items=[]

    def select_box(self,b):
        self.selected=b; self._clear_handles()
        if b:
            item=b['item']; r=item.rect(); c=QColor('#ffffff')
            points=[r.topLeft(),QPointF(r.center().x(),r.top()),r.topRight(),QPointF(r.right(),r.center().y()),r.bottomRight(),QPointF(r.center().x(),r.bottom()),r.bottomLeft(),QPointF(r.left(),r.center().y())]
            for p in points:
                h=self.scene.addEllipse(QRectF(p.x()-4,p.y()-4,8,8),QPen(QColor('#111111'),1),QBrush(c)); h.setZValue(100); self.handle_items.append(h)
            if self.on_box_info:self.on_box_info(self.boxes.index(b)+1,r)
        self.viewport().update()

    def get_rects(self): return [QRectF(b['item'].rect().translated(b['item'].pos())) for b in self.boxes]
    def delete_selected(self):
        if self.selected and self.selected in self.boxes:
            self.scene.removeItem(self.selected['item']); self.boxes.remove(self.selected); self.select_box(None); self._changed()
    def remove_last(self):
        if self.boxes:
            b=self.boxes.pop(); self.scene.removeItem(b['item']); self.select_box(self.boxes[-1] if self.boxes else None); self._changed()
    def copy_selected(self):
        if self.selected:
            r=self.selected['item'].rect().translated(self.selected['item'].pos()); r.translate(12,12); self.add_box(r)
    def reorder(self,old,new):
        if 0<=old<len(self.boxes) and 0<=new<len(self.boxes):
            b=self.boxes.pop(old); self.boxes.insert(new,b)
            for i,x in enumerate(self.boxes):x['item'].setZValue(5+i)
            self._changed()

    def wheelEvent(self,e):
        factor=1.15 if e.angleDelta().y()>0 else 1/1.15; self.scale(factor,factor); self._refresh_connectors()
    def mouseDoubleClickEvent(self,e):
        if e.button()==Qt.MouseButton.RightButton:
            self.resetTransform(); self.fitInView(self.scene.sceneRect(),Qt.AspectRatioMode.KeepAspectRatio); self._refresh_connectors(); e.accept(); return
        if e.button()==Qt.MouseButton.LeftButton:
            b=self._box_at(self.mapToScene(e.position().toPoint()))
            if b:
                self.mode='resize' if self.mode!='resize' else 'draw'; self.select_box(b); e.accept(); return
        super().mouseDoubleClickEvent(e)

    def mousePressEvent(self,e):
        p=self.mapToScene(e.position().toPoint()); left=e.buttons() & Qt.MouseButton.LeftButton; right=e.buttons() & Qt.MouseButton.RightButton
        if left and right:
            if self.rubber and self.rubber.scene(): self.scene.removeItem(self.rubber)
            self.rubber=None; self.start=None; self.drag_box=None
            self.hand_pan=True; self.pan_start=e.position().toPoint(); self.setCursor(Qt.CursorShape.ClosedHandCursor); e.accept(); return
        if e.button()==Qt.MouseButton.RightButton:
            b=self._box_at(p)
            if b:
                self.select_box(b); self.right_candidate=b; self.right_origin=p; self.right_moved=False
                self.drag_box=b; self.drag_offset=p-b['item'].pos()-b['item'].rect().topLeft(); e.accept(); return
        if e.button()==Qt.MouseButton.LeftButton:
            b=self._box_at(p)
            if b:
                self.select_box(b)
                if self.mode=='resize':
                    self.start=p; self.original_rect=QRectF(b['item'].rect()); self.drag_box=b
                    r=b['item'].rect(); pts=[r.topLeft(),QPointF(r.center().x(),r.top()),r.topRight(),QPointF(r.right(),r.center().y()),r.bottomRight(),QPointF(r.center().x(),r.bottom()),r.bottomLeft(),QPointF(r.left(),r.center().y())]
                    self.resize_index=min(range(8),key=lambda i:(pts[i].x()-p.x())**2+(pts[i].y()-p.y())**2)
                    if (pts[self.resize_index]-p).manhattanLength()>18/max(self.transform().m11(),.1):self.resize_index=4
                e.accept(); return
            self.select_box(None); self.start=p; self.rubber=QGraphicsRectItem(QRectF(p,p)); self.rubber.setPen(QPen(QColor('#ffffff'),2,Qt.PenStyle.DashLine)); self.rubber.setZValue(200); self.scene.addItem(self.rubber); e.accept(); return
        super().mousePressEvent(e)

    def mouseMoveEvent(self,e):
        p=self.mapToScene(e.position().toPoint())
        if self.hand_pan and self.pan_start is not None:
            d=e.position().toPoint()-self.pan_start; self.pan_start=e.position().toPoint(); self.horizontalScrollBar().setValue(self.horizontalScrollBar().value()-d.x()); self.verticalScrollBar().setValue(self.verticalScrollBar().value()-d.y()); e.accept(); return
        if self.drag_box and self.start is None and (e.buttons() & Qt.MouseButton.RightButton):
            item=self.drag_box['item']; nr=item.rect().translated(item.pos()); nr.moveTopLeft(p-self.drag_offset); nr=nr.intersected(self.scene.sceneRect()); item.setRect(nr); item.setPos(0,0); self.right_moved=True; self.select_box(self.drag_box); self._changed(False); e.accept(); return
        if self.start is not None and self.rubber:
            self.rubber.setRect(QRectF(self.start,p).normalized()); e.accept(); return
        if self.start is not None and self.drag_box and self.mode=='resize':
            r=QRectF(self.original_rect); idx=self.resize_index if self.resize_index is not None else 4
            if idx in (0,6,7):r.setLeft(p.x())
            if idx in (2,3,4):r.setRight(p.x())
            if idx in (0,1,2):r.setTop(p.y())
            if idx in (4,5,6):r.setBottom(p.y())
            self.drag_box['item'].setRect(r.normalized()); self.select_box(self.drag_box); self._changed(False); e.accept(); return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self,e):
        if self.hand_pan:
            self.hand_pan=False; self.pan_start=None; self.setCursor(Qt.CursorShape.ArrowCursor); e.accept(); return
        if e.button()==Qt.MouseButton.RightButton and self.drag_box:
            if not self.right_moved:
                menu=QMenu(self); copy=menu.addAction('复制该框（形状和大小）'); delete=menu.addAction('删除该框'); chosen=menu.exec(e.globalPosition().toPoint())
                if chosen==copy:self.copy_selected()
                elif chosen==delete:self.delete_selected()
            self.drag_box=None; self.right_candidate=None; self._changed(); e.accept(); return
        if e.button()==Qt.MouseButton.LeftButton and self.rubber:
            r=self.rubber.rect(); self.scene.removeItem(self.rubber); self.rubber=None; self.start=None; self.add_box(r); e.accept(); return
        if e.button()==Qt.MouseButton.LeftButton and self.start is not None:
            self.start=None; self.drag_box=None; self.resize_index=None; self._changed(); e.accept(); return
        super().mouseReleaseEvent(e)
