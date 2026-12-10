# -*- coding: utf-8 -*-
"""excel_io — خواندن اکسل (هدرها، سطرها، کالاها) با نگاشت ستون‌ها.

قرارداد مدل داده‌ی Catalog Studio:
- کد (اجباری)، نام، قیمت (اختیاری)، تا ۳ ستون اضافه‌ی دلخواه (extra1..extra3)
- دو بُعد مستقل: dim1 (یک یا دو سطح) و dim2 (یک سطح) — ستون و جداکننده در گام ۱
کد کالا همیشه متن خوانده می‌شود («12345.0» رخ نمی‌دهد).
(منتقل و تمیزشده از برنامه‌ی قدیمی — مستقل.)
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from openpyxl import load_workbook

from .textutils import clean_code, normalize_text, parse_price, split_multi

EXTRA_KEYS = ("extra1", "extra2", "extra3")


@dataclass
class Item:
    code: str
    name: str = ""
    price: float | None = None
    extra: dict[str, str] = field(default_factory=dict)     # extra1..3 → متن
    dim1: list[str] = field(default_factory=list)           # سطح ۱ (سطح ۲ در dim1b)
    dim1b: list[str] = field(default_factory=list)          # سطح ۲ دسته‌بندی (اختیاری)
    dim2: list[str] = field(default_factory=list)           # گروه‌بندی (چندمقداری)
    row: int = 0                                            # سطر در اکسل منبع
    fields: dict = field(default_factory=dict)              # همه‌ی ستون‌های خام


@dataclass
class CatalogData:
    items: list[Item]
    headers: list[str]
    dim1_values: list[str]
    dim1b_values: list[str]
    dim2_values: list[str]
    image_map: dict[str, str]        # code → مسیر عکس کالا
    missing_images: list[str]
    orphan_images: list[str]
    duplicate_codes: list[str]
    empty_price: list[str]
    warnings: list[str]
    excel_file: str = ""

    def summary(self) -> str:
        return (" | ".join([
            f"تعداد کالا: {len(self.items)}",
            f"دسته‌بندی سطح۱: {len(self.dim1_values)}",
            f"سطح۲: {len(self.dim1b_values)}",
            f"گروه: {len(self.dim2_values)}",
            f"کالای بدون عکس: {len(self.missing_images)}",
        ]))


def sheet_names(path: str) -> list[str]:
    from openpyxl import load_workbook
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        return list(wb.sheetnames)
    finally:
        wb.close()


def read_rows(path: str, sheet: str) -> tuple[list[str], list[list]]:
    """هدرهای نرمال‌شده + همه‌ی سطرها (بدون هدر)."""
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        if sheet not in wb.sheetnames:
            raise ValueError(f"شیت «{sheet}» در اکسل نیست. شیت‌ها: {', '.join(wb.sheetnames)}")
        ws = wb[sheet]
        rows = list(ws.iter_rows(values_only=True))
    finally:
        wb.close()
    if not rows:
        raise ValueError(f"شیت «{sheet}» خالی است.")
    headers = [normalize_text(v) if v is not None else "" for v in rows[0]]
    return headers, [list(r) for r in rows[1:]]


def guess_header(headers: list[str], patterns: list[str]) -> str | None:
    """حدس هوشمند هدر از روی الگوها (اولین تطبیق برنده است)."""
    import re
    for h in headers:
        if not h:
            continue
        for pat in patterns:
            if re.search(pat, h, re.IGNORECASE):
                return h
    return None


def resolve_columns(headers: list[str], mapping: dict[str, str | None]) -> dict[str, int | None]:
    """نگاشت کلید → شماره ستون (هدرِ انتخابی کاربر یا None)."""
    out: dict[str, int | None] = {}
    for key, header_name in mapping.items():
        if not header_name:
            out[key] = None
            continue
        try:
            out[key] = headers.index(normalize_text(header_name))
        except ValueError:
            out[key] = None
    return out


def load_items(path: str, sheet: str, mapping: dict[str, str | None],
               image_dir: str | None = None) -> CatalogData:
    """خواندن کامل اکسل و ساخت CatalogData (شامل اسکن پوشه‌ی عکس کالاها).

    mapping keys: code*, name, price, extra1..extra3, dim1a, dim1b, dim2
    (* = اجباری)
    """
    from .image_finder import product_image_map
    from .textutils import fa_sort_key

    if not mapping.get("code"):
        raise ValueError("ستون «کد کالا» نگاشت نشده است. از جدول نگاشت ستون‌ها انتخابش کنید.")

    headers, rows = read_rows(path, sheet)
    col = resolve_columns(headers, mapping)
    warnings: list[str] = []
    for f in ("name", "price", "dim1a", "dim2"):
        if col.get(f) is None and mapping.get(f) is not None:
            warnings.append(f"ستون «{mapping.get(f)}» در هدرها پیدا نشد؛ نمایش داده نمی‌شود.")

    items: list[Item] = []
    for i, row in enumerate(rows, start=2):
        code = clean_code(row[col["code"]]) if col.get("code") is not None and col["code"] < len(row) else ""
        if not code:
            continue
        def _txt(key):
            ci = col.get(key)
            if ci is None or ci >= len(row) or row[ci] is None:
                return ""
            return normalize_text(row[ci])

        def _multi(key):
            ci = col.get(key)
            if ci is None or ci >= len(row) or row[ci] is None:
                return []
            return split_multi(row[ci])

        extra = {}
        for ek in EXTRA_KEYS:
            v = _txt(ek)
            if v:
                extra[ek] = v
        it = Item(code=code, name=_txt("name"),
                  price=parse_price(row[col["price"]])
                  if col.get("price") is not None and col["price"] < len(row) else None,
                  extra=extra,
                  dim1=_multi("dim1a"), dim1b=_multi("dim1b"), dim2=_multi("dim2"),
                  row=i,
                  fields={h: row[j] for j, h in enumerate(headers)
                          if h and j < len(row) and row[j] is not None})
        items.append(it)

    if not items:
        raise ValueError("هیچ کالایی در اکسل پیدا نشد. ستون «کد کالا» را در نگاشت بررسی کنید.")

    # ------------------------------------------------------------- ساختارها
    def _collect(getter) -> list[str]:
        out: list[str] = []
        counts: dict[str, int] = {}
        for it in items:
            for v in getter(it):
                counts[v] = counts.get(v, 0) + 1
                if v not in out:
                    out.append(v)
        return sorted(out, key=fa_sort_key)

    dim1_values = _collect(lambda it: it.dim1)
    dim1b_values = _collect(lambda it: it.dim1b)
    dim2_values = _collect(lambda it: it.dim2)

    from collections import Counter
    dup_codes = sorted(c for c, n in Counter(it.code for it in items).items() if n > 1)
    if dup_codes:
        warnings.append("کد تکراری در اکسل: " + ", ".join(dup_codes[:10])
                        + (" و ..." if len(dup_codes) > 10 else ""))
    empty_price = [it.code for it in items if it.price is None]

    # ------------------------------------------------------------- تصاویر
    imap: dict[str, str] = {}
    orphans: list[str] = []
    if image_dir and os.path.isdir(image_dir):
        imap, orphans = product_image_map([it.code for it in items], image_dir)
    elif image_dir:
        warnings.append(f"پوشه تصاویر پیدا نشد: {image_dir}")
    missing = [it.code for it in items if it.code not in imap]

    return CatalogData(items=items, headers=headers,
                       dim1_values=dim1_values, dim1b_values=dim1b_values,
                       dim2_values=dim2_values, image_map=imap,
                       missing_images=missing, orphan_images=orphans,
                       duplicate_codes=dup_codes, empty_price=empty_price,
                       warnings=warnings, excel_file=path)
