"""将 glyph_map.csv 中的 SVG 轮廓生成可测试的 TrueType 草稿。
注意：此脚本不替代完整 OpenType 布局/字形质量校验。
"""
import argparse
import csv
from pathlib import Path

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.svgLib.path import parse_path


def parse_cp(value):
    raw = (value or "").strip().upper().replace("U+", "").replace("0X", "")
    if not raw:
        raise ValueError("Unicode/PUA 码位为空")
    try:
        cp = int(raw, 16)
    except ValueError as exc:
        raise ValueError(f"无效码位：{value!r}，请使用 U+E000 或 E000 格式") from exc
    if cp < 0 or cp > 0x10FFFF or 0xD800 <= cp <= 0xDFFF:
        raise ValueError(f"不是有效 Unicode 标量值：U+{cp:04X}")
    return cp


def locate_svg(map_path: Path, value: str) -> Path:
    candidate = (map_path.parent / value).resolve()
    if candidate.exists():
        return candidate
    candidate = (map_path.parent.parent / value).resolve()
    if candidate.exists():
        return candidate
    raise FileNotFoundError(f"找不到 SVG 文件：{value}")


def build(map_csv, output, family="Yi Ancient Draft"):
    map_path = Path(map_csv).resolve()
    with map_path.open("r", newline="", encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))
    if not rows:
        raise ValueError("字形映射表没有任何字形记录")

    fb = FontBuilder(1000, isTTF=True)
    glyph_order = [".notdef", "space"]
    cmap = {0x20: "space"}
    glyphs = {".notdef": TTGlyphPen(None).glyph(), "space": TTGlyphPen(None).glyph()}
    metrics = {".notdef": (1000, 0), "space": (1000, 0)}
    used_cps = set()
    for row_index, row in enumerate(rows, 1):
        raw_cp = row.get("unicode_or_pua", "").strip()
        if not raw_cp:
            continue
        cp = parse_cp(raw_cp)
        if cp in used_cps or cp in cmap:
            raise ValueError(f"第 {row_index} 行码位重复：U+{cp:04X}")
        used_cps.add(cp)
        glyph_name = f"uni{cp:04X}"
        svg_value = (row.get("svg_file") or "").strip()
        if not svg_value:
            raise ValueError(f"第 {row_index} 行缺少 svg_file")
        svg_path = locate_svg(map_path, svg_value)
        svg_text = svg_path.read_text(encoding="utf-8")
        import re
        path_data = re.findall(r'<path[^>]*\sd=["\']([^"\']+)["\']', svg_text, flags=re.I)
        if not path_data:
            raise ValueError(f"{svg_path} 中未找到 path 轮廓")
        pen = TTGlyphPen(None)
        # 本项目 SVG 统一为 1000×1000，字体坐标 Y 轴向上。
        transformed = TransformPen(pen, (1, 0, 0, -1, 0, 1000))
        quadratic_pen = Cu2QuPen(transformed, max_err=1.0, all_quadratic=True)
        for d in path_data:
            parse_path(d, quadratic_pen)
        glyphs[glyph_name] = pen.glyph()
        glyph_order.append(glyph_name)
        cmap[cp] = glyph_name
        metrics[glyph_name] = (1000, 0)

    if len(glyph_order) <= 2:
        raise ValueError("没有可编码的字形；请先为字形填写 Unicode/PUA 码位")

    fb.setupGlyphOrder(glyph_order)
    fb.setupCharacterMap(cmap)
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics(metrics)
    fb.setupHorizontalHeader(ascent=850, descent=-150)
    safe_family = family.strip() or "Yi Ancient Draft"
    ps_name = "".join(ch for ch in safe_family if ch.isalnum()) or "YiAncientDraft"
    fb.setupNameTable({
        "familyName": safe_family,
        "styleName": "Regular",
        "uniqueFontIdentifier": f"{ps_name}-1.0.3",
        "fullName": f"{safe_family} Regular",
        "psName": f"{ps_name}-Regular",
    })
    fb.setupOS2(sTypoAscender=850, sTypoDescender=-150, usWinAscent=1000, usWinDescent=200)
    fb.setupPost()
    fb.setupMaxp()
    output_path = Path(output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fb.save(output_path)
    return output_path


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--map", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--family", default="Yi Ancient Draft")
    args = parser.parse_args()
    result = build(args.map, args.output, args.family)
    print(f"已生成：{result}")
