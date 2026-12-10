import json,re
from pathlib import Path
import fitz
from PyQt6.QtWidgets import QWidget,QHBoxLayout,QVBoxLayout,QPushButton,QListWidget,QLabel,QFileDialog,QLineEdit,QMessageBox,QSplitter,QFormLayout,QInputDialog,QMenu,QDoubleSpinBox,QSpinBox,QDialog
from PyQt6.QtGui import QPixmap,QImage,QKeySequence,QShortcut
from PyQt6.QtCore import Qt,QRectF
from .canvas import CropCanvas
from .processor import export_crops,crop_to_transparent

class CropTool(QWidget):
    def __init__(self):
        super().__init__(); self.pdf_path=None; self.doc=None; self.page_index=0; self.page_pix=None; self.scale=2.5
        self.page_boxes={}; self.removed_pages=set(); self._switching=False; self._build_ui(); QShortcut(QKeySequence('Ctrl+Z'),self,activated=self.canvas.remove_last)

    def _build_ui(self):
        root=QHBoxLayout(self); split=QSplitter()
        left=QWidget(); ll=QVBoxLayout(left); b=QPushButton('打开 PDF'); b.clicked.connect(self.open_pdf); ll.addWidget(b); ll.addWidget(QLabel('PDF 页面（右键可去掉/恢复）'))
        self.pages=QListWidget(); self.pages.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu); self.pages.customContextMenuRequested.connect(self.page_menu); self.pages.currentRowChanged.connect(self.load_page); ll.addWidget(self.pages)
        self.page_expr=QLineEdit(); self.page_expr.setPlaceholderText('去掉页码：1~7，9'); ll.addWidget(self.page_expr)
        b=QPushButton('按页码表达式去掉页面'); b.clicked.connect(self.remove_pages_expression); ll.addWidget(b)
        b=QPushButton('恢复所有已去掉页面'); b.clicked.connect(self.restore_pages); ll.addWidget(b); split.addWidget(left)
        center=QWidget(); cl=QVBoxLayout(center); bar=QHBoxLayout(); self.page_label=QLabel('请先打开 PDF'); fit=QPushButton('适合窗口'); fit.clicked.connect(self.fit_page); text_view=QPushButton('查看本页文字层'); text_view.clicked.connect(self.show_page_text); delete=QPushButton('删除选中框'); delete.clicked.connect(self.canvas_delete); bar.addWidget(self.page_label); bar.addStretch(); bar.addWidget(text_view); bar.addWidget(fit); bar.addWidget(delete); cl.addLayout(bar)
        self.canvas=CropCanvas(self.refresh_box_list,self.show_box_info); cl.addWidget(self.canvas); self.info=QLabel('操作：左键拖动新建红色框；已完成框仅黄/蓝/紫；右键拖动移动，右键单击复制/删除；左键双击切换尺寸编辑；控制点固定屏幕大小；框间绿色虚线只接边缘；左右键同时按住平移；滚轮缩放；右键双击复位。'); self.info.setWordWrap(True); cl.addWidget(self.info); split.addWidget(center)
        right=QWidget(); rl=QVBoxLayout(right); rl.addWidget(QLabel('本页框选列表（可拖动排序）')); self.box_list=QListWidget(); self.box_list.setDragDropMode(QListWidget.DragDropMode.InternalMove); self.box_list.model().rowsMoved.connect(self.list_reordered); rl.addWidget(self.box_list)
        form=QFormLayout(); self.char_id=QLineEdit(); self.char_id.setPlaceholderText('真实字集编号，可留空'); self.variant=QLineEdit(); self.note=QLineEdit(); form.addRow('字集编号',self.char_id); form.addRow('异体字组',self.variant); form.addRow('备注',self.note); rl.addLayout(form)
        self.brightness=self._spin(1.0,.2,3,.1); self.contrast=self._spin(1.25,.2,4,.1); self.sharpness=self._spin(1.2,0,4,.1); self.binary=QSpinBox(); self.binary.setRange(0,255); self.binary.setSpecialValueText('关闭'); self.binary.setValue(0)
        form2=QFormLayout(); form2.addRow('亮度',self.brightness); form2.addRow('对比度',self.contrast); form2.addRow('锐化',self.sharpness); form2.addRow('二值化阈值（0关闭）',self.binary); rl.addLayout(form2)
        self.out_dir=QLineEdit(str(Path.cwd()/'yi_project_data')); rl.addWidget(self.out_dir); b=QPushButton('选择输出目录'); b.clicked.connect(self.choose_dir); rl.addWidget(b)
        b=QPushButton('预览增强效果'); b.clicked.connect(self.preview_crop); rl.addWidget(b); b=QPushButton('导出本页框选 PNG'); b.clicked.connect(self.export_page); rl.addWidget(b); b=QPushButton('保存全部页面框选模板'); b.clicked.connect(self.save_template); rl.addWidget(b); b=QPushButton('加载框选模板'); b.clicked.connect(self.load_template); rl.addWidget(b); rl.addStretch(); split.addWidget(right); split.setSizes([220,900,330]); root.addWidget(split)

    def _spin(self,val,mn,mx,step):
        s=QDoubleSpinBox(); s.setRange(mn,mx); s.setSingleStep(step); s.setValue(val); return s
    def open_pdf(self):
        path,_=QFileDialog.getOpenFileName(self,'选择扫描版 PDF','','PDF 文件 (*.pdf)')
        if not path:return
        try:
            if self.doc:self.doc.close()
            self.doc=None
            self.doc=fitz.open(path); self.pdf_path=path; self.page_index=-1; self.page_pix=None; self.page_boxes={}; self.removed_pages=set(); self.canvas.set_page(QPixmap()); self.pages.clear()
            for i in range(len(self.doc)):
                it=__import__('PyQt6.QtWidgets',fromlist=['QListWidgetItem']).QListWidgetItem(f'第 {i+1} 页'); it.setData(Qt.ItemDataRole.UserRole,i); self.pages.addItem(it)
            self.pages.setCurrentRow(0)
        except Exception as e:QMessageBox.critical(self,'打开失败',str(e))
    def _save_current_boxes(self):
        if self.doc and self.page_index>=0 and self.page_pix is not None:self.page_boxes[self.page_index]=[[r.x(),r.y(),r.width(),r.height()] for r in self.canvas.get_rects()]
    def load_page(self,index):
        if self._switching or not self.doc or index<0:return
        self._save_current_boxes(); item=self.pages.item(index); actual=item.data(Qt.ItemDataRole.UserRole) if item else index; self.page_index=int(actual)
        try:
            page=self.doc.load_page(self.page_index); pix=page.get_pixmap(matrix=fitz.Matrix(self.scale,self.scale),alpha=False); self.page_pix=pix
        except Exception as e:
            self.page_pix=None; QMessageBox.critical(self,'页面读取失败',str(e)); return
        q=QImage(pix.samples,pix.width,pix.height,pix.stride,QImage.Format.Format_RGB888).copy(); self.canvas.set_page(QPixmap.fromImage(q))
        for x,y,w,h in self.page_boxes.get(self.page_index,[]):self.canvas.add_box(QRectF(x,y,w,h))
        text_layer = bool(page.get_text('text').strip())
        layer_label = '有文字层' if text_layer else '扫描图像页'
        self.page_label.setText(f'{Path(self.pdf_path).name} | 第 {self.page_index+1}/{len(self.doc)} 页 | {layer_label}')
        self.refresh_box_list()
    def show_page_text(self):
        if not self.doc or self.page_index < 0:
            QMessageBox.information(self, '页面文字', '请先打开 PDF 并选择页面。')
            return
        try:
            text = self.doc.load_page(self.page_index).get_text('text').strip()
            if not text:
                QMessageBox.information(self, '页面文字', '本页没有可提取的文字层，可能是扫描图像页。当前版本不会自动执行 OCR。')
            else:
                preview = text[:12000]
                QMessageBox.information(self, '本页可提取文字', preview)
        except Exception as e:
            QMessageBox.warning(self, '读取文字层失败', str(e))

    def fit_page(self):
        if self.canvas.scene.sceneRect().isValid():self.canvas.fitInView(self.canvas.scene.sceneRect(),Qt.AspectRatioMode.KeepAspectRatio)
    def canvas_delete(self):self.canvas.delete_selected()
    def refresh_box_list(self):
        if not hasattr(self,'box_list'):return
        self.box_list.clear()
        for i,r in enumerate(self.canvas.get_rects()):
            it=__import__('PyQt6.QtWidgets',fromlist=['QListWidgetItem']).QListWidgetItem(f'框选 {i+1:03d}  |  {r.width():.0f} × {r.height():.0f}'); it.setData(Qt.ItemDataRole.UserRole,i); self.box_list.addItem(it)
    def show_box_info(self,i,r):self.info.setText(f'已选中第 {i} 框：X={r.x():.1f}，Y={r.y():.1f}，宽={r.width():.1f}，高={r.height():.1f}。')
    def list_reordered(self,*args):
        # 列表排序后按新顺序重排画布数据
        indices=[self.box_list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.box_list.count())]
        if len(indices)==len(self.canvas.boxes) and sorted(indices)==list(range(len(indices))):
            old=self.canvas.boxes[:]; self.canvas.boxes=[old[i] for i in indices]; self.canvas._changed(); self.refresh_box_list()
    def choose_dir(self):
        d=QFileDialog.getExistingDirectory(self,'选择项目数据输出目录',self.out_dir.text())
        if d:self.out_dir.setText(d)
    def preview_crop(self):
        if not self.page_pix or not self.canvas.selected:
            QMessageBox.information(self,'预览','请先选择一个裁剪框。'); return
        try:
            rect=self.canvas.get_rects()[self.canvas.boxes.index(self.canvas.selected)]
            img=crop_to_transparent(self.page_pix,rect,brightness=self.brightness.value(),contrast=self.contrast.value(),sharpness=self.sharpness.value(),binary=self.binary.value())
            raw=img.tobytes('raw','RGBA'); q=QImage(raw,img.width,img.height,img.width*4,QImage.Format.Format_RGBA8888).copy()
            dlg=QDialog(self); dlg.setWindowTitle('单字增强预览'); layout=QVBoxLayout(dlg); lab=QLabel(); lab.setPixmap(QPixmap.fromImage(q).scaled(420,420,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation)); layout.addWidget(lab); dlg.exec()
        except Exception as e: QMessageBox.critical(self,'预览失败',str(e))
    def export_page(self):
        if not self.page_pix:QMessageBox.warning(self,'提示','请先打开 PDF 并选择页面');return
        rects=self.canvas.get_rects()
        if not rects:QMessageBox.warning(self,'提示','当前页面还没有框选区域');return
        try:
            result=export_crops(self.pdf_path,self.page_index,self.page_pix,rects,self.out_dir.text(),self.char_id.text().strip(),self.variant.text().strip(),self.note.text().strip(),brightness=self.brightness.value(),contrast=self.contrast.value(),sharpness=self.sharpness.value(),binary=self.binary.value())
            QMessageBox.information(self,'导出完成',f'已导出 {len(rects)} 个 PNG\n{result[0]}\n清单：{result[1]}')
        except Exception as e:QMessageBox.critical(self,'导出失败',str(e))
    def parse_pages(self,s):
        found=set(); s=s.replace('，',',').replace('、',',').replace('～','~').replace('-', '~')
        for part in filter(None,[x.strip() for x in s.split(',')]):
            if '~' in part:
                a,b=part.split('~',1); start,end=int(a),int(b); found.update(range(min(start,end),max(start,end)+1))
            else:found.add(int(part))
        if any(x<1 or x>len(self.doc) for x in found):raise ValueError(f'页码必须在 1 到 {len(self.doc)} 之间')
        return {x-1 for x in found}
    def remove_pages_expression(self):
        if not self.doc:return
        try:self.removed_pages |= self.parse_pages(self.page_expr.text()); self.rebuild_pages()
        except Exception as e:QMessageBox.warning(self,'页码格式错误',str(e))
    def page_menu(self,pos):
        item=self.pages.itemAt(pos)
        if not item:return
        idx=int(item.data(Qt.ItemDataRole.UserRole)); menu=QMenu(self); a=menu.addAction('去掉此页面（保留框选数据）'); b=menu.exec(self.pages.mapToGlobal(pos))
        if b==a:self._save_current_boxes(); self.removed_pages.add(idx); self.rebuild_pages()
    def rebuild_pages(self):
        self._switching=True; self.pages.clear()
        for i in range(len(self.doc)):
            if i not in self.removed_pages:
                it=__import__('PyQt6.QtWidgets',fromlist=['QListWidgetItem']).QListWidgetItem(f'第 {i+1} 页'); it.setData(Qt.ItemDataRole.UserRole,i); self.pages.addItem(it)
        self._switching=False
        if self.pages.count():self.pages.setCurrentRow(0)
        else:self.canvas.set_page(QPixmap()); self.page_pix=None; self.page_label.setText('当前所有页面均已去掉；可恢复页面')
    def restore_pages(self):
        if not self.doc:return
        self._save_current_boxes(); self.removed_pages.clear(); self.rebuild_pages()
    def save_template(self):
        if not self.pdf_path:return
        self._save_current_boxes(); path,_=QFileDialog.getSaveFileName(self,'保存框选模板','crop_template.json','JSON (*.json)')
        if not path:return
        data={'pdf_path':self.pdf_path,'page_boxes':self.page_boxes,'removed_pages':sorted(self.removed_pages)}; Path(path).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8'); QMessageBox.information(self,'完成','全部页面的框选模板已保存')
    def load_template(self):
        path,_=QFileDialog.getOpenFileName(self,'加载框选模板','','JSON (*.json)')
        if not path:return
        try:
            d=json.loads(Path(path).read_text(encoding='utf-8')); pdf=d['pdf_path']
            if not self.doc or self.pdf_path!=pdf:
                if self.doc:
                    try:self.doc.close()
                    except Exception:pass
                self.doc=fitz.open(pdf); self.pdf_path=pdf; self.page_index=-1; self.page_pix=None; self.canvas.set_page(QPixmap())
            self.page_boxes={int(k):v for k,v in d.get('page_boxes',{}).items()}; self.removed_pages=set(d.get('removed_pages',[])); self.page_index=-1; self.page_pix=None; self.canvas.set_page(QPixmap()); self.rebuild_pages()
        except Exception as e:QMessageBox.critical(self,'加载失败',str(e))
