# ꏀꁱꂷ（shytbburma） 1.0.1

Windows 桌面端古彝文字体制作工具原型。软件界面显示名称为 **ꏀꁱꂷ**，程序打包使用 ASCII 名称 **shytbburma**，避免部分 Windows 构建工具对古彝文文件名处理不一致。

## 1. 当前版本功能

### 工具 A：PDF 单字裁剪

- 打开 PDF 并逐页查看；滚轮缩放、右键双击复位、左右键同时按住拖动页面。
- **左键按住拖动**：新建裁剪框。
- **右键按住拖动**：移动已有裁剪框。
- **右键单击已有框**：弹出“复制该框（形状和大小）/删除该框”。
- **左键双击已有框**：切换尺寸编辑模式；再次左键双击退出。编辑模式提供四角及四边中点控制点。
- 左键单击已有框显示坐标和尺寸；框选列表支持拖动排序。
- 框使用不同颜色区分；相邻框之间有虚线连接，放大后显示。
- 可按页码表达式去掉页面，例如 `1~7，9`；被去掉页面的框选数据仍保留，可恢复全部页面。
- 亮度、对比度、锐化、去噪和二值化参数；可先预览单字增强效果，再导出。原始 PDF 不会被修改。
- PNG 文件名格式：`PDF文件名+页码+本页裁剪顺序.png`，例如 `《滇川黔桂彝文字集》+56+35.png`。
- 输出 512×512 透明 PNG，并追加写入 `maps/crop_manifest.csv`。框选模板保存所有页面坐标和已去掉页面状态。

### 工具 B：CAD 式零件组装造字

- 基础图形：直线、椭圆/正圆、矩形、正方形、正三角形、弧线、样条曲线、正五边形、正六边形、多段线。
- 字线：矩形、圆形或鼠标逐点绘制的封闭区域。字线以紫红色和不同线宽显示，并在 SVG 中标记为 `letter-frame`。
- 图形选择、移动、缩放、旋转、镜像、颜色和统一笔画粗细。
- 设为基本笔画、组合/分解组合、图形合并、填充、偏移复制、定数划分、定距划分、尺寸标注。
- 锚点吸附：识别图形边界角点、中点及按设置细分的边界点；细分数可调（例如 3 等分、4 等分）。
- 导入 PNG 参考底图和 SVG 零件；导出 PNG/SVG；写入 `glyph_map.csv`。

### 字体生成

保留上一版 `build_font.py`，可从 SVG 字形映射生成实验性 TTF 草稿。Unicode/PUA 码位与字集编号必须由项目人员核对，不自动分配真实编号。

## 2. 安装与运行（Windows 10/11）

建议安装 Python 3.11（安装时勾选 **Add Python to PATH**）。解压 ZIP，在项目文件夹空白处按住 Shift 并点击鼠标右键，选择“在此处打开 PowerShell 窗口”或在终端进入该文件夹，然后逐行执行：

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python main.py
```

如果 PowerShell 不允许激活虚拟环境，可直接执行：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

## 3. GitHub Actions 构建 EXE

将项目上传到 GitHub。进入仓库的 **Actions** 页面，运行 **Build Windows application** 工作流。成功后下载 `shytbburma-Windows` 构建产物。也可本地执行：

```powershell
pip install pyinstaller
pyinstaller --noconfirm --windowed --name shytbburma main.py
```

## 4. 当前版本的边界与注意事项

1. 这是 1.0.1 原型升级，不等同于 AutoCAD。偏移目前是按 X/Y 位移生成副本，不是严格的等距曲线偏移；尺寸标注为画布坐标的基础标注。
2. 图形合并针对本软件创建的路径图形；SVG 导出会把曲线离散为路径折线以提高兼容性，复杂曲线可能有轻微精度损失。
3. 锚点吸附目前按图形外接矩形的角点、中点和细分点计算，不是完整的曲线拓扑/交点求解。自由字线通过重复点击起点附近完成闭合。
4. 当前版本尚未实现自动识别 PDF 字符、智能形近检索、完整 CAD 约束系统、任意角度/任意曲线的精确等距偏移、复杂布尔运算历史树。
5. 目前完成 Python 语法编译检查；构建环境未安装 PyQt6，因此尚未进行 Windows 图形界面实机测试。首次运行前请按上述步骤安装依赖。发现问题时请把报错窗口文字或日志 ZIP 发回，以便继续修复。

## 5. 数据安全

- 原始 PDF 不会被修改。
- 建议定期备份 `corpus_png/`、`stroke_parts/`、`glyphs/`、`maps/` 和框选模板。
- 请使用字集真实编号。未确认的字符码位暂时留空或由项目负责人分配 PUA，不要覆盖 Unicode 已编码字符。
