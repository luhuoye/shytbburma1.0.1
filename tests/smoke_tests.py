"""不启动图形界面的基础回归测试：PDF 裁剪处理与 TTF 生成。"""
import csv
import tempfile
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import fitz
from fontTools.ttLib import TTFont

from pdf_crop_tool.processor import crop_to_transparent
from build_font import build


def main():
    with tempfile.TemporaryDirectory(prefix="shytbburma_test_") as tmp:
        root = Path(tmp)
        pdf_path = root / "sample.pdf"
        doc = fitz.open()
        page = doc.new_page(width=200, height=200)
        page.draw_rect(fitz.Rect(50, 50, 150, 150), color=(0, 0, 0), fill=(0, 0, 0))
        doc.save(pdf_path)
        doc.close()

        doc = fitz.open(pdf_path)
        pix = doc[0].get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
        rect = SimpleNamespace(x=lambda: 80, y=lambda: 80, width=lambda: 240, height=lambda: 240)
        image = crop_to_transparent(pix, rect)
        assert image.size == (512, 512) and image.mode == "RGBA"
        doc.close()

        svg_dir = root / "glyph_svg"
        svg_dir.mkdir()
        (svg_dir / "sample.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="1000" viewBox="0 0 1000 1000">'
            '<path d="M 200 800 L 500 200 C 600 300 700 400 800 800 Z" fill="#000"/></svg>',
            encoding="utf-8",
        )
        map_path = root / "glyph_map.csv"
        with map_path.open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=["char_id", "variant_group", "unicode_or_pua", "svg_file", "parts_formula"])
            writer.writeheader()
            writer.writerow({"char_id": "TEST", "unicode_or_pua": "U+E000", "svg_file": "glyph_svg/sample.svg"})
        ttf_path = build(map_path, root / "sample.ttf")
        font = TTFont(str(ttf_path))
        assert 0xE000 in font.getBestCmap()
        font.close()
    print("PASS: PDF crop processor and TTF builder")


if __name__ == "__main__":
    main()
