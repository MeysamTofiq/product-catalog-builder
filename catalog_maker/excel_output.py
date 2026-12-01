# -*- coding: utf-8 -*-
"""
excel_output — ساخت اکسل خروجی مرتب‌شده، شیت گزارش مشکلات و شیت تغییر قیمت‌ها.
"""

from __future__ import annotations

import os

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from catalog_maker.utils import to_persian_digits

HEADER_FILL = "1AA5BE"
HEADER_TEXT = "FFFFFF"
SECTION_FILL = "212A3A"
WARN_FILL = "FFF3CD"
OK_FILL = "E6FBF7"
THIN = Side(style="thin", color="D8E1E8")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
BODY_FONT = Font(name="Vazirmatn", size=10)
RTL_ALIGN = Alignment(horizontal="right", vertical="center", wrap_text=True)
CENTER = Alignment(horizontal="center", vertical="center")


def _header_row(ws, row, titles, widths=None):
    for i, t in enumerate(titles, start=1):
        c = ws.cell(row=row, column=i, value=t)
        c.font = Font(name="Vazirmatn", bold=True, color=HEADER_TEXT, size=10)
        c.fill = PatternFill("solid", fgColor=HEADER_FILL)
        c.alignment = CENTER
        c.border = BORDER
    if widths:
        for i, w in enumerate(widths, start=1):
            ws.column_dimensions[get_column_letter(i)].width = w
    ws.row_dimensions[row].height = 20


def write_output_excel(catalog_data, out_path: str, theme: dict | None = None,
                       prev_output_path: str | None = None) -> dict:
    """ساخت اکسل خروجی. خروجی: dict(changed_count, warnings)"""
    wb = Workbook()

    # ------------------------------------------------------ شیت کاتالوگ
    ws = wb.active
    ws.title = "کاتالوگ"
    ws.sheet_view.rightToLeft = True
    ws.freeze_panes = "A2"
    _header_row(ws, 1, ["کد کالا", "شرح کالا", "دسته‌بندی", "نوع قطعه", "نوع خودرو",
                        "قیمت", "وضعیت قیمت", "صفحه در PDF"],
                widths=[14, 55, 28, 18, 24, 16, 12, 16])
    r = 2
    for it in catalog_data.items:
        page_txt = "، ".join(to_persian_digits(str(n)) for n in it.page_numbers)
        ws.cell(row=r, column=1, value=it.code)
        ws.cell(row=r, column=2, value=it.name)
        ws.cell(row=r, column=3, value="، ".join(it.categories))
        ws.cell(row=r, column=4, value=it.part_type)
        ws.cell(row=r, column=5, value="، ".join(it.cars))
        pc = ws.cell(row=r, column=6, value=it.price if it.price else "")
        pc.number_format = "#,##0"
        ws.cell(row=r, column=7, value="قیمت جدید" if it.changed else ("ندارد" if not it.price else ""))
        ws.cell(row=r, column=8, value=page_txt)
        for col in range(1, 9):
            cell = ws.cell(row=r, column=col)
            cell.font = BODY_FONT
            cell.border = BORDER
            cell.alignment = CENTER if col not in (2, 3) else RTL_ALIGN
        if it.changed:
            ws.cell(row=r, column=7).fill = PatternFill("solid", fgColor=OK_FILL)
        if not it.price:
            ws.cell(row=r, column=6).fill = PatternFill("solid", fgColor=WARN_FILL)
        r += 1

    # -------------------------------------------------- شیت گزارش مشکلات
    ws2 = wb.create_sheet("گزارش مشکلات")
    ws2.sheet_view.rightToLeft = True
    r = 1

    def section(title, rows_, fill=WARN_FILL):
        nonlocal r
        if not rows_:
            rows_ = ["مشکلی وجود ندارد ✔"]
            fill = OK_FILL
        c = ws2.cell(row=r, column=1, value=title)
        c.font = Font(name="Vazirmatn", bold=True, color="FFFFFF", size=10)
        c.fill = PatternFill("solid", fgColor=SECTION_FILL)
        c.alignment = CENTER
        ws2.merge_cells(start_row=r, start_column=1, end_row=r, end_column=2)
        r += 1
        for line in rows_:
            cc = ws2.cell(row=r, column=1, value=str(line))
            cc.font = BODY_FONT
            cc.fill = PatternFill("solid", fgColor=fill)
            cc.alignment = RTL_ALIGN
            ws2.merge_cells(start_row=r, start_column=1, end_row=r, end_column=2)
            r += 1
        r += 1

    section("کدهای بدون عکس", catalog_data.missing_images)
    section("عکس‌های بدون کد (فایل‌های اضافه در پوشه)", catalog_data.orphan_images)
    section("کدهای تکراری در اکسل", catalog_data.duplicate_codes)
    section("کالاهای بدون قیمت (در PDF: تماس بگیرید)", catalog_data.empty_price)
    for line in catalog_data.warnings:
        c = ws2.cell(row=r, column=1, value="هشدار: " + line)
        c.font = Font(name="Vazirmatn", size=9, color="856404")
        c.alignment = RTL_ALIGN
        ws2.merge_cells(start_row=r, start_column=1, end_row=r, end_column=2)
        r += 1
    ws2.column_dimensions["A"].width = 80
    ws2.column_dimensions["B"].width = 20

    # --------------------------------------------------- شیت تغییر قیمت‌ها
    changed_count = 0
    if prev_output_path and os.path.isfile(prev_output_path):
        old_prices = _read_prev_prices(prev_output_path)
        if old_prices:
            rows_ = []
            for it in catalog_data.items:
                old = old_prices.get(it.code)
                if old is not None and it.price and abs(old - it.price) > 0.5:
                    pct = (it.price - old) / old * 100 if old else None
                    rows_.append((it.code, it.name, old, it.price, pct))
                    it.changed = True
                elif old is None and it.price:
                    rows_.append((it.code, it.name, None, it.price, None))
                    it.changed = True
            changed_count = len(rows_)
            if rows_:
                ws3 = wb.create_sheet("تغییر قیمت‌ها")
                ws3.sheet_view.rightToLeft = True
                _header_row(ws3, 1, ["کد کالا", "شرح کالا", "قیمت قبلی", "قیمت جدید", "درصد تغییر"],
                            widths=[14, 50, 16, 16, 12])
                for i, (code, name, old, new, pct) in enumerate(rows_, start=2):
                    ws3.cell(row=i, column=1, value=code)
                    ws3.cell(row=i, column=2, value=name)
                    c1 = ws3.cell(row=i, column=3, value=old if old else "جدید")
                    c1.number_format = "#,##0"
                    c2 = ws3.cell(row=i, column=4, value=new)
                    c2.number_format = "#,##0"
                    if pct is not None:
                        c3 = ws3.cell(row=i, column=5, value=pct / 100)
                        c3.number_format = "+0.0%;-0.0%"
                        c3.font = Font(name="Vazirmatn", bold=True,
                                       color="0FA37F" if pct >= 0 else "C0392B")
                    for col in range(1, 6):
                        cell = ws3.cell(row=i, column=col)
                        cell.font = cell.font if col == 5 and pct is not None else BODY_FONT
                        cell.border = BORDER
                        cell.alignment = CENTER if col != 2 else RTL_ALIGN

    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
    try:
        wb.save(out_path)
    except PermissionError:
        raise PermissionError(f"ذخیره اکسل ممکن نشد؛ فایل «{os.path.basename(out_path)}» "
                              "در اکسل باز است. آن را ببندید و دوباره تلاش کنید.")
    return dict(changed_count=changed_count)


def _read_prev_prices(path: str) -> dict[str, float]:
    """خواندن قیمت‌های خروجی قبلی (ستون کد کالا و قیمت)."""
    from catalog_maker.utils import normalize_text, parse_price

    out: dict[str, float] = {}
    try:
        wb = load_workbook(path, read_only=True, data_only=True)
        ws = wb[wb.sheetnames[0]] if "کاتالوگ" not in wb.sheetnames else wb["کاتالوگ"]
        rows = ws.iter_rows(values_only=True)
        header = None
        code_col = price_col = None
        for i, row in enumerate(rows):
            if i == 0:
                header = [normalize_text(v) if v else "" for v in row]
                for j, h in enumerate(header):
                    if "کد" in h:
                        code_col = j
                    if "قیمت" in h and "تغییر" not in h:
                        price_col = j
                if code_col is None or price_col is None:
                    return {}
                continue
            if code_col is not None and row and len(row) > max(code_col, price_col):
                from catalog_maker.data_loader import clean_code
                code = clean_code(row[code_col])
                if code:
                    price = parse_price(row[price_col])
                    if price:
                        out[code] = price
        wb.close()
    except Exception:  # noqa: BLE001 — خروجی قبلی خراب نباید همه‌چیز را متوقف کند
        return {}
    return out
