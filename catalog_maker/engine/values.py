# -*- coding: utf-8 -*-
"""
engine.values — سفارشی‌سازی کاربر روی بسته‌ی تم (values.json) و ورودی/خروجی xlsx.

قاعده: ظاهر پیش‌فرض فقط در schema.json بسته است؛ چیزی که کاربر تغییر می‌دهد در
values.json کنار برنامه ذخیره می‌شود (هرگز داخل بسته نوشته نمی‌شود).
"""
from __future__ import annotations

import json
import os
import re

from catalog_maker.engine.packages import ThemePackage, ThemeError

VALUES_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                           "settings_values.json")

_NORM_DOT = re.compile(r"[\u200c\s]")


def _values_path(theme_id: str) -> str:
    return os.path.join(os.path.dirname(VALUES_FILE), "values", f"{theme_id}.json")


def norm_key(key: str) -> str:
    """کلیدهای قدیمی (با نیم‌فاصله/فاصله/متفاوت) به شناسه‌ی استاندارد دات."""
    k = str(key).strip().lower().replace("–", ".").replace("-", ".")
    k = _NORM_DOT.sub("", k) if "." not in k else k
    k = k.replace(" ", ".").replace("\u200c", "")
    k = re.sub(r"\.+", ".", k).strip(".")
    return k


def load_values(theme_id: str) -> dict:
    """values.json کاربر برای تم (اگر نباشد خالی)."""
    p = _values_path(theme_id)
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return {}


def save_values(theme_id: str, values: dict):
    p = _values_path(theme_id)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(values, f, ensure_ascii=False, indent=2)


def merge_values(pkg: ThemePackage, overrides: dict | None = None) -> dict:
    """ادغام کامل: پیش‌فرض والدین → default_overrides بسته‌ها → سفارشی کاربر.

    theme.json هر بسته می‌تواند «default_overrides» داشته باشد (مثل قالب
    پیش‌فرض نمایش) که روی پیش‌فرض‌های schema والد می‌نشیند.
    کلیدهای ناشناخته‌ی کاربر حذف نمی‌شوند تا اگر بعداً به schema برگشتند اثر کنند.
    """
    schema = pkg.schema
    defaults = dict(schema.get("defaults") or {})
    known = set()
    for g in schema.get("groups", []):
        for k in g.get("keys", []):
            if k.get("id"):
                known.add(k["id"])
    out = {k: v for k, v in defaults.items() if k in known or k.startswith("meta.")}
    # پیش‌فرض‌های ویژه‌ی هر بسته در زنجیره‌ی وراثت (والدین اول)
    for p in reversed(pkg.chain):
        for k, v in (p.meta.get("default_overrides") or {}).items():
            nk = norm_key(k)
            if nk in known or nk.startswith("meta."):
                out[nk] = v
    vals = dict(load_values(pkg.id))
    if overrides:
        vals.update(overrides)
    clean = {}
    for k, v in vals.items():
        nk = norm_key(k)
        if nk not in known and not nk.startswith("meta."):
            continue
        if v is None:
            continue
        clean[nk] = _coerce(nk, v, schema)
    out.update(clean)
    return out


def _coerce(key: str, value, schema: dict):
    """نوع‌دهی امن مقدار مطابق schema (bool/number/text/enum/color...)."""
    spec = None
    for g in schema.get("groups", []):
        for k in g.get("keys", []):
            if k.get("id") == key:
                spec = k
                break
    t = (spec or {}).get("type", "text")
    try:
        if t == "bool":
            if isinstance(value, bool):
                return value
            s = str(value).strip().lower()
            return s in ("1", "true", "yes", "on", "بله", "فعال", "روشن")
        if t in ("int",):
            return int(float(str(value).replace("٬", "").replace(",", "")))
        if t == "number":
            return float(str(value).replace("٬", "").replace(",", ""))
        if t == "enum":
            opts = [(spec or {}).get("options", [])]
            s = str(value).strip()
            for group in opts:
                for o in group:
                    if str(o.get("value", "")).strip() == s:
                        return s
            return s  # enum ناشناخته هم عبور می‌کند؛ قالب خودش fallback دارد
        return str(value)
    except (ValueError, TypeError):
        return value


# ------------------------------------------------------------- ورودی/خروجی xlsx
def export_values_xlsx(pkg: ThemePackage, values: dict, path: str):
    """خروجی تنظیمات فعلی تم به theme-values.xlsx (گروه | کلید | عنوان | مقدار | ...)."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    schema = pkg.schema
    spec_by_key = {}
    for g in schema.get("groups", []):
        for k in g.get("keys", []):
            spec_by_key[k["id"]] = (g, k)

    wb = Workbook()
    ws = wb.active
    ws.title = "تنظیمات"
    ws.sheet_view.rightToLeft = True
    headers = ["گروه", "کلید", "عنوان", "مقدار", "نوع", "توضیح"]
    widths = [22, 30, 28, 26, 10, 44]
    for i, (h, w) in enumerate(zip(headers, widths), start=1):
        c = ws.cell(row=1, column=i, value=h)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="212A3A")
        c.alignment = Alignment(horizontal="center", vertical="center")
        ws.column_dimensions[get_column_letter(i)].width = w
    r = 2
    for g in schema.get("groups", []):
        for k in g.get("keys", []):
            kid = k["id"]
            val = values.get(kid, schema.get("defaults", {}).get(kid, ""))
            if isinstance(val, bool):
                val = "بله" if val else "خیر"
            ws.cell(row=r, column=1, value=g.get("fa_name") or g.get("id"))
            ws.cell(row=r, column=2, value=kid)
            ws.cell(row=r, column=3, value=k.get("fa_name") or kid)
            if k.get("type") == "color":
                cc = ws.cell(row=r, column=4, value=str(val))
                cc.fill = PatternFill("solid", fgColor=str(val).replace("#", "") or "FFFFFF")
            else:
                ws.cell(row=r, column=4, value=val)
            ws.cell(row=r, column=5, value=k.get("type", "text"))
            ws.cell(row=r, column=6, value=k.get("desc", ""))
            r += 1
    ws2 = wb.create_sheet("راهنما")
    ws2.sheet_view.rightToLeft = True
    ws2.cell(row=1, column=1, value=f"تنظیمات تم «{pkg.fa_name}» (شناسه: {pkg.id})")
    ws2.cell(row=2, column=1,
             value="این فایل فقط برای پشتیبان/انتقال تنظیمات است؛ برای اعمال، در تب تم از دکمه «بارگذاری تم» استفاده کنید.")
    wb.save(path)


def import_values_xlsx(pkg: ThemePackage, path: str) -> tuple[dict, list[str]]:
    """خواندن theme-values.xlsx و ساخت دیکشنری سفارشی‌سازی (فقط کلیدهای شناخته‌شده)."""
    from openpyxl import load_workbook
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        ws = wb["تنظیمات"] if "تنظیمات" in wb.sheetnames else wb.active
        rows = list(ws.iter_rows(min_row=2, values_only=True))
    finally:
        wb.close()
    out: dict[str, object] = {}
    warns: list[str] = []
    for row in rows:
        if not row or len(row) < 4:
            continue
        kid = norm_key(row[1] or "")
        val = row[3]
        if kid in out:
            continue
        if kid not in ("", None):
            out[kid] = val
        else:
            # ستون کلید خالی: با عنوان جستجو کن
            title = str(row[2] or "").strip()
            hit = None
            for g in pkg.schema.get("groups", []):
                for k in g.get("keys", []):
                    if str(k.get("fa_name") or "").strip() == title:
                        hit = k["id"]
                        break
            if hit:
                out[hit] = val
            elif title:
                warns.append(f"کلید «{title}» در تم «{pkg.fa_name}» تعریف نشده؛ نادیده گرفته شد.")
    return out, warns
