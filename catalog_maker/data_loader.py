# -*- coding: utf-8 -*-
"""
data_loader — خواندن اکسل قیمت با نگاشت ستون‌ها و ساختاردهی داده کاتالوگ.

هیچ دسته، خودرو یا گروهی hardcode نمی‌شود؛ همه‌چیز از داده اکسل ساخته می‌شود.
کد کالا همیشه به صورت متن (str) خوانده می‌شود تا «12345.0» رخ ندهد.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

from openpyxl import load_workbook

from catalog_maker.utils import normalize_text, parse_price, to_latin_digits

# فیلدهای نگاشت‌پذیر: کلید داخلی → عنوان فارسی در GUI
FIELD_LABELS = {
    "code": "کد کالا",
    "name": "شرح کالا",
    "category": "دسته‌بندی",
    "part_type": "نوع قطعه (اختیاری)",
    "car": "نوع خودرو",
    "price": "قیمت",
}

# کلیدواژه‌های تطبیق هوشمند هدر (اولین تطبیق برنده است)
GUESS_PATTERNS = {
    "code": [r"کد\s*کالا", r"کد\s*محصول", r"^کد$", r"بارکد", r"part\s*no", r"code", r"sku"],
    "name": [r"شرح", r"نام\s*کالا", r"نام\s*محصول", r"عنوان", r"description", r"name", r"title"],
    "category": [r"دسته", r"گروه", r"طبقه", r"کتگوری", r"category", r"group"],
    "part_type": [r"نوع\s*قطعه", r"نوع\s*محصول", r"part\s*type", r"type"],
    "car": [r"خودرو", r"ماشین", r"سواری", r"وسیله", r"car", r"vehicle", r"auto"],
    "price": [r"قیمت", r"مبلغ", r"بها", r"فی", r"price", r"amount", r"cost"],
}

SPLIT_RE = re.compile(r"\s*[/،,\\|]\s*")
# مقادیر حاشیه‌ای مثل «-1» که در بعضی اکسل‌ها به معنی «ندارد» است، نام واقعی نیست
_SENTINEL_RE = re.compile(r"^-\d+$")


@dataclass
class Item:
    code: str
    name: str
    categories: list[str]
    cars: list[str]
    part_type: str
    price: float | None
    row: int                      # شماره سطر در اکسل منبع
    fields: dict = field(default_factory=dict)   # همه‌ی ستون‌های خام سطر: نام هدر → مقدار
    changed: bool = False         # نسبت به خروجی قبلی قیمتش عوض شده؟
    page_numbers: list[int] = field(default_factory=list)


@dataclass
class CatalogData:
    items: list[Item]
    cars: list[str]               # مرتب‌شده و بدون تکرار
    categories: list[str]
    part_types: list[str]
    image_map: dict[str, str]     # code → مسیر عکس
    missing_images: list[str]     # کدهای بدون عکس
    orphan_images: list[str]      # عکس‌هایی که کدشان در اکسل نیست
    duplicate_codes: list[str]
    empty_price: list[str]
    warnings: list[str]

    def summary(self) -> str:
        """خلاصه فارسی ساختار تشخیص‌داده‌شده."""
        lines = [
            f"تعداد کالا: {len(self.items)}",
            f"تعداد خودرو: {len(self.cars)}",
            f"تعداد دسته‌بندی: {len(self.categories)}",
            f"کالای بدون عکس: {len(self.missing_images)}",
        ]
        if self.part_types:
            lines.insert(3, f"تعداد نوع قطعه: {len(self.part_types)}")
        return " | ".join(lines)

    def items_by_car(self, car: str) -> list[Item]:
        return [it for it in self.items if car in it.cars]

    def items_by_category(self, cat: str) -> list[Item]:
        return [it for it in self.items if cat in it.categories]


def _guess_field(headers: list[str], field_key: str) -> str | None:
    """حدس هوشمند ستون متناظر یک فیلد از روی هدرهای فارسی/انگلیسی."""
    import unicodedata
    for pat in GUESS_PATTERNS[field_key]:
        for h in headers:
            if not h:
                continue
            norm = normalize_text(h)
            if re.search(pat, norm, re.IGNORECASE):
                return h
    return None


def guess_mapping(headers: list[str]) -> dict[str, str | None]:
    out = {}
    for field_key in FIELD_LABELS:
        out[field_key] = _guess_field(headers, field_key)
    return out


def sheet_names(path: str) -> list[str]:
    try:
        wb = load_workbook(path, read_only=True, data_only=True)
        names = wb.sheetnames
        wb.close()
        return names
    except PermissionError:
        raise PermissionError("فایل اکسل در اکسل باز است؛ ابتدا آن را ببندید.")
    except Exception as e:  # noqa: BLE001
        raise ValueError(f"خواندن فایل اکسل ممکن نشد: {e}")


def read_headers(path: str, sheet: str) -> list[str]:
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        ws = wb[sheet]
        for row in ws.iter_rows(min_row=1, max_row=1, values_only=True):
            return [normalize_text(v) if v is not None else "" for v in row]
        return []
    finally:
        wb.close()


def clean_code(value) -> str:
    """کد کالا همیشه متن؛ حذف «.0» ناشی از خواندن عددی."""
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    s = normalize_text(value)
    s = to_latin_digits(s)  # کد با ارقام فارسی هم درست خوانده شود
    s = re.sub(r"\.0+$", "", s)
    return s.strip()


def split_multi(value) -> list[str]:
    """تفکیک چند مقدار با «،» یا «/» یا «،» یا | ."""
    if value is None:
        return []
    s = normalize_text(value)
    if not s:
        return []
    parts = [p.strip() for p in SPLIT_RE.split(s) if p.strip() and not _SENTINEL_RE.match(p.strip())]
    # حذف تکرار با حفظ ترتیب
    seen, out = set(), []
    for p in parts:
        if p.lower() not in seen:
            seen.add(p.lower())
            out.append(p)
    return out


def load_items(path: str, sheet: str, mapping: dict[str, str | None],
               image_dir: str | None = None) -> CatalogData:
    """خواندن کامل اکسل قیمت و ساخت CatalogData (شامل اسکن پوشه عکس)."""
    required = ["code"]
    for f in required:
        if not mapping.get(f):
            raise ValueError(f"ستون «{FIELD_LABELS[f]}» نگاشت نشده است. از جدول نگاشت ستون‌ها انتخابش کنید.")

    wb = load_workbook(path, read_only=True, data_only=True)
    items: list[Item] = []
    warnings: list[str] = []
    try:
        ws = wb[sheet]
        rows = list(ws.iter_rows(values_only=True))
    finally:
        wb.close()
    if not rows:
        raise ValueError(f"شیت «{sheet}» خالی است.")

    headers = [normalize_text(v) if v is not None else "" for v in rows[0]]
    col_index: dict[str, int | None] = {}
    for field_key, header_name in mapping.items():
        if not header_name:
            col_index[field_key] = None
            continue
        try:
            col_index[field_key] = headers.index(normalize_text(header_name))
        except ValueError:
            col_index[field_key] = None

    for f in ("name", "price", "car", "category"):
        if col_index.get(f) is None:
            warnings.append(f"ستون «{FIELD_LABELS[f]}» پیدا نشد؛ این اطلاعات نمایش داده نخواهد شد.")

    for i, row in enumerate(rows[1:], start=2):
        code = clean_code(row[col_index["code"]]) if col_index["code"] is not None else ""
        if not code:
            continue
        name = ""
        if col_index["name"] is not None:
            name = normalize_text(row[col_index["name"]])
        categories = split_multi(row[col_index["category"]]) if col_index["category"] is not None else []
        cars = split_multi(row[col_index["car"]]) if col_index["car"] is not None else []
        part_type = ""
        if col_index["part_type"] is not None:
            part_type = normalize_text(row[col_index["part_type"]])
        price = None
        if col_index["price"] is not None:
            price = parse_price(row[col_index["price"]])
        items.append(Item(code=code, name=name, categories=categories, cars=cars,
                          part_type=part_type, price=price, row=i,
                          fields={h: row[j] for j, h in enumerate(headers)
                                  if h and row[j] is not None}))

    if not items:
        raise ValueError("هیچ کالایی در اکسل پیدا نشد. ستون «کد کالا» را در نگاشت بررسی کنید.")

    # ------------------------------------------------------------- ساختارها
    cars, categories, part_types = [], [], []
    for it in items:
        for c in it.cars:
            if c not in cars:
                cars.append(c)
        for c in it.categories:
            if c not in categories:
                categories.append(c)
        if it.part_type and it.part_type not in part_types:
            part_types.append(it.part_type)
    cars.sort(key=_fa_sort_key)
    categories.sort(key=_fa_sort_key)
    part_types.sort(key=_fa_sort_key)

    # ------------------------------------------------------------ مشکلات
    from collections import Counter
    code_counts = Counter(it.code for it in items)
    duplicate_codes = sorted([c for c, n in code_counts.items() if n > 1])
    if duplicate_codes:
        warnings.append(f"کد تکراری در اکسل: {', '.join(duplicate_codes[:10])}"
                        + (" و ..." if len(duplicate_codes) > 10 else ""))
    empty_price = [it.code for it in items if it.price is None]

    # ------------------------------------------------------------- تصاویر
    image_map: dict[str, str] = {}
    orphan_images: list[str] = []
    if image_dir and os.path.isdir(image_dir):
        files = {}
        for fn in os.listdir(image_dir):
            base, ext = os.path.splitext(fn)
            if ext.lower() in (".jpg", ".jpeg", ".png", ".webp"):
                files[base.strip().lower()] = os.path.join(image_dir, fn)
        for it in items:
            hit = files.get(it.code.lower())
            if hit:
                image_map[it.code] = hit
        known = {it.code.lower() for it in items}
        orphan_images = [os.path.basename(p) for k, p in files.items() if k not in known]
    elif image_dir:
        warnings.append(f"پوشه تصاویر پیدا نشد: {image_dir}")

    missing_images = [it.code for it in items if it.code not in image_map]

    return CatalogData(items=items, cars=cars, categories=categories,
                       part_types=part_types, image_map=image_map,
                       missing_images=missing_images, orphan_images=orphan_images,
                       duplicate_codes=duplicate_codes, empty_price=empty_price,
                       warnings=warnings)


def _fa_sort_key(text: str):
    """مرتب‌سازی فارسی با در نظر گرفتن ی/ک عربی و همزه."""
    text = normalize_text(text)
    table = str.maketrans({"ي": "ی", "ك": "ک", "أ": "ا", "إ": "ا", "ؤ": "و", "ة": "ه", "ٓ": "ا"})
    return text.translate(table)
