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

                self.last_clip_seq = seq
                time.sleep(0.18)

                clip = ImageGrab.grabclipboard()
                if not isinstance(clip, Image.Image):
                    continue
                if clip.width < 160 or clip.height < 120:
                    continue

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

    @classmethod
    def scan_vertical_photo_bounds(cls, img, x, y, w, h):
        H, W = img.shape[:2]
        x = max(0, min(W - 1, int(x)))
        y = max(0, min(H - 1, int(y)))
        w = max(1, min(W - x, int(w)))
        h = max(1, min(H - y, int(h)))

        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)

        gx = np.abs(cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3))
        gy = np.abs(cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3))
        grad = np.sqrt(gx * gx + gy * gy)

        sat = hsv[:, :, 1].astype(np.float32)
        val = hsv[:, :, 2].astype(np.float32)

        x1 = max(0, x + int(w * 0.10))
        x2 = min(W, x + w - int(w * 0.10))
        if x2 <= x1:
            x1, x2 = max(0, x), min(W, x + w)
        if x2 <= x1:
            return x, y, w, h

        sat_roi = sat[:, x1:x2]
        val_roi = val[:, x1:x2]
        grad_roi = grad[:, x1:x2]
        gy_roi = gy[:, x1:x2]

        # 一维行特征，避免任何二维 argmax 越界
        row_gy = gy_roi.mean(axis=1)
        row_sat = sat_roi.mean(axis=1)
        row_val = val_roi.mean(axis=1)
        row_grad = grad_roi.mean(axis=1)
        row_val_p80 = np.percentile(val_roi, 80, axis=1)
        row_sat_p80 = np.percentile(sat_roi, 80, axis=1)

        white_mask = (val_roi >= 238) & (sat_roi < 25)
        white_ratio = white_mask.mean(axis=1)

        cy1 = max(0, y + int(h * 0.20))
        cy2 = min(H, y + int(h * 0.80))
        center_white = float(np.mean(white_ratio[cy1:cy2])) if cy2 > cy1 else 0.0
        is_white_doc = center_white > 0.42

        if is_white_doc:
            white_doc_row = (white_ratio > 0.38) & (row_val_p80 >= 236)
            gray_like = (row_val_p80 >= 135) & (row_val_p80 <= 228) & (row_sat_p80 < 24)
            is_bg_row = (~white_doc_row) & gray_like
        else:
            is_bg_row = (
                (row_sat_p80 < 22) &
                (row_val_p80 >= 135) &
                (row_val_p80 <= 226) &
                (row_grad < 30)
            )

        def scan_down(start_idx, limit_idx, need=4):
            run = 0
            for idx in range(start_idx, limit_idx + 1):
                if is_bg_row[idx]:
                    run += 1
                    if run >= need:
                        return idx - (run - 1)
                else:
                    run = 0
            return None

        def scan_up(start_idx, limit_idx, need=4):
            run = 0
            for idx in range(start_idx, limit_idx - 1, -1):
                if is_bg_row[idx]:
                    run += 1
                    if run >= need:
                        return idx + (run - 1)
                else:
                    run = 0
            return None

        start_down = min(H - 1, y + int(h * 0.55))
        limit_down = min(H - 1, y + h + int(H * 0.35))
        b_down = scan_down(start_down, limit_down, need=4)

        start_up = max(0, y + int(h * 0.45))
        limit_up = max(0, y - int(H * 0.35))
        b_up = scan_up(start_up, limit_up, need=4)

        new_y = y
        new_bottom = y + h

        if b_up is not None:
            cand = max(0, min(H - 1, b_up + 1))
            s1 = max(0, cand - 2)
            s2 = min(H, cand + 3)
            if s2 > s1:
                peak = s1 + int(np.argmax(row_gy[s1:s2]))
                if row_gy[peak] > 6 and abs(peak - cand) <= 2:
                    cand = peak
            new_y = max(0, min(H - 1, cand))

        if b_down is not None:
            cand = max(0, min(H, b_down - 1))
            s1 = max(0, cand - 2)
            s2 = min(H, cand + 3)
            if s2 > s1:
                peak = s1 + int(np.argmax(row_gy[s1:s2]))
                if row_gy[peak] > 6 and abs(peak - cand) <= 2:
                    cand = peak
            new_bottom = max(0, min(H, cand))

        if new_bottom - new_y < H * 0.15:
            return x, y, w, h

        return x, int(new_y), w, int(new_bottom - new_y)

    @classmethod
    def scan_horizontal_photo_bounds(cls, img, x, y, w, h):
        H, W = img.shape[:2]
        x = max(0, min(W - 1, int(x)))
        y = max(0, min(H - 1, int(y)))
        w = max(1, min(W - x, int(w)))
        h = max(1, min(H - y, int(h)))

        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)

        gx = np.abs(cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3))
        gy = np.abs(cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3))
        grad = np.sqrt(gx * gx + gy * gy)

        sat = hsv[:, :, 1].astype(np.float32)
        val = hsv[:, :, 2].astype(np.float32)

        gray_bg = (sat < 35) & (val > 115) & (val <= 228) & (grad < 28)
        fg = (~gray_bg).astype(np.float32)

        y1 = max(0, y + int(h * 0.08))
        y2 = min(H, y + int(h * 0.92))
        if y2 <= y1:
            y1, y2 = max(0, y), min(H, y + h)
        if y2 <= y1:
            return x, y, w, h

        col_fg = fg[y1:y2, :].mean(axis=0)
        kernel = np.ones(5, dtype=np.float32) / 5.0
        col_smooth = np.convolve(col_fg, kernel, mode="same")
        col_gx = gx[y1:y2, :].mean(axis=0)

        cx = int(x + w / 2)
        cx = max(0, min(W - 1, cx))
        threshold = 0.45
        min_low_run = 4

        left = x
        low_run = 0
        found_left = False
        for c in range(cx, -1, -1):
            if col_smooth[c] < threshold:
                low_run += 1
                if low_run >= min_low_run:
                    boundary_c = c + min_low_run
                    s1 = max(0, boundary_c - 6)
                    s2 = min(W, boundary_c + 8)
                    if s2 > s1:
                        peak = s1 + int(np.argmax(col_gx[s1:s2]))
                        left = min(W - 1, peak + 3)
                    else:
                        left = boundary_c
                    found_left = True
                    break
            else:
                low_run = 0
        if not found_left:
            left = max(0, x)

        right = min(W - 1, x + w - 1)
        low_run = 0
        found_right = False
        for c in range(cx, W):
            if col_smooth[c] < threshold:
                low_run += 1
                if low_run >= min_low_run:
                    boundary_c = c - min_low_run
                    s1 = max(0, boundary_c - 8)
                    s2 = min(W, boundary_c + 6)
                    if s2 > s1:
                        peak = s1 + int(np.argmax(col_gx[s1:s2]))
                        right = max(0, peak - 3)
                    else:
                        right = boundary_c
                    found_right = True
                    break
            else:
                low_run = 0
        if not found_right:
            right = min(W - 1, x + w - 1)

        if right - left < W * 0.2:
            left, right = x, x + w - 1

        left = max(0, min(W - 1, int(left)))
        right = max(left, min(W - 1, int(right)))
        new_w = max(1, right - left + 1)
        return left, y, new_w, h

    @classmethod
    def extract_main_embedded(cls, img):
        H, W = img.shape[:2]

        proc_w = 640
        scale = proc_w / float(W)
        proc_h = max(1, int(H * scale))
        small = cv2.resize(img, (proc_w, proc_h), interpolation=cv2.INTER_AREA)

        hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)

        sat = hsv[:, :, 1].astype(np.float32)
        val = hsv[:, :, 2].astype(np.float32)
        gx = np.abs(cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3))
        gy = np.abs(cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3))
        grad = np.sqrt(gx ** 2 + gy ** 2)

        fg = (sat > 32) | (val < 150) | (grad > 26) | (val > 228)
        fg_u8 = fg.astype(np.uint8) * 255

        k_open = cv2.getStructuringElement(cv2.MORPH_RECT, (11, 11))
        fg_clean = cv2.morphologyEx(fg_u8, cv2.MORPH_OPEN, k_open)

        k_close = cv2.getStructuringElement(cv2.MORPH_RECT, (31, 31))
        closed = cv2.morphologyEx(fg_clean, cv2.MORPH_CLOSE, k_close, iterations=2)

        contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        total_area = proc_w * proc_h
        best = None
        best_score = -1.0

        for cnt in contours:
            bx, by, bw, bh = cv2.boundingRect(cnt)
            area = bw * bh
            area_ratio = area / float(total_area)
            aspect = bw / float(max(bh, 1))

            if area_ratio < 0.08 or area_ratio > 0.92:
                continue
            if bw < proc_w * 0.22 or bh < proc_h * 0.12:
                continue
            if aspect < 0.40 or aspect > 4.5:
                continue

            cx = bx + bw / 2.0
            cy = by + bh / 2.0
            norm_cx = cx / proc_w
            norm_cy = cy / proc_h

            if norm_cy < 0.12 or norm_cy > 0.90:
                continue

            roi_sat = sat[by:by + bh, bx:bx + bw]
            roi_grad = grad[by:by + bh, bx:bx + bw]
            fill_ratio = cv2.contourArea(cnt) / float(max(area, 1))

            color_score = float(np.mean(roi_sat)) / 255.0
            texture_score = float(np.mean(roi_grad)) / 80.0
            center_score = 1.0 - min(1.0, ((norm_cx - 0.5) ** 2 + (norm_cy - 0.5) ** 2) ** 0.5 * 2.2)
            size_score = min(area_ratio / 0.55, 1.0)
            rect_score = min(fill_ratio, 1.0)

            score = (
                0.28 * color_score +
                0.24 * min(texture_score, 1.2) +
                0.16 * center_score +
                0.22 * size_score +
                0.10 * rect_score
            )

            if score > best_score:
                best_score = score
                best = (bx, by, bw, bh)

        if best is None:
            x = int(W * 0.07)
            y = int(H * 0.15)
            w = int(W * 0.86)
            h = int(H * 0.70)
        else:
            bx, by, bw, bh = best
            x = int(round(bx / scale))
            y = int(round(by / scale))
            w = int(round(bw / scale))
            h = int(round(bh / scale))

        x = max(0, min(W - 1, x))
        y = max(0, min(H - 1, y))
        w = max(1, min(W - x, w))
        h = max(1, min(H - y, h))

        x, y, w, h = cls.scan_vertical_photo_bounds(img, x, y, w, h)
        x, y, w, h = cls.scan_horizontal_photo_bounds(img, x, y, w, h)

        x = max(0, min(W - 1, x))
        y = max(0, min(H - 1, y))
        w = max(1, min(W - x, w))
        h = max(1, min(H - y, h))
        return x, y, w, h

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
