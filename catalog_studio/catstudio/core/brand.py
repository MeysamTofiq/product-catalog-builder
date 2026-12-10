# -*- coding: utf-8 -*-
"""brand — پروفایل برند از brand.json کنار پروژه.

هیچ مقدار برند در کد موتور نیست؛ همه‌چیز از این فایل می‌آید.
(منتقل و تمیزشده از برنامه‌ی قدیمی — مستقل.)
"""

from __future__ import annotations

import json
import os

_APP_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_BRAND_PATH = os.path.join(_APP_DIR, "brand.json")

DEFAULT_BRAND = {
    "name": "",
    "slogan": "",
    "address": "",
    "phone": "",
    "website": "",
    "register": "",
    "footer_text": "",
    "logo_path": "",
}


def brand_path() -> str:
    return _BRAND_PATH


def load_brand() -> dict:
    try:
        with open(_BRAND_PATH, encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict):
            out = dict(DEFAULT_BRAND)
            out.update({k: v for k, v in d.items() if k in DEFAULT_BRAND})
            return out
    except Exception:  # noqa: BLE001 — فایل نبود/خراب = پیش‌فرض
        pass
    return dict(DEFAULT_BRAND)


def save_brand(brand: dict):
    out = dict(DEFAULT_BRAND)
    out.update({k: v for k, v in (brand or {}).items() if k in DEFAULT_BRAND})
    try:
        with open(_BRAND_PATH, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
    except Exception:  # noqa: BLE001
        pass
