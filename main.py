import sys
from PyQt6.QtWidgets import QApplication, QMainWindow, QTabWidget, QLabel
from PyQt6.QtCore import Qt
from pdf_crop_tool.ui import CropTool
from glyph_assembly_tool.ui import GlyphTool

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("ꏀꁱꂷ（shytbburma） - 1.0.1")
        self.resize(1500, 920)
        tabs = QTabWidget()
        tabs.addTab(CropTool(), "工具 A：PDF 单字裁剪")
        tabs.addTab(GlyphTool(), "工具 B：零件组装造字")
        about = QLabel(
            "《滇川黔贵彝文字集》字体项目工作站\n\n"
            "工作流程：PDF 人工框选 → 单字 PNG → 笔画零件库 → SVG 字形 → TTF 草稿\n\n"
            "请使用真实字集编号；异体字关系和 Unicode/私有区码位需要人工审核。"
        )
        about.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tabs.addTab(about, "项目说明")
        self.setCentralWidget(tabs)

if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    win = MainWindow()
    win.show()
    sys.exit(app.exec())
