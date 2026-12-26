# -*- coding: utf-8 -*-
# 作者：李 明
# 日期：2026-12-19
# 用途：截图内嵌主图/文档自动提取工具

import os
import sys
import json
import time
import ctypes
import datetime
import cv2
import numpy as np
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from PIL import Image, ImageGrab, ImageTk
import threading
import queue

try:
    import windnd
    HAS_DND = True
except Exception:
    HAS_DND = False

try:
    import winsound
    HAS_SOUND = True
except Exception:
    HAS_SOUND = False


FORMAT_OPTIONS = [
    "WebP (推荐·体积小画质高)",
    "JPG (高质量兼容)",
    "PNG (无损)"
]

FORMAT_MAP = {
    "WebP (推荐·体积小画质高)": ("webp", "WEBP"),
    "JPG (高质量兼容)": ("jpg", "JPEG"),
    "PNG (无损)": ("png", "PNG"),
}


def resource_path(rel_path):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, rel_path)


class ScreenshotExtractorApp:
    def __init__(self, root):
        self.root = root
        self.root.title("截图内嵌图自动提取工具")
        self.set_window_icon()
        self.root.geometry("1220x760")

        self.input_files = []
        self.msg_queue = queue.Queue()
        self.preview_img = None
        self._icon_img = None
        self.is_running = False

        self.config_path = self.get_config_path()
        self.config = self.load_config()

        self.output_dir = tk.StringVar(value=self.config.get("output_dir", ""))
        self.format_var = tk.StringVar(value=self.config.get("format", FORMAT_OPTIONS[0]))
        self.quality_var = tk.StringVar(value=str(self.config.get("quality", 95)))
        self.auto_watch_var = tk.BooleanVar(value=bool(self.config.get("auto_watch", True)))

        self.watch_enabled = bool(self.config.get("auto_watch", True))
        self.last_clip_seq = self.get_clipboard_seq()
        self.watcher_started = False

        self.setup_ui()
        self.setup_dnd()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        self.root.after(100, self.poll_queue)
        self.start_clipboard_watcher()

    def set_window_icon(self):
        try:
            ico = resource_path("app.ico")
            if os.path.isfile(ico):
                self.root.iconbitmap(ico)
                return
        except Exception:
            pass
        try:
            png = resource_path("app.png")
            if os.path.isfile(png):
                self._icon_img = ImageTk.PhotoImage(Image.open(png))
                self.root.iconphoto(True, self._icon_img)
        except Exception:
            pass

    @staticmethod
    def get_config_path():
        base = os.getenv("APPDATA") or os.path.expanduser("~")
        cfg_dir = os.path.join(base, "ScreenshotExtractor")
        os.makedirs(cfg_dir, exist_ok=True)
        return os.path.join(cfg_dir, "config.json")

    def load_config(self):
        try:
            if os.path.isfile(self.config_path):
                with open(self.config_path, "r", encoding="utf-8") as f:
                    return json.load(f)
        except Exception:
            pass
        return {}

    def save_config(self):
        data = {
            "output_dir": self.output_dir.get().strip(),
            "format": self.format_var.get(),
            "quality": self.quality_var.get(),
            "auto_watch": bool(self.auto_watch_var.get()),
        }
        try:
            with open(self.config_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def setup_ui(self):
        top = ttk.Frame(self.root, padding=10)
        top.pack(fill=tk.X)

        row1 = ttk.Frame(top)
        row1.pack(fill=tk.X, pady=(0, 6))

        ttk.Button(row1, text="选择图片", command=self.select_images).pack(side=tk.LEFT, padx=3)
        ttk.Button(row1, text="选择文件夹", command=self.select_folder).pack(side=tk.LEFT, padx=3)
        ttk.Button(row1, text="选择输出目录", command=self.select_output).pack(side=tk.LEFT, padx=3)
        ttk.Button(row1, text="处理剪贴板 (Ctrl+V)", command=self.process_clipboard_now).pack(side=tk.LEFT, padx=3)

        self.btn_run = ttk.Button(row1, text="开始批量提取", command=self.start_process)
        self.btn_run.pack(side=tk.LEFT, padx=10)

        ttk.Button(row1, text="关于", command=self.show_about).pack(side=tk.LEFT, padx=3)

        row2 = ttk.Frame(top)
        row2.pack(fill=tk.X, pady=(0, 6))

        ttk.Label(row2, text="输出目录:").pack(side=tk.LEFT, padx=(0, 4))
        ttk.Entry(row2, textvariable=self.output_dir, width=44).pack(side=tk.LEFT, padx=2)
        ttk.Label(row2, text="（自动记住；留空则按默认位置保存）", foreground="#666").pack(side=tk.LEFT, padx=6)

        row3 = ttk.Frame(top)
        row3.pack(fill=tk.X)

        ttk.Label(row3, text="输出格式:").pack(side=tk.LEFT, padx=(0, 4))
        fmt_box = ttk.Combobox(
            row3,
            textvariable=self.format_var,
            values=FORMAT_OPTIONS,
            state="readonly",
            width=26
        )
        fmt_box.pack(side=tk.LEFT, padx=(0, 14))
        fmt_box.bind("<<ComboboxSelected>>", lambda e: self.save_config())

        ttk.Label(row3, text="质量 (1-100):").pack(side=tk.LEFT, padx=(0, 4))
        q_spin = ttk.Spinbox(row3, from_=1, to=100, textvariable=self.quality_var, width=6)
        q_spin.pack(side=tk.LEFT, padx=(0, 14))
        q_spin.bind("<FocusOut>", lambda e: self.save_config())

        ttk.Checkbutton(
            row3,
            text="自动监听剪贴板 (Alt+PrintScreen)",
            variable=self.auto_watch_var,
            command=self.on_toggle_watch
        ).pack(side=tk.LEFT, padx=(0, 10))

        self.watch_status_var = tk.StringVar(
            value="监听中：等待截图..." if self.watch_enabled else "剪贴板监听已关闭"
        )
        self.watch_status_label = ttk.Label(
            row3,
            textvariable=self.watch_status_var,
            foreground="#0b8a2c" if self.watch_enabled else "#888"
        )
        self.watch_status_label.pack(side=tk.LEFT)

        tips = ttk.Label(
            self.root,
            text="支持拖入图片/文件夹、列表移除文件 | 留空目录时：批量存原图旁“提取结果”，剪贴板存桌面“提取结果”",
            padding=(10, 4),
            foreground="#0b61a4",
            wraplength=1180,
            justify=tk.LEFT
        )
        tips.pack(fill=tk.X)

        mid = ttk.PanedWindow(self.root, orient=tk.HORIZONTAL)
        mid.pack(fill=tk.BOTH, expand=True, padx=10, pady=6)

        left = ttk.LabelFrame(mid, text="处理队列 / 日志")
        mid.add(left, weight=2)

        list_toolbar = ttk.Frame(left)
        list_toolbar.pack(fill=tk.X, padx=5, pady=(5, 2))
        ttk.Button(list_toolbar, text="移除选中", command=self.remove_selected).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(list_toolbar, text="清空列表", command=self.clear_files).pack(side=tk.LEFT)

        list_frame = ttk.Frame(left)
        list_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=2)
        self.listbox = tk.Listbox(list_frame, height=16, selectmode=tk.EXTENDED)
        self.listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        lb_scroll = ttk.Scrollbar(list_frame, command=self.listbox.yview)
        lb_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.listbox.configure(yscrollcommand=lb_scroll.set)
        self.listbox.bind("<Delete>", lambda e: self.remove_selected())

        log_frame = ttk.Frame(left)
        log_frame.pack(fill=tk.X, padx=5, pady=(4, 5))
        self.log_text = tk.Text(log_frame, height=8, state=tk.DISABLED)
        self.log_text.pack(side=tk.LEFT, fill=tk.X, expand=True)
        scroll = ttk.Scrollbar(log_frame, command=self.log_text.yview)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.log_text.configure(yscrollcommand=scroll.set)

        right = ttk.LabelFrame(mid, text="最近一张提取预览")
        mid.add(right, weight=3)
        self.preview_label = ttk.Label(right, text="等待处理...", anchor=tk.CENTER)
        self.preview_label.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

        bottom = ttk.Frame(self.root, padding=(10, 4))
        bottom.pack(fill=tk.X)
        self.progress = ttk.Progressbar(bottom, mode="determinate")
        self.progress.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 10))
        self.status_var = tk.StringVar(value="就绪")
        ttk.Label(bottom, textvariable=self.status_var).pack(side=tk.RIGHT)

        self.root.bind("<Control-v>", self.on_ctrl_v)
        self.root.bind("<Control-V>", self.on_ctrl_v)

    def show_about(self):
        messagebox.showinfo(
            "关于",
            "截图内嵌图自动提取工具\n\n"
            "作者：李 明\n"
            "日期：2026年12月19日\n\n"
            "支持照片与白底文档截图的内嵌区域提取，支持批量、拖拽、剪贴板监听与多格式导出。"
        )

    def on_ctrl_v(self, event):
        widget = self.root.focus_get()
        if widget and isinstance(widget, (tk.Entry, ttk.Entry, tk.Text)):
            return
        self.process_clipboard_now()

    def setup_dnd(self):
        if HAS_DND:
            windnd.hook_dropfiles(self.root, func=self.on_drop)

    def on_toggle_watch(self):
        self.watch_enabled = bool(self.auto_watch_var.get())
        if self.watch_enabled:
            self.watch_status_var.set("监听中：等待截图...")
            self.watch_status_label.configure(foreground="#0b8a2c")
        else:
            self.watch_status_var.set("剪贴板监听已关闭")
            self.watch_status_label.configure(foreground="#888")
        self.save_config()
        self.log("剪贴板自动监听: " + ("开启" if self.watch_enabled else "关闭"))

    @staticmethod
    def get_clipboard_seq():
        try:
            return int(ctypes.windll.user32.GetClipboardSequenceNumber())
        except Exception:
            return 0

    def start_clipboard_watcher(self):
        if self.watcher_started:
            return
        self.watcher_started = True
        threading.Thread(target=self.clipboard_watch_loop, daemon=True).start()

    def clipboard_watch_loop(self):
        while True:
            try:
                if not self.watch_enabled:
                    time.sleep(0.35)
                    self.last_clip_seq = self.get_clipboard_seq()
                    continue

                seq = self.get_clipboard_seq()
                if seq == self.last_clip_seq or seq == 0:
                    time.sleep(0.25)
                    continue

                time.sleep(0.16)

                try:
                    clip = ImageGrab.grabclipboard()
                except Exception:
                    time.sleep(0.20)
                    continue

                self.last_clip_seq = seq

                if not isinstance(clip, Image.Image):
                    continue
                if clip.width < 160 or clip.height < 120:
                    continue

                while self.is_running:
                    time.sleep(0.06)

                self.handle_clipboard_image(clip, is_auto=True)
            except Exception:
                time.sleep(0.4)

    def process_clipboard_now(self):
        try:
            clip = ImageGrab.grabclipboard()
            if not isinstance(clip, Image.Image):
                messagebox.showinfo("提示", "当前剪贴板里没有图片。")
                return
            self.last_clip_seq = self.get_clipboard_seq()
            if self.is_running:
                messagebox.showinfo("提示", "正在处理上一张图片，请稍候再试。")
                return
            self.handle_clipboard_image(clip, is_auto=False)
        except Exception as e:
            messagebox.showerror("错误", f"读取剪贴板失败: {e}")

    def get_output_dir(self, for_clipboard=False):
        p = self.output_dir.get().strip()
        if p:
            return p
        if not for_clipboard:
            return None
        desktop = os.path.join(os.path.expanduser("~"), "Desktop")
        if not os.path.isdir(desktop):
            desktop = os.path.join(os.path.expanduser("~"), "Pictures")
        return os.path.join(desktop, "提取结果")

    def get_quality(self):
        try:
            q = int(str(self.quality_var.get()).strip())
            return max(1, min(100, q))
        except Exception:
            return 95

    def handle_clipboard_image(self, pil_img, is_auto=False):
        if self.is_running:
            return
        self.is_running = True
        threading.Thread(
            target=self._process_clipboard_worker,
            args=(pil_img, is_auto),
            daemon=True
        ).start()

    def _process_clipboard_worker(self, pil_img, is_auto=False):
        try:
            cv_img = cv2.cvtColor(np.array(pil_img.convert("RGB")), cv2.COLOR_RGB2BGR)
            x, y, w, h = self.extract_main_embedded(cv_img)
            crop = cv_img[y:y + h, x:x + w].copy()

            out_dir = self.get_output_dir(for_clipboard=True)
            os.makedirs(out_dir, exist_ok=True)

            fmt_label = self.format_var.get()
            ext, _ = FORMAT_MAP.get(fmt_label, ("webp", "WEBP"))
            quality = self.get_quality()

            now = datetime.datetime.now()
            fname = f"截图提取_{now.strftime('%Y%m%d_%H%M%S_%f')[:-3]}.{ext}"
            out_path = os.path.join(out_dir, fname)

            rgb = cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)
            out_pil = Image.fromarray(rgb)
            self.save_with_quality(out_pil, out_path, fmt_label, quality)

            size_kb = os.path.getsize(out_path) / 1024.0
            mode_txt = "自动剪贴板" if is_auto else "手动剪贴板"
            self.msg_queue.put(("log", f"[{mode_txt}] 成功: {fname} -> {w}x{h} | {ext.upper()} | {size_kb:.1f} KB"))
            self.msg_queue.put(("preview", out_pil))
            self.msg_queue.put(("status", f"已完成剪贴板提取: {fname} ({size_kb:.1f} KB)"))

            if HAS_SOUND:
                try:
                    winsound.MessageBeep(winsound.MB_OK)
                except Exception:
                    pass
        except Exception as e:
            self.msg_queue.put(("log", f"[剪贴板错误] {e}"))
        finally:
            self.is_running = False

    def on_drop(self, files):
        paths = [f.decode("gbk", errors="ignore") if isinstance(f, bytes) else str(f) for f in files]
        added = 0
        exts = {".png", ".jpg", ".jpeg", ".bmp", ".webp"}
        for p in paths:
            if os.path.isdir(p):
                for name in os.listdir(p):
                    fp = os.path.join(p, name)
                    if os.path.isfile(fp) and os.path.splitext(name)[1].lower() in exts:
                        self.add_file(fp)
                        added += 1
            elif os.path.isfile(p) and os.path.splitext(p)[1].lower() in exts:
                self.add_file(p)
                added += 1
        self.log(f"拖入添加了 {added} 张图片")

    def add_file(self, path):
        if path not in self.input_files:
            self.input_files.append(path)
            self.listbox.insert(tk.END, os.path.basename(path))

    def remove_selected(self):
        sel = list(self.listbox.curselection())
        if not sel:
            return
        for idx in sorted(sel, reverse=True):
            self.listbox.delete(idx)
            if 0 <= idx < len(self.input_files):
                del self.input_files[idx]
        self.log(f"已移除 {len(sel)} 个文件")

    def clear_files(self):
        if not self.input_files:
            return
        count = len(self.input_files)
        self.listbox.delete(0, tk.END)
        self.input_files.clear()
        self.log(f"已清空 {count} 个待处理文件")

    def select_images(self):
        files = filedialog.askopenfilenames(
            filetypes=[("Images", "*.png *.jpg *.jpeg *.bmp *.webp")]
        )
        for f in files:
            self.add_file(f)

    def select_folder(self):
        folder = filedialog.askdirectory()
        if not folder:
            return
        exts = {".png", ".jpg", ".jpeg", ".bmp", ".webp"}
        for name in sorted(os.listdir(folder)):
            fp = os.path.join(folder, name)
            if os.path.isfile(fp) and os.path.splitext(name)[1].lower() in exts:
                self.add_file(fp)
        self.log(f"已添加文件夹: {folder}")

    def select_output(self):
        folder = filedialog.askdirectory(initialdir=self.output_dir.get().strip() or None)
        if folder:
            self.output_dir.set(folder)
            self.save_config()
            self.log(f"输出目录已更新并保存: {folder}")

    def log(self, text):
        self.log_text.configure(state=tk.NORMAL)
        self.log_text.insert(tk.END, text + "\n")
        self.log_text.see(tk.END)
        self.log_text.configure(state=tk.DISABLED)

    def poll_queue(self):
        try:
            while True:
                item = self.msg_queue.get_nowait()
                kind = item[0]
                if kind == "log":
                    self.log(item[1])
                elif kind == "status":
                    self.status_var.set(item[1])
                elif kind == "progress":
                    self.progress["maximum"] = item[1]
                    self.progress["value"] = item[2]
                elif kind == "preview":
                    self.show_preview(item[1])
                elif kind == "done":
                    self.is_running = False
                    self.btn_run.configure(state=tk.NORMAL)
                    self.status_var.set(item[1])
                    messagebox.showinfo("完成", item[1])
        except queue.Empty:
            pass
        self.root.after(100, self.poll_queue)

    def show_preview(self, pil_img):
        w = self.preview_label.winfo_width() or 600
        h = self.preview_label.winfo_height() or 500
        img = pil_img.copy()
        img.thumbnail((max(w - 20, 300), max(h - 20, 300)))
        self.preview_img = ImageTk.PhotoImage(img)
        self.preview_label.configure(image=self.preview_img, text="")

    @staticmethod
    def imread_unicode(path):
        data = np.fromfile(path, dtype=np.uint8)
        return cv2.imdecode(data, cv2.IMREAD_COLOR)

    @staticmethod
    def strip_light_edge(img, x1, y1, x2, y2):
        H, W = img.shape[:2]
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        sat = hsv[:, :, 1].astype(np.float32)
        val = hsv[:, :, 2].astype(np.float32)
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
        grad = np.hypot(
            cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3),
            cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
        )

        def is_flat_light(region_sat, region_val, region_grad):
            return (
                (np.median(region_sat) <= 14.0) &
                (np.median(region_val) >= 200.0) &
                (np.median(region_grad) <= 12.0)
            )

        max_strip = max(6, int(min(W, H) * 0.012))

        for _ in range(max_strip):
            if x2 - x1 < 20:
                break
            if is_flat_light(sat[y1:y2, x1:x1 + 2], val[y1:y2, x1:x1 + 2], grad[y1:y2, x1:x1 + 2]):
                x1 += 1
            else:
                break

        for _ in range(max_strip):
            if x2 - x1 < 20:
                break
            if is_flat_light(sat[y1:y2, x2 - 2:x2], val[y1:y2, x2 - 2:x2], grad[y1:y2, x2 - 2:x2]):
                x2 -= 1
            else:
                break

        for _ in range(max_strip):
            if y2 - y1 < 20:
                break
            if is_flat_light(sat[y1:y1 + 2, x1:x2], val[y1:y1 + 2, x1:x2], grad[y1:y1 + 2, x1:x2]):
                y1 += 1
            else:
                break

        for _ in range(max_strip):
            if y2 - y1 < 20:
                break
            if is_flat_light(sat[y2 - 2:y2, x1:x2], val[y2 - 2:y2, x1:x2], grad[y2 - 2:y2, x1:x2]):
                y2 -= 1
            else:
                break

        return x1, y1, x2, y2

    @classmethod
    def extract_main_embedded(cls, img):
        H, W = img.shape[:2]
        if H < 20 or W < 20:
            return 0, 0, W, H

        proc_w = 640
        scale = proc_w / float(W)
        proc_h = max(1, int(round(H * scale)))
        small = cv2.resize(img, (proc_w, proc_h), interpolation=cv2.INTER_AREA)

        hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).astype(np.float32)

        gx = np.abs(cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3))
        gy = np.abs(cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3))
        grad = np.sqrt(gx * gx + gy * gy)

        sat = hsv[:, :, 1].astype(np.float32)
        val = hsv[:, :, 2].astype(np.float32)

        # 外侧背景采样
        lx1 = max(0, int(proc_w * 0.015))
        lx2 = max(lx1 + 1, int(proc_w * 0.045))
        rx1 = min(proc_w - 1, int(proc_w * 0.955))
        rx2 = min(proc_w, int(proc_w * 0.985))
        edge_strips = []
        if lx2 > lx1:
            edge_strips.append(small[:, lx1:lx2, :].reshape(-1, 3))
        if rx2 > rx1:
            edge_strips.append(small[:, rx1:rx2, :].reshape(-1, 3))
        if edge_strips:
            edge_pixels = np.concatenate(edge_strips, axis=0)
            mask_bgr = np.median(edge_pixels, axis=0).astype(np.float32)
        else:
            mask_bgr = np.array([248.0, 248.0, 248.0], dtype=np.float32)
        mask_val = float(mask_bgr.mean())
        mask_sat = float(cv2.cvtColor(np.uint8([[mask_bgr]]), cv2.COLOR_BGR2HSV)[0, 0, 1])
        mask_blue = float(mask_bgr[0] - mask_bgr[2])

        # =========================================================
        # 新版 PC 微信纯白/浅白图片查看器
        # =========================================================
        if mask_val > 220.0 and mask_sat < 30.0:
            small_f = small.astype(np.float32)
            canvas_diff = np.abs(small_f - mask_bgr[None, None, :]).mean(axis=2)
            blue_shift = (small_f[:, :, 0] - small_f[:, :, 2]) - mask_blue

            # 纯白画布像素：贴近外侧背景色，或者接近纯白且平坦
            canvas_pix = (
                ((canvas_diff < 12.0) & (sat <= 16.0) & (grad <= 10.0) & (np.abs(blue_shift) <= 6.0)) |
                ((val >= 242.0) & (sat <= 10.0) & (grad <= 8.0))
            )

            # 1. 定位左右边界
            yb1 = int(proc_h * 0.22)
            yb2 = int(proc_h * 0.78)
            if yb2 <= yb1:
                yb1, yb2 = int(proc_h * 0.10), int(proc_h * 0.90)

            col_canvas = canvas_pix[yb1:yb2, :].mean(axis=0)
            col_canvas_s = np.convolve(col_canvas, np.ones(5, dtype=np.float32) / 5.0, mode="same")

            cxm = proc_w // 2
            left = int(proc_w * 0.04)
            run = 0
            for c in range(cxm, -1, -1):
                if col_canvas_s[c] > 0.72:
                    run += 1
                    if run >= 4:
                        left = min(proc_w - 1, c + run)
                        break
                else:
                    run = 0

            right = int(proc_w * 0.96)
            run = 0
            for c in range(cxm, proc_w):
                if col_canvas_s[c] > 0.72:
                    run += 1
                    if run >= 4:
                        right = max(0, c - run + 1)
                        break
                else:
                    run = 0

            if right - left < proc_w * 0.35:
                col_gx = gx[yb1:yb2, :].mean(axis=0)
                col_gx_s = np.convolve(col_gx, np.ones(5, dtype=np.float32) / 5.0, mode="same")
                left_min = max(2, int(proc_w * 0.015))
                left_max = max(left_min + 1, int(proc_w * 0.22))
                right_min = min(proc_w - 3, int(proc_w * 0.78))
                right_max = min(proc_w - 2, int(proc_w * 0.985))
                left = left_min + int(np.argmax(col_gx_s[left_min:left_max])) if left_max > left_min else int(proc_w * 0.06)
                right = right_min + int(np.argmax(col_gx_s[right_min:right_max])) if right_max > right_min else int(proc_w * 0.94)

            x_left_p = max(0, min(proc_w - 1, int(left)))
            x_right_p = max(x_left_p + 2, min(proc_w, int(right)))

            inner_x1 = max(0, x_left_p + 4)
            inner_x2 = min(proc_w, x_right_p - 4)
            if inner_x2 <= inner_x1:
                inner_x1, inner_x2 = x_left_p, x_right_p
            inner_w = max(1, inner_x2 - inner_x1)
            ew = max(6, int(inner_w * 0.12))

            # 2. 判断是否白底黑字文档
            cy1 = int(proc_h * 0.22)
            cy2 = int(proc_h * 0.78)
            cx1 = int(proc_w * 0.20)
            cx2 = int(proc_w * 0.80)
            if cy2 <= cy1:
                cy1, cy2 = 0, proc_h
            if cx2 <= cx1:
                cx1, cx2 = 0, proc_w

            center_color_ratio = float((sat[cy1:cy2, cx1:cx2] > 25.0).mean())
            center_canvas_ratio = float(canvas_pix[cy1:cy2, cx1:cx2].mean())
            is_true_doc = (center_color_ratio < 0.03) and (center_canvas_ratio > 0.50)

            if is_true_doc:
                row_text = ((val[:, inner_x1:inner_x2] < 165.0).mean(axis=1) > 0.003) | (grad[:, inner_x1:inner_x2].mean(axis=1) > 12.0)
                idxs = np.where(row_text)[0]
                if len(idxs) > 0:
                    pad = int(proc_h * 0.06)
                    y_top_p = max(0, int(idxs[0]) - pad)
                    y_bottom_p = min(proc_h, int(idxs[-1]) + pad + 1)
                else:
                    y_top_p = cy1
                    y_bottom_p = cy2
            else:
                # 3. 照片模式：行分类看“纯白画布占比”与“左右边缘是否纯白”
                row_canvas = canvas_pix[:, inner_x1:inner_x2].mean(axis=1)
                le_canvas = canvas_pix[:, inner_x1:inner_x1 + ew].mean(axis=1)
                re_canvas = canvas_pix[:, inner_x2 - ew:inner_x2].mean(axis=1)
                edge_canvas = (le_canvas + re_canvas) * 0.5

                # 底部文字行虽然含深色笔画，但整体仍有 70%+ 纯白画布；顶部窄预览行左右两侧是纯白
                is_bg_row = (row_canvas > 0.58) | (edge_canvas > 0.58)

                # 选中心区域内最像照片的一行作为锚点
                ay1 = int(proc_h * 0.30)
                ay2 = int(proc_h * 0.70)
                if ay2 <= ay1:
                    ay1, ay2 = 0, proc_h
                anchor = ay1 + int(np.argmin(row_canvas[ay1:ay2]))

                need = 3
                y_top_p = 0
                run = 0
                found_up = False
                for idx in range(anchor, -1, -1):
                    if is_bg_row[idx]:
                        run += 1
                        if run >= need:
                            y_top_p = idx + run
                            found_up = True
                            break
                    else:
                        run = 0
                if not found_up:
                    y_top_p = 0

                y_bottom_p = proc_h
                run = 0
                found_down = False
                for idx in range(anchor, proc_h):
                    if is_bg_row[idx]:
                        run += 1
                        if run >= need:
                            y_bottom_p = idx - run + 1
                            found_down = True
                            break
                    else:
                        run = 0
                if not found_down:
                    y_bottom_p = proc_h

                # 若顶部/底部遇到 1~2 行圆角空白，做小幅修剪
                while y_top_p < y_bottom_p - 2 and is_bg_row[y_top_p]:
                    y_top_p += 1
                while y_bottom_p > y_top_p + 2 and is_bg_row[y_bottom_p - 1]:
                    y_bottom_p -= 1

            x_left = int(round(x_left_p / scale))
            x_right = int(round(x_right_p / scale))
            y_top = int(round(y_top_p / scale))
            y_bottom = int(round(y_bottom_p / scale))

            x_left = max(0, min(W - 1, x_left))
            x_right = max(x_left + 1, min(W, x_right))
            y_top = max(0, min(H - 1, y_top))
            y_bottom = max(y_top + 1, min(H, y_bottom))

            # 全分辨率精修
            full_gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
            full_gx = np.abs(cv2.Sobel(full_gray, cv2.CV_32F, 1, 0, ksize=3))
            full_gy = np.abs(cv2.Sobel(full_gray, cv2.CV_32F, 0, 1, ksize=3))

            hy1 = max(0, y_top + int((y_bottom - y_top) * 0.15))
            hy2 = min(H, y_bottom - int((y_bottom - y_top) * 0.15))
            if hy2 <= hy1:
                hy1, hy2 = y_top, y_bottom

            sx1 = max(0, x_left - 6)
            sx2 = min(W, x_left + 7)
            if sx2 > sx1 and hy2 > hy1:
                prof = full_gx[hy1:hy2, sx1:sx2].mean(axis=0)
                if prof.max() > 6.0:
                    peak_x1 = sx1 + int(np.argmax(prof))
                    x_left = min(W - 2, peak_x1 + 2)

            sx1 = max(0, x_right - 6)
            sx2 = min(W, x_right + 7)
            if sx2 > sx1 and hy2 > hy1:
                prof = full_gx[hy1:hy2, sx1:sx2].mean(axis=0)
                if prof.max() > 6.0:
                    peak_x2 = sx1 + int(np.argmax(prof))
                    x_right = max(x_left + 2, peak_x2 - 2)

            wx1 = max(0, x_left + int((x_right - x_left) * 0.12))
            wx2 = min(W, x_right - int((x_right - x_left) * 0.12))
            if wx2 <= wx1:
                wx1, wx2 = x_left, x_right

            sy1 = max(0, y_top - 6)
            sy2 = min(H, y_top + 7)
            if sy2 > sy1 and wx2 > wx1:
                prof = full_gy[sy1:sy2, wx1:wx2].mean(axis=1)
                if prof.max() > 6.0:
                    peak_y1 = sy1 + int(np.argmax(prof))
                    y_top = min(H - 2, peak_y1 + 2)

            sy1 = max(0, y_bottom - 6)
            sy2 = min(H, y_bottom + 7)
            if sy2 > sy1 and wx2 > wx1:
                prof = full_gy[sy1:sy2, wx1:wx2].mean(axis=1)
                if prof.max() > 6.0:
                    peak_y2 = sy1 + int(np.argmax(prof))
                    y_bottom = max(y_top + 2, peak_y2 - 2)

            # 去除圆角与投影
            inset_x = max(4, int(W * 0.003))
            inset_y = max(4, int(H * 0.003))
            x_left = min(max(0, x_left + inset_x), W - 2)
            y_top = min(max(0, y_top + inset_y), H - 2)
            x_right = max(x_left + 2, min(W, x_right - inset_x))
            y_bottom = max(y_top + 2, min(H, y_bottom - inset_y))

            x_left, y_top, x_right, y_bottom = cls.strip_light_edge(img, x_left, y_top, x_right, y_bottom)

            w = max(1, min(W - x_left, x_right - x_left))
            h = max(1, min(H - y_top, y_bottom - y_top))
            return x_left, y_top, w, h

        # =========================================================
        # 旧版灰色遮罩样式：保持 v1.0.12 已验证逻辑
        # =========================================================
        y_band1 = int(proc_h * 0.18)
        y_band2 = int(proc_h * 0.82)
        if y_band2 <= y_band1:
            y_band1, y_band2 = int(proc_h * 0.10), int(proc_h * 0.90)

        col_gx = gx[y_band1:y_band2, :].mean(axis=0)
        k_col = np.ones(5, dtype=np.float32) / 5.0
        col_gx_s = np.convolve(col_gx, k_col, mode="same")

        left_min = max(2, int(proc_w * 0.015))
        left_max = max(left_min + 1, int(proc_w * 0.22))
        right_min = min(proc_w - 3, int(proc_w * 0.78))
        right_max = min(proc_w - 2, int(proc_w * 0.985))

        if left_max > left_min:
            x_left_p = left_min + int(np.argmax(col_gx_s[left_min:left_max]))
        else:
            x_left_p = int(proc_w * 0.06)

        if right_max > right_min:
            x_right_p = right_min + int(np.argmax(col_gx_s[right_min:right_max]))
        else:
            x_right_p = int(proc_w * 0.94)

        if x_right_p - x_left_p < proc_w * 0.35:
            x_left_p = int(proc_w * 0.06)
            x_right_p = int(proc_w * 0.94)

        cy1 = int(proc_h * 0.20)
        cy2 = int(proc_h * 0.80)
        cx1 = int(proc_w * 0.20)
        cx2 = int(proc_w * 0.80)
        if cy2 <= cy1:
            cy1, cy2 = 0, proc_h
        if cx2 <= cx1:
            cx1, cx2 = 0, proc_w

        center_val = val[cy1:cy2, cx1:cx2]
        center_sat = sat[cy1:cy2, cx1:cx2]
        center_white = float(((center_val >= 230) & (center_sat <= 28)).mean())
        is_white_doc = center_white > 0.50

        if is_white_doc:
            white_mask = (val >= 228) & (sat <= 30)
            col_white = white_mask[cy1:cy2, :].mean(axis=0)
            col_white_s = np.convolve(col_white, k_col, mode="same")

            cxm = proc_w // 2
            left = int(proc_w * 0.04)
            run = 0
            for c in range(cxm, -1, -1):
                if col_white_s[c] < 0.18:
                    run += 1
                    if run >= 4:
                        left = c + run
                        break
                else:
                    run = 0

            right = int(proc_w * 0.96)
            run = 0
            for c in range(cxm, proc_w):
                if col_white_s[c] < 0.18:
                    run += 1
                    if run >= 4:
                        right = c - run + 1
                        break
                else:
                    run = 0

            if right - left < proc_w * 0.30:
                left = int(proc_w * 0.05)
                right = int(proc_w * 0.95)

            inner_x1 = max(0, left + 3)
            inner_x2 = min(proc_w, right - 3)
            if inner_x2 <= inner_x1:
                inner_x1, inner_x2 = left, right

            ew = max(4, int((inner_x2 - inner_x1) * 0.12))
            le_val = val[:, inner_x1:inner_x1 + ew]
            re_val = val[:, inner_x2 - ew:inner_x2]
            le_sat = sat[:, inner_x1:inner_x1 + ew]
            re_sat = sat[:, inner_x2 - ew:inner_x2]

            edge_white = (
                ((le_val >= 230) & (le_sat <= 30)).mean(axis=1) +
                ((re_val >= 230) & (re_sat <= 30)).mean(axis=1)
            ) * 0.5
            row_white = white_mask[:, inner_x1:inner_x2].mean(axis=1)

            is_paper_row = (edge_white > 0.32) | (row_white > 0.65)
            is_bg_row = ~is_paper_row

            cym = proc_h // 2
            need = 4

            top_p = 0
            run = 0
            found_up = False
            for idx in range(cym, -1, -1):
                if is_bg_row[idx]:
                    run += 1
                    if run >= need:
                        top_p = idx + run
                        found_up = True
                        break
                else:
                    run = 0
            if not found_up:
                top_p = 0

            bottom_p = proc_h
            run = 0
            found_down = False
            for idx in range(cym, proc_h):
                if is_bg_row[idx]:
                    run += 1
                    if run >= need:
                        bottom_p = idx - run + 1
                        found_down = True
                        break
                else:
                    run = 0
            if not found_down:
                bottom_p = proc_h

            x_left_p = left
            x_right_p = right
            y_top_p = top_p
            y_bottom_p = bottom_p

        else:
            mask_bgr_ref = mask_bgr
            mask_blue_shift = mask_blue

            inner_x1 = max(0, x_left_p + 3)
            inner_x2 = min(proc_w, x_right_p - 3)
            if inner_x2 <= inner_x1:
                inner_x1, inner_x2 = x_left_p, x_right_p

            val_roi = val[:, inner_x1:inner_x2]
            sat_roi = sat[:, inner_x1:inner_x2]
            grad_roi = grad[:, inner_x1:inner_x2]
            row_slice = small[:, inner_x1:inner_x2, :]
            row_med = np.median(row_slice, axis=1).astype(np.float32)

            dist_per_ch = np.abs(row_med - mask_bgr_ref[None, :]).mean(axis=1)
            blue_shift = (row_med[:, 0] - row_med[:, 2]) - mask_blue_shift

            row_white_ratio = ((val_roi >= 242) & (sat_roi < 25)).mean(axis=1)
            row_dark_ratio = (val_roi < 115).mean(axis=1)
            row_color_ratio = (sat_roi > 45).mean(axis=1)
            row_blue_ratio = ((row_slice[:, :, 0] - row_slice[:, :, 2]) > 8).mean(axis=1)
            row_strong_grad = (grad_roi > 35).mean(axis=1)
            row_grad = grad_roi.mean(axis=1)

            ui_pill_ratio = (
                ((val_roi >= 242) & (sat_roi < 20) & (grad_roi < 15)).mean(axis=1)
            )
            row_sat_med = np.median(sat_roi, axis=1)
            row_val_med = np.median(val_roi, axis=1)

            toolbar_like = (
                (ui_pill_ratio > 0.22) &
                (row_sat_med < 24) &
                (row_val_med > 188)
            ) | (
                (row_white_ratio > 0.50) &
                (row_strong_grad < 0.04) &
                (row_dark_ratio < 0.015) &
                (row_color_ratio < 0.025)
            ) | (
                (dist_per_ch < 20.0) &
                (row_sat_med < 26) &
                (row_val_med > 175)
            )

            top_photo_content = (
                (row_dark_ratio > 0.025) |
                (row_color_ratio > 0.035) |
                (row_blue_ratio > 0.25) |
                (row_strong_grad > 0.045) |
                (dist_per_ch > 19.0) |
                (np.abs(blue_shift) > 5.5)
            )

            bottom_photo_content = (
                (row_dark_ratio > 0.03) |
                (row_color_ratio > 0.04) |
                (row_blue_ratio > 0.30) |
                (row_strong_grad > 0.06) |
                (dist_per_ch > 22.0) |
                (np.abs(blue_shift) > 6.5) |
                (
                    (row_white_ratio > 0.45) &
                    (row_strong_grad > 0.02) &
                    (~toolbar_like)
                )
            )

            is_bg_top = (~top_photo_content) & ((dist_per_ch < 16.0) | (row_grad < 10.0))
            is_bg_bottom = ((~bottom_photo_content) & ((dist_per_ch < 18.0) | (row_grad < 12.0))) | toolbar_like

            cym = proc_h // 2
            need = 4

            y_top_p = 0
            run = 0
            found_up = False
            for idx in range(cym, -1, -1):
                if is_bg_top[idx]:
                    run += 1
                    if run >= need:
                        y_top_p = idx + run
                        found_up = True
                        break
                else:
                    run = 0
            if not found_up:
                y_top_p = 0

            y_bottom_p = proc_h
            run = 0
            found_down = False
            for idx in range(cym, proc_h):
                if is_bg_bottom[idx]:
                    run += 1
                    if run >= need:
                        y_bottom_p = idx - run + 1
                        found_down = True
                        break
                else:
                    run = 0
            if not found_down:
                y_bottom_p = proc_h

            scan_start = max(cym, y_bottom_p - int(proc_h * 0.25))
            bottom_cut = y_bottom_p
            while bottom_cut > scan_start and is_bg_bottom[bottom_cut - 1]:
                bottom_cut -= 1
            if y_bottom_p - bottom_cut >= 3:
                y_bottom_p = bottom_cut

        x1 = int(round(x_left_p / scale))
        x2 = int(round(x_right_p / scale))
        y1 = int(round(y_top_p / scale))
        y2 = int(round(y_bottom_p / scale))

        x1 = max(0, min(W - 1, x1))
        x2 = max(x1 + 1, min(W, x2))
        y1 = max(0, min(H - 1, y1))
        y2 = max(y1 + 1, min(H, y2))

        full_gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
        full_gx = np.abs(cv2.Sobel(full_gray, cv2.CV_32F, 1, 0, ksize=3))
        full_gy = np.abs(cv2.Sobel(full_gray, cv2.CV_32F, 0, 1, ksize=3))

        hy1 = max(0, y1 + int((y2 - y1) * 0.15))
        hy2 = min(H, y2 - int((y2 - y1) * 0.15))
        if hy2 <= hy1:
            hy1, hy2 = y1, y2

        sx1 = max(0, x1 - 12)
        sx2 = min(W, x1 + 13)
        if sx2 > sx1 and hy2 > hy1:
            prof = full_gx[hy1:hy2, sx1:sx2].mean(axis=0)
            if prof.max() > 7.0:
                peak_x1 = sx1 + int(np.argmax(prof))
                x1 = min(W - 2, peak_x1 + 1)

        sx1 = max(0, x2 - 12)
        sx2 = min(W, x2 + 13)
        if sx2 > sx1 and hy2 > hy1:
            prof = full_gx[hy1:hy2, sx1:sx2].mean(axis=0)
            if prof.max() > 7.0:
                peak_x2 = sx1 + int(np.argmax(prof))
                x2 = max(x1 + 2, peak_x2 - 1)

        wx1 = max(0, x1 + int((x2 - x1) * 0.10))
        wx2 = min(W, x2 - int((x2 - x1) * 0.10))
        if wx2 <= wx1:
            wx1, wx2 = x1, x2

        sy1 = max(0, y1 - 10)
        sy2 = min(H, y1 + 11)
        if sy2 > sy1 and wx2 > wx1:
            prof = full_gy[sy1:sy2, wx1:wx2].mean(axis=1)
            if prof.max() > 8.0:
                peak_y1 = sy1 + int(np.argmax(prof))
                y1 = min(H - 2, peak_y1 + 1)

        sy1 = max(0, y2 - 10)
        sy2 = min(H, y2 + 11)
        if sy2 > sy1 and wx2 > wx1:
            prof = full_gy[sy1:sy2, wx1:wx2].mean(axis=1)
            if prof.max() > 8.0:
                peak_y2 = sy1 + int(np.argmax(prof))
                y2 = max(y1 + 2, peak_y2 - 1)

        inset = 1 if min(W, H) < 1200 else 2
        x1 = min(max(0, x1 + inset), W - 2)
        y1 = min(max(0, y1 + inset), H - 2)
        x2 = max(x1 + 2, min(W, x2 - inset))
        y2 = max(y1 + 2, min(H, y2 - inset))

        w = max(1, min(W - x1, x2 - x1))
        h = max(1, min(H - y1, y2 - y1))
        return x1, y1, w, h

    @staticmethod
    def save_with_quality(pil_img, out_path, fmt_label, quality):
        if fmt_label == "PNG (无损)":
            pil_img.save(out_path, format="PNG", optimize=True, compress_level=9)
        elif fmt_label == "JPG (高质量兼容)":
            pil_img.save(
                out_path,
                format="JPEG",
                quality=quality,
                optimize=True,
                progressive=True,
                subsampling=0
            )
        else:
            try:
                pil_img.save(out_path, format="WEBP", quality=quality, method=6)
            except Exception:
                bgr = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)
                ok, buf = cv2.imencode(".webp", bgr, [int(cv2.IMWRITE_WEBP_QUALITY), quality])
                if not ok:
                    raise
                buf.tofile(out_path)

    def start_process(self):
        if self.is_running:
            return
        if not self.input_files:
            messagebox.showwarning("提示", "请先添加图片或拖入文件夹")
            return

        self.save_config()
        self.is_running = True
        self.btn_run.configure(state=tk.DISABLED)
        threading.Thread(target=self.worker, daemon=True).start()

    def worker(self):
        files = list(self.input_files)
        total = len(files)
        self.msg_queue.put(("progress", total, 0))

        base_out = self.get_output_dir(for_clipboard=False)
        fmt_label = self.format_var.get()
        ext, _ = FORMAT_MAP.get(fmt_label, ("webp", "WEBP"))
        quality = self.get_quality()

        success = 0

        for idx, path in enumerate(files, 1):
            try:
                img = self.imread_unicode(path)
                if img is None:
                    self.msg_queue.put(("log", f"[跳过] 读取失败: {os.path.basename(path)}"))
                    continue

                x, y, w, h = self.extract_main_embedded(img)
                crop = img[y:y + h, x:x + w].copy()

                out_dir = base_out or os.path.join(os.path.dirname(path), "提取结果")
                os.makedirs(out_dir, exist_ok=True)
                name = os.path.splitext(os.path.basename(path))[0]
                out_path = os.path.join(out_dir, f"{name}_提取.{ext}")

                rgb = cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)
                pil = Image.fromarray(rgb)
                self.save_with_quality(pil, out_path, fmt_label, quality)

                size_kb = os.path.getsize(out_path) / 1024.0
                success += 1
                self.msg_queue.put(
                    ("log", f"[{idx}/{total}] 成功: {os.path.basename(path)} -> {w}x{h} | {ext.upper()} | {size_kb:.1f} KB")
                )
                self.msg_queue.put(("progress", total, idx))
                self.msg_queue.put(("preview", pil))

            except Exception as e:
                self.msg_queue.put(("log", f"[错误] {os.path.basename(path)}: {e}"))

        self.msg_queue.put(("done", f"批量完成：成功 {success}/{total} 张"))

    def on_close(self):
        self.save_config()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    app = ScreenshotExtractorApp(root)
    root.mainloop()
