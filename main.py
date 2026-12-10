import sys
import logging
import traceback
from pathlib import Path

from PyQt6.QtWidgets import QApplication, QMainWindow, QTabWidget, QLabel, QMessageBox
from PyQt6.QtCore import Qt
from pdf_crop_tool.ui import CropTool
from glyph_assembly_tool.ui import GlyphTool

APP_NAME = "ꏀꁱꂷ（shytbburma）"
APP_VERSION = "1.0.3"
LOG_DIR = Path.home() / "shytbburma" / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)
LOG_FILE = LOG_DIR / "crash.log"
logging.basicConfig(filename=LOG_FILE, level=logging.ERROR,
                    format="%(asctime)s %(levelname)s %(message)s", encoding="utf-8")


def handle_exception(exc_type, exc_value, exc_tb):
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc_value, exc_tb)
        return
    details = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
    logging.error("未捕获异常：\n%s", details)
    app = QApplication.instance()
    if app is not None:
        QMessageBox.critical(None, "程序发生错误", f"程序遇到未处理错误。\n\n日志位置：{LOG_FILE}\n\n错误摘要：{exc_value}")
    else:
        sys.stderr.write(details)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} - {APP_VERSION}")
        self.resize(1540, 960)
        tabs = QTabWidget()
        self.crop_tool = CropTool()
        self.glyph_tool = GlyphTool()
        tabs.addTab(self.crop_tool, "工具 A：PDF 单字裁剪")
        tabs.addTab(self.glyph_tool, "工具 B：字库工作室")
        about = QLabel(
            "《滇川黔贵彝文字集》字体项目工作站\n\n"
            "工作流程：PDF 页面整理与单字框选 → PNG 字形素材 → 字库管理与单字轮廓编辑 → SVG / TTF 草稿\n\n"
            "工具 B 参考 CAD 精确绘图和专业字体编辑器的工作流，提供本项目所需的轻量实现。\n"
            "请使用真实字集编号；Unicode/PUA 分配必须人工审核，不自动编造码位。\n\n"
            f"异常日志：{LOG_FILE}"
        )
        about.setAlignment(Qt.AlignmentFlag.AlignCenter)
        about.setWordWrap(True)
        tabs.addTab(about, "项目说明")
        self.setCentralWidget(tabs)

    def closeEvent(self, event):
        try:
            if self.crop_tool.doc:
                self.crop_tool._save_current_boxes()
                self.crop_tool.doc.close()
                self.crop_tool.doc = None
        except Exception:
            logging.exception("关闭 PDF 文档时发生错误")
        event.accept()


if __name__ == "__main__":
    sys.excepthook = handle_exception
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setStyle("Fusion")
    try:
        win = MainWindow()
        win.show()
        sys.exit(app.exec())
    except Exception:
        logging.exception("应用启动失败")
        raise
