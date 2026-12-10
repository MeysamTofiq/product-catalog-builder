# -*- coding: utf-8 -*-
"""unit_overrides_test — ویرایش دستی: عنوان، ترتیب، حذف/بازگرداندن، ذخیره/بارگذاری."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from catstudio.core.excel_io import Item  # noqa: E402
from catstudio.core.overrides import Overrides, load, save  # noqa: E402
from catstudio.core.structure import (GeometryConfig,  # noqa: E402
                                      StaticPagesConfig, StructureConfig,
                                      build_page_plan)

_app = QApplication.instance() or QApplication([])
_RESULTS: list[tuple[str, bool, str]] = []


def check(name, ok, info=""):
    _RESULTS.append((name, bool(ok), info))
    print(("✅" if ok else "❌"), name, info)


def _plan(ov=None, cover=False, multi_membership=False):
    items = []
    for g, n in (("آفتاب‌گیر", 7), ("روتختی", 8), ("ساعت", 5), ("کوسن", 4)):
        for i in range(n):
            dims = [g]
            if multi_membership and g == "آفتاب‌گیر" and i == 0:
                dims.append("روتختی")
            items.append(Item(code=f"T-{g[:2]}{i}", name=f"کالا {i+1}",
                              dim1=["دسته"], dim2=dims))
    data = type("D", (), {})()
    data.items = items
    data.dim1_values = ["دسته"]
    data.dim1b_values = []
    data.dim2_values = ["آفتاب‌گیر", "روتختی", "ساعت", "کوسن"]
    s = StructureConfig(dim1_enabled=False, dim2_enabled=True)
    s.merge_threshold = 3                 # همه بزرگ — بدون ادغام
    g = GeometryConfig()
    st = StaticPagesConfig(cover_enabled=cover)
    return build_page_plan(data, s, g, st, ov=ov)


def main() -> int:
    base = _plan()
    base_titles = [b.bid for b in base.blocks]
    check("o0_baseline", [b.title for b in base.blocks] ==
          ["آفتاب‌گیر", "روتختی", "ساعت", "کوسن"] and len(base_titles) == 4)

    # o1: حذف بلوک — کالاها هم از خروجی می‌روند و صفحه‌ها از نو حساب می‌شوند
    ov = Overrides(excluded={"dim2|ساعت"})
    p = _plan(ov)
    check("o1_exclude", "dim2|ساعت" not in {b.bid for b in p.blocks}
          and sum(b.pages and len(b.items) for b in p.blocks if b.bid == "dim2|ساعت") == 0
          and sum(len(b.items) for b in p.blocks) == 19,
          f"صفحه‌ها: {len(p.pages)}")

    # o2: عنوان دستی — در بلوک اعمال می‌شود (پسوند «(ادامه)» حفظ می‌شود)
    ov = Overrides(titles={"dim2|آفتاب‌گیر": "پرده و آفتاب‌گیر"})
    p = _plan(ov)
    blk = next(b for b in p.blocks if b.bid == "dim2|آفتاب‌گیر")
    check("o2_title", blk.title == "پرده و آفتاب‌گیر", blk.title)

    # o3: ترتیب دستی — کوسن اول شود
    ov = Overrides(order=["dim2|کوسن", "dim2|ساعت", "dim2|روتختی", "dim2|آفتاب‌گیر"])
    p = _plan(ov)
    got = [b.title for b in p.blocks]
    check("o3_order", got[0] == "کوسن" and got[-1] == "آفتاب‌گیر", " ← ".join(got))

    # o4: ترتیب ناقص — بقیه به ترتیب طبیعی بعد از دستی‌ها
    ov = Overrides(order=["dim2|ساعت"])
    p = _plan(ov)
    got = [b.bid for b in p.blocks]
    check("o4_partial_order", got[0] == "dim2|ساعت" and got[1:] ==
          ["dim2|آفتاب‌گیر", "dim2|روتختی", "dim2|کوسن"], " ← ".join(got))

    # o5: ذخیره/بارگذاری رفت‌و‌برگشت + اعمال از دیسک
    tmp = tempfile.mkdtemp(prefix="cs_ov_")
    path = os.path.join(tmp, "overrides.json")
    ov = Overrides(titles={"dim2|کوسن": "کوسن و بالشت"},
                   order=["dim2|کوسن"], excluded={"dim2|روتختی"})
    save(ov, path)
    ov2 = load(path)
    p = _plan(ov2)
    titles = [b.title for b in p.blocks]
    check("o5_io_roundtrip",
          ov2.titles == ov.titles and ov2.excluded == ov.excluded
          and titles == ["کوسن و بالشت", "آفتاب‌گیر", "ساعت"], " ← ".join(titles))

    # o6: پاک‌کردن ویرایش‌ها → برنامه‌ی خودکار طبیعی
    check("o6_clear", _plan(Overrides()) is not None and base_titles == [
        "dim2|آفتاب‌گیر", "dim2|روتختی", "dim2|ساعت", "dim2|کوسن"])

    # o7: bid پایدار — با تغییر ترتیب، bid همان بلوک می‌ماند
    ov = Overrides(order=["dim2|کوسن"])
    p = _plan(ov)
    k = next(b for b in p.blocks if b.bid == "dim2|کوسن")
    check("o7_bid_stable", k.items == base.blocks[3].items)

    # o8: فایل نبود → Overrides خالی، بدون خطا
    ov2 = load(os.path.join(tmp, "نبود.json"))
    check("o8_missing_file", ov2.is_empty())
    broken_path = os.path.join(tmp, "خراب.json")
    with open(broken_path, "w", encoding="utf-8") as broken:
        broken.write("[]")
    try:
        load(broken_path)
    except ValueError:
        malformed_rejected = True
    else:
        malformed_rejected = False
    check("o8b_corrupt_file_is_not_silently_discarded", malformed_rejected)

    # o9: block order applies to block objects (not mixed IDs and objects)
    ov = Overrides(order=["dim2|کوسن", "dim2|ساعت"])
    p = _plan(ov)
    check("o9_order_objects", [b.bid for b in p.blocks] == [
        "dim2|کوسن", "dim2|ساعت", "dim2|آفتاب‌گیر", "dim2|روتختی"])

    # o10: product hide is global to the catalog; product moves stay in a dimension
    ov = Overrides(hidden_codes={"T-آف0"})
    p = _plan(ov)
    check("o10_hide_product", sum(len(b.items) for b in p.blocks) == 23)
    ov = Overrides(item_moves={"dim2\x1fdim2|آفتاب‌گیر\x1fT-آف0": "dim2|روتختی"})
    p = _plan(ov)
    by_bid = {b.bid: b for b in p.blocks}
    check("o11_move_product", "T-آف0" not in [it.code for it in by_bid["dim2|آفتاب‌گیر"].items]
          and "T-آف0" in [it.code for it in by_bid["dim2|روتختی"].items]
          and sum(len(b.items) for b in p.blocks) == 24)

    ov = Overrides(item_moves={"dim2\x1fdim2|آفتاب‌گیر\x1fT-آف0": "dim2|ساعت"})
    p = _plan(ov, multi_membership=True)
    by_bid = {b.bid: b for b in p.blocks}
    check("o11b_move_preserves_multivalue_membership",
          "T-آف0" not in [it.code for it in by_bid["dim2|آفتاب‌گیر"].items]
          and "T-آف0" in [it.code for it in by_bid["dim2|روتختی"].items]
          and "T-آف0" in [it.code for it in by_bid["dim2|ساعت"].items])

    # o12: product order persists and page breaks start a new page before the code
    ov = Overrides(item_order={"dim2|آفتاب‌گیر": ["T-آف6", "T-آف0"]})
    p = _plan(ov)
    block = next(b for b in p.blocks if b.bid == "dim2|آفتاب‌گیر")
    check("o12_product_order", block.items[0].code == "T-آف6")
    ov = Overrides(item_page_breaks={"dim2\x1fdim2|آفتاب‌گیر\x1fT-آف1"})
    p = _plan(ov)
    block = next(b for b in p.blocks if b.bid == "dim2|آفتاب‌گیر")
    page_for = {i: page.index for page in p.pages for bid, start, take in page.slices
                if bid == block.bid for i in range(start, start + take)}
    check("o13_item_page_break", page_for[0] < page_for[1])

    # o14: explicit breaks before/after blocks force a new page, without changing geometry
    base = _plan()
    ov = Overrides(break_before={"dim2|ساعت"})
    p = _plan(ov)
    by_bid = {b.bid: b for b in p.blocks}
    check("o14_break_before", by_bid["dim2|ساعت"].pages[0]
          > by_bid["dim2|روتختی"].pages[-1])
    ov = Overrides(break_after={"dim2|روتختی"})
    p = _plan(ov)
    by_bid = {b.bid: b for b in p.blocks}
    check("o15_break_after", by_bid["dim2|ساعت"].pages[0]
          > by_bid["dim2|روتختی"].pages[-1])

    # o16: old entries are retained and reported instead of silently applied
    ov = Overrides(titles={"dim2|حذف‌شده": "نام قدیمی"},
                   hidden_codes={"کد-ناموجود"})
    p = _plan()
    raw_items = {b.bid: {it.code for it in b.items} for b in p.blocks}
    unused = ov.unused_entries(set(raw_items), raw_items,
                               {it.code for b in p.blocks for it in b.items})
    check("o16_unused_report", len(unused) == 2, " | ".join(unused))

    # o17: roundtrip includes the expanded manual-edit schema
    ov = Overrides(hidden_codes={"X"}, item_order={"dim2|a": ["X"]},
                   item_moves={"dim2\x1fdim2|a\x1fX": "dim2|b"},
                   item_page_breaks={"dim2\x1fdim2|a\x1fX"},
                   break_before={"dim2|a"}, break_after={"dim2|b"})
    save(ov, path)
    ov2 = load(path)
    check("o17_extended_roundtrip", ov2.to_json() == ov.to_json())

    print(f"— نتیجه: {sum(1 for _, ok, _ in _RESULTS if ok)}/{len(_RESULTS)} —")
    return 0 if all(ok for _, ok, _ in _RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
