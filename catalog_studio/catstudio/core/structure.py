# -*- coding: utf-8 -*-
"""structure — تنظیمات ساختار و سازنده‌ی «برنامه‌ی صفحه» (page plan).

قواعد نقض‌ناشدنی (فاز ۱):
- هیچ اندازه‌ای که کاربر داده خودکار عوض نمی‌شود؛ اگر جا نشد، هشدار.
- هر بلوک سرگروه تمام‌عرض دارد (هرگز داخل شبکه‌ی کارت‌ها نه) و اگر
  وسط صفحه شروع شود، ردیف تازه می‌گیرد.
- بلوک بزرگ بین صفحه‌ها ادامه می‌یابد با سرگروه «… (ادامه)».
- آستانه‌ی ادغام n: زیرگروه‌های کوچک‌تر از n در بلوک مشترک می‌آیند.
"""

from __future__ import annotations

from dataclasses import dataclass, field



# ============================================================== تنظیمات
@dataclass
class StructureConfig:
    """دو بُعد مستقل گروه‌بندی — هیچ واژه‌ی صنعتی در پیش‌فرض‌ها نیست."""
    dim1_enabled: bool = True
    dim1_title: str = "دسته‌بندی"           # نام نمایشی بُعد
    dim1_two_levels: bool = False
    dim1_label1: str = ""                    # نام نمایشی سطح ۱
    dim1_label2: str = ""                    # نام نمایشی سطح ۲
    dim1_image_dir: str = ""                 # تصویر هر مقدار: نام فایل = نام مقدار
    dim1_index: bool = True                  # صفحه‌ی کاشی انتخاب بخش

    dim2_enabled: bool = False
    dim2_title: str = "گروه‌بندی"
    dim2_label: str = ""
    dim2_image_dir: str = ""
    dim2_index: bool = True

    merge_threshold: int = 10                # آستانه‌ی ادغام n
    merged_title: str = "متفرقه"             # عنوان بلوک مشترک زیرگروه‌های کوچک


@dataclass
class GeometryConfig:
    """هندسه‌ی کارت — متعلق به موتور، یکسان برای همه‌ی تم‌ها.

    عرض کارت از این‌ها حساب می‌شود؛ تعداد سطر خودکار = بیشترین ممکن؛
    ارتفاع کارت هرگز با ارتفاع صفحه کش نمی‌آید.
    """
    cols: int = 4
    card_h: float = 52.0            # mm — عدد کاربر، ثابت
    gap_x: float = 3.0
    gap_y: float = 3.0
    header_h: float = 9.0           # نوار سرگروه
    fill_mode: str = "top"          # top = بالا‌چین | spread = پخش بین ردیف‌ها
    # کاغذ و حاشیه (تنظیمات پروژه)
    page_w: float = 210.0
    page_h: float = 297.0
    margin_top: float = 12.0
    margin_bottom: float = 12.0
    margin_left: float = 12.0
    margin_right: float = 12.0
    page_header_h: float = 0.0
    page_footer_h: float = 0.0

    @property
    def products_top(self) -> float:
        return self.margin_top + self.page_header_h

    @property
    def products_bottom(self) -> float:
        return self.page_h - self.margin_bottom - self.page_footer_h

    @property
    def card_w(self) -> float:
        return max(10.0, (self.page_w - self.margin_left - self.margin_right
                          - (self.cols - 1) * self.gap_x) / self.cols)

    @property
    def usable_h(self) -> float:
        return self.products_bottom - self.products_top

    def rows_capacity(self) -> int:
        """بیشترین تعداد سطر کارت در یک صفحه بدون سرگروه (نمایش در رابط)."""
        slot = self.card_h + self.gap_y
        if slot <= 0:
            return 0
        return max(0, int((self.usable_h + self.gap_y + 1e-9) // slot))

    def fit_rows(self, n: int) -> float | None:
        """«جا بده N سطر»: محاسبه‌ی ارتفاع کارت برای دقیقاً N سطر (با یک سرگروه).

        خروجی: ارتفاع پیشنهادی (mm) یا None اگر نشود. هیچ‌چیز خودکار اعمال
        نمی‌شود؛ رابط مقدار را نشان می‌دهد و با تأیید کاربر ذخیره می‌شود.
        """
        n = max(1, int(n))
        avail = self.usable_h - (self.header_h + self.gap_y)
        h = (avail - (n - 1) * self.gap_y) / n
        if h < 15.0 or h > self.page_h:
            return None
        return round(h, 1)


@dataclass
class StaticPagesConfig:
    """صفحه‌های ثابت: جلد، ۰ تا ۵ تصویر تمام‌صفحه، فهرست بخش، پشت جلد."""
    cover_enabled: bool = True
    static_images: list[str] = field(default_factory=list)   # حداکثر ۵ مسیر
    static_fit: str = "contain"                              # contain | cover
    index_enabled: bool = True
    back_cover_enabled: bool = False


@dataclass
class ProjectSettings:
    """تنظیمات پروژه (نه تم): جهت، ارقام، پول، کاغذ."""
    rtl: bool = True
    persian_digits: bool = True
    currency_symbol: str = "تومان"
    currency_position: str = "after"          # after | before
    paper: str = "A4"                         # A4 | A5 | custom
    custom_w: float = 210.0
    custom_h: float = 297.0


# ============================================================== برنامه‌ی صفحه
@dataclass
class PlanBlock:
    bid: str                 # شناسه پایدار برای overrides (فاز ۵)
    section: str             # "dim1" | "dim2"
    section_title: str
    title: str               # عنوان سرگروه
    parent: str = ""         # برای دو سطح: مقدار سطح ۱
    items: list = field(default_factory=list)
    merged: bool = False
    merged_from: list[str] = field(default_factory=list)
    pages: list[int] = field(default_factory=list)


@dataclass
class PlanPage:
    index: int
    kind: str                # cover | static | index | products | back
    section: str = ""
    blocks: list[str] = field(default_factory=list)   # bid سرگروه‌های این صفحه
    slices: list[tuple[str, int, int]] = field(default_factory=list)  # (bid, start, take)
    cards: int = 0
    used_h: float = 0.0


@dataclass
class PagePlan:
    pages: list[PlanPage] = field(default_factory=list)
    blocks: list[PlanBlock] = field(default_factory=list)
    sections: list[dict] = field(default_factory=list)   # {title, key, page_start}
    merged_report: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def page_count(self) -> int:
        return len(self.pages)

    def product_pages(self) -> list[PlanPage]:
        return [p for p in self.pages if p.kind == "products"]

    def sparse_pages(self, min_cards: int = 3) -> list[PlanPage]:
        return [p for p in self.product_pages() if 0 < p.cards < min_cards]


# ============================================================== سازنده
def _section_blocks(section_key: str, section_title: str, values_items: list[tuple[str, list]],
                    sub_of: dict[str, list[tuple[str, list]]] | None,
                    n: int, merged_title: str,
                    blocks: list[PlanBlock], merged_report: list[dict]):
    """بلوک‌های یک بخش: زیرگروه‌های بزرگ جدا، کوچک‌ها ادغام‌شده.

    values_items: [(مقدار سطح۱، کالاها)] — sub_of: مقدار سطح۱ → [(زیرگروه، کالاها)]
    """
    for l1, items in values_items:
        if not items:
            continue
        subs = (sub_of or {}).get(l1)
        if subs is None:
            # تک‌سطحی: مقادیر بزرگ جدا، کوچک‌ها ادغام
            big = [(v, its) for v, its in values_items if len(its) >= n]
            small = [(v, its) for v, its in values_items if 0 < len(its) < n]
            for v, its in big:
                blocks.append(PlanBlock(bid=f"{section_key}|{v}", section=section_key,
                                        section_title=section_title, title=v, items=list(its)))
            if small:
                all_small = [it for _, its in small for it in its]
                blocks.append(PlanBlock(
                    bid=f"{section_key}|merged", section=section_key,
                    section_title=section_title, title=merged_title,
                    items=all_small, merged=True,
                    merged_from=[v for v, _ in small]))
                merged_report.append(dict(section=section_title, parent="",
                                          subgroups=[v for v, _ in small],
                                          count=len(all_small)))
            return   # تک‌سطحی با یک فراخوان کامل می‌شود
        # دو سطحی
        small, big = [], []
        for v, its in subs:
            (small if len(its) < n else big).append((v, its))
        if not big and small and len(small) == 1:
            # کل والد کمتر از n: یک بلوک با عنوان والد
            v, its = small[0]
            blocks.append(PlanBlock(bid=f"{section_key}|{l1}", section=section_key,
                                    section_title=section_title, title=l1,
                                    parent=l1, items=list(its)))
            continue
        for v, its in big:
            blocks.append(PlanBlock(bid=f"{section_key}|{l1}›{v}", section=section_key,
                                    section_title=section_title, title=f"{l1} › {v}",
                                    parent=l1, items=list(its)))
        if small:
            all_small = [it for _, its in small for it in its]
            blocks.append(PlanBlock(bid=f"{section_key}|{l1}|merged", section=section_key,
                                    section_title=section_title, title=f"{l1} — {merged_title}",
                                    parent=l1, items=all_small, merged=True,
                                    merged_from=[v for v, _ in small]))
            merged_report.append(dict(section=section_title, parent=l1,
                                      subgroups=[v for v, _ in small],
                                      count=len(all_small)))
        # کالاهای بدون سطح ۲
        no_sub = [it for it in items if not _sub_keys(it, sub_of, l1)]
        if no_sub:
            blocks.append(PlanBlock(bid=f"{section_key}|{l1}|plain", section=section_key,
                                    section_title=section_title, title=l1,
                                    parent=l1, items=no_sub))
    # تک‌سطحی مسیر return دارد؛ برای دو سطحی همه‌ی والدین پردازش شدند


def _sub_keys(it, sub_of, l1) -> list[str]:
    subs = (sub_of or {}).get(l1) or []
    ids = {id(x) for _, its in subs for x in its}
    return [] if id(it) not in ids else ["x"]


def _manual(blocks: list, ov) -> list:
    """Apply corrections to fresh blocks without changing their geometry."""
    if ov is None:
        return blocks
    from .overrides import apply_to_block, sort_blocks

    out = [b for b in blocks if b.bid not in ov.excluded]
    section = blocks[0].section if blocks else ""
    if ov.hidden_codes:
        for block in out:
            block.items = [it for it in block.items if it.code not in ov.hidden_codes]

    by_id = {block.bid: block for block in out}
    move_prefix = f"{section}\x1f"
    for key, target_bid in ov.item_moves.items():
        if not key.startswith(move_prefix) or target_bid not in by_id:
            continue
        parts = key.split("\x1f", 2)
        if len(parts) != 3 or parts[1] not in by_id:
            continue
        source = by_id[parts[1]]
        matches = [item for item in source.items if item.code == parts[2]]
        if len(matches) != 1:
            continue
        source.items.remove(matches[0])
        if all(item.code != parts[2] for item in by_id[target_bid].items):
            by_id[target_bid].items.append(matches[0])

    for b in out:
        apply_to_block(b, ov)
        order = ov.item_order.get(b.bid, [])
        if order:
            rank = {code: i for i, code in reversed(list(enumerate(order)))}
            b.items.sort(key=lambda item: rank.get(item.code, len(rank)))
    return sort_blocks(out, ov)


def build_page_plan(data, s: StructureConfig, g: GeometryConfig,
                    st: StaticPagesConfig, ov=None) -> PagePlan:
    """ساخت کامل برنامه‌ی صفحه — بدون هیچ رندر. تعداد صفحه دقیق است."""
    plan = PagePlan()
    row_slot = g.card_h + g.gap_y
    header_slot = g.header_h + g.gap_y
    usable = g.usable_h

    # قاعده‌ی ۱: اگر جا نشد، هشدار — هیچ اندازه‌ای عوض نمی‌شود
    if row_slot <= 0 or usable < header_slot + row_slot:
        plan.warnings.append(
            f"ارتفاع مفید صفحه ({usable:.0f}mm) برای یک سرگروه + یک ردیف کارت "
            f"({header_slot + row_slot:.0f}mm) کافی نیست؛ اندازه‌ها را دستی کم کنید.")
        if row_slot <= 0:
            return plan

    def new_page(kind: str, section: str = "") -> PlanPage:
        p = PlanPage(index=len(plan.pages), kind=kind, section=section)
        plan.pages.append(p)
        return p

    # ---------------------------------------------------------- ثابت‌ها
    if st.cover_enabled:
        new_page("cover")
    for img in (st.static_images or [])[:5]:
        if img:
            new_page("static")

    # ---------------------------------------------------------- بخش‌ها
    sections: list[tuple[str, str, list[PlanBlock]]] = []
    n = max(1, int(s.merge_threshold))

    if s.dim1_enabled and data is not None and data.dim1_values:
        l1_items: list[tuple[str, list]] = []
        sub_of: dict[str, list[tuple[str, list]]] = {}
        two = bool(s.dim1_two_levels)
        for v in data.dim1_values:
            its = [it for it in data.items if v in (it.dim1 or [])]
            if its:
                l1_items.append((v, its))
        if two:
            for v in data.dim1b_values:
                for l1, items in l1_items:
                    sub_its = [it for it in items if v in (it.dim1b or [])]
                    if sub_its:
                        sub_of.setdefault(l1, []).append((v, sub_its))
        sec_title = s.dim1_title
        sec_blocks: list[PlanBlock] = []
        if two:
            _section_blocks("dim1", sec_title, l1_items, sub_of, n,
                            s.merged_title, sec_blocks, plan.merged_report)
        else:
            big = [(v, its) for v, its in l1_items if len(its) >= n]
            small = [(v, its) for v, its in l1_items if 0 < len(its) < n]
            for v, its in big:
                sec_blocks.append(PlanBlock(bid=f"dim1|{v}", section="dim1",
                                            section_title=sec_title, title=v,
                                            items=list(its)))
            if small:
                all_small = [it for _, its in small for it in its]
                sec_blocks.append(PlanBlock(bid="dim1|merged", section="dim1",
                                            section_title=sec_title,
                                            title=s.merged_title, items=all_small,
                                            merged=True, merged_from=[v for v, _ in small]))
                plan.merged_report.append(dict(section=sec_title, parent="",
                                               subgroups=[v for v, _ in small],
                                               count=len(all_small)))
        sections.append(("dim1", sec_title, _manual(sec_blocks, ov)))

    if s.dim2_enabled and data is not None and data.dim2_values:
        sec_title = s.dim2_title
        sec_blocks: list[PlanBlock] = []
        vals: list[tuple[str, list]] = []
        for v in data.dim2_values:
            its = [it for it in data.items if v in (it.dim2 or [])]
            if its:
                vals.append((v, its))
        big = [(v, its) for v, its in vals if len(its) >= n]
        small = [(v, its) for v, its in vals if 0 < len(its) < n]
        for v, its in big:
            sec_blocks.append(PlanBlock(bid=f"dim2|{v}", section="dim2",
                                        section_title=sec_title, title=v,
                                        items=list(its)))
        if small:
            all_small = [it for _, its in small for it in its]
            sec_blocks.append(PlanBlock(bid="dim2|merged", section="dim2",
                                        section_title=sec_title,
                                        title=s.merged_title, items=all_small,
                                        merged=True, merged_from=[v for v, _ in small]))
            plan.merged_report.append(dict(section=sec_title, parent="",
                                           subgroups=[v for v, _ in small],
                                           count=len(all_small)))
        sections.append(("dim2", sec_title, _manual(sec_blocks, ov)))

    if not sections and data is not None and data.items:
        fallback = [PlanBlock(bid="dim1|all", section="dim1",
                              section_title=s.dim1_title, title="همه کالاها",
                              items=list(data.items))]
        sections.append(("dim1", s.dim1_title, _manual(fallback, ov)))

    # ---------------------------------------------------------- چیدمان
    force_next_page = False
    for key, sec_title, sec_blocks in sections:
        force_next_page = False
        if st.index_enabled:
            new_page("index", key)
        plan.sections.append(dict(key=key, title=sec_title,
                                  page_start=len(plan.pages)))
        page = new_page("products", key)
        y = g.products_top
        bottom = g.products_bottom
        for blk in sec_blocks:
            if not blk.items:
                continue
            blk.pages = []
            plan.blocks.append(blk)
            from .overrides import item_page_key
            first_item_break = bool(ov and item_page_key(
                blk.section, blk.bid, blk.items[0].code) in ov.item_page_breaks)
            break_before = bool(ov and blk.bid in ov.break_before)
            # A block/item page break starts at a new page only when the current
            # page already contains content; no blank pages are introduced.
            if (force_next_page or break_before or first_item_break) and y > g.products_top:
                page = new_page("products", key)
                y = g.products_top
            force_next_page = False
            # A group header always starts on a fresh row.
            if y + header_slot + row_slot > bottom and y > g.products_top:
                page = new_page("products", key)
                y = g.products_top
            page.blocks.append(blk.bid)
            blk.pages.append(page.index)
            y += header_slot
            page.used_h = max(page.used_h, y)
            # کارت‌ها ردیف‌به‌ردیف
            i = 0
            items = blk.items
            while i < len(items):
                if (i > 0 and ov and item_page_key(
                        blk.section, blk.bid, items[i].code) in ov.item_page_breaks
                        and y > g.products_top):
                    page = new_page("products", key)
                    y = g.products_top
                    page.blocks.append(blk.bid)
                    blk.pages.append(page.index)
                    y += header_slot
                    page.used_h = max(page.used_h, y)
                if y + row_slot > bottom + 1e-9:
                    page = new_page("products", key)
                    y = g.products_top
                    # ادامه‌ی بلوک: سرگروه ادامه
                    page.blocks.append(blk.bid)
                    blk.pages.append(page.index)
                    y += header_slot
                take = min(g.cols, len(items) - i)
                if ov and take > 1:
                    for offset in range(1, take):
                        if item_page_key(
                                blk.section, blk.bid, items[i + offset].code
                        ) in ov.item_page_breaks:
                            take = offset
                            break
                page.cards += take
                page.slices.append((blk.bid, i, take))
                i += take
                y += row_slot
                page.used_h = y - g.gap_y
            force_next_page = bool(ov and blk.bid in ov.break_after)

    if st.back_cover_enabled:
        new_page("back")

    # بررسی سرریز (قاعده‌ی ۱): نباید رخ دهد ولی برای اطمینان گزارش می‌شود
    for p in plan.pages:
        if p.kind == "products" and p.used_h > g.products_bottom + 1e-6:
            plan.warnings.append(
                f"سرریز در صفحه‌ی {p.index + 1} ({p.used_h:.0f}mm) — "
                "ارتفاع کارت/فاصله‌ها را کم کنید.")
    return plan


def merged_subgroup_report(data, s: StructureConfig) -> list[dict]:
    """فهرست زیرگروه‌های ادغام‌شونده برای نمایش در گام ۲ (بدون ساخت برنامه)."""
    n = max(1, int(s.merge_threshold))
    out: list[dict] = []
    if data is None:
        return out
    if s.dim1_enabled and data.dim1_values:
        two = bool(s.dim1_two_levels)
        if two:
            for v in data.dim1_values:
                its = [it for it in data.items if v in (it.dim1 or [])]
                subs: list[tuple[str, list]] = []
                for sv in data.dim1b_values:
                    sub_its = [it for it in its if sv in (it.dim1b or [])]
                    if sub_its:
                        subs.append((sv, sub_its))
                small = [sv for sv, si in subs if len(si) < n]
                if small:
                    out.append(dict(section=s.dim1_title, parent=v,
                                    subgroups=small, count=sum(len(si) for sv, si in subs
                                                               if sv in small)))
        else:
            small = [v for v in data.dim1_values
                     if 0 < len([it for it in data.items if v in (it.dim1 or [])]) < n]
            if small:
                out.append(dict(section=s.dim1_title, parent="", subgroups=small,
                                count=len(small)))
    if s.dim2_enabled and data.dim2_values:
        small = [v for v in data.dim2_values
                 if 0 < len([it for it in data.items if v in (it.dim2 or [])]) < n]
        if small:
            out.append(dict(section=s.dim2_title, parent="", subgroups=small,
                            count=len(small)))
    return out
