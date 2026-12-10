# -*- coding: utf-8 -*-
"""textutils — ارقام فارسی، نرمال‌سازی فارسی، تاریخ شمسی، قیمت، شناسه امن.

منتقل و تمیزشده از برنامه‌ی قدیمی (مستقل؛ هیچ import بین پروژه‌ها).
"""

from __future__ import annotations

import datetime
import re
import unicodedata

# ---------------------------------------------------------------- ارقام فارسی
_FA_DIGITS = "۰۱۲۳۴۵۶۷۸۹"
_AR_DIGITS = "٠١٢٣٤٥٦٧٨٩"
_LATIN_DIGITS = "0123456789"

_FA_TRANS = {ord(c): f for c, f in zip(_LATIN_DIGITS, _FA_DIGITS)}
# ارقام عربی (٠-٩) و فارسی (۰-۹) → لاتین
_EASTERN_TRANS = {**{ord(c): _LATIN_DIGITS[i] for i, c in enumerate(_AR_DIGITS)},
                  **{ord(c): _LATIN_DIGITS[i] for i, c in enumerate(_FA_DIGITS)}}


def to_persian_digits(text) -> str:
    if text is None:
        return ""
    return str(text).translate(_FA_TRANS)


def to_latin_digits(text) -> str:
    if text is None:
        return ""
    return str(text).translate(_EASTERN_TRANS)


def normalize_text(value) -> str:
    """نرمال‌سازی متن فارسی: نیم‌فاصله، فاصله‌های تکراری (ارقام دست‌نخورده)."""
    if value is None:
        return ""
    s = str(value)
    s = s.replace("\u200c", " ").replace("\u066b", ".").replace("\u066c", ",")
    s = unicodedata.normalize("NFKC", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def fa_sort_key(text: str):
    """مرتب‌سازی فارسی با در نظر گرفتن ی/ک عربی و همزه."""
    text = normalize_text(text)
    table = str.maketrans({"ي": "ی", "ك": "ک", "أ": "ا", "إ": "ا",
                           "ؤ": "و", "ة": "ه", "ٓ": "ا"})
    return text.translate(table)


# ---------------------------------------------------------------- تاریخ شمسی
_JALALI_ANCHOR_G = (2025, 3, 21)
_JALALI_ANCHOR_JY = 1404
_LEAP_MOD33 = {1, 5, 9, 13, 17, 22, 26, 30}


def _is_leap_jalali(jy: int) -> bool:
    return (jy % 33) in _LEAP_MOD33


def _jalali_month_len(jy: int, jm: int) -> int:
    if jm <= 6:
        return 31
    if jm <= 11:
        return 30
    return 30 if _is_leap_jalali(jy) else 29


def _jalali_month_total(jy: int) -> int:
    return 366 if _is_leap_jalali(jy) else 365


def to_jalali(gy: int, gm: int, gd: int) -> tuple[int, int, int]:
    """میلادی → جلالی با شمارش روز از مبنای معلوم (بدون وابستگی خارجی)."""
    n = (datetime.date(gy, gm, gd) - datetime.date(*_JALALI_ANCHOR_G)).days
    jy = _JALALI_ANCHOR_JY
    if n >= 0:
        while n >= _jalali_month_total(jy):
            n -= _jalali_month_total(jy)
            jy += 1
    else:
        while n < 0:
            jy -= 1
            n += _jalali_month_total(jy)
    jm = 1
    while n >= _jalali_month_len(jy, jm):
        n -= _jalali_month_len(jy, jm)
        jm += 1
    return jy, jm, n + 1


def jalali_today() -> str:
    t = datetime.date.today()
    jy, jm, jd = to_jalali(t.year, t.month, t.day)
    return to_persian_digits(f"{jy}/{jm:02d}/{jd:02d}")


def jalali_date_slug() -> str:
    t = datetime.date.today()
    jy, jm, jd = to_jalali(t.year, t.month, t.day)
    return f"{jy}-{jm:02d}-{jd:02d}"


# ---------------------------------------------------------------- قیمت
def parse_price(raw) -> float | None:
    """پارس قیمت از هر قالبی (ارقام فارسی، جداکننده هزارگان، واحد پول)."""
    if raw is None:
        return None
    s = to_latin_digits(normalize_text(raw))
    if not s:
        return None
    s = re.sub(r"[^0-9.\-]", "", s.replace("٬", "").replace(",", ""))
    s = s.strip(".")
    if not s or s in {"-", "."}:
        return None
    try:
        value = float(s)
    except ValueError:
        return None
    if value <= 0:
        return None
    return value


def format_price(price: float | None, unit: str = "", persian_digits: bool = True) -> str:
    """قالب‌بندی قیمت با جداکننده هزارگان و ارقام فارسی."""
    if price is None or price <= 0:
        return ""
    s = f"{price:,.0f}".replace(",", "٬")
    if persian_digits:
        s = to_persian_digits(s)
    return f"{s} {unit or ''}".strip()


# ---------------------------------------------------------------- شناسه HTML
_FA_CHAR_MAP = str.maketrans({
    "آ": "a", "ا": "a", "ب": "b", "پ": "p", "ت": "t", "ث": "s", "ج": "j", "چ": "ch",
    "ح": "h", "خ": "kh", "د": "d", "ذ": "z", "ر": "r", "ز": "z", "ژ": "zh", "س": "s",
    "ش": "sh", "ص": "s", "ض": "z", "ط": "t", "ظ": "z", "ع": "a", "غ": "gh", "ف": "f",
    "ق": "q", "ک": "k", "گ": "g", "ل": "l", "م": "m", "ن": "n", "و": "v", "ه": "h",
    "ی": "y", " ": "-",
})

_ID_REGISTRY: dict[tuple[str, str], str] = {}


def html_id(text: str, prefix: str = "x") -> str:
    """شناسه امن لاتین برای anchor از متن فارسی (پایدار و بدون تکرار)."""
    key = (prefix, str(text))
    if key in _ID_REGISTRY:
        return _ID_REGISTRY[key]
    s = normalize_text(text).lower().translate(_FA_CHAR_MAP)
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-") or "id"
    base = f"{prefix}-{s}"
    candidate, n = base, 1
    taken = set(_ID_REGISTRY.values())
    while candidate in taken:
        n += 1
        candidate = f"{base}-{n}"
    _ID_REGISTRY[key] = candidate
    return candidate


def file_url(path: str) -> str:
    """مسیر ویندوز → file:/// برای استفاده در HTML."""
    if not path:
        return ""
    p = str(path).replace("\\", "/")
    if not p.startswith("/"):
        p = "/" + p
    p = re.sub(r"([^A-Za-z0-9_\-./:])", lambda m: "%%%02X" % ord(m.group(1)), p)
    return f"file://{p}"


def mm(value, default=0.0) -> float:
    """تبدیل امن به عدد (میلی‌متر/پوینت)."""
    try:
        v = float(value)
        return v if v == v else default  # NaN
    except (TypeError, ValueError):
        return default


SPLIT_RE = re.compile(r"\s*[/،,\\|]\s*")
# مقادیر حاشیه‌ای مثل «-1» به معنی «ندارد» — نام واقعی گروه نیست
_SENTINEL_RE = re.compile(r"^-\d+$")


def split_multi(value) -> list[str]:
    """تفکیک چند مقدار با / ، , | — حذف تکرار با حفظ ترتیب."""
    if value is None:
        return []
    s = normalize_text(value)
    if not s:
        return []
    parts = [p.strip() for p in SPLIT_RE.split(s)
             if p.strip() and not _SENTINEL_RE.match(p.strip())]
    seen: set[str] = set()
    out: list[str] = []
    for p in parts:
        if p.lower() not in seen:
            seen.add(p.lower())
            out.append(p)
    return out


def clean_code(value) -> str:
    """کد کالا همیشه متن؛ حذف «.0» ناشی از خواندن عددی اکسل."""
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    s = to_latin_digits(normalize_text(value))
    s = re.sub(r"\.0+$", "", s)
    return s.strip()
