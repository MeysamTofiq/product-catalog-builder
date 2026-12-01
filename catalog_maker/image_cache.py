# -*- coding: utf-8 -*-
"""
image_cache — پردازش و کش تصاویر محصول (PNG شفاف با نسبت‌های متفاوت).

- حاشیه‌ی شفاف با bounding box آلفا بریده می‌شود (trim).
- کالا با حفظ نسبت و پدینگ تم، وسط‌چین داخل کادر با نسبت واقعی کادر می‌نشیند.
- سایه‌ی زیر کالا با Pillow داخل تصویر «پخته» می‌شود (نه filter در CSS).
- خروجی WebP/PNG/JPEG با حفظ آلفا؛ کیفیت/اندازه از کلید images.* تم.
- کلید کش = مسیر + mtime + «همه‌ی پارامترهای تم» → با تغییر تنظیمات فقط
  تصاویری که واقعاً وابسته‌اند دوباره ساخته می‌شوند.
"""

from __future__ import annotations

import hashlib
import json
import os

from PIL import Image, ImageDraw, ImageFilter

# کیفیت → (حد کادر، کیفیت ذخیره)
QUALITY_MAP = {"print": (800, 85), "medium": (520, 75), "light": (400, 72)}


def program_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def resolve_path(path: str) -> str:
    """مسیرهای نسبی نسبت به پوشه‌ی برنامه حل می‌شوند (بدون حساسیت به بزرگی حروف)."""
    if not path:
        return ""
    if os.path.isabs(path) and os.path.isfile(path):
        return path
    cand = path if os.path.isabs(path) else os.path.join(program_root(), path)
    if os.path.isfile(cand):
        return cand
    # جست‌وجوی بدون حساسیت به بزرگی حروف در همان پوشه
    folder = os.path.dirname(cand) or "."
    name = os.path.basename(cand).lower()
    try:
        for fn in os.listdir(folder):
            if fn.lower() == name and os.path.isfile(os.path.join(folder, fn)):
                return os.path.join(folder, fn)
    except OSError:
        pass
    return cand


def image_params_from_theme(theme: dict, box_w_mm: float, box_h_mm: float) -> dict:
    """پارامترهای پردازش تصویر از تم (برای کلید کش هم استفاده می‌شود)."""
    q = theme.get("images.quality", "light")
    cap, qval = QUALITY_MAP.get(q, QUALITY_MAP["light"])
    return dict(
        fit=theme.get("images.fit_mode", "contain"),
        padding=int(theme.get("images.padding", 5)),
        fill=float(theme.get("images.fill_ratio", 0.9)),
        max_upscale=float(theme.get("images.max_upscale", 1.5)),
        normalize=bool(theme.get("images.normalize", True)),
        bg_mode=theme.get("images.box_bg_mode", "theme"),
        bg_color=theme.get("card.image_bg", "#F7FAFC") if theme.get("images.box_bg_mode", "theme") == "theme"
                 else theme.get("images.box_color", "#F7FAFC"),
        bg_g1=theme.get("images.box_gradient_start", "#FFFFFF"),
        bg_g2=theme.get("images.box_gradient_end", "#DCE7EE"),
        bg_angle=int(theme.get("images.box_gradient_angle", 180)),
        shadow=bool(theme.get("images.shadow_enabled", False)),
        sh_color=theme.get("images.shadow_color", "#212A3A"),
        sh_strength=float(theme.get("images.shadow_strength", 0.28)),
        sh_offset=int(theme.get("images.shadow_offset", 6)),
        cap=cap, quality=qval,
        fmt=theme.get("images.output_format", "webp"),
        box_w=float(box_w_mm), box_h=float(box_h_mm),
    )


def params_hash(params: dict) -> str:
    return hashlib.md5(json.dumps(params, sort_keys=True).encode()).hexdigest()[:12]


def prepare_downscaled(path: str, cap_px: int = 1200, quality: int = 82,
                       fmt: str = "jpeg") -> str:
    """نسخه‌ی سبک‌شده‌ی عکس دکوراتیو/لوگو برای PDF؛ کش بر اساس mtime و قالب.

    لوگوها معمولاً PNG بزرگ با آلفا هستند و Chromium آن‌ها را به‌صورت بیت‌مپ
    خام (چند مگابایت) در PDF می‌گذارد؛ پیش‌کوچک‌سازی تا حد امکان جلوی آن را
    می‌گیرد. fmt=png برای حفظ شفافیت.
    """
    src = resolve_path(path)
    if not src or not os.path.isfile(src):
        return ""
    cache_dir = os.path.join(os.path.expanduser("~"), ".catalog_maker_cache", "decor")
    os.makedirs(cache_dir, exist_ok=True)
    st = os.stat(src)
    key = hashlib.md5(f"{os.path.abspath(src)}|{st.st_mtime_ns}|{cap_px}|{quality}|{fmt}".encode()).hexdigest()[:16]
    ext = ".jpg" if fmt == "jpeg" else ".png"
    out = os.path.join(cache_dir, key + ext)
    if os.path.isfile(out):
        return out
    img = Image.open(src)
    img.thumbnail((cap_px, cap_px), Image.LANCZOS)
    if fmt == "jpeg":
        img = img.convert("RGB")
        img.save(out, "JPEG", quality=quality, optimize=True)
    else:
        if img.mode not in ("RGBA", "RGB"):
            img = img.convert("RGBA")
        img.save(out, "PNG", optimize=True)
    return out


def prepare_sky_page(sky_path: str, w_px: int, h_px: int, tri, page_bg: str = "#FFFFFF",
                     opacity: float = 1.0, quality: int = 85) -> str:
    """بختن پس‌زمینه‌ی صفحه‌ی ورودی بخش: آسمان داخل مثلث + سفید در مابقی.

    خروجی JPEG با ابعاد دقیقاً برابر اندازه‌ی نمایش (CSS px) تا Chromium آن را
    بدون رستر و دست‌نخورده در PDF جاسازی کند (حجم چند ده کیلوبایت).
    tri = (fx_top, fx_apex, fy_apex) به‌صورت کسر عرض/ارتفاع.
    """
    src = resolve_path(sky_path)
    if not src or not os.path.isfile(src):
        return ""
    cache_dir = os.path.join(os.path.expanduser("~"), ".catalog_maker_cache", "decor")
    os.makedirs(cache_dir, exist_ok=True)
    st = os.stat(src)
    key = hashlib.md5(f"{os.path.abspath(src)}|{st.st_mtime_ns}|{w_px}|{h_px}|{tri}|{page_bg}|{opacity:.2f}".encode()).hexdigest()[:16]
    out = os.path.join(cache_dir, key + ".jpg")
    if os.path.isfile(out):
        return out

    bg = _hex_to_rgba(page_bg, (255, 255, 255, 255))[:3]
    canvas = Image.new("RGB", (w_px, h_px), bg)
    sky = Image.open(src).convert("RGB")
    # cover-crop: پر کردن کل بوم با حفظ نسبت
    sw, sh = sky.size
    scale = max(w_px / sw, h_px / sh)
    new_size = (max(1, round(sw * scale)), max(1, round(sh * scale)))
    sky = sky.resize(new_size, Image.LANCZOS)
    x = (w_px - new_size[0]) // 2
    y = (h_px - new_size[1]) // 2
    fx_top, fx_ax, fy_ay = tri
    pts = [(0, fx_top * h_px), (fx_ax * w_px, fy_ay * h_px), (0, h_px)]
    mask = Image.new("L", (w_px, h_px), 0)
    ImageDraw.Draw(mask).polygon(pts, fill=255)
    if opacity < 0.999:
        sky = Image.blend(sky, Image.new("RGB", sky.size, bg), 1 - opacity)
    # برش مرکزی cover (چون scale=max همیشه کل بوم پوشیده می‌شود)
    x0, y0 = max(0, -x), max(0, -y)
    region = sky.crop((x0, y0, x0 + w_px, y0 + h_px))
    canvas.paste(region, (0, 0), mask)
    canvas.save(out, "JPEG", quality=quality, optimize=True)
    return out


def _hex_to_rgba(s: str, default=(0, 0, 0, 0)):
    h = (s or "").lstrip("#")
    try:
        if len(h) == 6:
            return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 255)
        if len(h) == 8:
            return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), int(h[6:8], 16))
    except ValueError:
        pass
    return default


def _gradient_bg(w: int, h: int, c1, c2, angle: int) -> Image.Image:
    """گرادیان خطی ساده؛ برای زاویه فقط جهت عمودی/افقی متمایز می‌شود (PDF-safe)."""
    import math
    rad = math.radians(angle % 360)
    dx, dy = math.cos(rad), -math.sin(rad)
    horizontal = abs(dx) >= abs(dy)
    if horizontal:
        lo, hi = sorted((0.0, dx * w))
        span = max(1.0, hi - lo)
        strip = Image.new("RGBA", (w, 1))
        spx = strip.load()
        for x in range(w):
            t = min(1.0, max(0.0, (abs(dx * x) - lo) / span))
            if dx < 0:
                t = 1.0 - t
            spx[x, 0] = tuple(round(c1[i] + (c2[i] - c1[i]) * t) for i in range(4))
        return strip.resize((w, h))
    lo, hi = sorted((0.0, dy * h))
    span = max(1.0, hi - lo)
    strip = Image.new("RGBA", (1, h))
    spx = strip.load()
    for y in range(h):
        t = min(1.0, max(0.0, (abs(dy * y) - lo) / span))
        if dy < 0:
            t = 1.0 - t
        spx[0, y] = tuple(round(c1[i] + (c2[i] - c1[i]) * t) for i in range(4))
    return strip.resize((w, h))


class ImageProcessor:
    """پردازش تصاویر محصول بر اساس تم؛ خروجی فایل آماده‌ی HTML در cache."""

    def __init__(self, theme: dict, box_w_mm: float = 40.0, box_h_mm: float = 34.0,
                 cache_dir: str | None = None):
        self.cache_dir = cache_dir or os.path.join(os.path.expanduser("~"), ".catalog_maker_cache", "v2")
        os.makedirs(self.cache_dir, exist_ok=True)
        self.params = image_params_from_theme(theme, box_w_mm, box_h_mm)
        self.phash = params_hash(self.params)
        self._placeholder_path: str | None = None

    def _effective_fmt(self) -> str:
        """انتخاب هوشمند قالب خروجی.

        Chromium عکس JPEG را در PDF دست‌نخورده نگه می‌دارد (چند ده KB) ولی
        تصاویر شفاف را به پیکسل خام + Flate تبدیل می‌کند (چند صد KB). پس هرگاه
        شفافیت لازم نباشد (زمینه ساده/رنگ تم و بدون سایه)، روی JPEG فلت می‌کنیم.
        """
        p = self.params
        needs_alpha = p["bg_mode"] in ("transparent", "gradient") or p["shadow"]
        fmt = p["fmt"]
        if not needs_alpha:
            return "jpeg" if fmt in ("webp", "jpeg") else "png"
        return fmt

    def _ext(self) -> str:
        return {"webp": ".webp", "png": ".png", "jpeg": ".jpg"}[self._effective_fmt()]

    # ------------------------------------------------------------- API اصلی
    def process(self, src_path: str) -> str:
        src = resolve_path(src_path)
        if not src or not os.path.isfile(src):
            return self.placeholder()
        try:
            st = os.stat(src)
            key = hashlib.md5(f"{os.path.abspath(src)}|{st.st_mtime_ns}|{st.st_size}|{self.phash}".encode()).hexdigest()[:20]
            cached = os.path.join(self.cache_dir, key + self._ext())
            if os.path.isfile(cached):
                return cached
            img = self._build(Image.open(src))
            self._save(img, cached, self._effective_fmt())
            return cached
        except Exception:  # noqa: BLE001 — عکس خراب نباید کاتالوگ را بترکاند
            return self.placeholder()

    # placeholder سازگار با کادر واقعی
    def placeholder(self) -> str:
        path = os.path.join(self.cache_dir, "_placeholder_" + self.phash + self._ext())
        if os.path.isfile(path):
            return path
        cw, ch = self._canvas_size()
        img = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        fg = (168, 180, 194, 255)
        # شبیه قطعه‌ی خودرو: بلوک اصلی + دو پایه (مثل دموی catalog)
        w, h = int(cw * 0.86), int(ch * 0.30)
        x0, y0 = int((cw - w) / 2), int(ch * 0.42)
        d.rounded_rectangle([x0, y0, x0 + w, y0 + h], radius=int(h * 0.4), fill=fg)
        s = int(cw * 0.12)
        d.rounded_rectangle([x0 + s * 0.7, y0 + h, x0 + s * 0.7 + s, y0 + h + s], radius=s // 4, fill=fg)
        d.rounded_rectangle([x0 + w - s * 1.7, y0 + h, x0 + w - s * 0.7, y0 + h + s], radius=s // 4, fill=fg)
        self._apply_bg(img)
        self._save(img, path, self._effective_fmt())
        self._placeholder_path = path
        return path

    # ------------------------------------------------------------ پیاده‌سازی
    def _canvas_size(self) -> tuple[int, int]:
        aspect = self.params["box_w"] / max(0.1, self.params["box_h"])
        cap = self.params["cap"]
        if aspect >= 1:
            return cap, max(1, round(cap / aspect))
        return max(1, round(cap * aspect)), cap

    def _build(self, img: Image.Image) -> Image.Image:
        p = self.params
        # --- آلفا و تریم
        has_alpha = img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info)
        if has_alpha:
            img = img.convert("RGBA")
            bbox = img.getchannel("A").getbbox()
            if bbox:
                img = img.crop(bbox)
        else:
            img = img.convert("RGB")

        pw, ph = img.size
        cw, ch = self._canvas_size()
        pad = round(min(cw, ch) * p["padding"] / 100)
        avail_w, avail_h = max(1, cw - 2 * pad), max(1, ch - 2 * pad)

        if p["fit"] == "cover" and not has_alpha:
            # فقط برای عکس‌های بدون آلفا: کادر پر شود (کات از لبه‌ها)
            scale = max(avail_w / pw, avail_h / ph)
        else:
            scale = min(avail_w / pw, avail_h / ph) * p["fill"]

        if not p["normalize"]:
            # حفظ اندازه نسبی: تصویر کوچک بیش از حد بزرگ نشود
            longest_native = max(pw, ph)
            scale = min(scale, (longest_native * p["max_upscale"]) / max(1, max(pw, ph)))
        else:
            scale = min(scale, p["max_upscale"] * max(avail_w, avail_h) / max(1, max(pw, ph)))

        new_w = max(1, round(pw * scale))
        new_h = max(1, round(ph * scale))
        img = img.resize((new_w, new_h), Image.LANCZOS)
        if not has_alpha:
            img = img.convert("RGBA")

        # --- فضای سایه
        sh_h = 0
        shadow_img = None
        if p["shadow"] and has_alpha:
            off = round(p["sh_offset"] * ch / max(1, self.params["cap"]) / 2 + 2)
            sh_h = off
            # اگر جا نیست، کالا کمی کوچک شود
            if new_h + off * 2 > ch - 2 * pad:
                k = (ch - 2 * pad - off * 2) / new_h
                img = img.resize((max(1, round(new_w * k)), max(1, round(new_h * k))), Image.LANCZOS)
                new_w, new_h = img.size
            shadow_img = self._make_shadow(img, ch)

        canvas = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        self._apply_bg(canvas)
        x = (cw - new_w) // 2
        y = max(pad, (ch - new_h - sh_h) // 2)
        if shadow_img is not None:
            canvas.alpha_composite(shadow_img, (x, y))
        canvas.alpha_composite(img, (x, y))
        return canvas

    def _make_shadow(self, product: Image.Image, ch: int) -> Image.Image:
        p = self.params
        pw, ph = product.size
        off = round(p["sh_offset"] * ch / max(1, p["cap"]) / 2 + 2)
        w = Image.new("RGBA", (pw + 40, ph + off + 40), (0, 0, 0, 0))
        d = ImageDraw.Draw(w)
        col = _hex_to_rgba(p["sh_color"], (33, 42, 58, 255))
        alpha = int(255 * min(1.0, p["sh_strength"]))
        rx, ry = int(pw * 0.40), max(2, int(ph * 0.07))
        cx, cy = w.width // 2, 20 + ph + off // 2
        d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=col[:3] + (alpha,))
        w = w.filter(ImageFilter.GaussianBlur(3 + p["sh_strength"] * 8))
        # برش به اندازه لازم
        w = w.crop((20, 20, 20 + pw, 20 + ph + off))
        return w

    def _apply_bg(self, canvas: Image.Image):
        p = self.params
        mode = p["bg_mode"]
        if mode == "transparent":
            return
        if mode == "gradient":
            bg = _gradient_bg(canvas.width, canvas.height,
                              _hex_to_rgba(p["bg_g1"], (255, 255, 255, 255)),
                              _hex_to_rgba(p["bg_g2"], (220, 231, 238, 255)),
                              p["bg_angle"])
        else:
            bg = Image.new("RGBA", canvas.size, _hex_to_rgba(p["bg_color"], (247, 250, 252, 255)))
        canvas.alpha_composite(bg)

    def _save(self, img: Image.Image, path: str, fmt: str):
        try:
            if fmt == "jpeg":
                bg = Image.new("RGB", img.size, (255, 255, 255))
                bg.paste(img, mask=img.split()[-1] if img.mode == "RGBA" else None)
                bg.save(path, "JPEG", quality=self.params["quality"], optimize=True)
            elif fmt == "png":
                img.save(path, "PNG", optimize=True)
            else:
                img.save(path, "WEBP", quality=self.params["quality"], method=4)
        except Exception:  # noqa: BLE001 — fallback به PNG
            img.save(path, "PNG", optimize=True)
