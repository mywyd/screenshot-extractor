# Screenshot Extractor

A lightweight, fast Windows desktop tool that automatically crops the main embedded photo from article/info/reading-page screenshots, removes surrounding UI/text/overlay and leftover side margins, and exports high-quality compressed images. It supports batch folder/drag-and-drop processing and real-time clipboard capture (`Alt + PrintScreen`) with automatic processing and saving.

---

## Features

- **Smart Embedded Image Cropping**
  - Automatically locates the single main embedded image in typical article/reading/App screenshots.
  - Removes top/bottom text, translucent gray masks, toolbars, and `Alt + PrintScreen` window borders.
  - Precisely strips left/right gray margins and `<` / `>` navigation arrows using center-outward scanning and vertical gradient edge snapping.
- **Clipboard Auto-Extraction (`Alt + PrintScreen`)**
  - Runs a near-zero-CPU background clipboard watcher (`GetClipboardSequenceNumber`).
  - Once a screenshot is copied to clipboard via `Alt + PrintScreen`, the tool automatically crops, compresses, saves, previews, and plays a completion beep.
  - Also supports manual clipboard processing via button or `Ctrl + V`.
- **Batch Processing**
  - Add images one by one, select a whole folder, or drag-and-drop images/folders into the window.
  - Manage the pending list: remove selected files (multi-select + `Delete` key) or clear the entire list.
  - Keeps filename-based output for batch mode: `<original_name>_提取.<ext>`.
- **Output Format & Quality Control**
  - Supports **WebP (recommended)**, **JPG**, and **PNG**.
  - Adjustable quality slider/spinbox (`1–100`, default `95`).
  - Optimized encoding:
    - WebP: `quality=95`, `method=6` (high compression, near-lossless visual quality).
    - JPG: `quality=95`, `optimize=True`, `progressive=True`, `subsampling=0` (4:4:4, no chroma subsampling).
    - PNG: `optimize=True`, `compress_level=9` (lossless).
- **Persistent Settings**
  - Remembers output directory, output format, quality value, and clipboard watching state in `%APPDATA%\ScreenshotExtractor\config.json`.
  - If output directory is left empty:
    - Batch mode saves to a `提取结果` folder next to each source image.
    - Clipboard mode saves to `Desktop\提取结果`.
- **Live Preview & Lightweight Packaging**
  - Built with Python + Tkinter + OpenCV + Pillow, packaged by PyInstaller into a single Windows `.exe`.
  - No heavy AI models or extra runtime required.
  - Real-time preview of the latest extracted result.

---

## Recommended Workflow

1. Launch `ScreenshotExtractor.exe`.
2. Select an output directory once (saved automatically), choose **WebP** and quality **95**, and keep **"自动监听剪贴板"** checked.
3. Minimize the tool to the system tray/background.
4. Capture any screen region/window using **`Alt + PrintScreen`**.
5. The tool automatically reads the clipboard image, crops the embedded main image, strips gray side margins, saves a compressed result, updates the preview, and emits a beep.

No more intermediate steps such as pasting into Fireworks, exporting an uncompressed PNG, and manually importing it back into the batch tool.

---

## Batch Mode Usage

1. Click **选择图片** / **选择文件夹**, or drag-and-drop image files/folders into the window.
2. To remove unwanted items, select one or more entries and click **移除选中** (or press `Delete`), or click **清空列表**.
3. Set output directory (optional), output format, and quality.
4. Click **开始批量提取**.
5. Results are saved as:
   - Custom output directory if specified.
   - Otherwise: `提取结果/` next to the original images.

Troubleshooting
Chrome blocks the artifact download

Because GitHub Actions artifacts are served via a redirected storage domain and the unsigned PyInstaller exe triggers heuristic scanning, Chrome may block the zip.

In the Chrome download item menu, choose 下载危险文件 / Keep dangerous file, or use Edge/Firefox, or download via GitHub CLI (gh run download -n ScreenshotExtractor-windows).

Windows SmartScreen warning

Click More info → Run anyway.

WebP compatibility

If a target system does not support WebP, switch output format to JPG (高质量兼容) with quality 95.

---

截图内嵌图自动提取工具
一款轻量、快速的 Windows 桌面工具：自动从文章、资讯、阅读页或窗口截图中提取中间唯一的内嵌主图，去除上下文字/遮罩/工具栏以及左右残留灰边和翻页箭头，并以高质量、小体积格式保存。支持整文件夹批量处理、拖拽添加，以及 Alt + PrintScreen 剪贴板实时自动提取。

功能特性
智能提取内嵌主图

自动定位常见文章/资讯/App 截图中位于中间的唯一主图。

清理上下方文字、半透明灰色遮罩、工具栏及窗口截图边框。

通过中心向左右扫描 + 竖直梯度边缘吸附，精准去除左右浅灰边和 <、> 翻页箭头。

剪贴板自动提取（Alt + PrintScreen）

后台通过 GetClipboardSequenceNumber 监听剪贴板变化，CPU 占用极低。

按 Alt + PrintScreen 截图后，软件自动完成裁剪、压缩、保存、预览，并发出提示音。

同时支持手动点击 处理剪贴板 (Ctrl+V) 或直接按 Ctrl + V 处理。

批量处理与列表管理

支持选择图片、选择整个文件夹，或直接把图片/文件夹拖进窗口。

支持从待处理列表移除指定文件（可多选，支持 Delete 键）或一键清空列表。

批量输出保留原文件名：<原文件名>_提取.<扩展名>。

输出格式与画质控制

支持 WebP（推荐）、JPG、PNG 三种格式。

质量参数 1–100 可调，默认 95。

针对不同格式采用高质量压缩策略：

WebP：quality=95、method=6，体积通常只有 PNG 的 1/5~1/10，肉眼几乎无损。

JPG：quality=95、optimize=True、progressive=True、subsampling=0（4:4:4，不抽稀色度）。

PNG：optimize=True、compress_level=9，无损压缩。

记住配置

自动在 %APPDATA%\ScreenshotExtractor\config.json 保存输出目录、输出格式、质量参数、剪贴板监听开关。

输出目录留空时：

批量模式默认保存到每张原图旁的 提取结果 文件夹；

剪贴板模式默认保存到 桌面\提取结果。

实时预览与轻量打包

基于 Python + Tkinter + OpenCV + Pillow，使用 PyInstaller 打包为单文件 Windows .exe。

不依赖重型 AI 模型，体积小、速度快。

右侧实时预览最近一张提取结果。

推荐工作流
打开 ScreenshotExtractor.exe。

第一次使用时设置好输出目录（会自动记住），格式选 WebP、质量 95，保持勾选 自动监听剪贴板。

把软件最小化挂在后台即可。

看到需要的内容，直接按 Alt + PrintScreen。

软件会自动读取剪贴板原图、提取中间主图、去掉左右灰边、按压缩设置保存到输出目录，并更新预览、发出提示音。

不再需要“粘贴到 Fireworks → 导出原始 PNG → 再拖进批量软件”这一整套中间流程。

批量模式使用方法
点击 选择图片 / 选择文件夹，或把图片/文件夹直接拖入窗口。

如需移除部分待处理文件：在列表中选中（可按住 Ctrl / Shift 多选），点击 移除选中 或按 Delete 键；也可点击 清空列表。

选择输出目录（可不填）、输出格式与质量。

点击 开始批量提取。

结果保存位置：

已设置输出目录：保存到该目录；

未设置输出目录：保存到每张原图旁的 提取结果 文件夹。

常见问题
Chrome 拦截下载

GitHub Actions Artifact 通过重定向存储域名下载，且 PyInstaller 打包的未签名 exe 容易触发启发式拦截。

在 Chrome 下载项的三个点菜单中选择 下载危险文件；或换用 Edge / Firefox；或使用 GitHub CLI（gh run download -n ScreenshotExtractor-windows）。

Windows SmartScreen 提示

点击 更多信息 → 仍要运行。

WebP 兼容性

如果目标软件或系统不支持 WebP，可把输出格式改为 JPG (高质量兼容)，质量保持 95。
