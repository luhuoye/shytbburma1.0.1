# ꏀꁱꂷ（shytbburma）1.0.3

Windows 桌面端古彝文字体素材整理与字库制作工作站。软件内部/构建标识使用 ASCII 名称 `shytbburma`，界面显示 `ꏀꁱꂷ`。

## 1. 1.0.3 的主要变化

### 工具 A：PDF 单字裁剪

在原有 PDF 页面浏览、框选、排序、去页/恢复、模板保存、PNG 归一化和 CSV 清单基础上，补充了页面文字层状态提示（有文字层/扫描图像页），保留亮度、对比度、锐化、二值化和增强预览。页面框选数据按 PDF 原始页索引保存；去掉页面只是从工作列表隐藏，不删除页面数据。

设计思路参考 ABBYY FineReader PDF 的页面管理、扫描页处理、图像质量校正、区域处理和识别结果核对流程。当前工具仍以人工框选裁剪为核心，不包含 ABBYY 级 OCR 引擎，也不会修改原 PDF。

### 工具 B：字库工作室（旧版 CAD 画布已整体替换）

- **字库管理**：新建字形、编号、名称、Unicode/PUA、异体字组、字宽和左边距。
- **单字轮廓编辑**：选择/移动、直线、横线、竖线、圆、椭圆、矩形、正方形、三角形、弧线、曲线草图、多段线和字框工具。
- **精确绘图**：网格、对象/网格捕捉、锚点捕捉、正交约束、滚轮缩放、中键平移。
- **图层思路**：轮廓层、参考图层、辅助层；参考图可导入 PNG/JPG/SVG。
- **可复用组件**：保存选中的轮廓为 JSON 组件，再插入其他字形。
- **遮罩**：将选中轮廓标记为遮罩，在导出轮廓时从普通轮廓中扣除；编辑数据保留原始对象。
- **质量检查**：基础几何清理、字形集缺字清单、试排文本、字宽/左边距信息。
- **输出**：单字 SVG、透明 PNG、glyph_map.csv 和 TTF 草稿。

设计参考 AutoCAD 2027 的对象捕捉、正交绘图、几何清理、参数化/精确绘图思路，以及 FontCreator 16 的字形集合、图层、参考图、组件、遮罩、轮廓编辑和字体验证思路。它是面向本项目的轻量实现，不是 AutoCAD 或 FontCreator 的完整替代品。

## 2. Windows 安装与启动

推荐 Python 3.11（64 位）。

1. 解压源码 ZIP。
2. 打开解压目录中的 `yi_glyph_workstation` 文件夹。
3. 在该文件夹地址栏输入 `powershell` 并回车。
4. 依次执行：

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python main.py
```

如果 PowerShell 阻止激活脚本，可在当前窗口执行：

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

## 3. TTF 草稿生成

在工具 B 中填写真实 Unicode/PUA 码位，点击“生成 TTF 草稿”。也可以在命令行运行：

```powershell
python build_font.py --map yi_project_data\glyph_map.csv --output yi_project_data\yi_glyph_draft.ttf
```

请先审核码位分配，避免重复码位。PUA 只是临时映射，不代表标准 Unicode 编码。

## 4. 稳定性与日志

未捕获的 Python 异常会写入：

`%USERPROFILE%\shytbburma\logs\crash.log`

如果软件闪退或出现错误提示，请把此文件压缩后发送。不要只截取最后一行；完整日志有助于定位调用位置。

## 5. 当前版本边界

- 当前没有集成完整 OCR 引擎；PDF 页面文字层提示不是 OCR 识别结果。
- 字形编辑器的布尔合并/遮罩由 Qt 几何路径处理，复杂自交轮廓仍需人工检查。
- 组件系统是本项目的轻量参数化复用起点，不等同于专业字体软件的智能组件/多母版系统。
- 当前 TTF 输出是可安装测试的基础轮廓草稿，不包含完整 OpenType 特性、复杂文字塑形、自动字距、hinting 和专业字体验证。
- 字形集覆盖检查使用用户提供的编号清单；软件不会擅自推断古彝文字集的完整字数或编码。
- Windows 实机 GUI、鼠标交互、长时间稳定性需要在目标电脑进一步测试。
