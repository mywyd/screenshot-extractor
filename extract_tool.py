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

        ly1 = int(proc_h * 0.25)
        ly2 = int(proc_h * 0.75)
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

        if mask_val > 232.0 and mask_sat < 26.0:
            white_card = cls.extract_white_card_full(img)
            if white_card is not None:
                x1, y1, w, h = white_card
                return x1, y1, w, h

            small_f = small.astype(np.float32)
            diff_bg = np.abs(small_f - mask_bgr[None, None, :]).mean(axis=2)
            B = small_f[:, :, 0]
            R = small_f[:, :, 2]

            is_canvas_pix = (
                ((val >= 225.0) & (sat <= 16.0) & (grad <= 14.0)) |
                ((diff_bg < 18.0) & (sat <= 16.0) & (grad <= 14.0))
            )
            fg_photo = (~is_canvas_pix).astype(np.float32)

            cy1 = int(proc_h * 0.22)
            cy2 = int(proc_h * 0.78)
            cx1 = int(proc_w * 0.20)
            cx2 = int(proc_w * 0.80)
            if cy2 <= cy1:
                cy1, cy2 = 0, proc_h
            if cx2 <= cx1:
                cx1, cx2 = 0, proc_w

            center_color = float((sat[cy1:cy2, cx1:cx2] > 25.0).mean())
            center_canvas = float(is_canvas_pix[cy1:cy2, cx1:cx2].mean())
            center_dark = float((val[cy1:cy2, cx1:cx2] < 170.0).mean())
            is_true_doc = (center_color < 0.025) and (center_canvas > 0.55) and (center_dark < 0.12)

            if is_true_doc:
                k_open = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
                text_u8 = cv2.morphologyEx(fg_photo.astype(np.uint8) * 255, cv2.MORPH_OPEN, k_open)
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
                my1 = int(proc_h * 0.34)
                my2 = int(proc_h * 0.66)
                if my2 <= my1:
                    my1, my2 = int(proc_h * 0.25), int(proc_h * 0.75)
                col_fg = fg_photo[my1:my2, :].mean(axis=0)
                col_s = np.convolve(col_fg, np.ones(5, dtype=np.float32) / 5.0, mode="same")

                col_mask = col_s > 0.28
                x_left_p, x_right_p = cls.longest_true_run(col_mask, bridge_gap=6, anchor=proc_w // 2)

                if x_right_p - x_left_p < proc_w * 0.35:
                    col_gx = gx[my1:my2, :].mean(axis=0)
                    col_gx_s = np.convolve(col_gx, np.ones(5, dtype=np.float32) / 5.0, mode="same")
                    left_min = max(2, int(proc_w * 0.015))
                    left_max = max(left_min + 1, int(proc_w * 0.25))
                    right_min = min(proc_w - 3, int(proc_w * 0.75))
                    right_max = min(proc_w - 2, int(proc_w * 0.985))
                    x_left_p = left_min + int(np.argmax(col_gx_s[left_min:left_max])) if left_max > left_min else int(proc_w * 0.05)
                    x_right_p = right_min + int(np.argmax(col_gx_s[right_min:right_max])) if right_max > right_min else int(proc_w * 0.95)

                x_left_p = max(0, min(proc_w - 1, int(x_left_p)))
                x_right_p = max(x_left_p + 2, min(proc_w, int(x_right_p)))

                for side in ("left", "right"):
                    if side == "left":
                        ss1 = max(0, x_left_p - 4)
                        ss2 = min(proc_w, x_left_p + 5)
                    else:
                        ss1 = max(0, x_right_p - 5)
                        ss2 = min(proc_w, x_right_p + 4)
                    if ss2 > ss1:
                        prof = gx[my1:my2, ss1:ss2].mean(axis=0)
                        if prof.max() > 6.0:
                            peak = ss1 + int(np.argmax(prof))
                            if side == "left":
                                if abs(peak - x_left_p) <= 4:
                                    x_left_p = min(proc_w - 2, peak + 1)
                            else:
                                if abs(peak - x_right_p) <= 4:
                                    x_right_p = max(x_left_p + 2, peak - 1)

                span_w = max(1, x_right_p - x_left_p)

                ss1 = x_left_p + max(2, int(span_w * 0.015))
                ss2 = max(ss1 + 2, x_left_p + int(span_w * 0.06))
                ss3 = min(x_right_p - 2, x_right_p - int(span_w * 0.06))
                ss4 = max(ss3 + 2, x_right_p - max(2, int(span_w * 0.015)))
                ss2 = min(ss2, x_right_p)
                ss3 = max(ss3, x_left_p)

                in_x1 = x_left_p + int(span_w * 0.12)
                in_x2 = x_right_p - int(span_w * 0.12)
                if in_x2 <= in_x1:
                    in_x1, in_x2 = x_left_p, x_right_p

                # 严格纯白画布：只在左右两侧同时为纯白且核心无内容时判为 UI 行
                strict_canvas = (val >= 245.0) & (sat <= 10.0) & (grad <= 8.0)
                left_canvas = strict_canvas[:, ss1:ss2].mean(axis=1)
                right_canvas = strict_canvas[:, ss3:ss4].mean(axis=1)
                both_canvas = (left_canvas > 0.60) & (right_canvas > 0.60)

                core_white = strict_canvas[:, in_x1:in_x2].mean(axis=1)
                core_color = (sat[:, in_x1:in_x2] > 18.0).mean(axis=1)
                core_dark = (val[:, in_x1:in_x2] < 155.0).mean(axis=1)
                core_grad = (grad[:, in_x1:in_x2] > 18.0).mean(axis=1)
                core_busy = (core_color > 0.03) | (core_dark > 0.03) | (core_grad > 0.03)

                is_ui_row = both_canvas & (~core_busy)

                ay1 = int(proc_h * 0.30)
                ay2 = int(proc_h * 0.70)
                if ay2 <= ay1:
                    ay1, ay2 = 0, proc_h
                photo_score = core_color * 2.0 + core_dark * 2.0 + core_grad * 2.0 + (1.0 - core_white)
                anchor = ay1 + int(np.argmax(photo_score[ay1:ay2]))

                need = 3
                y_top_p = 0
                run = 0
                found_up = False
                for idx in range(anchor, -1, -1):
                    if is_ui_row[idx]:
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
                    if is_ui_row[idx]:
                        run += 1
                        if run >= need:
                            y_bottom_p = idx - run + 1
                            found_down = True
                            break
                    else:
                        run = 0
                if not found_down:
                    y_bottom_p = proc_h

                while y_bottom_p > anchor + 10 and is_ui_row[y_bottom_p - 1]:
                    y_bottom_p -= 1

                while y_top_p < y_bottom_p - 2 and is_ui_row[y_top_p]:
                    y_top_p += 1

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

            sx1 = max(0, x1 - 6)
            sx2 = min(W, x1 + 7)
            if sx2 > sx1 and hy2 > hy1:
                prof = full_gx[hy1:hy2, sx1:sx2].mean(axis=0)
                if prof.max() > 6.0:
                    peak_x1 = sx1 + int(np.argmax(prof))
                    if abs(peak_x1 - x1) <= 5:
                        x1 = min(W - 2, peak_x1 + 1)

            sx1 = max(0, x2 - 7)
            sx2 = min(W, x2 + 6)
            if sx2 > sx1 and hy2 > hy1:
                prof = full_gx[hy1:hy2, sx1:sx2].mean(axis=0)
                if prof.max() > 6.0:
                    peak_x2 = sx1 + int(np.argmax(prof))
                    if abs(peak_x2 - x2) <= 5:
                        x2 = max(x1 + 2, peak_x2 - 1)

            wx1 = max(0, x1 + int((x2 - x1) * 0.12))
            wx2 = min(W, x2 - int((x2 - x1) * 0.12))
            if wx2 <= wx1:
                wx1, wx2 = x1, x2

            sy1 = max(0, y1 - 4)
            sy2 = min(H, y1 + 5)
            if sy2 > sy1 and wx2 > wx1:
                prof = full_gy[sy1:sy2, wx1:wx2].mean(axis=1)
                if prof.max() > 6.0:
                    peak_y1 = sy1 + int(np.argmax(prof))
                    if abs(peak_y1 - y1) <= 4:
                        y1 = min(H - 2, peak_y1 + 1)

            sy1 = max(0, y2 - 5)
            sy2 = min(H, y2 + 4)
            if sy2 > sy1 and wx2 > wx1:
                prof = full_gy[sy1:sy2, wx1:wx2].mean(axis=1)
                if prof.max() > 6.0:
                    peak_y2 = sy1 + int(np.argmax(prof))
                    if abs(peak_y2 - y2) <= 4:
                        y2 = max(y1 + 2, peak_y2 - 1)

            inset_x = max(3, int(W * 0.0035))
            inset_y = max(3, int(H * 0.0035))
            x1 = min(max(0, x1 + inset_x), W - 2)
            y1 = min(max(0, y1 + inset_y), H - 2)
            x2 = max(x1 + 2, min(W, x2 - inset_x))
            y2 = max(y1 + 2, min(H, y2 - inset_y))

            w = max(1, min(W - x1, x2 - x1))
            h = max(1, min(H - y1, y2 - y1))
            return x1, y1, w, h

        # 旧版灰色遮罩样式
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
            inner_x1 = max(0, x_left_p + 3)
            inner_x2 = min(proc_w, x_right_p - 3)
            if inner_x2 <= inner_x1:
                inner_x1, inner_x2 = x_left_p, x_right_p

            val_roi = val[:, inner_x1:inner_x2]
            sat_roi = sat[:, inner_x1:inner_x2]
            grad_roi = grad[:, inner_x1:inner_x2]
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
