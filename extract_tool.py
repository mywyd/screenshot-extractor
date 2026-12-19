import os
import json
import cv2
import numpy as np
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from PIL import Image, ImageTk
import threading
import queue

try:
    import windnd
    HAS_DND = True
except Exception:
    HAS_DND = False


FORMAT_OPTIONS = [
    "WebP (推荐·体积小画质高)",
    "JPG (高质量兼容)",
    "PNG (无损)"
]


class ScreenshotExtractorApp:
    def __init__(self, root):
        self.root = root
        self.root.title("截图内嵌图自动提取工具（轻量批量版）")
        self.root.geometry("1120x740")

        self.input_files = []
        self.msg_queue = queue.Queue()
        self.preview_img = None
        self.is_running = False

        self.config_path = self.get_config_path()
        self.config = self.load_config()

        self.output_dir = tk.StringVar(value=self.config.get("output_dir", ""))
        self.format_var = tk.StringVar(value=self.config.get("format", FORMAT_OPTIONS[0]))
        self.quality_var = tk.StringVar(value=str(self.config.get("quality", 95)))

        self.setup_ui()
        self.setup_dnd()
        self.root.after(100, self.poll_queue)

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

        ttk.Button(row1, text="选择图片", command=self.select_images).pack(side=tk.LEFT, padx=4)
        ttk.Button(row1, text="选择文件夹", command=self.select_folder).pack(side=tk.LEFT, padx=4)
        ttk.Button(row1, text="选择输出目录", command=self.select_output).pack(side=tk.LEFT, padx=4)

        self.btn_run = ttk.Button(row1, text="开始批量提取", command=self.start_process)
        self.btn_run.pack(side=tk.LEFT, padx=12)

        ttk.Label(row1, text="输出目录:").pack(side=tk.LEFT, padx=(15, 2))
        ttk.Entry(row1, textvariable=self.output_dir, width=40).pack(side=tk.LEFT, padx=2)
        ttk.Label(row1, text="（自动记住上次目录；留空则存到原图旁“提取结果”）", foreground="#666").pack(side=tk.LEFT)

        row2 = ttk.Frame(top)
        row2.pack(fill=tk.X)

        ttk.Label(row2, text="输出格式:").pack(side=tk.LEFT, padx=(0, 4))
        fmt_box = ttk.Combobox(
            row2,
            textvariable=self.format_var,
            values=FORMAT_OPTIONS,
            state="readonly",
            width=26
        )
        fmt_box.pack(side=tk.LEFT, padx=(0, 16))

        ttk.Label(row2, text="质量 (1-100):").pack(side=tk.LEFT, padx=(0, 4))
        ttk.Spinbox(row2, from_=1, to=100, textvariable=self.quality_var, width=6).pack(side=tk.LEFT, padx=(0, 12))
        ttk.Label(row2, text="PNG 为无损压缩，忽略质量值；JPG/WebP 推荐 95", foreground="#666").pack(side=tk.LEFT)

        tips = ttk.Label(
            self.root,
            text="支持把图片或整个文件夹拖进窗口 | 可从列表移除指定文件 | 自动识别中间唯一主图并裁剪",
            padding=(10, 4),
            foreground="#0b61a4"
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

    def setup_dnd(self):
        if HAS_DND:
            windnd.hook_dropfiles(self.root, func=self.on_drop)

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
    def refine_box(img, x, y, w, h):
        H, W = img.shape[:2]
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)

        gx = np.abs(cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3))
        gy = np.abs(cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3))

        margin_x = max(25, int(W * 0.07))
        margin_y = max(10, int(H * 0.03))

        lx1 = max(0, x - margin_x)
        lx2 = min(W - 1, x + margin_x)
        rx1 = max(0, x + w - margin_x)
        rx2 = min(W - 1, x + w + margin_x)

        y1 = max(0, y)
        y2 = min(H, y + h)

        if lx2 > lx1 and y2 > y1:
            col_prof = gx[y1:y2, lx1:lx2].mean(axis=0)
            x = lx1 + int(np.argmax(col_prof))
        if rx2 > rx1 and y2 > y1:
            col_prof = gx[y1:y2, rx1:rx2].mean(axis=0)
            new_x2 = rx1 + int(np.argmax(col_prof))
            if new_x2 > x + 20:
                w = new_x2 - x

        x1 = max(0, x)
        x2 = min(W, x + w)

        ty1 = max(0, y - margin_y)
        ty2 = min(H - 1, y + margin_y)
        by1 = max(0, y + h - margin_y)
        by2 = min(H - 1, y + h + margin_y)

        if ty2 > ty1 and x2 > x1:
            row_prof = gy[ty1:ty2, x1:x2].mean(axis=1)
            y = ty1 + int(np.argmax(row_prof))
        if by2 > by1 and x2 > x1:
            row_prof = gy[by1:by2, x1:x2].mean(axis=1)
            new_y2 = by1 + int(np.argmax(row_prof))
            if new_y2 > y + 20:
                h = new_y2 - y

        inset = 2
        x = min(max(0, x + inset), W - 2)
        y = min(max(0, y + inset), H - 2)
        w = max(10, min(w - 2 * inset, W - x))
        h = max(10, min(h - 2 * inset, H - y))

        return x, y, w, h

    @classmethod
    def scan_horizontal_photo_bounds(cls, img, x, y, w, h):
        H, W = img.shape[:2]
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)

        gx = np.abs(cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3))
        gy = np.abs(cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3))
        grad = np.sqrt(gx * gx + gy * gy)

        sat = hsv[:, :, 1].astype(np.float32)
        val = hsv[:, :, 2].astype(np.float32)

        gray_bg = (sat < 35) & (val > 105) & (grad < 28)
        fg = (~gray_bg).astype(np.float32)

        y1 = max(0, y + int(h * 0.08))
        y2 = min(H, y + int(h * 0.92))
        if y2 <= y1:
            y1, y2 = max(0, y), min(H, y + h)

        col_fg = fg[y1:y2, :].mean(axis=0)
        kernel = np.ones(5, dtype=np.float32) / 5.0
        col_smooth = np.convolve(col_fg, kernel, mode="same")

        col_gx = gx[y1:y2, :].mean(axis=0)

        cx = int(x + w / 2)
        cx = min(max(cx, 0), W - 1)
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

        right = x + w - 1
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

        new_x = int(left)
        new_w = int(right - left + 1)
        return new_x, y, new_w, h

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

        fg = (sat > 35) | (val < 145) | (grad > 28)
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
            x, y, w, h = cv2.boundingRect(cnt)
            area = w * h
            area_ratio = area / float(total_area)
            aspect = w / float(max(h, 1))

            if area_ratio < 0.08 or area_ratio > 0.90:
                continue
            if w < proc_w * 0.22 or h < proc_h * 0.12:
                continue
            if aspect < 0.45 or aspect > 4.2:
                continue

            cx = x + w / 2.0
            cy = y + h / 2.0
            norm_cx = cx / proc_w
            norm_cy = cy / proc_h

            if norm_cy < 0.15 or norm_cy > 0.88:
                continue

            roi_sat = sat[y:y + h, x:x + w]
            roi_grad = grad[y:y + h, x:x + w]
            fill_ratio = cv2.contourArea(cnt) / float(max(area, 1))

            color_score = float(np.mean(roi_sat)) / 255.0
            texture_score = float(np.mean(roi_grad)) / 80.0
            center_score = 1.0 - min(1.0, ((norm_cx - 0.5) ** 2 + (norm_cy - 0.5) ** 2) ** 0.5 * 2.2)
            size_score = min(area_ratio / 0.55, 1.0)

            score = (
                0.35 * color_score +
                0.30 * min(texture_score, 1.2) +
                0.15 * center_score +
                0.12 * size_score +
                0.08 * min(fill_ratio, 1.0)
            )

            if score > best_score:
                best_score = score
                best = (x, y, w, h)

        if best is None:
            x = int(W * 0.07)
            y = int(H * 0.20)
            w = int(W * 0.86)
            h = int(H * 0.60)
        else:
            x, y, w, h = best
            x = int(x / scale)
            y = int(y / scale)
            w = int(w / scale)
            h = int(h / scale)

        x, y, w, h = cls.refine_box(img, x, y, w, h)
        x, y, w, h = cls.scan_horizontal_photo_bounds(img, x, y, w, h)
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
        else:  # WebP
            try:
                pil_img.save(out_path, format="WEBP", quality=quality, method=6)
            except Exception:
                # 极端情况下回退到 OpenCV 编码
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

        base_out = self.output_dir.get().strip()
        fmt_label = self.format_var.get()

        fmt_map = {
            "WebP (推荐·体积小画质高)": ("webp", "WEBP"),
            "JPG (高质量兼容)": ("jpg", "JPEG"),
            "PNG (无损)": ("png", "PNG"),
        }
        ext, pil_fmt = fmt_map.get(fmt_label, ("webp", "WEBP"))

        try:
            quality = int(str(self.quality_var.get()).strip())
            quality = max(1, min(100, quality))
        except Exception:
            quality = 95

        success = 0

        for idx, path in enumerate(files, 1):
            try:
                img = self.imread_unicode(path)
                if img is None:
                    self.msg_queue.put(("log", f"[跳过] 读取失败: {os.path.basename(path)}"))
                    continue

                x, y, w, h = self.extract_main_embedded(img)
                crop = img[y:y + h, x:x + w].copy()

                if base_out:
                    out_dir = base_out
                else:
                    out_dir = os.path.join(os.path.dirname(path), "提取结果")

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


if __name__ == "__main__":
    root = tk.Tk()
    app = ScreenshotExtractorApp(root)
    root.mainloop()
