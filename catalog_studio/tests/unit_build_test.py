# -*- coding: utf-8 -*-
"""unit_build_test — آزمون گام ساخت: گزارش کیفیت، ساخت PDF، خروجی اکسل."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "windows")

from PySide6.QtWidgets import QApplication  # noqa: E402

from catstudio.core.excel_io import CatalogData, Item  # noqa: E402
from catstudio.core.quality import (LEVEL_ERROR, LEVEL_WARN,  # noqa: E402
                                    quality_report, worst_level)
from catstudio.core.renderer import build_pdf  # noqa: E402
from catstudio.core.session import Session  # noqa: E402
from catstudio.core.structure import (GeometryConfig,  # noqa: E402
                                      ProjectSettings, StaticPagesConfig,
                                      StructureConfig, build_page_plan)
from catstudio.core.theme_engine import theme_soft_cards  # noqa: E402

_app = QApplication.instance() or QApplication([])
_RESULTS: list[tuple[str, bool, str]] = []


def check(name, ok, info=""):
    _RESULTS.append((name, bool(ok), info))
    print(("✅" if ok else "❌"), name, info)


def _session(dup=False, no_price=False, no_images=True):
    items = []
    for g, n in (("گروه الف", 4), ("گروه ب", 3)):
        for i in range(n):
            code = f"T-{g[-1]}{i}"
            if dup and i == 0:
                code = "T-DUP"
            items.append(Item(
                code=code, name=f"کالا {i+1} {g}",
                price=None if (no_price and i < 2) else 10000 + i * 500,
                dim1=["دسته‌ی نمونه"], dim2=[g]))
    data = CatalogData(
        items=items, headers=[], dim1_values=["دسته‌ی نمونه"],
        dim1b_values=[], dim2_values=["گروه الف", "گروه ب"],
        image_map={}, missing_images=[], orphan_images=[],
        duplicate_codes=["T-DUP"] if dup else [],
        empty_price=[it.code for it in items if it.price is None],
        warnings=[], excel_file="")
    sess = Session()
    sess.data = data
    sess.struct = StructureConfig()
    sess.geom = GeometryConfig()
    sess.statics = StaticPagesConfig()
    sess.proj = ProjectSettings()
    sess.plan = build_page_plan(data, sess.struct, sess.geom, sess.statics)
    return sess


def main() -> int:
    # q1: جلسه‌ی تمیز → بدون error
    rows = quality_report(_session())
    check("q1_clean_no_error", worst_level(rows) != LEVEL_ERROR,
          f"{len(rows)} یافته")

    # q2: تکراری/بی‌قیمت/بی‌تصویر → هشدارهای مستقل
    rows = quality_report(_session(dup=True, no_price=True))
    titles = " ".join(r["title"] for r in rows)
    ok = (any("تکراری" in r["title"] and r["level"] == LEVEL_WARN for r in rows)
          and any("بی‌قیمت" in r["title"] for r in rows)
          and any("کالای گمشده" in r["title"] for r in rows))
    check("q2_warns_detected", ok, titles[:80])

    # q3: جلسه‌ی خالی → خطای مسدودکننده
    rows = quality_report(Session())
    check("q3_empty_blocks", worst_level(rows) == LEVEL_ERROR)

    # q4: ساخت PDF — تعداد صفحه دقیق و callback کامل
    sess = _session()
    theme = theme_soft_cards()
    fd, path = tempfile.mkstemp(suffix=".pdf", prefix="cs_build_")
    os.close(fd)
    seen = []
    warnings, outline = build_pdf(sess, theme, path, dpi=120,
                                  progress_cb=lambda i, t: seen.append((i, t)))
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(path)
    n = len(doc)
    doc.close()
    ok = (n == len(sess.plan.pages)
          and seen and seen[-1] == (len(sess.plan.pages), len(sess.plan.pages))
          and os.path.getsize(path) > 10000)
    check("q4_build_pdf", ok, f"{n} صفحه | callback={len(seen)}")
    dom_overflow = [w for w in warnings
                    if "بیرون زده" in w or "سرریز" in w]
    check("q4b_no_dom_overflow", not dom_overflow, str(dom_overflow))
    from pypdf import PdfReader
    page_box = PdfReader(path).pages[0].mediabox
    expected_w = sess.geom.page_w * 72 / 25.4
    expected_h = sess.geom.page_h * 72 / 25.4
    physical_size_ok = (abs(float(page_box.width) - expected_w) < 1
                        and abs(float(page_box.height) - expected_h) < 1)
    check("q4c_physical_page_size", physical_size_ok,
          f"{float(page_box.width):.1f}x{float(page_box.height):.1f}pt")
    os.remove(path)

    # q5: خروجی اکسل — سطرها = کالاها + سرستون
    from catstudio.core.excel_out import export_items_xlsx
    fd, xlsx = tempfile.mkstemp(suffix=".xlsx", prefix="cs_xlsx_")
    os.close(fd)
    export_items_xlsx(sess, xlsx)
    from openpyxl import load_workbook
    ws = load_workbook(xlsx).active
    rows_n = sum(1 for row in ws.iter_rows() if any(c.value for c in row))
    check("q5_xlsx", rows_n == len(sess.data.items) + 1,
          f"{rows_n} سطر (با سرستون)")
    os.remove(xlsx)

    print(f"— نتیجه: {sum(1 for _, ok, _ in _RESULTS if ok)}/{len(_RESULTS)} —")
    return 0 if all(ok for _, ok, _ in _RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
