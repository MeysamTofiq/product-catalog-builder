# -*- coding: utf-8 -*-
"""excel_out — خروجی اکسل فهرست کالاها (بررسی/چاپ قیمت).

ستون‌ها: کد، نام، قیمت، سطح ۱، سطح ۲، برچسب‌های extra فعال.
"""

from __future__ import annotations

import os


def export_items_xlsx(session, path: str) -> str:
    """فهرست کالاها را به اکسل می‌نویسد. خروجی: مسیر فایل."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    data = session.data
    s = session.struct

    labels = dict(getattr(session, "extra_labels", None) or {}) or {
        "extra1": "توضیح ۱", "extra2": "توضیح ۲", "extra3": "توضیح ۳"}
    extra_keys = [k for k in ("extra1", "extra2", "extra3")
                  if any(it.extra.get(k) for it in data.items)]
    heads = ["کد", "نام کالا", "قیمت"]
    if s.dim1_title:
        heads.append(s.dim1_title)
    if s.dim2_title:
        heads.append(s.dim2_title)
    heads += [labels.get(k, k) for k in extra_keys]

    wb = Workbook()
    ws = wb.active
    ws.title = "کالاها"
    ws.sheet_view.rightToLeft = True
    fill = PatternFill("solid", fgColor="12839B")
    for c, h in enumerate(heads, 1):
        cell = ws.cell(row=1, column=c, value=h)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = fill
        cell.alignment = Alignment(horizontal="center", vertical="center")
    ws.freeze_panes = "A2"

    def groups_of(it, attr):
        return "؛ ".join(getattr(it, attr, []) or [])

    r = 2
    for it in data.items:
        vals = [it.code, it.name or "",
                (it.price if it.price is not None else "")]
        if s.dim1_title:
            vals.append(groups_of(it, "dim1"))
        if s.dim2_title:
            vals.append(groups_of(it, "dim2"))
        vals += [it.extra.get(k, "") for k in extra_keys]
        for c, v in enumerate(vals, 1):
            ws.cell(row=r, column=c, value=v)
        r += 1

    widths = [14, 34, 14] + [22] * (len(heads) - 3)
    for c, w in enumerate(widths[:len(heads)], 1):
        ws.column_dimensions[get_column_letter(c)].width = w

    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    wb.save(path)
    return path
