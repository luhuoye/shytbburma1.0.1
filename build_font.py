"""基础 SVG path -> TTF 草稿生成器。要求 glyph_map.csv 的 svg_file 指向含单一路径的 SVG。"""
import argparse, csv, re
from pathlib import Path
from fontTools.ttLib import TTFont, newTable
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.pens.transformPen import TransformPen
from fontTools.svgLib.path import parse_path

def parse_cp(value):
    s = value.strip().upper().replace("U+", "").replace("0X", "")
    return int(s, 16)

def build(map_csv, output):
    rows = list(csv.DictReader(open(map_csv, newline="", encoding="utf-8-sig")))
    fb = FontBuilder(1000, isTTF=True)
    glyph_order = [".notdef", "space"]
    cmap = {0x20: "space"}
    glyphs = {}
    metrics = {".notdef": (600, 50), "space": (600, 50)}
    glyphs[".notdef"] = TTGlyphPen(None).glyph()
    glyphs["space"] = TTGlyphPen(None).glyph()
    for index, row in enumerate(rows, 1):
        cp = parse_cp(row["unicode_or_pua"])
        name = f"uni{cp:04X}"
        if name in glyphs: raise ValueError(f"码位重复：{row['unicode_or_pua']}")
        svg_path = Path(map_csv).parent.parent / row["svg_file"]
        if not svg_path.exists():
            # 也允许 svg_file 相对 CSV 所在目录
            svg_path = Path(map_csv).parent / row["svg_file"]
        text = svg_path.read_text(encoding="utf-8")
        paths = re.findall(r'<path[^>]*\sd="([^"]+)"', text, flags=re.I)
        if not paths:
            raise ValueError(f"{svg_path} 中未找到 path。请先把零件转换为 path。")
        pen = TTGlyphPen(None)
        # 当前版本使用 viewBox=0 0 1000 1000 的坐标约定，翻转 SVG 的 Y 轴。
        tpen = TransformPen(pen, (1, 0, 0, -1, 0, 1000))
        for d in paths:
            parse_path(d, tpen)
        glyphs[name] = pen.glyph()
        glyph_order.append(name)
        cmap[cp] = name
        metrics[name] = (1000, 0)
    fb.setupGlyphOrder(glyph_order)
    fb.setupCharacterMap(cmap)
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics(metrics)
    fb.setupHorizontalHeader(ascent=850, descent=-150)
    fb.setupNameTable({"familyName":"Yi Ancient Draft","styleName":"Regular",
                       "uniqueFontIdentifier":"YiAncientDraft-001",
                       "fullName":"Yi Ancient Draft Regular","psName":"YiAncientDraft-Regular"})
    fb.setupOS2(sTypoAscender=850, sTypoDescender=-150, usWinAscent=1000, usWinDescent=200)
    fb.setupPost()
    fb.setupMaxp()
    fb.save(output)
    print(f"已生成：{output}")

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--map", required=True)
    ap.add_argument("--output", required=True)
    args = ap.parse_args()
    build(args.map, args.output)
