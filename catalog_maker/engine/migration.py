# -*- coding: utf-8 -*-
"""
engine.migration — مهاجرت یک‌باره از تم‌های xlsx قدیمی و settings.json دوکلیدی
به قرارداد جدید «تم فعال» (active_theme) + values.json.

- اگر settings.json کلیدهای قدیمی catalog_theme_file / theme_file داشته باشد:
  تم مربوط تشخیص داده می‌شود (از layout.template)، مقادیر xlsx به values.json
  آن بسته منتقل و کلیدهای قدیمی حذف می‌شوند.
- اگر تم فعال نباشد: catalog-base فعال می‌شود.
"""
from __future__ import annotations

import os

from catalog_maker.engine import values as V
from catalog_maker.engine.packages import ThemeError, ThemePackage, get_package, list_packages


class MigrationResult(dict):
    pass


def detect_legacy_template(theme_xlsx: str) -> str | None:
    """قالب ذخیره‌شده در تم قدیمی xlsx (برای انتخاب بسته‌ی مقصد)."""
    try:
        from openpyxl import load_workbook
        wb = load_workbook(theme_xlsx, read_only=True, data_only=True)
        try:
            ws = wb["تنظیمات"] if "تنظیمات" in wb.sheetnames else wb.active
            for row in ws.iter_rows(values_only=True):
                if row and len(row) >= 4 and str(row[1] or "").strip() == "layout.template":
                    return str(row[3] or "").strip() or None
        finally:
            wb.close()
    except Exception:  # noqa: BLE001
        pass
    return None


_TEMPLATE_TO_PKG = {
    "grid_cards": "catalog-base",
    "industrial_rows": "catalog-industrial",
    "soft_cards": "catalog-soft",
}


def import_legacy_theme(pkg: ThemePackage, theme_xlsx: str) -> tuple[dict, list[str]]:
    """خواندن theme*.xlsx قدیمی و تبدیل به سفارشی‌سازی values.json برای بسته.

    فقط کلیدهایی که در schema.json بسته تعریف شده‌اند قبول می‌شوند؛ بقیه هشدار می‌گیرند.
    """
    try:
        from openpyxl import load_workbook
        wb = load_workbook(theme_xlsx, read_only=True, data_only=True)
        try:
            ws = wb["تنظیمات"] if "تنظیمات" in wb.sheetnames else wb.active
            rows = list(ws.iter_rows(min_row=2, values_only=True))
        finally:
            wb.close()
    except Exception as e:  # noqa: BLE001
        return {}, [f"خواندن تم قدیمی ممکن نشد: {e}"]
    raw: dict[str, object] = {}
    for row in rows:
        if not row or len(row) < 4 or row[1] in (None, ""):
            continue
        kid = V.norm_key(str(row[1]))
        raw[kid] = row[3]
    known = set()
    for g in pkg.schema.get("groups", []):
        for k in g.get("keys", []):
            known.add(k["id"])
    out = {k: v for k, v in raw.items() if k in known}
    warns = [f"کلید «{k}» در تم جدید «{pkg.fa_name}» تعریف نشده و نادیده گرفته شد."
             for k in raw if k not in known]
    return out, warns


def migrate_settings() -> MigrationResult:
    """مهاجرت settings.json به قرارداد «تم فعال». فقط یک بار اثر دارد."""
    import json
    settings_path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))), "settings.json")
    try:
        with open(settings_path, encoding="utf-8") as f:
            s = json.load(f)
    except Exception:  # noqa: BLE001
        s = {}
    res = MigrationResult(changed=False, active_theme=None, imported=None, warnings=[])

    if not s.get("active_theme"):
        # ۱) اولویت: تم قدیمی که کاربر آخرین بار تنظیم کرده
        legacy_path = s.get("theme_file") or s.get("catalog_theme_file") or ""
        chosen = None
        warns: list[str] = []
        if legacy_path and os.path.isfile(legacy_path):
            tpl = detect_legacy_template(legacy_path) or "grid_cards"
            chosen = _TEMPLATE_TO_PKG.get(tpl, "catalog-base")
            try:
                pkg = get_package(chosen)
                vals, w = import_legacy_theme(pkg, legacy_path)
                if vals:
                    V.save_values(pkg.id, vals)
                    res["imported"] = pkg.id
                warns = w
            except Exception as e:  # noqa: BLE001
                warns.append(f"انتقال تم قدیمی ناقص ماند: {e}")
                chosen = None
        # ۲) بدون تم قدیمی: اگر قالب انتخابی در settings باشد
        if not chosen:
            chosen = _TEMPLATE_TO_PKG.get(s.get("mode", "grid_cards"), "catalog-base")
        try:
            get_package(chosen)
        except Exception:  # noqa: BLE001
            pkgs = list_packages()
            chosen = pkgs[0].id if pkgs else "catalog-base"
        s["active_theme"] = chosen
        s.pop("theme_file", None)
        s.pop("catalog_theme_file", None)
        # ساخت/ذخیره settings
        s.setdefault("excel_file", "")
        s.setdefault("images_dir", "")
        s.setdefault("output_dir", "")
        s.setdefault("mapping", {})
        try:
            with open(settings_path, "w", encoding="utf-8") as f:
                json.dump(s, f, ensure_ascii=False, indent=2)
            res["changed"] = True
        except Exception as e:  # noqa: BLE001
            warns.append(f"ذخیره settings.json ممکن نشد: {e}")
        res["active_theme"] = chosen
        res["warnings"] = warns
    return res


def load_active_theme(overrides: dict | None = None) -> tuple[ThemePackage, dict]:
    """بارگذاری تم فعال + مقادیر نهایی (پیش‌فرض + سفارشی‌سازی کاربر).

    خطای فارسی ThemeError اگر تم فعال ناقص باشد؛ پیام صریح نه سکوت.
    """
    import json
    settings_path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))), "settings.json")
    try:
        with open(settings_path, encoding="utf-8") as f:
            s = json.load(f)
    except Exception:  # noqa: BLE001
        s = {}
    tid = s.get("active_theme")
    if not tid:
        raise ThemeError("تم فعال تنظیم نشده است. در تب «ساخت تم» یک تم را فعال کنید.")
    pkg = get_package(tid)  # ThemeError با پیام فارسی
    vals = V.merge_values(pkg, overrides)
    return pkg, vals


def set_active_theme(theme_id: str):
    """تعویض تم فعال در settings.json (بدون راه‌اندازی مجدد برنامه)."""
    import json
    get_package(theme_id)  # اعتبارسنجی قبل از نوشتن
    settings_path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))), "settings.json")
    try:
        with open(settings_path, encoding="utf-8") as f:
            s = json.load(f)
    except Exception:  # noqa: BLE001
        s = {}
    s["active_theme"] = theme_id
    s.pop("theme_file", None)
    s.pop("catalog_theme_file", None)
    with open(settings_path, "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False, indent=2)
