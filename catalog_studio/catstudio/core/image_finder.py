# -*- coding: utf-8 -*-
"""image_finder — یافتن تصویر کالا/گروه از روی نام فایل.

نام فایل تصویر = کد کالا (یا نام مقدار گروه)؛ تطبیق با نرمال‌سازی
فارسی و ارقام فارسی/عربی = لاتین تا «TS-۱.jpg» هم «TS-1» را بگیرد.
(منتقل و تمیزشده از برنامه‌ی قدیمی — مستقل.)
"""

from __future__ import annotations

import os
import re

from .textutils import fa_sort_key, normalize_text, to_latin_digits

IMAGE_EXTS = (".jpg", ".jpeg", ".png")


def _file_key(base: str) -> str:
    """کلید تطبیق نام فایل: نرمال + ارقام لاتین + بدون فاصله‌های اضافه."""
    base = to_latin_digits(normalize_text(base))
    return re.sub(r"\s+", " ", base).strip().lower()


def scan_images(folder: str) -> dict[str, str]:
    """فهرست تصویرهای پوشه: کلید نرمال‌شده → مسیر کامل."""
    out: dict[str, str] = {}
    if not folder or not os.path.isdir(folder):
        return out
    for fn in os.listdir(folder):
        base, ext = os.path.splitext(fn)
        if ext.lower() in IMAGE_EXTS:
            out.setdefault(_file_key(base), os.path.join(folder, fn))
    return out


def find_image(files: dict[str, str], name: str) -> str | None:
    """یافتن تصویر برای یک نام (کد کالا یا نام گروه)."""
    return files.get(_file_key(name))


def product_image_map(codes: list[str], folder: str) -> tuple[dict[str, str], list[str]]:
    """تصویر هر کالا. خروجی: (code→path، فهرست عکس بی‌صاحب)."""
    files = scan_images(folder)
    imap: dict[str, str] = {}
    if not files:
        return imap, []
    for code in codes:
        hit = find_image(files, code)
        if hit:
            imap[code] = hit
    known = {_file_key(c) for c in codes}
    orphans = [os.path.basename(p) for k, p in files.items() if k not in known]
    return imap, orphans


def group_image_map(values: list[str], folder: str) -> dict[str, str]:
    """تصویر هر مقدار گروه (نام فایل = نام مقدار، با همان نرمال‌سازی)."""
    files = scan_images(folder)
    out: dict[str, str] = {}
    if not files:
        return out
    for v in values:
        hit = find_image(files, v)
        if hit:
            out[v] = hit
    return out


def sort_values(values: list[str]) -> list[str]:
    """مرتب‌سازی نمایشی مقادیر گروه/دسته (فارسی‌سازگار)."""
    return sorted(values, key=fa_sort_key)
