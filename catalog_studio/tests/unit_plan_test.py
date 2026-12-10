# -*- coding: utf-8 -*-
"""unit_plan_test.py — آزمون‌های واحد فاز ۱: ادغام و ریخته‌شدن بلوک‌ها در صفحه.

اجرا:  python tests/unit_plan_test.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.stdout.reconfigure(encoding="utf-8")

from catstudio.core.excel_io import Item
from catstudio.core.structure import (GeometryConfig, StaticPagesConfig,
                                      StructureConfig, build_page_plan,
                                      merged_subgroup_report)

RESULTS = []


def check(name, cond, extra=""):
    RESULTS.append((name, bool(cond)))
    print(("✅" if cond else "❌") + f" {name}" + (f" — {extra}" if extra and not cond else ""))


def make_items(spec: list[tuple[str, int, list[str], list[str]]]) -> list[Item]:
    """spec: (پیشوند، شمار، dim1، dim2)"""
    out = []
    k = 0
    for prefix, cnt, d1, d2 in spec:
        for i in range(cnt):
            k += 1
            out.append(Item(code=f"{prefix}-{i}", name=f"کالا {k}",
                            dim1=list(d1), dim1b=[], dim2=list(d2), row=k))
    return out


class _Data:
    def __init__(self, items):
        self.items = items
        self.dim1_values = []
        self.dim1b_values = []
        self.dim2_values = []
        seen = set()
        for it in items:
            for v in it.dim1:
                if v not in seen:
                    seen.add(v)
                    self.dim1_values.append(v)
            for v in it.dim2:
                if v not in seen:
                    seen.add(v)
                    self.dim2_values.append(v)
        self.image_map = {}


def test_merge():
    """آستانه‌ی ادغام: زیرگروه‌های کوچک در بلوک مشترک + فهرست گزارش."""
    # dim1 تک‌سطحی: A=12 (بزرگ)، B=4، C=3 (کوچک → ادغام)، n=10
    items = make_items([("A", 12, ["A"], []), ("B", 4, ["B"], []), ("C", 3, ["C"], [])])
    data = _Data(items)
    s = StructureConfig(dim1_enabled=True, dim1_two_levels=False,
                        dim2_enabled=False, merge_threshold=10)
    g = GeometryConfig(cols=4, card_h=40.0, gap_y=4.0, header_h=8.0,
                       page_h=400.0, margin_top=0, margin_bottom=0)
    plan = build_page_plan(data, s, g, StaticPagesConfig(cover_enabled=False))
    titles = [b.title for b in plan.blocks]
    merged = [b for b in plan.blocks if b.merged]
    check("m1_big_blocks", "A" in titles and len(merged) == 1, str(titles))
    check("m2_merged_contents", merged and sorted(merged[0].merged_from) == ["B", "C"]
          and len(merged[0].items) == 7, str(merged[0].merged_from if merged else ""))
    rep = merged_subgroup_report(data, s)
    check("m3_report", rep and rep[0]["subgroups"] == ["B", "C"], str(rep))
    # دو سطحی: والد P با زیرگروه‌های 15/2/1 → دو کوچک ادغام زیر عنوان P
    items2 = (make_items([("P1", 15, ["P"], ["S1"])])
              + make_items([("P2", 2, ["P"], ["S2"])])
              + make_items([("P3", 1, ["P"], ["S3"])]))
    for it in items2:
        it.dim1b = ["S1"] if it.code.startswith("P1") else (
            ["S2"] if it.code.startswith("P2") else ["S3"])
    data2 = _Data(items2)
    data2.dim1b_values = ["S1", "S2", "S3"]
    s2 = StructureConfig(dim1_enabled=True, dim1_two_levels=True,
                         dim2_enabled=False, merge_threshold=10)
    plan2 = build_page_plan(data2, s2, g, StaticPagesConfig(cover_enabled=False))
    big = [b for b in plan2.blocks if not b.merged and b.parent == "P"]
    m2 = [b for b in plan2.blocks if b.merged]
    check("m4_two_level", len(big) == 1 and big[0].title == "P › S1"
          and len(m2) == 1 and sorted(m2[0].merged_from) == ["S2", "S3"]
          and len(m2[0].items) == 3,
          str([(b.title, b.merged_from) for b in plan2.blocks]))


def test_assembly():
    """۷+۴+۵ با ۴ ستون و ظرفیت ۳ سطر — تقسیم دقیق صفحات.

    هندسه: usable=148، ردیف=44، سرگروه=12 →
    صفحه۱: سرگروهA + ۲ ردیف (۷) ؛ سرگروهB جا نشد → صفحه۲
    صفحه۲: سرگروهB + ۴ ؛ سرگروهC + ۴ ؛ ردیف آخر به صفحه۳
    صفحه۳: ادامه‌ی C (سرگروه ادامه) + ۱
    """
    items = (make_items([("A", 7, ["A"], [])]) + make_items([("B", 4, ["B"], [])])
             + make_items([("C", 5, ["C"], [])]))
    data = _Data(items)
    # آستانه‌ی ۳ تا هر سه بلوک (۷/۴/۵) جدا بمانند
    s = StructureConfig(dim1_enabled=True, dim2_enabled=False, merge_threshold=3)
    g = GeometryConfig(cols=4, card_h=40.0, gap_y=4.0, header_h=8.0,
                       page_h=148.0, margin_top=0, margin_bottom=0)
    plan = build_page_plan(data, s, g, StaticPagesConfig(cover_enabled=False,
                                                         index_enabled=False))
    prod = plan.product_pages()
    check("a1_pages", len(prod) == 3, f"pages={len(prod)}")
    cards = [p.cards for p in prod]
    check("a2_cards", cards == [7, 8, 1], str(cards))
    blocks_by_page = {p.index: p.blocks for p in prod}
    a = next(b for b in plan.blocks if b.title == "A")
    b_ = next(b for b in plan.blocks if b.title == "B")
    c = next(b for b in plan.blocks if b.title == "C")
    check("a3_block_pages", a.pages == [0] and b_.pages == [1] and c.pages == [1, 2],
          f"A={a.pages} B={b_.pages} C={c.pages}")
    # سرگروه ادامه روی صفحه۳ باید آمده باشد (بلوک C در صفحه۳ هم سرگروه دارد)
    check("a4_continuation", "C" in [next((b for b in plan.blocks if b.bid == bid), None).title
                                     for bid in blocks_by_page[2]])
    # هیچ صفحه‌ای سرریز ندارد (قاعده‌ی ۱)
    check("a5_no_overflow", all(p.used_h <= 148.0 + 1e-6 for p in prod),
          str([p.used_h for p in prod]))
    # بدون هشدار سرریز
    check("a6_no_warn", not [w for w in plan.warnings if "سرریز" in w], str(plan.warnings))


def test_no_oversize():
    """قاعده‌ی ۱: کارت خیلی بلند → هشدار، نه تغییر اندازه؛ ترکیب‌های مختلف بدون سرریز."""
    items = make_items([("A", 30, ["A"], [])])
    data = _Data(items)
    s = StructureConfig(dim1_enabled=True, dim2_enabled=False, merge_threshold=10)
    # کارت ۱۲۰mm با صفحه A4: ۲ سطر جا می‌شود — هیچ تغییر خودکار نباید رخ دهد
    g = GeometryConfig(cols=4, card_h=120.0, gap_y=4.0, header_h=8.0)
    plan = build_page_plan(data, s, g, StaticPagesConfig(cover_enabled=False))
    check("o1_no_resize", g.card_h == 120.0, f"card_h={g.card_h}")
    check("o2_capacity_rows", g.rows_capacity() == 2, str(g.rows_capacity()))
    check("o3_no_overflow", all(p.used_h <= g.usable_h + 1e-6
                                for p in plan.product_pages()),
          str([p.used_h for p in plan.product_pages()]))
    # ترکیب‌های مختلف ستون/ارتفاع: هر جا سرگروه+یک ردیف جا شود، بدون سرریز
    ok = True
    for cols in (2, 3, 4, 6):
        for ch in (30.0, 45.0, 60.0, 80.0):
            gg = GeometryConfig(cols=cols, card_h=ch, gap_y=3.0, header_h=8.0)
            pp = build_page_plan(data, s, gg, StaticPagesConfig(cover_enabled=False))
            if any(p.used_h > gg.usable_h + 1e-6 for p in pp.product_pages()):
                ok = False
    check("o4_all_combos", ok)
    # جا بده N سطر: دقیق
    g2 = GeometryConfig(cols=4, card_h=52.0)
    h = g2.fit_rows(3)
    ok_fit = h is not None
    if ok_fit:
        g3 = GeometryConfig(cols=4, card_h=h, gap_y=g2.gap_y, header_h=g2.header_h)
        check("o5_fit_rows", abs(g3.rows_capacity() - 3) <= 0
              or g3.rows_capacity() == 3, f"h={h} rows={g3.rows_capacity()}")
    else:
        check("o5_fit_rows", False, "fit_rows None")


def main() -> int:
    test_merge()
    test_assembly()
    test_no_oversize()
    data = _Data(make_items([("A",50,["A"],[])]))
    config = StructureConfig(merge_threshold=1)
    statics = StaticPagesConfig(cover_enabled=False,index_enabled=False)
    plain = build_page_plan(data,config,GeometryConfig(),statics)
    regions = GeometryConfig(page_header_h=50,page_footer_h=50)
    reserved = build_page_plan(data,config,regions,statics)
    check("r1_page_regions_reduce_capacity",len(reserved.pages)>len(plain.pages))
    check("r2_page_regions_preserve_card_size",regions.card_h==52 and regions.cols==4)
    check("r3_page_regions_fit",all(page.used_h<=regions.products_bottom for page in reserved.product_pages())
          and regions.products_top==62 and regions.products_bottom==235)
    impossible = GeometryConfig(card_h=220,page_header_h=50,page_footer_h=50)
    warned = build_page_plan(data,config,impossible,statics)
    check("r4_impossible_region_warns",bool(warned.warnings) and impossible.card_h==220)
    bad = [n for n, ok in RESULTS if not ok]
    print(f"\n— نتیجه واحد: {len(RESULTS) - len(bad)}/{len(RESULTS)} سبز")
    if bad:
        print("خطاها:", bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
