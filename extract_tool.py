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
        fmt_box = ttk.Combobox(row3, textvariable=self.format_var, values=FORMAT_OPTIONS, state="readonly", width=26)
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
        threading.Thread(target=self._process_clipboard_worker, args=(pil_img, is_auto), daemon=True).start()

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
        files = filedialog.askopenfilenames(filetypes=[("Images", "*.png *.jpg *.jpeg *.bmp *.webp")])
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
    def longest_true_run(arr, bridge_gap=2, anchor=None):
        n = len(arr)
        if n == 0:
            return 0, 0
        bridged = arr.astype(bool).copy()
        i = 0
        while i < n:
            if not bridged[i]:
                s = i
                while i < n and not bridged[i]:
                    i += 1
                if s > 0 and i < n and (i - s) <= bridge_gap:
                    bridged[s:i] = True
            else:
                i += 1

        runs = []
        i = 0
        while i < n:
            if bridged[i]:
                s = i
                while i < n and bridged[i]:
                    i += 1
                runs.append((s, i))
            else:
                i += 1
        if not runs:
            return 0, 0
        if anchor is not None:
            candidates = [r for r in runs if r[0] <= anchor < r[1]]
            if candidates:
                return max(candidates, key=lambda r: r[1] - r[0])
        return max(runs, key=lambda r: r[1] - r[0])

    @classmethod
    def extract_white_card_full(cls, img):
        H, W = img.shape[:2]
        proc_w = 640
        scale = proc_w / float(W)
        proc_h = max(1, int(round(H * scale)))
        small = cv2.resize(img, (proc_w, proc_h), interpolation=cv2.INTER_AREA)

        hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
        sat = hsv[:, :, 1].astype(np.float32)
        val = hsv[:, :, 2].astype(np.float32)

        gray_s = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).astype(np.float32)
        grad_s = np.hypot(
            cv2.Sobel(gray_s, cv2.CV_32F, 1, 0, ksize=3),
            cv2.Sobel(gray_s, cv2.CV_32F, 0, 1, ksize=3)
        )

        pure_white = (val >= 244.0) & (sat <= 12.0)
        cy1, cy2 = int(proc_h * 0.15), int(proc_h * 0.85)
        cx1, cx2 = int(proc_w * 0.12), int(proc_w * 0.88)
        if cy2 <= cy1 or cx2 <= cx1:
            return None

        if float(pure_white[cy1:cy2, cx1:cx2].mean()) < 0.24:
            return None

        strong = (sat > 22.0) | (val < 100.0)
        strong_u8 = strong.astype(np.uint8) * 255
        s_open = cv2.morphologyEx(
            strong_u8, cv2.MORPH_OPEN,
            cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
        )
        s_close = cv2.morphologyEx(
            s_open, cv2.MORPH_CLOSE,
            cv2.getStructuringElement(cv2.MORPH_RECT, (15, 15))
        )
        contours, _ = cv2.findContours(s_close, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        total_area = float(proc_w * proc_h)
        best, best_score = None, -1.0
        for cnt in contours:
            bx, by, bw, bh = cv2.boundingRect(cnt)
            ratio = (bw * bh) / total_area
            if ratio < 0.03 or bw < proc_w * 0.22 or bh < proc_h * 0.15:
                continue
            color_ratio = float((sat[by:by + bh, bx:bx + bw] > 25.0).mean())
            if color_ratio < 0.03:
                continue
            cx = (bx + bw / 2.0) / proc_w
            cy = (by + bh / 2.0) / proc_h
            score = ratio * (1.0 + color_ratio) - (abs(cx - 0.5) + abs(cy - 0.5)) * 0.5
            if score > best_score:
                best_score, best = score, (bx, by, bw, bh)
        if best is None:
            return None

        bx, by, bw, bh = best
        bx1, by1, bx2, by2 = int(bx), int(by), int(bx + bw), int(by + bh)

        # 插画卡片内部必须有大量平坦纯白，真实照片达不到该比例
        flat_white = (val >= 246.0) & (sat <= 8.0) & (grad_s <= 8.0)
        if float(flat_white[by1:by2, bx1:bx2].mean()) < 0.26:
            return None
        if float(pure_white[by1:by2, bx1:bx2].mean()) < 0.30:
            return None

        dark_pix = (val < 185.0)
        content_pix = (sat > 18.0) | (val < 155.0)

        scan_x1 = max(0, bx1 + int(bw * 0.05))
        scan_x2 = min(proc_w, bx2 - int(bw * 0.05))
        if scan_x2 <= scan_x1:
            scan_x1, scan_x2 = bx1, bx2

        # 向上追深色导管
        top_p, gap = by1, 0
        max_up = max(0, by1 - int(proc_h * 0.22))
        for r in range(by1 - 1, max_up - 1, -1):
            if pure_white[r, scan_x1:scan_x2].mean() > 0.78:
                gap += 1
                if gap >= 2:
                    break
                continue
            if dark_pix[r, scan_x1:scan_x2].mean() > 0.0015:
                top_p, gap = r, 0
            else:
                gap += 1
                if gap >= 3:
                    break

        # 向下找彩色/深色底座，排斥灰字
        bottom_p, gap = by2, 0
        max_down = min(proc_h - 1, by2 + int(proc_h * 0.12))
        sb_x1, sb_x2 = max(0, bx1), min(proc_w, bx2)
        if sb_x2 <= sb_x1:
            sb_x1, sb_x2 = scan_x1, scan_x2

        strong_bottom_pix = (sat > 15.0) | (val < 115.0)
        gray_text_pix = (sat <= 8.0) & (val >= 110.0) & (val <= 225.0)
        for r in range(by2 + 1, max_down + 1):
            if pure_white[r, sb_x1:sb_x2].mean() > 0.78:
                break
            row_sb = strong_bottom_pix[r, sb_x1:sb_x2].mean()
            row_gray = gray_text_pix[r, sb_x1:sb_x2].mean()
            if row_gray > 0.004 and row_sb < 0.01:
                break
            if row_sb > 0.002:
                bottom_p, gap = r + 1, 0
            else:
                gap += 1
                if gap >= 2:
                    break

        v1 = max(0, min(proc_h - 1, top_p + int((bottom_p - top_p) * 0.05)))
        v2 = max(v1 + 1, min(proc_h, bottom_p - int((bottom_p - top_p) * 0.05)))
        if v2 <= v1:
            v1, v2 = max(0, top_p), min(proc_h, bottom_p)

        left_p, gap = bx1, 0
        max_left = max(0, bx1 - int(proc_w * 0.20))
        for c in range(bx1 - 1, max_left - 1, -1):
            if content_pix[v1:v2, c].mean() > 0.002:
                left_p, gap = c, 0
            else:
                gap += 1
                if gap >= 5:
                    break

        right_p, gap = bx2, 0
        max_right = min(proc_w - 1, bx2 + int(proc_w * 0.20))
        for c in range(bx2, max_right + 1):
            if content_pix[v1:v2, c].mean() > 0.002:
                right_p, gap = c + 1, 0
            else:
                gap += 1
                if gap >= 5:
                    break

        if right_p - left_p > 30:
            tx1 = left_p + int((right_p - left_p) * 0.35)
            tx2 = right_p - max(2, int((right_p - left_p) * 0.03))
            if tx2 > tx1 + 2:
                for _ in range(max(6, int(proc_h * 0.035))):
                    if bottom_p <= top_p + int(proc_h * 0.15):
                        break
                    r = bottom_p - 1
                    rsat, rval = sat[r, tx1:tx2], val[r, tx1:tx2]
                    rwhite = float(pure_white[r, tx1:tx2].mean())
                    rgray = float(((rsat <= 10.0) & (rval >= 95.0) & (rval <= 225.0)).mean())
                    rcol = float((rsat > 15.0).mean())
                    if rwhite > 0.80 or (rgray > 0.008 and rcol < 0.02):
                        bottom_p -= 1
                    else:
                        break

        pad_x_max = int(proc_w * 0.015)
        pad_y_max_top = int(proc_h * 0.015)
        pad_y_max_bottom = int(proc_h * 0.005)
        pure_white_strict = (val >= 244.0) & (sat <= 8.0)

        add_l = add_r = add_t = add_b = 0
        for c in range(left_p - 1, max(-1, left_p - 1 - pad_x_max), -1):
            if c >= 0 and pure_white_strict[v1:v2, c].mean() > 0.92:
                add_l += 1
            else:
                break
        for c in range(right_p, min(proc_w, right_p + pad_x_max)):
            if pure_white_strict[v1:v2, c].mean() > 0.92:
                add_r += 1
            else:
                break
        for r in range(top_p - 1, max(-1, top_p - 1 - pad_y_max_top), -1):
            if r >= 0 and pure_white_strict[r, scan_x1:scan_x2].mean() > 0.92:
                add_t += 1
            else:
                break
        for r in range(bottom_p, min(proc_h, bottom_p + pad_y_max_bottom)):
            if pure_white_strict[r, sb_x1:sb_x2].mean() > 0.95:
                add_b += 1
            else:
                break

        left_p = max(0, left_p - add_l)
        right_p = min(proc_w, right_p + add_r)
        top_p = max(0, top_p - add_t)
        bottom_p = min(proc_h, bottom_p + add_b)
        if right_p - left_p < proc_w * 0.20 or bottom_p - top_p < proc_h * 0.15:
            return None

        inv = 1.0 / scale
        x1, x2 = int(round(left_p * inv)), int(round(right_p * inv))
        y1, y2 = int(round(top_p * inv)), int(round(bottom_p * inv))
        x1 = max(0, min(W - 2, x1))
        x2 = max(x1 + 2, min(W, x2))
        y1 = max(0, min(H - 2, y1))
        y2 = max(y1 + 2, min(H, y2))

        ix = max(2, int(W * 0.002))
        iyt = max(2, int(H * 0.002))
        iyb = max(3, int(H * 0.0025))
        x1 = min(max(0, x1 + ix), W - 2)
        y1 = min(max(0, y1 + iyt), H - 2)
        x2 = max(x1 + 2, min(W, x2 - ix))
        y2 = max(y1 + 2, min(H, y2 - iyb))
        return x1, y1, max(1, x2 - x1), max(1, y2 - y1)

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

        ly1, ly2 = int(proc_h * 0.25), int(proc_h * 0.75)
        if ly2 <= ly1:
            ly1, ly2 = int(proc_h * 0.10), int(proc_h * 0.90)
        sw = max(4, int(proc_w * 0.018))
        margin_pixels = np.concatenate([
            small[ly1:ly2, :sw].reshape(-1, 3),
            small[ly1:ly2, -sw:].reshape(-1, 3),
        ], axis=0).astype(np.float32)
        mask_bgr = np.median(margin_pixels, axis=0).astype(np.float32)
        mask_val = float(mask_bgr.mean())
        mask_sat = float(cv2.cvtColor(np.uint8([[mask_bgr]]), cv2.COLOR_BGR2HSV)[0, 0, 1])
        mask_blue = float(mask_bgr[0] - mask_bgr[2])

        # 新版白底/浅白查看器
        if mask_val > 232.0 and mask_sat < 26.0:
            white_card = cls.extract_white_card_full(img)
            if white_card is not None:
                return white_card

            small_f = small.astype(np.float32)
            diff_bg = np.abs(small_f - mask_bgr[None, None, :]).mean(axis=2)
            B, R = small_f[:, :, 0], small_f[:, :, 2]

            canvas_pix = (
                ((diff_bg < 20.0) & (sat <= 15.0) & (grad <= 13.0)) |
                ((val >= 235.0) & (sat <= 15.0) & (grad <= 13.0))
            )
            fg = (~canvas_pix).astype(np.float32)

            cy1, cy2 = int(proc_h * 0.22), int(proc_h * 0.78)
            cx1, cx2 = int(proc_w * 0.20), int(proc_w * 0.80)
            if cy2 <= cy1:
                cy1, cy2 = 0, proc_h
            if cx2 <= cx1:
                cx1, cx2 = 0, proc_w

            center_color = float((sat[cy1:cy2, cx1:cx2] > 25.0).mean())
            center_canvas = float(canvas_pix[cy1:cy2, cx1:cx2].mean())
            center_dark = float((val[cy1:cy2, cx1:cx2] < 170.0).mean())
            is_true_doc = (center_color < 0.025) and (center_canvas > 0.55) and (center_dark < 0.12)

            if is_true_doc:
                k_open = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
                text_u8 = cv2.morphologyEx(fg.astype(np.uint8) * 255, cv2.MORPH_OPEN, k_open)
                idxs_y = np.where(text_u8.sum(axis=1) > 255 * 2)[0]
                idxs_x = np.where(text_u8.sum(axis=0) > 255 * 2)[0]
                if len(idxs_y) > 0 and len(idxs_x) > 0:
                    pad_y = int(proc_h * 0.06)
                    pad_x = int(proc_w * 0.05)
                    y_top_p = max(0, int(idxs_y[0]) - pad_y)
                    y_bottom_p = min(proc_h, int(idxs_y[-1]) + pad_y + 1)
                    x_left_p = max(0, int(idxs_x[0]) - pad_x)
                    x_right_p = min(proc_w, int(idxs_x[-1]) + pad_x + 1)
                else:
                    x_left_p, x_right_p = int(proc_w * 0.08), int(proc_w * 0.92)
                    y_top_p, y_bottom_p = cy1, cy2
            else:
                # 满幅照片：中段高度带找左右边界（保持已正常的左右效果）
                my1, my2 = int(proc_h * 0.28), int(proc_h * 0.68)
                if my2 <= my1:
                    my1, my2 = 0, proc_h

                col_fg = fg[my1:my2, :].mean(axis=0)
                col_fg_s = np.convolve(col_fg, np.ones(3, dtype=np.float32) / 3.0, mode="same")

                left_min = max(1, int(proc_w * 0.005))
                left_max = max(left_min + 1, int(proc_w * 0.25))
                x_left_p = int(proc_w * 0.04)
                for c in range(left_min, left_max):
                    if col_fg_s[c] > 0.22:
                        x_left_p = c
                        break

                right_min = min(proc_w - 3, int(proc_w * 0.75))
                right_max = min(proc_w - 2, int(proc_w * 0.995))
                x_right_p = int(proc_w * 0.96)
                for c in range(right_max, right_min, -1):
                    if col_fg_s[c] > 0.22:
                        x_right_p = c + 1
                        break

                if x_right_p - x_left_p < proc_w * 0.35:
                    col_gx = gx[my1:my2, :].mean(axis=0)
                    col_gx_s = np.convolve(col_gx, np.ones(3, dtype=np.float32) / 3.0, mode="same")
                    left_min, left_max = max(2, int(proc_w * 0.015)), max(3, int(proc_w * 0.25))
                    right_min, right_max = min(proc_w - 3, int(proc_w * 0.75)), min(proc_w - 2, int(proc_w * 0.985))
                    x_left_p = left_min + int(np.argmax(col_gx_s[left_min:left_max]))
                    x_right_p = right_min + int(np.argmax(col_gx_s[right_min:right_max]))

                x_left_p = max(0, min(proc_w - 1, int(x_left_p)))
                x_right_p = max(x_left_p + 2, min(proc_w, int(x_right_p)))

                # 左右小范围梯度吸附（±6px），保持两侧内容完整
                col_gx_core = gx[my1:my2, :].mean(axis=0)
                s_l1 = max(0, x_left_p - 6)
                s_l2 = min(proc_w, x_left_p + 7)
                if s_l2 > s_l1:
                    pk = s_l1 + int(np.argmax(col_gx_core[s_l1:s_l2]))
                    if abs(pk - x_left_p) <= 6:
                        x_left_p = min(proc_w - 2, pk + 1)

                s_r1 = max(0, x_right_p - 7)
                s_r2 = min(proc_w, x_right_p + 6)
                if s_r2 > s_r1:
                    pk = s_r1 + int(np.argmax(col_gx_core[s_r1:s_r2]))
                    if abs(pk - x_right_p) <= 6:
                        x_right_p = max(x_left_p + 2, pk - 1)

                # 只内缩 2px
                x_left_p = min(proc_w - 2, x_left_p + 2)
                x_right_p = max(x_left_p + 2, x_right_p - 2)

                span_w = max(1, x_right_p - x_left_p)
                # 主图左右外侧条带：淡化预览比主图窄，所以在主图外侧条带处必然是白色画布
                ss1 = x_left_p + max(2, int(span_w * 0.025))
                ss2 = max(ss1 + 2, x_left_p + int(span_w * 0.10))
                ss3 = min(x_right_p - 2, x_right_p - int(span_w * 0.10))
                ss4 = max(ss3 + 2, x_right_p - max(2, int(span_w * 0.025)))
                ss2, ss3 = min(ss2, x_right_p), max(ss3, x_left_p)

                in_x1 = x_left_p + int(span_w * 0.12)
                in_x2 = x_right_p - int(span_w * 0.12)
                if in_x2 <= in_x1:
                    in_x1, in_x2 = x_left_p, x_right_p

                left_fg = fg[:, ss1:ss2].mean(axis=1)
                right_fg = fg[:, ss3:ss4].mean(axis=1)
                both_side_bg = (left_fg < 0.26) & (right_fg < 0.26)

                strict_canvas = (
                    ((diff_bg < 16.0) & (sat <= 12.0) & (grad <= 10.0)) |
                    ((val >= 242.0) & (sat <= 10.0) & (grad <= 10.0))
                )
                left_c = strict_canvas[:, ss1:ss2].mean(axis=1)
                right_c = strict_canvas[:, ss3:ss4].mean(axis=1)
                both_strict = (left_c > 0.62) & (right_c > 0.62)

                # 关键：上下停止只认“左右外侧同时变成白画布”
                # 不再用整行变亮/对比度下降判断，避免把主图内亮棚顶、雪地、白箱子误切
                is_stop_row = both_side_bg | both_strict

                # 锚点放在主照片中段内容最丰富的位置
                ay1, ay2 = int(proc_h * 0.35), int(proc_h * 0.65)
                if ay2 <= ay1:
                    ay1, ay2 = 0, proc_h
                core_dark = (val[:, in_x1:in_x2] < 115.0).mean(axis=1)
                core_grad = (grad[:, in_x1:in_x2] > 28.0).mean(axis=1)
                core_color = (sat[:, in_x1:in_x2] > 30.0).mean(axis=1)
                core_fg = fg[:, in_x1:in_x2].mean(axis=1)
                photo_score = core_dark * 1.5 + core_grad * 1.0 + core_color * 1.0 + core_fg * 0.5
                anchor = ay1 + int(np.argmax(photo_score[ay1:ay2]))

                # 向上扫描：连续 2 行双侧画布即停
                need = 2
                y_top_p = 0
                run = 0
                found_up = False
                for idx in range(anchor, -1, -1):
                    if is_stop_row[idx]:
                        run += 1
                        if run >= need:
                            y_top_p = idx + run
                            found_up = True
                            break
                    else:
                        run = 0
                if not found_up:
                    y_top_p = 0

                # 向下扫描：连续 2 行双侧画布即停
                y_bottom_p = proc_h
                run = 0
                found_down = False
                for idx in range(anchor, proc_h):
                    if is_stop_row[idx]:
                        run += 1
                        if run >= need:
                            y_bottom_p = idx - (run - 1)
                            found_down = True
                            break
                    else:
                        run = 0
                if not found_down:
                    y_bottom_p = proc_h

                # 修剪最边缘可能残留的 1~2 行双侧浅背景/阴影
                while y_top_p < y_bottom_p - 10 and (left_fg[y_top_p] < 0.32 and right_fg[y_top_p] < 0.32):
                    y_top_p += 1
                while y_bottom_p > y_top_p + 10 and (left_fg[y_bottom_p - 1] < 0.32 and right_fg[y_bottom_p - 1] < 0.32):
                    y_bottom_p -= 1

            x1 = max(0, min(W - 1, int(round(x_left_p / scale))))
            x2 = max(x1 + 1, min(W, int(round(x_right_p / scale))))
            y1 = max(0, min(H - 1, int(round(y_top_p / scale))))
            y2 = max(y1 + 1, min(H, int(round(y_bottom_p / scale))))

            # 全分辨率精修：仅做小范围边界微调，绝不按亮度/对比度向内剥主图内容
            full_gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
            full_gx = np.abs(cv2.Sobel(full_gray, cv2.CV_32F, 1, 0, ksize=3))
            full_gy = np.abs(cv2.Sobel(full_gray, cv2.CV_32F, 0, 1, ksize=3))

            hy1 = max(0, y1 + int((y2 - y1) * 0.15))
            hy2 = min(H, y2 - int((y2 - y1) * 0.15))
            if hy2 <= hy1:
                hy1, hy2 = y1, y2

            sx1, sx2 = max(0, x1 - 3), min(W, x1 + 4)
            if sx2 > sx1 and hy2 > hy1:
                prof = full_gx[hy1:hy2, sx1:sx2].mean(axis=0)
                if prof.max() > 6.0:
                    peak_x1 = sx1 + int(np.argmax(prof))
                    if abs(peak_x1 - x1) <= 3:
                        x1 = min(W - 2, peak_x1 + 1)

            sx1, sx2 = max(0, x2 - 4), min(W, x2 + 3)
            if sx2 > sx1 and hy2 > hy1:
                prof = full_gx[hy1:hy2, sx1:sx2].mean(axis=0)
                if prof.max() > 6.0:
                    peak_x2 = sx1 + int(np.argmax(prof))
                    if abs(peak_x2 - x2) <= 3:
                        x2 = max(x1 + 2, peak_x2 - 1)

            wx1 = max(0, x1 + int((x2 - x1) * 0.12))
            wx2 = min(W, x2 - int((x2 - x1) * 0.12))
            if wx2 <= wx1:
                wx1, wx2 = x1, x2

            # 顶部/底部只做 ±2px 梯度微调
            sy1, sy2 = max(0, y1 - 2), min(H, y1 + 3)
            if sy2 > sy1 and wx2 > wx1:
                prof = full_gy[sy1:sy2, wx1:wx2].mean(axis=1)
                if prof.max() > 6.0:
                    peak_y1 = sy1 + int(np.argmax(prof))
                    if abs(peak_y1 - y1) <= 2:
                        y1 = max(0, min(H - 2, peak_y1 + 1))

            sy1, sy2 = max(0, y2 - 3), min(H, y2 + 2)
            if sy2 > sy1 and wx2 > wx1:
                prof = full_gy[sy1:sy2, wx1:wx2].mean(axis=1)
                if prof.max() > 6.0:
                    peak_y2 = sy1 + int(np.argmax(prof))
                    if abs(peak_y2 - y2) <= 2:
                        y2 = max(y1 + 2, min(H, peak_y2 - 1))

            # 最终仅内缩 2px 去圆角/抗锯齿毛边
            inset_x = max(2, int(W * 0.0015))
            inset_y = max(2, int(H * 0.0015))
            x1 = min(max(0, x1 + inset_x), W - 2)
            y1 = min(max(0, y1 + inset_y), H - 2)
            x2 = max(x1 + 2, min(W, x2 - inset_x))
            y2 = max(y1 + 2, min(H, y2 - inset_y))

            return x1, y1, max(1, min(W - x1, x2 - x1)), max(1, min(H - y1, y2 - y1))

        # 旧版灰色遮罩样式（保持原逻辑不变）
        y_band1, y_band2 = int(proc_h * 0.18), int(proc_h * 0.82)
        if y_band2 <= y_band1:
            y_band1, y_band2 = int(proc_h * 0.10), int(proc_h * 0.90)

        col_gx = gx[y_band1:y_band2, :].mean(axis=0)
        k_col = np.ones(5, dtype=np.float32) / 5.0
        col_gx_s = np.convolve(col_gx, k_col, mode="same")

        left_min, left_max = max(2, int(proc_w * 0.015)), max(3, int(proc_w * 0.22))
        right_min, right_max = min(proc_w - 3, int(proc_w * 0.78)), min(proc_w - 2, int(proc_w * 0.985))

        x_left_p = left_min + int(np.argmax(col_gx_s[left_min:left_max])) if left_max > left_min else int(proc_w * 0.06)
        x_right_p = right_min + int(np.argmax(col_gx_s[right_min:right_max])) if right_max > right_min else int(proc_w * 0.94)
        if x_right_p - x_left_p < proc_w * 0.35:
            x_left_p, x_right_p = int(proc_w * 0.06), int(proc_w * 0.94)

        cy1, cy2 = int(proc_h * 0.20), int(proc_h * 0.80)
        cx1, cx2 = int(proc_w * 0.20), int(proc_w * 0.80)
        if cy2 <= cy1:
            cy1, cy2 = 0, proc_h
        if cx2 <= cx1:
            cx1, cx2 = 0, proc_w

        center_white = float(((val[cy1:cy2, cx1:cx2] >= 230) & (sat[cy1:cy2, cx1:cx2] <= 28)).mean())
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
                left, right = int(proc_w * 0.05), int(proc_w * 0.95)

            inner_x1, inner_x2 = max(0, left + 3), min(proc_w, right - 3)
            if inner_x2 <= inner_x1:
                inner_x1, inner_x2 = left, right
            ew = max(4, int((inner_x2 - inner_x1) * 0.12))
            le_val, re_val = val[:, inner_x1:inner_x1 + ew], val[:, inner_x2 - ew:inner_x2]
            le_sat, re_sat = sat[:, inner_x1:inner_x1 + ew], sat[:, inner_x2 - ew:inner_x2]
            edge_white = (
                ((le_val >= 230) & (le_sat <= 30)).mean(axis=1) +
                ((re_val >= 230) & (re_sat <= 30)).mean(axis=1)
            ) * 0.5
            row_white = white_mask[:, inner_x1:inner_x2].mean(axis=1)
            is_bg_row = ~((edge_white > 0.32) | (row_white > 0.65))

            cym, need = proc_h // 2, 4
            top_p, run, found_up = 0, 0, False
            for idx in range(cym, -1, -1):
                if is_bg_row[idx]:
                    run += 1
                    if run >= need:
                        top_p, found_up = idx + run, True
                        break
                else:
                    run = 0
            if not found_up:
                top_p = 0

            bottom_p, run, found_down = proc_h, 0, False
            for idx in range(cym, proc_h):
                if is_bg_row[idx]:
                    run += 1
                    if run >= need:
                        bottom_p, found_down = idx - run + 1, True
                        break
                else:
                    run = 0
            if not found_down:
                bottom_p = proc_h

            x_left_p, x_right_p, y_top_p, y_bottom_p = left, right, top_p, bottom_p
        else:
            inner_x1, inner_x2 = max(0, x_left_p + 3), min(proc_w, x_right_p - 3)
            if inner_x2 <= inner_x1:
                inner_x1, inner_x2 = x_left_p, x_right_p
            val_roi, sat_roi, grad_roi = val[:, inner_x1:inner_x2], sat[:, inner_x1:inner_x2], grad[:, inner_x1:inner_x2]
            row_slice = small[:, inner_x1:inner_x2, :]
            row_med = np.median(row_slice, axis=1).astype(np.float32)
            dist_per_ch = np.abs(row_med - mask_bgr[None, :]).mean(axis=1)
            blue_shift = (row_med[:, 0] - row_med[:, 2]) - mask_blue

            row_white_ratio = ((val_roi >= 242) & (sat_roi < 25)).mean(axis=1)
            row_dark_ratio = (val_roi < 115).mean(axis=1)
            row_color_ratio = (sat_roi > 45).mean(axis=1)
            row_blue_ratio = ((row_slice[:, :, 0] - row_slice[:, :, 2]) > 8).mean(axis=1)
            row_strong_grad = (grad_roi > 35).mean(axis=1)
            row_grad = grad_roi.mean(axis=1)
            ui_pill_ratio = (((val_roi >= 242) & (sat_roi < 20) & (grad_roi < 15)).mean(axis=1))
            row_sat_med, row_val_med = np.median(sat_roi, axis=1), np.median(val_roi, axis=1)

            toolbar_like = (
                (ui_pill_ratio > 0.22) & (row_sat_med < 24) & (row_val_med > 188)
            ) | (
                (row_white_ratio > 0.50) & (row_strong_grad < 0.04) & (row_dark_ratio < 0.015) & (row_color_ratio < 0.025)
            ) | (
                (dist_per_ch < 20.0) & (row_sat_med < 26) & (row_val_med > 175)
            )

            top_photo_content = (
                (row_dark_ratio > 0.025) | (row_color_ratio > 0.035) | (row_blue_ratio > 0.25) |
                (row_strong_grad > 0.045) | (dist_per_ch > 19.0) | (np.abs(blue_shift) > 5.5)
            )
            bottom_photo_content = (
                (row_dark_ratio > 0.03) | (row_color_ratio > 0.04) | (row_blue_ratio > 0.30) |
                (row_strong_grad > 0.06) | (dist_per_ch > 22.0) | (np.abs(blue_shift) > 6.5) |
                ((row_white_ratio > 0.45) & (row_strong_grad > 0.02) & (~toolbar_like))
            )
            is_bg_top = (~top_photo_content) & ((dist_per_ch < 16.0) | (row_grad < 10.0))
            is_bg_bottom = ((~bottom_photo_content) & ((dist_per_ch < 18.0) | (row_grad < 12.0))) | toolbar_like

            cym, need = proc_h // 2, 4
            y_top_p, run, found_up = 0, 0, False
            for idx in range(cym, -1, -1):
                if is_bg_top[idx]:
                    run += 1
                    if run >= need:
                        y_top_p, found_up = idx + run, True
                        break
                else:
                    run = 0
            if not found_up:
                y_top_p = 0

            y_bottom_p, run, found_down = proc_h, 0, False
            for idx in range(cym, proc_h):
                if is_bg_bottom[idx]:
                    run += 1
                    if run >= need:
                        y_bottom_p, found_down = idx - run + 1, True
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

        x1 = max(0, min(W - 1, int(round(x_left_p / scale))))
        x2 = max(x1 + 1, min(W, int(round(x_right_p / scale))))
        y1 = max(0, min(H - 1, int(round(y_top_p / scale))))
        y2 = max(y1 + 1, min(H, int(round(y_bottom_p / scale))))

        full_gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
        full_gx = np.abs(cv2.Sobel(full_gray, cv2.CV_32F, 1, 0, ksize=3))
        full_gy = np.abs(cv2.Sobel(full_gray, cv2.CV_32F, 0, 1, ksize=3))

        hy1, hy2 = max(0, y1 + int((y2 - y1) * 0.15)), min(H, y2 - int((y2 - y1) * 0.15))
        if hy2 <= hy1:
            hy1, hy2 = y1, y2

        sx1, sx2 = max(0, x1 - 12), min(W, x1 + 13)
        if sx2 > sx1 and hy2 > hy1:
            prof = full_gx[hy1:hy2, sx1:sx2].mean(axis=0)
            if prof.max() > 7.0:
                x1 = min(W - 2, sx1 + int(np.argmax(prof)) + 1)

        sx1, sx2 = max(0, x2 - 12), min(W, x2 + 13)
        if sx2 > sx1 and hy2 > hy1:
            prof = full_gx[hy1:hy2, sx1:sx2].mean(axis=0)
            if prof.max() > 7.0:
                x2 = max(x1 + 2, sx1 + int(np.argmax(prof)) - 1)

        wx1, wx2 = max(0, x1 + int((x2 - x1) * 0.10)), min(W, x2 - int((x2 - x1) * 0.10))
        if wx2 <= wx1:
            wx1, wx2 = x1, x2

        sy1, sy2 = max(0, y1 - 10), min(H, y1 + 11)
        if sy2 > sy1 and wx2 > wx1:
            prof = full_gy[sy1:sy2, wx1:wx2].mean(axis=1)
            if prof.max() > 8.0:
                y1 = min(H - 2, sy1 + int(np.argmax(prof)) + 1)

        sy1, sy2 = max(0, y2 - 10), min(H, y2 + 11)
        if sy2 > sy1 and wx2 > wx1:
            prof = full_gy[sy1:sy2, wx1:wx2].mean(axis=1)
            if prof.max() > 8.0:
                y2 = max(y1 + 2, sy1 + int(np.argmax(prof)) - 1)

        inset = 1 if min(W, H) < 1200 else 2
        x1 = min(max(0, x1 + inset), W - 2)
        y1 = min(max(0, y1 + inset), H - 2)
        x2 = max(x1 + 2, min(W, x2 - inset))
        y2 = max(y1 + 2, min(H, y2 - inset))

        return x1, y1, max(1, min(W - x1, x2 - x1)), max(1, min(H - y1, y2 - y1))

        # 旧版灰色遮罩样式（保持原逻辑不变）
        y_band1, y_band2 = int(proc_h * 0.18), int(proc_h * 0.82)
        if y_band2 <= y_band1:
            y_band1, y_band2 = int(proc_h * 0.10), int(proc_h * 0.90)

        col_gx = gx[y_band1:y_band2, :].mean(axis=0)
        k_col = np.ones(5, dtype=np.float32) / 5.0
        col_gx_s = np.convolve(col_gx, k_col, mode="same")

        left_min, left_max = max(2, int(proc_w * 0.015)), max(3, int(proc_w * 0.22))
        right_min, right_max = min(proc_w - 3, int(proc_w * 0.78)), min(proc_w - 2, int(proc_w * 0.985))

        x_left_p = left_min + int(np.argmax(col_gx_s[left_min:left_max])) if left_max > left_min else int(proc_w * 0.06)
        x_right_p = right_min + int(np.argmax(col_gx_s[right_min:right_max])) if right_max > right_min else int(proc_w * 0.94)
        if x_right_p - x_left_p < proc_w * 0.35:
            x_left_p, x_right_p = int(proc_w * 0.06), int(proc_w * 0.94)

        cy1, cy2 = int(proc_h * 0.20), int(proc_h * 0.80)
        cx1, cx2 = int(proc_w * 0.20), int(proc_w * 0.80)
        if cy2 <= cy1:
            cy1, cy2 = 0, proc_h
        if cx2 <= cx1:
            cx1, cx2 = 0, proc_w

        center_white = float(((val[cy1:cy2, cx1:cx2] >= 230) & (sat[cy1:cy2, cx1:cx2] <= 28)).mean())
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
                left, right = int(proc_w * 0.05), int(proc_w * 0.95)

            inner_x1, inner_x2 = max(0, left + 3), min(proc_w, right - 3)
            if inner_x2 <= inner_x1:
                inner_x1, inner_x2 = left, right
            ew = max(4, int((inner_x2 - inner_x1) * 0.12))
            le_val, re_val = val[:, inner_x1:inner_x1 + ew], val[:, inner_x2 - ew:inner_x2]
            le_sat, re_sat = sat[:, inner_x1:inner_x1 + ew], sat[:, inner_x2 - ew:inner_x2]
            edge_white = (
                ((le_val >= 230) & (le_sat <= 30)).mean(axis=1) +
                ((re_val >= 230) & (re_sat <= 30)).mean(axis=1)
            ) * 0.5
            row_white = white_mask[:, inner_x1:inner_x2].mean(axis=1)
            is_bg_row = ~((edge_white > 0.32) | (row_white > 0.65))

            cym, need = proc_h // 2, 4
            top_p, run, found_up = 0, 0, False
            for idx in range(cym, -1, -1):
                if is_bg_row[idx]:
                    run += 1
                    if run >= need:
                        top_p, found_up = idx + run, True
                        break
                else:
                    run = 0
            if not found_up:
                top_p = 0

            bottom_p, run, found_down = proc_h, 0, False
            for idx in range(cym, proc_h):
                if is_bg_row[idx]:
                    run += 1
                    if run >= need:
                        bottom_p, found_down = idx - run + 1, True
                        break
                else:
                    run = 0
            if not found_down:
                bottom_p = proc_h

            x_left_p, x_right_p, y_top_p, y_bottom_p = left, right, top_p, bottom_p
        else:
            inner_x1, inner_x2 = max(0, x_left_p + 3), min(proc_w, x_right_p - 3)
            if inner_x2 <= inner_x1:
                inner_x1, inner_x2 = x_left_p, x_right_p
            val_roi, sat_roi, grad_roi = val[:, inner_x1:inner_x2], sat[:, inner_x1:inner_x2], grad[:, inner_x1:inner_x2]
            row_slice = small[:, inner_x1:inner_x2, :]
            row_med = np.median(row_slice, axis=1).astype(np.float32)
            dist_per_ch = np.abs(row_med - mask_bgr[None, :]).mean(axis=1)
            blue_shift = (row_med[:, 0] - row_med[:, 2]) - mask_blue

            row_white_ratio = ((val_roi >= 242) & (sat_roi < 25)).mean(axis=1)
            row_dark_ratio = (val_roi < 115).mean(axis=1)
            row_color_ratio = (sat_roi > 45).mean(axis=1)
            row_blue_ratio = ((row_slice[:, :, 0] - row_slice[:, :, 2]) > 8).mean(axis=1)
            row_strong_grad = (grad_roi > 35).mean(axis=1)
            row_grad = grad_roi.mean(axis=1)
            ui_pill_ratio = (((val_roi >= 242) & (sat_roi < 20) & (grad_roi < 15)).mean(axis=1))
            row_sat_med, row_val_med = np.median(sat_roi, axis=1), np.median(val_roi, axis=1)

            toolbar_like = (
                (ui_pill_ratio > 0.22) & (row_sat_med < 24) & (row_val_med > 188)
            ) | (
                (row_white_ratio > 0.50) & (row_strong_grad < 0.04) & (row_dark_ratio < 0.015) & (row_color_ratio < 0.025)
            ) | (
                (dist_per_ch < 20.0) & (row_sat_med < 26) & (row_val_med > 175)
            )

            top_photo_content = (
                (row_dark_ratio > 0.025) | (row_color_ratio > 0.035) | (row_blue_ratio > 0.25) |
                (row_strong_grad > 0.045) | (dist_per_ch > 19.0) | (np.abs(blue_shift) > 5.5)
            )
            bottom_photo_content = (
                (row_dark_ratio > 0.03) | (row_color_ratio > 0.04) | (row_blue_ratio > 0.30) |
                (row_strong_grad > 0.06) | (dist_per_ch > 22.0) | (np.abs(blue_shift) > 6.5) |
                ((row_white_ratio > 0.45) & (row_strong_grad > 0.02) & (~toolbar_like))
            )
            is_bg_top = (~top_photo_content) & ((dist_per_ch < 16.0) | (row_grad < 10.0))
            is_bg_bottom = ((~bottom_photo_content) & ((dist_per_ch < 18.0) | (row_grad < 12.0))) | toolbar_like

            cym, need = proc_h // 2, 4
            y_top_p, run, found_up = 0, 0, False
            for idx in range(cym, -1, -1):
                if is_bg_top[idx]:
                    run += 1
                    if run >= need:
                        y_top_p, found_up = idx + run, True
                        break
                else:
                    run = 0
            if not found_up:
                y_top_p = 0

            y_bottom_p, run, found_down = proc_h, 0, False
            for idx in range(cym, proc_h):
                if is_bg_bottom[idx]:
                    run += 1
                    if run >= need:
                        y_bottom_p, found_down = idx - run + 1, True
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

        x1 = max(0, min(W - 1, int(round(x_left_p / scale))))
        x2 = max(x1 + 1, min(W, int(round(x_right_p / scale))))
        y1 = max(0, min(H - 1, int(round(y_top_p / scale))))
        y2 = max(y1 + 1, min(H, int(round(y_bottom_p / scale))))

        full_gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
        full_gx = np.abs(cv2.Sobel(full_gray, cv2.CV_32F, 1, 0, ksize=3))
        full_gy = np.abs(cv2.Sobel(full_gray, cv2.CV_32F, 0, 1, ksize=3))

        hy1, hy2 = max(0, y1 + int((y2 - y1) * 0.15)), min(H, y2 - int((y2 - y1) * 0.15))
        if hy2 <= hy1:
            hy1, hy2 = y1, y2

        sx1, sx2 = max(0, x1 - 12), min(W, x1 + 13)
        if sx2 > sx1 and hy2 > hy1:
            prof = full_gx[hy1:hy2, sx1:sx2].mean(axis=0)
            if prof.max() > 7.0:
                x1 = min(W - 2, sx1 + int(np.argmax(prof)) + 1)

        sx1, sx2 = max(0, x2 - 12), min(W, x2 + 13)
        if sx2 > sx1 and hy2 > hy1:
            prof = full_gx[hy1:hy2, sx1:sx2].mean(axis=0)
            if prof.max() > 7.0:
                x2 = max(x1 + 2, sx1 + int(np.argmax(prof)) - 1)

        wx1, wx2 = max(0, x1 + int((x2 - x1) * 0.10)), min(W, x2 - int((x2 - x1) * 0.10))
        if wx2 <= wx1:
            wx1, wx2 = x1, x2

        sy1, sy2 = max(0, y1 - 10), min(H, y1 + 11)
        if sy2 > sy1 and wx2 > wx1:
            prof = full_gy[sy1:sy2, wx1:wx2].mean(axis=1)
            if prof.max() > 8.0:
                y1 = min(H - 2, sy1 + int(np.argmax(prof)) + 1)

        sy1, sy2 = max(0, y2 - 10), min(H, y2 + 11)
        if sy2 > sy1 and wx2 > wx1:
            prof = full_gy[sy1:sy2, wx1:wx2].mean(axis=1)
            if prof.max() > 8.0:
                y2 = max(y1 + 2, sy1 + int(np.argmax(prof)) - 1)

        inset = 1 if min(W, H) < 1200 else 2
        x1 = min(max(0, x1 + inset), W - 2)
        y1 = min(max(0, y1 + inset), H - 2)
        x2 = max(x1 + 2, min(W, x2 - inset))
        y2 = max(y1 + 2, min(H, y2 - inset))

        return x1, y1, max(1, min(W - x1, x2 - x1)), max(1, min(H - y1, y2 - y1))

        # 旧版灰色遮罩样式（保持原逻辑不变）
        y_band1, y_band2 = int(proc_h * 0.18), int(proc_h * 0.82)
        if y_band2 <= y_band1:
            y_band1, y_band2 = int(proc_h * 0.10), int(proc_h * 0.90)

        col_gx = gx[y_band1:y_band2, :].mean(axis=0)
        k_col = np.ones(5, dtype=np.float32) / 5.0
        col_gx_s = np.convolve(col_gx, k_col, mode="same")

        left_min, left_max = max(2, int(proc_w * 0.015)), max(3, int(proc_w * 0.22))
        right_min, right_max = min(proc_w - 3, int(proc_w * 0.78)), min(proc_w - 2, int(proc_w * 0.985))

        x_left_p = left_min + int(np.argmax(col_gx_s[left_min:left_max])) if left_max > left_min else int(proc_w * 0.06)
        x_right_p = right_min + int(np.argmax(col_gx_s[right_min:right_max])) if right_max > right_min else int(proc_w * 0.94)
        if x_right_p - x_left_p < proc_w * 0.35:
            x_left_p, x_right_p = int(proc_w * 0.06), int(proc_w * 0.94)

        cy1, cy2 = int(proc_h * 0.20), int(proc_h * 0.80)
        cx1, cx2 = int(proc_w * 0.20), int(proc_w * 0.80)
        if cy2 <= cy1:
            cy1, cy2 = 0, proc_h
        if cx2 <= cx1:
            cx1, cx2 = 0, proc_w

        center_white = float(((val[cy1:cy2, cx1:cx2] >= 230) & (sat[cy1:cy2, cx1:cx2] <= 28)).mean())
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
                left, right = int(proc_w * 0.05), int(proc_w * 0.95)

            inner_x1, inner_x2 = max(0, left + 3), min(proc_w, right - 3)
            if inner_x2 <= inner_x1:
                inner_x1, inner_x2 = left, right
            ew = max(4, int((inner_x2 - inner_x1) * 0.12))
            le_val, re_val = val[:, inner_x1:inner_x1 + ew], val[:, inner_x2 - ew:inner_x2]
            le_sat, re_sat = sat[:, inner_x1:inner_x1 + ew], sat[:, inner_x2 - ew:inner_x2]
            edge_white = (
                ((le_val >= 230) & (le_sat <= 30)).mean(axis=1) +
                ((re_val >= 230) & (re_sat <= 30)).mean(axis=1)
            ) * 0.5
            row_white = white_mask[:, inner_x1:inner_x2].mean(axis=1)
            is_bg_row = ~((edge_white > 0.32) | (row_white > 0.65))

            cym, need = proc_h // 2, 4
            top_p, run, found_up = 0, 0, False
            for idx in range(cym, -1, -1):
                if is_bg_row[idx]:
                    run += 1
                    if run >= need:
                        top_p, found_up = idx + run, True
                        break
                else:
                    run = 0
            if not found_up:
                top_p = 0

            bottom_p, run, found_down = proc_h, 0, False
            for idx in range(cym, proc_h):
                if is_bg_row[idx]:
                    run += 1
                    if run >= need:
                        bottom_p, found_down = idx - run + 1, True
                        break
                else:
                    run = 0
            if not found_down:
                bottom_p = proc_h

            x_left_p, x_right_p, y_top_p, y_bottom_p = left, right, top_p, bottom_p
        else:
            inner_x1, inner_x2 = max(0, x_left_p + 3), min(proc_w, x_right_p - 3)
            if inner_x2 <= inner_x1:
                inner_x1, inner_x2 = x_left_p, x_right_p
            val_roi, sat_roi, grad_roi = val[:, inner_x1:inner_x2], sat[:, inner_x1:inner_x2], grad[:, inner_x1:inner_x2]
            row_slice = small[:, inner_x1:inner_x2, :]
            row_med = np.median(row_slice, axis=1).astype(np.float32)
            dist_per_ch = np.abs(row_med - mask_bgr[None, :]).mean(axis=1)
            blue_shift = (row_med[:, 0] - row_med[:, 2]) - mask_blue

            row_white_ratio = ((val_roi >= 242) & (sat_roi < 25)).mean(axis=1)
            row_dark_ratio = (val_roi < 115).mean(axis=1)
            row_color_ratio = (sat_roi > 45).mean(axis=1)
            row_blue_ratio = ((row_slice[:, :, 0] - row_slice[:, :, 2]) > 8).mean(axis=1)
            row_strong_grad = (grad_roi > 35).mean(axis=1)
            row_grad = grad_roi.mean(axis=1)
            ui_pill_ratio = (((val_roi >= 242) & (sat_roi < 20) & (grad_roi < 15)).mean(axis=1))
            row_sat_med, row_val_med = np.median(sat_roi, axis=1), np.median(val_roi, axis=1)

            toolbar_like = (
                (ui_pill_ratio > 0.22) & (row_sat_med < 24) & (row_val_med > 188)
            ) | (
                (row_white_ratio > 0.50) & (row_strong_grad < 0.04) & (row_dark_ratio < 0.015) & (row_color_ratio < 0.025)
            ) | (
                (dist_per_ch < 20.0) & (row_sat_med < 26) & (row_val_med > 175)
            )

            top_photo_content = (
                (row_dark_ratio > 0.025) | (row_color_ratio > 0.035) | (row_blue_ratio > 0.25) |
                (row_strong_grad > 0.045) | (dist_per_ch > 19.0) | (np.abs(blue_shift) > 5.5)
            )
            bottom_photo_content = (
                (row_dark_ratio > 0.03) | (row_color_ratio > 0.04) | (row_blue_ratio > 0.30) |
                (row_strong_grad > 0.06) | (dist_per_ch > 22.0) | (np.abs(blue_shift) > 6.5) |
                ((row_white_ratio > 0.45) & (row_strong_grad > 0.02) & (~toolbar_like))
            )
            is_bg_top = (~top_photo_content) & ((dist_per_ch < 16.0) | (row_grad < 10.0))
            is_bg_bottom = ((~bottom_photo_content) & ((dist_per_ch < 18.0) | (row_grad < 12.0))) | toolbar_like

            cym, need = proc_h // 2, 4
            y_top_p, run, found_up = 0, 0, False
            for idx in range(cym, -1, -1):
                if is_bg_top[idx]:
                    run += 1
                    if run >= need:
                        y_top_p, found_up = idx + run, True
                        break
                else:
                    run = 0
            if not found_up:
                y_top_p = 0

            y_bottom_p, run, found_down = proc_h, 0, False
            for idx in range(cym, proc_h):
                if is_bg_bottom[idx]:
                    run += 1
                    if run >= need:
                        y_bottom_p, found_down = idx - run + 1, True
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

        x1 = max(0, min(W - 1, int(round(x_left_p / scale))))
        x2 = max(x1 + 1, min(W, int(round(x_right_p / scale))))
        y1 = max(0, min(H - 1, int(round(y_top_p / scale))))
        y2 = max(y1 + 1, min(H, int(round(y_bottom_p / scale))))

        full_gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
        full_gx = np.abs(cv2.Sobel(full_gray, cv2.CV_32F, 1, 0, ksize=3))
        full_gy = np.abs(cv2.Sobel(full_gray, cv2.CV_32F, 0, 1, ksize=3))

        hy1, hy2 = max(0, y1 + int((y2 - y1) * 0.15)), min(H, y2 - int((y2 - y1) * 0.15))
        if hy2 <= hy1:
            hy1, hy2 = y1, y2

        sx1, sx2 = max(0, x1 - 12), min(W, x1 + 13)
        if sx2 > sx1 and hy2 > hy1:
            prof = full_gx[hy1:hy2, sx1:sx2].mean(axis=0)
            if prof.max() > 7.0:
                x1 = min(W - 2, sx1 + int(np.argmax(prof)) + 1)

        sx1, sx2 = max(0, x2 - 12), min(W, x2 + 13)
        if sx2 > sx1 and hy2 > hy1:
            prof = full_gx[hy1:hy2, sx1:sx2].mean(axis=0)
            if prof.max() > 7.0:
                x2 = max(x1 + 2, sx1 + int(np.argmax(prof)) - 1)

        wx1, wx2 = max(0, x1 + int((x2 - x1) * 0.10)), min(W, x2 - int((x2 - x1) * 0.10))
        if wx2 <= wx1:
            wx1, wx2 = x1, x2

        sy1, sy2 = max(0, y1 - 10), min(H, y1 + 11)
        if sy2 > sy1 and wx2 > wx1:
            prof = full_gy[sy1:sy2, wx1:wx2].mean(axis=1)
            if prof.max() > 8.0:
                y1 = min(H - 2, sy1 + int(np.argmax(prof)) + 1)

        sy1, sy2 = max(0, y2 - 10), min(H, y2 + 11)
        if sy2 > sy1 and wx2 > wx1:
            prof = full_gy[sy1:sy2, wx1:wx2].mean(axis=1)
            if prof.max() > 8.0:
                y2 = max(y1 + 2, sy1 + int(np.argmax(prof)) - 1)

        inset = 1 if min(W, H) < 1200 else 2
        x1 = min(max(0, x1 + inset), W - 2)
        y1 = min(max(0, y1 + inset), H - 2)
        x2 = max(x1 + 2, min(W, x2 - inset))
        y2 = max(y1 + 2, min(H, y2 - inset))

        return x1, y1, max(1, min(W - x1, x2 - x1)), max(1, min(H - y1, y2 - y1))

        # 旧版灰色遮罩样式（保持原逻辑不变）
        y_band1, y_band2 = int(proc_h * 0.18), int(proc_h * 0.82)
        if y_band2 <= y_band1:
            y_band1, y_band2 = int(proc_h * 0.10), int(proc_h * 0.90)

        col_gx = gx[y_band1:y_band2, :].mean(axis=0)
        k_col = np.ones(5, dtype=np.float32) / 5.0
        col_gx_s = np.convolve(col_gx, k_col, mode="same")

        left_min, left_max = max(2, int(proc_w * 0.015)), max(3, int(proc_w * 0.22))
        right_min, right_max = min(proc_w - 3, int(proc_w * 0.78)), min(proc_w - 2, int(proc_w * 0.985))

        x_left_p = left_min + int(np.argmax(col_gx_s[left_min:left_max])) if left_max > left_min else int(proc_w * 0.06)
        x_right_p = right_min + int(np.argmax(col_gx_s[right_min:right_max])) if right_max > right_min else int(proc_w * 0.94)
        if x_right_p - x_left_p < proc_w * 0.35:
            x_left_p, x_right_p = int(proc_w * 0.06), int(proc_w * 0.94)

        cy1, cy2 = int(proc_h * 0.20), int(proc_h * 0.80)
        cx1, cx2 = int(proc_w * 0.20), int(proc_w * 0.80)
        if cy2 <= cy1:
            cy1, cy2 = 0, proc_h
        if cx2 <= cx1:
            cx1, cx2 = 0, proc_w

        center_white = float(((val[cy1:cy2, cx1:cx2] >= 230) & (sat[cy1:cy2, cx1:cx2] <= 28)).mean())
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
                left, right = int(proc_w * 0.05), int(proc_w * 0.95)

            inner_x1, inner_x2 = max(0, left + 3), min(proc_w, right - 3)
            if inner_x2 <= inner_x1:
                inner_x1, inner_x2 = left, right
            ew = max(4, int((inner_x2 - inner_x1) * 0.12))
            le_val, re_val = val[:, inner_x1:inner_x1 + ew], val[:, inner_x2 - ew:inner_x2]
            le_sat, re_sat = sat[:, inner_x1:inner_x1 + ew], sat[:, inner_x2 - ew:inner_x2]
            edge_white = (
                ((le_val >= 230) & (le_sat <= 30)).mean(axis=1) +
                ((re_val >= 230) & (re_sat <= 30)).mean(axis=1)
            ) * 0.5
            row_white = white_mask[:, inner_x1:inner_x2].mean(axis=1)
            is_bg_row = ~((edge_white > 0.32) | (row_white > 0.65))

            cym, need = proc_h // 2, 4
            top_p, run, found_up = 0, 0, False
            for idx in range(cym, -1, -1):
                if is_bg_row[idx]:
                    run += 1
                    if run >= need:
                        top_p, found_up = idx + run, True
                        break
                else:
                    run = 0
            if not found_up:
                top_p = 0

            bottom_p, run, found_down = proc_h, 0, False
            for idx in range(cym, proc_h):
                if is_bg_row[idx]:
                    run += 1
                    if run >= need:
                        bottom_p, found_down = idx - run + 1, True
                        break
                else:
                    run = 0
            if not found_down:
                bottom_p = proc_h

            x_left_p, x_right_p, y_top_p, y_bottom_p = left, right, top_p, bottom_p
        else:
            inner_x1, inner_x2 = max(0, x_left_p + 3), min(proc_w, x_right_p - 3)
            if inner_x2 <= inner_x1:
                inner_x1, inner_x2 = x_left_p, x_right_p
            val_roi, sat_roi, grad_roi = val[:, inner_x1:inner_x2], sat[:, inner_x1:inner_x2], grad[:, inner_x1:inner_x2]
            row_slice = small[:, inner_x1:inner_x2, :]
            row_med = np.median(row_slice, axis=1).astype(np.float32)
            dist_per_ch = np.abs(row_med - mask_bgr[None, :]).mean(axis=1)
            blue_shift = (row_med[:, 0] - row_med[:, 2]) - mask_blue

            row_white_ratio = ((val_roi >= 242) & (sat_roi < 25)).mean(axis=1)
            row_dark_ratio = (val_roi < 115).mean(axis=1)
            row_color_ratio = (sat_roi > 45).mean(axis=1)
            row_blue_ratio = ((row_slice[:, :, 0] - row_slice[:, :, 2]) > 8).mean(axis=1)
            row_strong_grad = (grad_roi > 35).mean(axis=1)
            row_grad = grad_roi.mean(axis=1)
            ui_pill_ratio = (((val_roi >= 242) & (sat_roi < 20) & (grad_roi < 15)).mean(axis=1))
            row_sat_med, row_val_med = np.median(sat_roi, axis=1), np.median(val_roi, axis=1)

            toolbar_like = (
                (ui_pill_ratio > 0.22) & (row_sat_med < 24) & (row_val_med > 188)
            ) | (
                (row_white_ratio > 0.50) & (row_strong_grad < 0.04) & (row_dark_ratio < 0.015) & (row_color_ratio < 0.025)
            ) | (
                (dist_per_ch < 20.0) & (row_sat_med < 26) & (row_val_med > 175)
            )

            top_photo_content = (
                (row_dark_ratio > 0.025) | (row_color_ratio > 0.035) | (row_blue_ratio > 0.25) |
                (row_strong_grad > 0.045) | (dist_per_ch > 19.0) | (np.abs(blue_shift) > 5.5)
            )
            bottom_photo_content = (
                (row_dark_ratio > 0.03) | (row_color_ratio > 0.04) | (row_blue_ratio > 0.30) |
                (row_strong_grad > 0.06) | (dist_per_ch > 22.0) | (np.abs(blue_shift) > 6.5) |
                ((row_white_ratio > 0.45) & (row_strong_grad > 0.02) & (~toolbar_like))
            )
            is_bg_top = (~top_photo_content) & ((dist_per_ch < 16.0) | (row_grad < 10.0))
            is_bg_bottom = ((~bottom_photo_content) & ((dist_per_ch < 18.0) | (row_grad < 12.0))) | toolbar_like

            cym, need = proc_h // 2, 4
            y_top_p, run, found_up = 0, 0, False
            for idx in range(cym, -1, -1):
                if is_bg_top[idx]:
                    run += 1
                    if run >= need:
                        y_top_p, found_up = idx + run, True
                        break
                else:
                    run = 0
            if not found_up:
                y_top_p = 0

            y_bottom_p, run, found_down = proc_h, 0, False
            for idx in range(cym, proc_h):
                if is_bg_bottom[idx]:
                    run += 1
                    if run >= need:
                        y_bottom_p, found_down = idx - run + 1, True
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

        x1 = max(0, min(W - 1, int(round(x_left_p / scale))))
        x2 = max(x1 + 1, min(W, int(round(x_right_p / scale))))
        y1 = max(0, min(H - 1, int(round(y_top_p / scale))))
        y2 = max(y1 + 1, min(H, int(round(y_bottom_p / scale))))

        full_gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
        full_gx = np.abs(cv2.Sobel(full_gray, cv2.CV_32F, 1, 0, ksize=3))
        full_gy = np.abs(cv2.Sobel(full_gray, cv2.CV_32F, 0, 1, ksize=3))

        hy1, hy2 = max(0, y1 + int((y2 - y1) * 0.15)), min(H, y2 - int((y2 - y1) * 0.15))
        if hy2 <= hy1:
            hy1, hy2 = y1, y2

        sx1, sx2 = max(0, x1 - 12), min(W, x1 + 13)
        if sx2 > sx1 and hy2 > hy1:
            prof = full_gx[hy1:hy2, sx1:sx2].mean(axis=0)
            if prof.max() > 7.0:
                x1 = min(W - 2, sx1 + int(np.argmax(prof)) + 1)

        sx1, sx2 = max(0, x2 - 12), min(W, x2 + 13)
        if sx2 > sx1 and hy2 > hy1:
            prof = full_gx[hy1:hy2, sx1:sx2].mean(axis=0)
            if prof.max() > 7.0:
                x2 = max(x1 + 2, sx1 + int(np.argmax(prof)) - 1)

        wx1, wx2 = max(0, x1 + int((x2 - x1) * 0.10)), min(W, x2 - int((x2 - x1) * 0.10))
        if wx2 <= wx1:
            wx1, wx2 = x1, x2

        sy1, sy2 = max(0, y1 - 10), min(H, y1 + 11)
        if sy2 > sy1 and wx2 > wx1:
            prof = full_gy[sy1:sy2, wx1:wx2].mean(axis=1)
            if prof.max() > 8.0:
                y1 = min(H - 2, sy1 + int(np.argmax(prof)) + 1)

        sy1, sy2 = max(0, y2 - 10), min(H, y2 + 11)
        if sy2 > sy1 and wx2 > wx1:
            prof = full_gy[sy1:sy2, wx1:wx2].mean(axis=1)
            if prof.max() > 8.0:
                y2 = max(y1 + 2, sy1 + int(np.argmax(prof)) - 1)

        inset = 1 if min(W, H) < 1200 else 2
        x1 = min(max(0, x1 + inset), W - 2)
        y1 = min(max(0, y1 + inset), H - 2)
        x2 = max(x1 + 2, min(W, x2 - inset))
        y2 = max(y1 + 2, min(H, y2 - inset))

        return x1, y1, max(1, min(W - x1, x2 - x1)), max(1, min(H - y1, y2 - y1))

        # 旧版灰色遮罩样式（保持原逻辑不变）
        y_band1, y_band2 = int(proc_h * 0.18), int(proc_h * 0.82)
        if y_band2 <= y_band1:
            y_band1, y_band2 = int(proc_h * 0.10), int(proc_h * 0.90)

        col_gx = gx[y_band1:y_band2, :].mean(axis=0)
        k_col = np.ones(5, dtype=np.float32) / 5.0
        col_gx_s = np.convolve(col_gx, k_col, mode="same")

        left_min, left_max = max(2, int(proc_w * 0.015)), max(3, int(proc_w * 0.22))
        right_min, right_max = min(proc_w - 3, int(proc_w * 0.78)), min(proc_w - 2, int(proc_w * 0.985))

        x_left_p = left_min + int(np.argmax(col_gx_s[left_min:left_max])) if left_max > left_min else int(proc_w * 0.06)
        x_right_p = right_min + int(np.argmax(col_gx_s[right_min:right_max])) if right_max > right_min else int(proc_w * 0.94)
        if x_right_p - x_left_p < proc_w * 0.35:
            x_left_p, x_right_p = int(proc_w * 0.06), int(proc_w * 0.94)

        cy1, cy2 = int(proc_h * 0.20), int(proc_h * 0.80)
        cx1, cx2 = int(proc_w * 0.20), int(proc_w * 0.80)
        if cy2 <= cy1:
            cy1, cy2 = 0, proc_h
        if cx2 <= cx1:
            cx1, cx2 = 0, proc_w

        center_white = float(((val[cy1:cy2, cx1:cx2] >= 230) & (sat[cy1:cy2, cx1:cx2] <= 28)).mean())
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
                left, right = int(proc_w * 0.05), int(proc_w * 0.95)

            inner_x1, inner_x2 = max(0, left + 3), min(proc_w, right - 3)
            if inner_x2 <= inner_x1:
                inner_x1, inner_x2 = left, right
            ew = max(4, int((inner_x2 - inner_x1) * 0.12))
            le_val, re_val = val[:, inner_x1:inner_x1 + ew], val[:, inner_x2 - ew:inner_x2]
            le_sat, re_sat = sat[:, inner_x1:inner_x1 + ew], sat[:, inner_x2 - ew:inner_x2]
            edge_white = (
                ((le_val >= 230) & (le_sat <= 30)).mean(axis=1) +
                ((re_val >= 230) & (re_sat <= 30)).mean(axis=1)
            ) * 0.5
            row_white = white_mask[:, inner_x1:inner_x2].mean(axis=1)
            is_bg_row = ~((edge_white > 0.32) | (row_white > 0.65))

            cym, need = proc_h // 2, 4
            top_p, run, found_up = 0, 0, False
            for idx in range(cym, -1, -1):
                if is_bg_row[idx]:
                    run += 1
                    if run >= need:
                        top_p, found_up = idx + run, True
                        break
                else:
                    run = 0
            if not found_up:
                top_p = 0

            bottom_p, run, found_down = proc_h, 0, False
            for idx in range(cym, proc_h):
                if is_bg_row[idx]:
                    run += 1
                    if run >= need:
                        bottom_p, found_down = idx - run + 1, True
                        break
                else:
                    run = 0
            if not found_down:
                bottom_p = proc_h

            x_left_p, x_right_p, y_top_p, y_bottom_p = left, right, top_p, bottom_p
        else:
            inner_x1, inner_x2 = max(0, x_left_p + 3), min(proc_w, x_right_p - 3)
            if inner_x2 <= inner_x1:
                inner_x1, inner_x2 = x_left_p, x_right_p
            val_roi, sat_roi, grad_roi = val[:, inner_x1:inner_x2], sat[:, inner_x1:inner_x2], grad[:, inner_x1:inner_x2]
            row_slice = small[:, inner_x1:inner_x2, :]
            row_med = np.median(row_slice, axis=1).astype(np.float32)
            dist_per_ch = np.abs(row_med - mask_bgr[None, :]).mean(axis=1)
            blue_shift = (row_med[:, 0] - row_med[:, 2]) - mask_blue

            row_white_ratio = ((val_roi >= 242) & (sat_roi < 25)).mean(axis=1)
            row_dark_ratio = (val_roi < 115).mean(axis=1)
            row_color_ratio = (sat_roi > 45).mean(axis=1)
            row_blue_ratio = ((row_slice[:, :, 0] - row_slice[:, :, 2]) > 8).mean(axis=1)
            row_strong_grad = (grad_roi > 35).mean(axis=1)
            row_grad = grad_roi.mean(axis=1)
            ui_pill_ratio = (((val_roi >= 242) & (sat_roi < 20) & (grad_roi < 15)).mean(axis=1))
            row_sat_med, row_val_med = np.median(sat_roi, axis=1), np.median(val_roi, axis=1)

            toolbar_like = (
                (ui_pill_ratio > 0.22) & (row_sat_med < 24) & (row_val_med > 188)
            ) | (
                (row_white_ratio > 0.50) & (row_strong_grad < 0.04) & (row_dark_ratio < 0.015) & (row_color_ratio < 0.025)
            ) | (
                (dist_per_ch < 20.0) & (row_sat_med < 26) & (row_val_med > 175)
            )

            top_photo_content = (
                (row_dark_ratio > 0.025) | (row_color_ratio > 0.035) | (row_blue_ratio > 0.25) |
                (row_strong_grad > 0.045) | (dist_per_ch > 19.0) | (np.abs(blue_shift) > 5.5)
            )
            bottom_photo_content = (
                (row_dark_ratio > 0.03) | (row_color_ratio > 0.04) | (row_blue_ratio > 0.30) |
                (row_strong_grad > 0.06) | (dist_per_ch > 22.0) | (np.abs(blue_shift) > 6.5) |
                ((row_white_ratio > 0.45) & (row_strong_grad > 0.02) & (~toolbar_like))
            )
            is_bg_top = (~top_photo_content) & ((dist_per_ch < 16.0) | (row_grad < 10.0))
            is_bg_bottom = ((~bottom_photo_content) & ((dist_per_ch < 18.0) | (row_grad < 12.0))) | toolbar_like

            cym, need = proc_h // 2, 4
            y_top_p, run, found_up = 0, 0, False
            for idx in range(cym, -1, -1):
                if is_bg_top[idx]:
                    run += 1
                    if run >= need:
                        y_top_p, found_up = idx + run, True
                        break
                else:
                    run = 0
            if not found_up:
                y_top_p = 0

            y_bottom_p, run, found_down = proc_h, 0, False
            for idx in range(cym, proc_h):
                if is_bg_bottom[idx]:
                    run += 1
                    if run >= need:
                        y_bottom_p, found_down = idx - run + 1, True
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

        x1 = max(0, min(W - 1, int(round(x_left_p / scale))))
        x2 = max(x1 + 1, min(W, int(round(x_right_p / scale))))
        y1 = max(0, min(H - 1, int(round(y_top_p / scale))))
        y2 = max(y1 + 1, min(H, int(round(y_bottom_p / scale))))

        full_gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
        full_gx = np.abs(cv2.Sobel(full_gray, cv2.CV_32F, 1, 0, ksize=3))
        full_gy = np.abs(cv2.Sobel(full_gray, cv2.CV_32F, 0, 1, ksize=3))

        hy1, hy2 = max(0, y1 + int((y2 - y1) * 0.15)), min(H, y2 - int((y2 - y1) * 0.15))
        if hy2 <= hy1:
            hy1, hy2 = y1, y2

        sx1, sx2 = max(0, x1 - 12), min(W, x1 + 13)
        if sx2 > sx1 and hy2 > hy1:
            prof = full_gx[hy1:hy2, sx1:sx2].mean(axis=0)
            if prof.max() > 7.0:
                x1 = min(W - 2, sx1 + int(np.argmax(prof)) + 1)

        sx1, sx2 = max(0, x2 - 12), min(W, x2 + 13)
        if sx2 > sx1 and hy2 > hy1:
            prof = full_gx[hy1:hy2, sx1:sx2].mean(axis=0)
            if prof.max() > 7.0:
                x2 = max(x1 + 2, sx1 + int(np.argmax(prof)) - 1)

        wx1, wx2 = max(0, x1 + int((x2 - x1) * 0.10)), min(W, x2 - int((x2 - x1) * 0.10))
        if wx2 <= wx1:
            wx1, wx2 = x1, x2

        sy1, sy2 = max(0, y1 - 10), min(H, y1 + 11)
        if sy2 > sy1 and wx2 > wx1:
            prof = full_gy[sy1:sy2, wx1:wx2].mean(axis=1)
            if prof.max() > 8.0:
                y1 = min(H - 2, sy1 + int(np.argmax(prof)) + 1)

        sy1, sy2 = max(0, y2 - 10), min(H, y2 + 11)
        if sy2 > sy1 and wx2 > wx1:
            prof = full_gy[sy1:sy2, wx1:wx2].mean(axis=1)
            if prof.max() > 8.0:
                y2 = max(y1 + 2, sy1 + int(np.argmax(prof)) - 1)

        inset = 1 if min(W, H) < 1200 else 2
        x1 = min(max(0, x1 + inset), W - 2)
        y1 = min(max(0, y1 + inset), H - 2)
        x2 = max(x1 + 2, min(W, x2 - inset))
        y2 = max(y1 + 2, min(H, y2 - inset))

        return x1, y1, max(1, min(W - x1, x2 - x1)), max(1, min(H - y1, y2 - y1))

        # 旧版灰色遮罩样式（保持原逻辑不变）
        y_band1, y_band2 = int(proc_h * 0.18), int(proc_h * 0.82)
        if y_band2 <= y_band1:
            y_band1, y_band2 = int(proc_h * 0.10), int(proc_h * 0.90)

        col_gx = gx[y_band1:y_band2, :].mean(axis=0)
        k_col = np.ones(5, dtype=np.float32) / 5.0
        col_gx_s = np.convolve(col_gx, k_col, mode="same")

        left_min, left_max = max(2, int(proc_w * 0.015)), max(3, int(proc_w * 0.22))
        right_min, right_max = min(proc_w - 3, int(proc_w * 0.78)), min(proc_w - 2, int(proc_w * 0.985))

        x_left_p = left_min + int(np.argmax(col_gx_s[left_min:left_max])) if left_max > left_min else int(proc_w * 0.06)
        x_right_p = right_min + int(np.argmax(col_gx_s[right_min:right_max])) if right_max > right_min else int(proc_w * 0.94)
        if x_right_p - x_left_p < proc_w * 0.35:
            x_left_p, x_right_p = int(proc_w * 0.06), int(proc_w * 0.94)

        cy1, cy2 = int(proc_h * 0.20), int(proc_h * 0.80)
        cx1, cx2 = int(proc_w * 0.20), int(proc_w * 0.80)
        if cy2 <= cy1:
            cy1, cy2 = 0, proc_h
        if cx2 <= cx1:
            cx1, cx2 = 0, proc_w

        center_white = float(((val[cy1:cy2, cx1:cx2] >= 230) & (sat[cy1:cy2, cx1:cx2] <= 28)).mean())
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
                left, right = int(proc_w * 0.05), int(proc_w * 0.95)

            inner_x1, inner_x2 = max(0, left + 3), min(proc_w, right - 3)
            if inner_x2 <= inner_x1:
                inner_x1, inner_x2 = left, right
            ew = max(4, int((inner_x2 - inner_x1) * 0.12))
            le_val, re_val = val[:, inner_x1:inner_x1 + ew], val[:, inner_x2 - ew:inner_x2]
            le_sat, re_sat = sat[:, inner_x1:inner_x1 + ew], sat[:, inner_x2 - ew:inner_x2]
            edge_white = (
                ((le_val >= 230) & (le_sat <= 30)).mean(axis=1) +
                ((re_val >= 230) & (re_sat <= 30)).mean(axis=1)
            ) * 0.5
            row_white = white_mask[:, inner_x1:inner_x2].mean(axis=1)
            is_bg_row = ~((edge_white > 0.32) | (row_white > 0.65))

            cym, need = proc_h // 2, 4
            top_p, run, found_up = 0, 0, False
            for idx in range(cym, -1, -1):
                if is_bg_row[idx]:
                    run += 1
                    if run >= need:
                        top_p, found_up = idx + run, True
                        break
                else:
                    run = 0
            if not found_up:
                top_p = 0

            bottom_p, run, found_down = proc_h, 0, False
            for idx in range(cym, proc_h):
                if is_bg_row[idx]:
                    run += 1
                    if run >= need:
                        bottom_p, found_down = idx - run + 1, True
                        break
                else:
                    run = 0
            if not found_down:
                bottom_p = proc_h

            x_left_p, x_right_p, y_top_p, y_bottom_p = left, right, top_p, bottom_p
        else:
            inner_x1, inner_x2 = max(0, x_left_p + 3), min(proc_w, x_right_p - 3)
            if inner_x2 <= inner_x1:
                inner_x1, inner_x2 = x_left_p, x_right_p
            val_roi, sat_roi, grad_roi = val[:, inner_x1:inner_x2], sat[:, inner_x1:inner_x2], grad[:, inner_x1:inner_x2]
            row_slice = small[:, inner_x1:inner_x2, :]
            row_med = np.median(row_slice, axis=1).astype(np.float32)
            dist_per_ch = np.abs(row_med - mask_bgr[None, :]).mean(axis=1)
            blue_shift = (row_med[:, 0] - row_med[:, 2]) - mask_blue

            row_white_ratio = ((val_roi >= 242) & (sat_roi < 25)).mean(axis=1)
            row_dark_ratio = (val_roi < 115).mean(axis=1)
            row_color_ratio = (sat_roi > 45).mean(axis=1)
            row_blue_ratio = ((row_slice[:, :, 0] - row_slice[:, :, 2]) > 8).mean(axis=1)
            row_strong_grad = (grad_roi > 35).mean(axis=1)
            row_grad = grad_roi.mean(axis=1)
            ui_pill_ratio = (((val_roi >= 242) & (sat_roi < 20) & (grad_roi < 15)).mean(axis=1))
            row_sat_med, row_val_med = np.median(sat_roi, axis=1), np.median(val_roi, axis=1)

            toolbar_like = (
                (ui_pill_ratio > 0.22) & (row_sat_med < 24) & (row_val_med > 188)
            ) | (
                (row_white_ratio > 0.50) & (row_strong_grad < 0.04) & (row_dark_ratio < 0.015) & (row_color_ratio < 0.025)
            ) | (
                (dist_per_ch < 20.0) & (row_sat_med < 26) & (row_val_med > 175)
            )

            top_photo_content = (
                (row_dark_ratio > 0.025) | (row_color_ratio > 0.035) | (row_blue_ratio > 0.25) |
                (row_strong_grad > 0.045) | (dist_per_ch > 19.0) | (np.abs(blue_shift) > 5.5)
            )
            bottom_photo_content = (
                (row_dark_ratio > 0.03) | (row_color_ratio > 0.04) | (row_blue_ratio > 0.30) |
                (row_strong_grad > 0.06) | (dist_per_ch > 22.0) | (np.abs(blue_shift) > 6.5) |
                ((row_white_ratio > 0.45) & (row_strong_grad > 0.02) & (~toolbar_like))
            )
            is_bg_top = (~top_photo_content) & ((dist_per_ch < 16.0) | (row_grad < 10.0))
            is_bg_bottom = ((~bottom_photo_content) & ((dist_per_ch < 18.0) | (row_grad < 12.0))) | toolbar_like

            cym, need = proc_h // 2, 4
            y_top_p, run, found_up = 0, 0, False
            for idx in range(cym, -1, -1):
                if is_bg_top[idx]:
                    run += 1
                    if run >= need:
                        y_top_p, found_up = idx + run, True
                        break
                else:
                    run = 0
            if not found_up:
                y_top_p = 0

            y_bottom_p, run, found_down = proc_h, 0, False
            for idx in range(cym, proc_h):
                if is_bg_bottom[idx]:
                    run += 1
                    if run >= need:
                        y_bottom_p, found_down = idx - run + 1, True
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

        x1 = max(0, min(W - 1, int(round(x_left_p / scale))))
        x2 = max(x1 + 1, min(W, int(round(x_right_p / scale))))
        y1 = max(0, min(H - 1, int(round(y_top_p / scale))))
        y2 = max(y1 + 1, min(H, int(round(y_bottom_p / scale))))

        full_gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
        full_gx = np.abs(cv2.Sobel(full_gray, cv2.CV_32F, 1, 0, ksize=3))
        full_gy = np.abs(cv2.Sobel(full_gray, cv2.CV_32F, 0, 1, ksize=3))

        hy1, hy2 = max(0, y1 + int((y2 - y1) * 0.15)), min(H, y2 - int((y2 - y1) * 0.15))
        if hy2 <= hy1:
            hy1, hy2 = y1, y2

        sx1, sx2 = max(0, x1 - 12), min(W, x1 + 13)
        if sx2 > sx1 and hy2 > hy1:
            prof = full_gx[hy1:hy2, sx1:sx2].mean(axis=0)
            if prof.max() > 7.0:
                x1 = min(W - 2, sx1 + int(np.argmax(prof)) + 1)

        sx1, sx2 = max(0, x2 - 12), min(W, x2 + 13)
        if sx2 > sx1 and hy2 > hy1:
            prof = full_gx[hy1:hy2, sx1:sx2].mean(axis=0)
            if prof.max() > 7.0:
                x2 = max(x1 + 2, sx1 + int(np.argmax(prof)) - 1)

        wx1, wx2 = max(0, x1 + int((x2 - x1) * 0.10)), min(W, x2 - int((x2 - x1) * 0.10))
        if wx2 <= wx1:
            wx1, wx2 = x1, x2

        sy1, sy2 = max(0, y1 - 10), min(H, y1 + 11)
        if sy2 > sy1 and wx2 > wx1:
            prof = full_gy[sy1:sy2, wx1:wx2].mean(axis=1)
            if prof.max() > 8.0:
                y1 = min(H - 2, sy1 + int(np.argmax(prof)) + 1)

        sy1, sy2 = max(0, y2 - 10), min(H, y2 + 11)
        if sy2 > sy1 and wx2 > wx1:
            prof = full_gy[sy1:sy2, wx1:wx2].mean(axis=1)
            if prof.max() > 8.0:
                y2 = max(y1 + 2, sy1 + int(np.argmax(prof)) - 1)

        inset = 1 if min(W, H) < 1200 else 2
        x1 = min(max(0, x1 + inset), W - 2)
        y1 = min(max(0, y1 + inset), H - 2)
        x2 = max(x1 + 2, min(W, x2 - inset))
        y2 = max(y1 + 2, min(H, y2 - inset))

        return x1, y1, max(1, min(W - x1, x2 - x1)), max(1, min(H - y1, y2 - y1))

        # 旧版灰色遮罩样式（保持原逻辑不变）
        y_band1, y_band2 = int(proc_h * 0.18), int(proc_h * 0.82)
        if y_band2 <= y_band1:
            y_band1, y_band2 = int(proc_h * 0.10), int(proc_h * 0.90)

        col_gx = gx[y_band1:y_band2, :].mean(axis=0)
        k_col = np.ones(5, dtype=np.float32) / 5.0
        col_gx_s = np.convolve(col_gx, k_col, mode="same")

        left_min, left_max = max(2, int(proc_w * 0.015)), max(3, int(proc_w * 0.22))
        right_min, right_max = min(proc_w - 3, int(proc_w * 0.78)), min(proc_w - 2, int(proc_w * 0.985))

        x_left_p = left_min + int(np.argmax(col_gx_s[left_min:left_max])) if left_max > left_min else int(proc_w * 0.06)
        x_right_p = right_min + int(np.argmax(col_gx_s[right_min:right_max])) if right_max > right_min else int(proc_w * 0.94)
        if x_right_p - x_left_p < proc_w * 0.35:
            x_left_p, x_right_p = int(proc_w * 0.06), int(proc_w * 0.94)

        cy1, cy2 = int(proc_h * 0.20), int(proc_h * 0.80)
        cx1, cx2 = int(proc_w * 0.20), int(proc_w * 0.80)
        if cy2 <= cy1:
            cy1, cy2 = 0, proc_h
        if cx2 <= cx1:
            cx1, cx2 = 0, proc_w

        center_white = float(((val[cy1:cy2, cx1:cx2] >= 230) & (sat[cy1:cy2, cx1:cx2] <= 28)).mean())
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
                left, right = int(proc_w * 0.05), int(proc_w * 0.95)

            inner_x1, inner_x2 = max(0, left + 3), min(proc_w, right - 3)
            if inner_x2 <= inner_x1:
                inner_x1, inner_x2 = left, right
            ew = max(4, int((inner_x2 - inner_x1) * 0.12))
            le_val, re_val = val[:, inner_x1:inner_x1 + ew], val[:, inner_x2 - ew:inner_x2]
            le_sat, re_sat = sat[:, inner_x1:inner_x1 + ew], sat[:, inner_x2 - ew:inner_x2]
            edge_white = (
                ((le_val >= 230) & (le_sat <= 30)).mean(axis=1) +
                ((re_val >= 230) & (re_sat <= 30)).mean(axis=1)
            ) * 0.5
            row_white = white_mask[:, inner_x1:inner_x2].mean(axis=1)
            is_bg_row = ~((edge_white > 0.32) | (row_white > 0.65))

            cym, need = proc_h // 2, 4
            top_p, run, found_up = 0, 0, False
            for idx in range(cym, -1, -1):
                if is_bg_row[idx]:
                    run += 1
                    if run >= need:
                        top_p, found_up = idx + run, True
                        break
                else:
                    run = 0
            if not found_up:
                top_p = 0

            bottom_p, run, found_down = proc_h, 0, False
            for idx in range(cym, proc_h):
                if is_bg_row[idx]:
                    run += 1
                    if run >= need:
                        bottom_p, found_down = idx - run + 1, True
                        break
                else:
                    run = 0
            if not found_down:
                bottom_p = proc_h

            x_left_p, x_right_p, y_top_p, y_bottom_p = left, right, top_p, bottom_p
        else:
            inner_x1, inner_x2 = max(0, x_left_p + 3), min(proc_w, x_right_p - 3)
            if inner_x2 <= inner_x1:
                inner_x1, inner_x2 = x_left_p, x_right_p
            val_roi, sat_roi, grad_roi = val[:, inner_x1:inner_x2], sat[:, inner_x1:inner_x2], grad[:, inner_x1:inner_x2]
            row_slice = small[:, inner_x1:inner_x2, :]
            row_med = np.median(row_slice, axis=1).astype(np.float32)
            dist_per_ch = np.abs(row_med - mask_bgr[None, :]).mean(axis=1)
            blue_shift = (row_med[:, 0] - row_med[:, 2]) - mask_blue

            row_white_ratio = ((val_roi >= 242) & (sat_roi < 25)).mean(axis=1)
            row_dark_ratio = (val_roi < 115).mean(axis=1)
            row_color_ratio = (sat_roi > 45).mean(axis=1)
            row_blue_ratio = ((row_slice[:, :, 0] - row_slice[:, :, 2]) > 8).mean(axis=1)
            row_strong_grad = (grad_roi > 35).mean(axis=1)
            row_grad = grad_roi.mean(axis=1)
            ui_pill_ratio = (((val_roi >= 242) & (sat_roi < 20) & (grad_roi < 15)).mean(axis=1))
            row_sat_med, row_val_med = np.median(sat_roi, axis=1), np.median(val_roi, axis=1)

            toolbar_like = (
                (ui_pill_ratio > 0.22) & (row_sat_med < 24) & (row_val_med > 188)
            ) | (
                (row_white_ratio > 0.50) & (row_strong_grad < 0.04) & (row_dark_ratio < 0.015) & (row_color_ratio < 0.025)
            ) | (
                (dist_per_ch < 20.0) & (row_sat_med < 26) & (row_val_med > 175)
            )

            top_photo_content = (
                (row_dark_ratio > 0.025) | (row_color_ratio > 0.035) | (row_blue_ratio > 0.25) |
                (row_strong_grad > 0.045) | (dist_per_ch > 19.0) | (np.abs(blue_shift) > 5.5)
            )
            bottom_photo_content = (
                (row_dark_ratio > 0.03) | (row_color_ratio > 0.04) | (row_blue_ratio > 0.30) |
                (row_strong_grad > 0.06) | (dist_per_ch > 22.0) | (np.abs(blue_shift) > 6.5) |
                ((row_white_ratio > 0.45) & (row_strong_grad > 0.02) & (~toolbar_like))
            )
            is_bg_top = (~top_photo_content) & ((dist_per_ch < 16.0) | (row_grad < 10.0))
            is_bg_bottom = ((~bottom_photo_content) & ((dist_per_ch < 18.0) | (row_grad < 12.0))) | toolbar_like

            cym, need = proc_h // 2, 4
            y_top_p, run, found_up = 0, 0, False
            for idx in range(cym, -1, -1):
                if is_bg_top[idx]:
                    run += 1
                    if run >= need:
                        y_top_p, found_up = idx + run, True
                        break
                else:
                    run = 0
            if not found_up:
                y_top_p = 0

            y_bottom_p, run, found_down = proc_h, 0, False
            for idx in range(cym, proc_h):
                if is_bg_bottom[idx]:
                    run += 1
                    if run >= need:
                        y_bottom_p, found_down = idx - run + 1, True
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

        x1 = max(0, min(W - 1, int(round(x_left_p / scale))))
        x2 = max(x1 + 1, min(W, int(round(x_right_p / scale))))
        y1 = max(0, min(H - 1, int(round(y_top_p / scale))))
        y2 = max(y1 + 1, min(H, int(round(y_bottom_p / scale))))

        full_gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
        full_gx = np.abs(cv2.Sobel(full_gray, cv2.CV_32F, 1, 0, ksize=3))
        full_gy = np.abs(cv2.Sobel(full_gray, cv2.CV_32F, 0, 1, ksize=3))

        hy1, hy2 = max(0, y1 + int((y2 - y1) * 0.15)), min(H, y2 - int((y2 - y1) * 0.15))
        if hy2 <= hy1:
            hy1, hy2 = y1, y2

        sx1, sx2 = max(0, x1 - 12), min(W, x1 + 13)
        if sx2 > sx1 and hy2 > hy1:
            prof = full_gx[hy1:hy2, sx1:sx2].mean(axis=0)
            if prof.max() > 7.0:
                x1 = min(W - 2, sx1 + int(np.argmax(prof)) + 1)

        sx1, sx2 = max(0, x2 - 12), min(W, x2 + 13)
        if sx2 > sx1 and hy2 > hy1:
            prof = full_gx[hy1:hy2, sx1:sx2].mean(axis=0)
            if prof.max() > 7.0:
                x2 = max(x1 + 2, sx1 + int(np.argmax(prof)) - 1)

        wx1, wx2 = max(0, x1 + int((x2 - x1) * 0.10)), min(W, x2 - int((x2 - x1) * 0.10))
        if wx2 <= wx1:
            wx1, wx2 = x1, x2

        sy1, sy2 = max(0, y1 - 10), min(H, y1 + 11)
        if sy2 > sy1 and wx2 > wx1:
            prof = full_gy[sy1:sy2, wx1:wx2].mean(axis=1)
            if prof.max() > 8.0:
                y1 = min(H - 2, sy1 + int(np.argmax(prof)) + 1)

        sy1, sy2 = max(0, y2 - 10), min(H, y2 + 11)
        if sy2 > sy1 and wx2 > wx1:
            prof = full_gy[sy1:sy2, wx1:wx2].mean(axis=1)
            if prof.max() > 8.0:
                y2 = max(y1 + 2, sy1 + int(np.argmax(prof)) - 1)

        inset = 1 if min(W, H) < 1200 else 2
        x1 = min(max(0, x1 + inset), W - 2)
        y1 = min(max(0, y1 + inset), H - 2)
        x2 = max(x1 + 2, min(W, x2 - inset))
        y2 = max(y1 + 2, min(H, y2 - inset))

        return x1, y1, max(1, min(W - x1, x2 - x1)), max(1, min(H - y1, y2 - y1))

        # 旧版灰色遮罩样式（保持原逻辑不变）
        y_band1, y_band2 = int(proc_h * 0.18), int(proc_h * 0.82)
        if y_band2 <= y_band1:
            y_band1, y_band2 = int(proc_h * 0.10), int(proc_h * 0.90)

        col_gx = gx[y_band1:y_band2, :].mean(axis=0)
        k_col = np.ones(5, dtype=np.float32) / 5.0
        col_gx_s = np.convolve(col_gx, k_col, mode="same")

        left_min, left_max = max(2, int(proc_w * 0.015)), max(3, int(proc_w * 0.22))
        right_min, right_max = min(proc_w - 3, int(proc_w * 0.78)), min(proc_w - 2, int(proc_w * 0.985))

        x_left_p = left_min + int(np.argmax(col_gx_s[left_min:left_max])) if left_max > left_min else int(proc_w * 0.06)
        x_right_p = right_min + int(np.argmax(col_gx_s[right_min:right_max])) if right_max > right_min else int(proc_w * 0.94)
        if x_right_p - x_left_p < proc_w * 0.35:
            x_left_p, x_right_p = int(proc_w * 0.06), int(proc_w * 0.94)

        cy1, cy2 = int(proc_h * 0.20), int(proc_h * 0.80)
        cx1, cx2 = int(proc_w * 0.20), int(proc_w * 0.80)
        if cy2 <= cy1:
            cy1, cy2 = 0, proc_h
        if cx2 <= cx1:
            cx1, cx2 = 0, proc_w

        center_white = float(((val[cy1:cy2, cx1:cx2] >= 230) & (sat[cy1:cy2, cx1:cx2] <= 28)).mean())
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
                left, right = int(proc_w * 0.05), int(proc_w * 0.95)

            inner_x1, inner_x2 = max(0, left + 3), min(proc_w, right - 3)
            if inner_x2 <= inner_x1:
                inner_x1, inner_x2 = left, right
            ew = max(4, int((inner_x2 - inner_x1) * 0.12))
            le_val, re_val = val[:, inner_x1:inner_x1 + ew], val[:, inner_x2 - ew:inner_x2]
            le_sat, re_sat = sat[:, inner_x1:inner_x1 + ew], sat[:, inner_x2 - ew:inner_x2]
            edge_white = (
                ((le_val >= 230) & (le_sat <= 30)).mean(axis=1) +
                ((re_val >= 230) & (re_sat <= 30)).mean(axis=1)
            ) * 0.5
            row_white = white_mask[:, inner_x1:inner_x2].mean(axis=1)
            is_bg_row = ~((edge_white > 0.32) | (row_white > 0.65))

            cym, need = proc_h // 2, 4
            top_p, run, found_up = 0, 0, False
            for idx in range(cym, -1, -1):
                if is_bg_row[idx]:
                    run += 1
                    if run >= need:
                        top_p, found_up = idx + run, True
                        break
                else:
                    run = 0
            if not found_up:
                top_p = 0

            bottom_p, run, found_down = proc_h, 0, False
            for idx in range(cym, proc_h):
                if is_bg_row[idx]:
                    run += 1
                    if run >= need:
                        bottom_p, found_down = idx - run + 1, True
                        break
                else:
                    run = 0
            if not found_down:
                bottom_p = proc_h

            x_left_p, x_right_p, y_top_p, y_bottom_p = left, right, top_p, bottom_p
        else:
            inner_x1, inner_x2 = max(0, x_left_p + 3), min(proc_w, x_right_p - 3)
            if inner_x2 <= inner_x1:
                inner_x1, inner_x2 = x_left_p, x_right_p
            val_roi, sat_roi, grad_roi = val[:, inner_x1:inner_x2], sat[:, inner_x1:inner_x2], grad[:, inner_x1:inner_x2]
            row_slice = small[:, inner_x1:inner_x2, :]
            row_med = np.median(row_slice, axis=1).astype(np.float32)
            dist_per_ch = np.abs(row_med - mask_bgr[None, :]).mean(axis=1)
            blue_shift = (row_med[:, 0] - row_med[:, 2]) - mask_blue

            row_white_ratio = ((val_roi >= 242) & (sat_roi < 25)).mean(axis=1)
            row_dark_ratio = (val_roi < 115).mean(axis=1)
            row_color_ratio = (sat_roi > 45).mean(axis=1)
            row_blue_ratio = ((row_slice[:, :, 0] - row_slice[:, :, 2]) > 8).mean(axis=1)
            row_strong_grad = (grad_roi > 35).mean(axis=1)
            row_grad = grad_roi.mean(axis=1)
            ui_pill_ratio = (((val_roi >= 242) & (sat_roi < 20) & (grad_roi < 15)).mean(axis=1))
            row_sat_med, row_val_med = np.median(sat_roi, axis=1), np.median(val_roi, axis=1)

            toolbar_like = (
                (ui_pill_ratio > 0.22) & (row_sat_med < 24) & (row_val_med > 188)
            ) | (
                (row_white_ratio > 0.50) & (row_strong_grad < 0.04) & (row_dark_ratio < 0.015) & (row_color_ratio < 0.025)
            ) | (
                (dist_per_ch < 20.0) & (row_sat_med < 26) & (row_val_med > 175)
            )

            top_photo_content = (
                (row_dark_ratio > 0.025) | (row_color_ratio > 0.035) | (row_blue_ratio > 0.25) |
                (row_strong_grad > 0.045) | (dist_per_ch > 19.0) | (np.abs(blue_shift) > 5.5)
            )
            bottom_photo_content = (
                (row_dark_ratio > 0.03) | (row_color_ratio > 0.04) | (row_blue_ratio > 0.30) |
                (row_strong_grad > 0.06) | (dist_per_ch > 22.0) | (np.abs(blue_shift) > 6.5) |
                ((row_white_ratio > 0.45) & (row_strong_grad > 0.02) & (~toolbar_like))
            )
            is_bg_top = (~top_photo_content) & ((dist_per_ch < 16.0) | (row_grad < 10.0))
            is_bg_bottom = ((~bottom_photo_content) & ((dist_per_ch < 18.0) | (row_grad < 12.0))) | toolbar_like

            cym, need = proc_h // 2, 4
            y_top_p, run, found_up = 0, 0, False
            for idx in range(cym, -1, -1):
                if is_bg_top[idx]:
                    run += 1
                    if run >= need:
                        y_top_p, found_up = idx + run, True
                        break
                else:
                    run = 0
            if not found_up:
                y_top_p = 0

            y_bottom_p, run, found_down = proc_h, 0, False
            for idx in range(cym, proc_h):
                if is_bg_bottom[idx]:
                    run += 1
                    if run >= need:
                        y_bottom_p, found_down = idx - run + 1, True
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

        x1 = max(0, min(W - 1, int(round(x_left_p / scale))))
        x2 = max(x1 + 1, min(W, int(round(x_right_p / scale))))
        y1 = max(0, min(H - 1, int(round(y_top_p / scale))))
        y2 = max(y1 + 1, min(H, int(round(y_bottom_p / scale))))

        full_gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
        full_gx = np.abs(cv2.Sobel(full_gray, cv2.CV_32F, 1, 0, ksize=3))
        full_gy = np.abs(cv2.Sobel(full_gray, cv2.CV_32F, 0, 1, ksize=3))

        hy1, hy2 = max(0, y1 + int((y2 - y1) * 0.15)), min(H, y2 - int((y2 - y1) * 0.15))
        if hy2 <= hy1:
            hy1, hy2 = y1, y2

        sx1, sx2 = max(0, x1 - 12), min(W, x1 + 13)
        if sx2 > sx1 and hy2 > hy1:
            prof = full_gx[hy1:hy2, sx1:sx2].mean(axis=0)
            if prof.max() > 7.0:
                x1 = min(W - 2, sx1 + int(np.argmax(prof)) + 1)

        sx1, sx2 = max(0, x2 - 12), min(W, x2 + 13)
        if sx2 > sx1 and hy2 > hy1:
            prof = full_gx[hy1:hy2, sx1:sx2].mean(axis=0)
            if prof.max() > 7.0:
                x2 = max(x1 + 2, sx1 + int(np.argmax(prof)) - 1)

        wx1, wx2 = max(0, x1 + int((x2 - x1) * 0.10)), min(W, x2 - int((x2 - x1) * 0.10))
        if wx2 <= wx1:
            wx1, wx2 = x1, x2

        sy1, sy2 = max(0, y1 - 10), min(H, y1 + 11)
        if sy2 > sy1 and wx2 > wx1:
            prof = full_gy[sy1:sy2, wx1:wx2].mean(axis=1)
            if prof.max() > 8.0:
                y1 = min(H - 2, sy1 + int(np.argmax(prof)) + 1)

        sy1, sy2 = max(0, y2 - 10), min(H, y2 + 11)
        if sy2 > sy1 and wx2 > wx1:
            prof = full_gy[sy1:sy2, wx1:wx2].mean(axis=1)
            if prof.max() > 8.0:
                y2 = max(y1 + 2, sy1 + int(np.argmax(prof)) - 1)

        inset = 1 if min(W, H) < 1200 else 2
        x1 = min(max(0, x1 + inset), W - 2)
        y1 = min(max(0, y1 + inset), H - 2)
        x2 = max(x1 + 2, min(W, x2 - inset))
        y2 = max(y1 + 2, min(H, y2 - inset))

        return x1, y1, max(1, min(W - x1, x2 - x1)), max(1, min(H - y1, y2 - y1))

        # 旧版灰色遮罩样式（保持原逻辑不变）
        y_band1, y_band2 = int(proc_h * 0.18), int(proc_h * 0.82)
        if y_band2 <= y_band1:
            y_band1, y_band2 = int(proc_h * 0.10), int(proc_h * 0.90)

        col_gx = gx[y_band1:y_band2, :].mean(axis=0)
        k_col = np.ones(5, dtype=np.float32) / 5.0
        col_gx_s = np.convolve(col_gx, k_col, mode="same")

        left_min, left_max = max(2, int(proc_w * 0.015)), max(3, int(proc_w * 0.22))
        right_min, right_max = min(proc_w - 3, int(proc_w * 0.78)), min(proc_w - 2, int(proc_w * 0.985))

        x_left_p = left_min + int(np.argmax(col_gx_s[left_min:left_max])) if left_max > left_min else int(proc_w * 0.06)
        x_right_p = right_min + int(np.argmax(col_gx_s[right_min:right_max])) if right_max > right_min else int(proc_w * 0.94)
        if x_right_p - x_left_p < proc_w * 0.35:
            x_left_p, x_right_p = int(proc_w * 0.06), int(proc_w * 0.94)

        cy1, cy2 = int(proc_h * 0.20), int(proc_h * 0.80)
        cx1, cx2 = int(proc_w * 0.20), int(proc_w * 0.80)
        if cy2 <= cy1:
            cy1, cy2 = 0, proc_h
        if cx2 <= cx1:
            cx1, cx2 = 0, proc_w

        center_white = float(((val[cy1:cy2, cx1:cx2] >= 230) & (sat[cy1:cy2, cx1:cx2] <= 28)).mean())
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
                left, right = int(proc_w * 0.05), int(proc_w * 0.95)

            inner_x1, inner_x2 = max(0, left + 3), min(proc_w, right - 3)
            if inner_x2 <= inner_x1:
                inner_x1, inner_x2 = left, right
            ew = max(4, int((inner_x2 - inner_x1) * 0.12))
            le_val, re_val = val[:, inner_x1:inner_x1 + ew], val[:, inner_x2 - ew:inner_x2]
            le_sat, re_sat = sat[:, inner_x1:inner_x1 + ew], sat[:, inner_x2 - ew:inner_x2]
            edge_white = (
                ((le_val >= 230) & (le_sat <= 30)).mean(axis=1) +
                ((re_val >= 230) & (re_sat <= 30)).mean(axis=1)
            ) * 0.5
            row_white = white_mask[:, inner_x1:inner_x2].mean(axis=1)
            is_bg_row = ~((edge_white > 0.32) | (row_white > 0.65))

            cym, need = proc_h // 2, 4
            top_p, run, found_up = 0, 0, False
            for idx in range(cym, -1, -1):
                if is_bg_row[idx]:
                    run += 1
                    if run >= need:
                        top_p, found_up = idx + run, True
                        break
                else:
                    run = 0
            if not found_up:
                top_p = 0

            bottom_p, run, found_down = proc_h, 0, False
            for idx in range(cym, proc_h):
                if is_bg_row[idx]:
                    run += 1
                    if run >= need:
                        bottom_p, found_down = idx - run + 1, True
                        break
                else:
                    run = 0
            if not found_down:
                bottom_p = proc_h

            x_left_p, x_right_p, y_top_p, y_bottom_p = left, right, top_p, bottom_p
        else:
            inner_x1, inner_x2 = max(0, x_left_p + 3), min(proc_w, x_right_p - 3)
            if inner_x2 <= inner_x1:
                inner_x1, inner_x2 = x_left_p, x_right_p
            val_roi, sat_roi, grad_roi = val[:, inner_x1:inner_x2], sat[:, inner_x1:inner_x2], grad[:, inner_x1:inner_x2]
            row_slice = small[:, inner_x1:inner_x2, :]
            row_med = np.median(row_slice, axis=1).astype(np.float32)
            dist_per_ch = np.abs(row_med - mask_bgr[None, :]).mean(axis=1)
            blue_shift = (row_med[:, 0] - row_med[:, 2]) - mask_blue

            row_white_ratio = ((val_roi >= 242) & (sat_roi < 25)).mean(axis=1)
            row_dark_ratio = (val_roi < 115).mean(axis=1)
            row_color_ratio = (sat_roi > 45).mean(axis=1)
            row_blue_ratio = ((row_slice[:, :, 0] - row_slice[:, :, 2]) > 8).mean(axis=1)
            row_strong_grad = (grad_roi > 35).mean(axis=1)
            row_grad = grad_roi.mean(axis=1)
            ui_pill_ratio = (((val_roi >= 242) & (sat_roi < 20) & (grad_roi < 15)).mean(axis=1))
            row_sat_med, row_val_med = np.median(sat_roi, axis=1), np.median(val_roi, axis=1)

            toolbar_like = (
                (ui_pill_ratio > 0.22) & (row_sat_med < 24) & (row_val_med > 188)
            ) | (
                (row_white_ratio > 0.50) & (row_strong_grad < 0.04) & (row_dark_ratio < 0.015) & (row_color_ratio < 0.025)
            ) | (
                (dist_per_ch < 20.0) & (row_sat_med < 26) & (row_val_med > 175)
            )

            top_photo_content = (
                (row_dark_ratio > 0.025) | (row_color_ratio > 0.035) | (row_blue_ratio > 0.25) |
                (row_strong_grad > 0.045) | (dist_per_ch > 19.0) | (np.abs(blue_shift) > 5.5)
            )
            bottom_photo_content = (
                (row_dark_ratio > 0.03) | (row_color_ratio > 0.04) | (row_blue_ratio > 0.30) |
                (row_strong_grad > 0.06) | (dist_per_ch > 22.0) | (np.abs(blue_shift) > 6.5) |
                ((row_white_ratio > 0.45) & (row_strong_grad > 0.02) & (~toolbar_like))
            )
            is_bg_top = (~top_photo_content) & ((dist_per_ch < 16.0) | (row_grad < 10.0))
            is_bg_bottom = ((~bottom_photo_content) & ((dist_per_ch < 18.0) | (row_grad < 12.0))) | toolbar_like

            cym, need = proc_h // 2, 4
            y_top_p, run, found_up = 0, 0, False
            for idx in range(cym, -1, -1):
                if is_bg_top[idx]:
                    run += 1
                    if run >= need:
                        y_top_p, found_up = idx + run, True
                        break
                else:
                    run = 0
            if not found_up:
                y_top_p = 0

            y_bottom_p, run, found_down = proc_h, 0, False
            for idx in range(cym, proc_h):
                if is_bg_bottom[idx]:
                    run += 1
                    if run >= need:
                        y_bottom_p, found_down = idx - run + 1, True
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

        x1 = max(0, min(W - 1, int(round(x_left_p / scale))))
        x2 = max(x1 + 1, min(W, int(round(x_right_p / scale))))
        y1 = max(0, min(H - 1, int(round(y_top_p / scale))))
        y2 = max(y1 + 1, min(H, int(round(y_bottom_p / scale))))

        full_gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
        full_gx = np.abs(cv2.Sobel(full_gray, cv2.CV_32F, 1, 0, ksize=3))
        full_gy = np.abs(cv2.Sobel(full_gray, cv2.CV_32F, 0, 1, ksize=3))

        hy1, hy2 = max(0, y1 + int((y2 - y1) * 0.15)), min(H, y2 - int((y2 - y1) * 0.15))
        if hy2 <= hy1:
            hy1, hy2 = y1, y2

        sx1, sx2 = max(0, x1 - 12), min(W, x1 + 13)
        if sx2 > sx1 and hy2 > hy1:
            prof = full_gx[hy1:hy2, sx1:sx2].mean(axis=0)
            if prof.max() > 7.0:
                x1 = min(W - 2, sx1 + int(np.argmax(prof)) + 1)

        sx1, sx2 = max(0, x2 - 12), min(W, x2 + 13)
        if sx2 > sx1 and hy2 > hy1:
            prof = full_gx[hy1:hy2, sx1:sx2].mean(axis=0)
            if prof.max() > 7.0:
                x2 = max(x1 + 2, sx1 + int(np.argmax(prof)) - 1)

        wx1, wx2 = max(0, x1 + int((x2 - x1) * 0.10)), min(W, x2 - int((x2 - x1) * 0.10))
        if wx2 <= wx1:
            wx1, wx2 = x1, x2

        sy1, sy2 = max(0, y1 - 10), min(H, y1 + 11)
        if sy2 > sy1 and wx2 > wx1:
            prof = full_gy[sy1:sy2, wx1:wx2].mean(axis=1)
            if prof.max() > 8.0:
                y1 = min(H - 2, sy1 + int(np.argmax(prof)) + 1)

        sy1, sy2 = max(0, y2 - 10), min(H, y2 + 11)
        if sy2 > sy1 and wx2 > wx1:
            prof = full_gy[sy1:sy2, wx1:wx2].mean(axis=1)
            if prof.max() > 8.0:
                y2 = max(y1 + 2, sy1 + int(np.argmax(prof)) - 1)

        inset = 1 if min(W, H) < 1200 else 2
        x1 = min(max(0, x1 + inset), W - 2)
        y1 = min(max(0, y1 + inset), H - 2)
        x2 = max(x1 + 2, min(W, x2 - inset))
        y2 = max(y1 + 2, min(H, y2 - inset))

        return x1, y1, max(1, min(W - x1, x2 - x1)), max(1, min(H - y1, y2 - y1))

    @staticmethod
    def save_with_quality(pil_img, out_path, fmt_label, quality):
        if fmt_label == "PNG (无损)":
            pil_img.save(out_path, format="PNG", optimize=True, compress_level=9)
        elif fmt_label == "JPG (高质量兼容)":
            pil_img.save(out_path, format="JPEG", quality=quality, optimize=True, progressive=True, subsampling=0)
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
                self.msg_queue.put(("log", f"[{idx}/{total}] 成功: {os.path.basename(path)} -> {w}x{h} | {ext.upper()} | {size_kb:.1f} KB"))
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
