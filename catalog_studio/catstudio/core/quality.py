# -*- coding: utf-8 -*-
"""quality — گزارش کیفیت کاتالوگ قبل از ساخت نهایی.

سطوح: ok (سبز) / info (آبی) / warn (زرد) / error (قرمز).
قاعده: هیچ چیز بی‌صدا اصلاح نمی‌شود؛ error ساخت را مسدود می‌کند،
warn فقط خبر می‌دهد و کاربر تصمیم می‌گیرد.
"""

from __future__ import annotations

import os

from .image_finder import _file_key

LEVEL_OK = "ok"
LEVEL_INFO = "info"
LEVEL_WARN = "warn"
LEVEL_ERROR = "error"

_LEVEL_ORDER = {LEVEL_ERROR: 0, LEVEL_WARN: 1, LEVEL_INFO: 2, LEVEL_OK: 3}


def _fa(n) -> str:
    return str(n).translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))


def quality_report(session) -> list[dict]:
    """فهرست یافته‌ها: [{level, title, detail}]. مرتب از قرمز به سبز."""
    out: list[dict] = []
    data = session.data
    plan = session.plan
    n_items = len(getattr(data, "items", []) or []) if data else 0

    # ---------------------------------------------------------- مسدودکننده
    if not n_items:
        out.append(dict(level=LEVEL_ERROR, title="داده‌ای بارگذاری نشده",
                        detail="ابتدا در گام «داده» اکسل را بارگذاری کنید."))
    elif not (plan and plan.pages):
        out.append(dict(level=LEVEL_ERROR, title="برنامه‌ی صفحه خالی است",
                        detail="در گام «ساختار» تنظیمات را کامل کنید."))
    else:
        out.append(dict(level=LEVEL_OK, title="داده و برنامه‌ی صفحه آماده است",
                        detail=f"{_fa(n_items)} کالا در {_fa(len(plan.pages))} صفحه"))

    if data and n_items:
        # ------------------------------------------------------ کدها و قیمت
        if getattr(data, "duplicate_codes", None):
            out.append(dict(
                level=LEVEL_WARN, title="کد کالای تکراری",
                detail=f"{_fa(len(data.duplicate_codes))} کد تکراری: "
                       + "، ".join(data.duplicate_codes[:5])))
        if getattr(data, "empty_price", None):
            out.append(dict(
                level=LEVEL_WARN, title="کالای بی‌قیمت",
                detail=f"{_fa(len(data.empty_price))} کالا قیمت ندارند "
                       "(در کارت فقط نام چاپ می‌شود)."))

        # ------------------------------------------------------ تصاویر کالا
        imap = getattr(data, "image_map", {}) or {}
        miss = [it.code for it in data.items if it.code not in imap]
        if miss:
            out.append(dict(level=LEVEL_WARN, title="تصویر کالای گمشده",
                            detail=f"{_fa(len(miss))} کالا بدون تصویر "
                                   "(کارت با جای خالی چاپ می‌شود)."))
        else:
            out.append(dict(level=LEVEL_OK, title="تصویر کالاها کامل",
                            detail=f"هر {_fa(n_items)} کالا تصویر دارد."))

        # ------------------------------------------------------ تصاویر گروه
        st = session.struct
        for dim in ("dim1", "dim2"):
            vals = getattr(data, f"{dim}_values", []) or []
            if not vals or not getattr(st, f"{dim}_enabled", False):
                continue
            title = getattr(st, f"{dim}_title", dim) or dim
            folder = getattr(st, f"{dim}_image_dir", "")
            from .image_finder import scan_images
            gm = set(scan_images(folder).keys()) if folder and os.path.isdir(folder) else set()
            miss_g = [v for v in vals if _file_key(v) not in gm]
            if miss_g:
                out.append(dict(level=LEVEL_INFO, title=f"تصویر گروه گمشده ({title})",
                                detail=f"{_fa(len(miss_g))} گروه از {_fa(len(vals))} "
                                       "بدون تصویر — سرگروه بدون عکس چاپ می‌شود."))

        # ------------------------------------------------------ گروه خالی
        for attr in ("dim1_values", "dim2_values"):
            vals = getattr(data, attr, []) or []
            empty = [v for v in vals
                     if not any(v in (getattr(it, attr.replace("values", ""), []) or [])
                                for it in data.items)]
            if empty:
                out.append(dict(level=LEVEL_INFO, title="گروه‌های بی‌کالا",
                                detail="؛ ".join(empty[:6])))

    # ---------------------------------------------------------- هشدارهای برنامه
    if plan:
        for w in plan.warnings:
            out.append(dict(level=LEVEL_WARN, title="هشدار چیدمان", detail=w))
        merged = getattr(plan, "merged_report", []) or []
        if merged:
            total = sum(len(m.get("subgroups") or []) for m in merged)
            out.append(dict(level=LEVEL_INFO, title="زیرگروه‌های ادغام‌شده",
                            detail=f"{_fa(total)} زیرگروه کم‌کالا در بلوک مشترک قرار گرفت."))

    out.sort(key=lambda r: _LEVEL_ORDER.get(r["level"], 9))
    return out


def worst_level(rows: list[dict]) -> str:
    if not rows:
        return LEVEL_OK
    order = {LEVEL_OK: 0, LEVEL_INFO: 1, LEVEL_WARN: 2, LEVEL_ERROR: 3}
    return max((r["level"] for r in rows), key=lambda lv: order.get(lv, 0))
