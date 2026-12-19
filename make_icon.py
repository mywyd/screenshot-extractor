# -*- coding: utf-8 -*-
# 作者：李 明
# 日期：2026-12-19
# 用途：生成软件图标 app.ico / app.png

import os
import numpy as np
from PIL import Image, ImageDraw, ImageFilter


def linear_gradient(size, c1, c2):
    w, h = size
    y = np.linspace(0, 1, h, dtype=np.float32)[:, None]
    x = np.linspace(0, 1, w, dtype=np.float32)[None, :]
    t = np.clip((x * 0.55 + y * 0.45), 0, 1)
    arr = np.zeros((h, w, 3), dtype=np.float32)
    for i in range(3):
        arr[:, :, i] = c1[i] * (1 - t) + c2[i] * t
    return Image.fromarray(arr.astype(np.uint8), "RGB")


def rounded_mask(size, radius):
    m = Image.new("L", size, 0)
    d = ImageDraw.Draw(m)
    d.rounded_rectangle((0, 0, size[0] - 1, size[1] - 1), radius=radius, fill=255)
    return m


def paste_rounded(base, layer, box, radius):
    x1, y1, x2, y2 = box
    w, h = x2 - x1, y2 - y1
    mask = rounded_mask((w, h), radius)
    base.paste(layer, (x1, y1), mask)


def make_icon():
    S = 1024
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))

    # 1. 深蓝渐变圆角底
    bg = linear_gradient((S, S), (9, 46, 82), (18, 124, 184)).convert("RGBA")
    bg_mask = rounded_mask((S, S), 220)
    img.paste(bg, (0, 0), bg_mask)

    # 2. 顶部柔和高光
    glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((260, -260, 900, 380), fill=(90, 200, 255, 48))
    glow = glow.filter(ImageFilter.GaussianBlur(90))
    img = Image.alpha_composite(img, glow)

    # 3. 截图窗口外层卡片（代表文章/阅读页）
    card_w, card_h = 684, 664
    card = Image.new("RGBA", (card_w, card_h), (242, 245, 248, 255))
    cd = ImageDraw.Draw(card)

    # 上下/左右灰色遮罩区
    mask_gray = (214, 221, 229, 255)
    cd.rectangle((0, 0, card_w, 150), fill=mask_gray)
    cd.rectangle((0, card_h - 150, card_w, card_h), fill=mask_gray)
    cd.rectangle((0, 150, 80, card_h - 150), fill=mask_gray)
    cd.rectangle((card_w - 80, 150, card_w, card_h - 150), fill=mask_gray)

    # 遮罩区淡文字线
    line_col = (182, 192, 204, 255)
    cd.rounded_rectangle((120, 52, 560, 72), radius=10, fill=line_col)
    cd.rounded_rectangle((120, 92, 460, 110), radius=9, fill=line_col)
    cd.rounded_rectangle((120, card_h - 112, 520, card_h - 92), radius=10, fill=line_col)
    cd.rounded_rectangle((120, card_h - 72, 420, card_h - 54), radius=9, fill=line_col)

    # 4. 中间目标主图（蓝天+太阳+山峦）
    px1, py1, px2, py2 = 80, 150, card_w - 80, card_h - 150
    pw, ph = px2 - px1, py2 - py1
    photo = linear_gradient((pw, ph), (62, 184, 242), (224, 245, 252)).convert("RGBA")
    pd = ImageDraw.Draw(photo)

    # 太阳
    pd.ellipse((pw - 210, 46, pw - 100, 156), fill=(255, 200, 64, 255))

    # 远山
    pd.polygon(
        [(0, ph), (0, int(ph * 0.66)), (int(pw * 0.28), int(ph * 0.40)),
         (int(pw * 0.55), int(ph * 0.68)), (int(pw * 0.78), int(ph * 0.45)),
         (pw, int(ph * 0.70)), (pw, ph)],
        fill=(2, 136, 194, 255)
    )
    # 近山
    pd.polygon(
        [(0, ph), (0, int(ph * 0.80)), (int(pw * 0.35), int(ph * 0.58)),
         (int(pw * 0.68), int(ph * 0.82)), (pw, int(ph * 0.62)), (pw, ph)],
        fill=(1, 87, 155, 255)
    )

    paste_rounded(card, photo, (px1, py1, px2, py2), 34)

    # 卡片贴到底图
    paste_rounded(img, card, (170, 180, 170 + card_w, 180 + card_h), 64)

    # 5. 四角白色取景框（带深色投影）
    bracket_len = 118
    bracket_w = 30
    corners = [
        (px1 + 170 - 18, py1 + 180 - 18, 1, 1),
        (px2 + 170 + 18, py1 + 180 - 18, -1, 1),
        (px1 + 170 - 18, py2 + 180 + 18, 1, -1),
        (px2 + 170 + 18, py2 + 180 + 18, -1, -1),
    ]

    shadow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    for cx, cy, dx, dy in corners:
        hx1 = cx if dx > 0 else cx - bracket_len
        hx2 = cx + bracket_len if dx > 0 else cx
        hy1 = cy if dy > 0 else cy - bracket_w
        hy2 = cy + bracket_w if dy > 0 else cy
        sd.rounded_rectangle((hx1 + 6, hy1 + 8, hx2 + 6, hy2 + 8), radius=bracket_w // 2, fill=(0, 0, 0, 110))

        vx1 = cx if dx > 0 else cx - bracket_w
        vx2 = cx + bracket_w if dx > 0 else cx
        vy1 = cy if dy > 0 else cy - bracket_len
        vy2 = cy + bracket_len if dy > 0 else cy
        sd.rounded_rectangle((vx1 + 6, vy1 + 8, vx2 + 6, vy2 + 8), radius=bracket_w // 2, fill=(0, 0, 0, 110))

    shadow = shadow.filter(ImageFilter.GaussianBlur(8))
    img = Image.alpha_composite(img, shadow)

    fg = ImageDraw.Draw(img)
    white = (255, 255, 255, 255)
    for cx, cy, dx, dy in corners:
        hx1 = cx if dx > 0 else cx - bracket_len
        hx2 = cx + bracket_len if dx > 0 else cx
        hy1 = cy if dy > 0 else cy - bracket_w
        hy2 = cy + bracket_w if dy > 0 else cy
        fg.rounded_rectangle((hx1, hy1, hx2, hy2), radius=bracket_w // 2, fill=white)

        vx1 = cx if dx > 0 else cx - bracket_w
        vx2 = cx + bracket_w if dx > 0 else cx
        vy1 = cy if dy > 0 else cy - bracket_len
        vy2 = cy + bracket_len if dy > 0 else cy
        fg.rounded_rectangle((vx1, vy1, vx2, vy2), radius=bracket_w // 2, fill=white)

    # 输出
    icon_256 = img.resize((256, 256), Image.Resampling.LANCZOS)
    icon_256.save("app.png")
    icon_256.save(
        "app.ico",
        format="ICO",
        sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (24, 24), (16, 16)]
    )
    print("已生成 app.ico 和 app.png")


if __name__ == "__main__":
    make_icon()
