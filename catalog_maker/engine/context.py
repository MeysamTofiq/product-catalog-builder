# -*- coding: utf-8 -*-
"""
engine.context — مدل داده‌ی کامل context برای قالب‌ها (فاز ۱ بند ۳).

هر قالب فقط از این context می‌خواند:
  catalog  → عنوان، زیرعنوان، تاریخ شمسی، مشخصات تماس
  nav      → فهرست خودروها/دسته‌ها/نوع قطعه با شماره صفحه و anchor
  page     → نوع، شماره، total، نان‌خبری (breadcrumb)، قبلی/بعدی، blocks، cells
  item     → کد، نام، خودروها، دسته‌ها، قیمت خام/قالب‌بندی‌شده، عکس، fields، صفحه‌ها
توابع کمکی قالب: fa_digits، money، anchor

جریان صفحات (گروه‌بندی بخش الف/ب و صفحه‌بندی) هم اینجاست؛ فاز ۲ موتور
بسته‌بندی هوشمند جایگزین همین بخش می‌شود.
"""
from __future__ import annotations

import os

from catalog_maker.utils import (file_url, format_price, html_id, jalali_today,
                                 mm, to_persian_digits)

PAGE_SIZES = {"A4": (210, 297), "A5": (148, 210), "Letter": (216, 279)}


def page_size_mm(values: dict) -> tuple[float, float]:
    return PAGE_SIZES.get(values.get("layout.page_size", "A4"), PAGE_SIZES["A4"])


def fa_digits(text, values: dict) -> str:
    """ارقام فارسی در صورت انتخاب کاربر در تم."""
    if values.get("font.digits", "persian") == "persian":
        return to_persian_digits(text)
    return str(text)


def money(price, values: dict) -> str:
    """قالب‌بندی قیمت با جداکننده هزارگان + واحد پول تم."""
    return format_price(price, values)


# ----------------------------------------------------------------- جریان صفحات
def _fa_key(s: str):
    return s


def _flow(group: dict, per_page: int, cols: int) -> list[dict]:
    """پخش گروه در صفحات؛ هر زیرگروه از صفحه‌ی تازه شروع می‌شود.

    - group["subgroups"]: فهرست (label, items)؛ اگر نبود یک زیرگروه از خود گروه ساخته می‌شود.
    - سرگروه بیرون از شبکه رندر می‌شود و خانه‌ای اشغال نمی‌کند؛ ظرفیت هر صفحه = per_page کالا.
    - خروجی: لیست dict(blocks=…, label=…) — label برای نوار عنوان قالب جدولی در صفحات ادامه است.
    - group["_sub_rel"]: صفحه‌ی نسبی شروع هر زیرگروه (به مطلق تبدیل می‌شود).
    """
    pages_out: list[dict] = []
    subs = group.get("subgroups")
    if not subs:
        label = group.get("category") or ""
        if group.get("part_type"):
            label = f"{label} / {group['part_type']}"
        subs = [(label, list(group.get("items") or []))]
    rel: dict[str, int] = {}
    buf: list = []
    cur_label = None

    def flush():
        nonlocal buf
        if buf:
            cards = len(buf) - (1 if buf and buf[0] and buf[0][0] == "head" else 0)
            buf += [None] * max(0, per_page - cards)
            pages_out.append(dict(blocks=buf, label=cur_label))
            buf = []

    for label, items in subs:
        flush()
        cur_label = label
        rel[label] = len(pages_out)
        buf.append(("head", label, len(items)))
        for it in items:
            if len(buf) >= per_page + 1:  # +1 برای سرگروه ابتدای صفحه
                flush()
            buf.append(("card", it))
    flush()
    group["_sub_rel"] = rel
    return pages_out or [dict(blocks=[], label=None)]


def build_groups(data, mode: str) -> tuple[list[dict], dict]:
    """گروه‌بندی بخش الف (یک جلسه برای هر خودرو) و بخش ب. خروجی: (sections, car_groups)."""
    car_groups: dict[str, dict] = {}

    def groups_for_section_a():
        out = []
        for car in data.cars:
            items_car = data.items_by_car(car)
            cats = []
            for it in items_car:
                for c in it.categories:
                    if c not in cats:
                        cats.append(c)
            if any(not it.categories for it in items_car) and "سایر" not in cats:
                cats.append("سایر")
            cats.sort(key=_fa_key)
            subgroups = []
            for cat in cats:
                its = [it for it in items_car if cat in it.categories] if cat != "سایر" \
                    else [it for it in items_car if not it.categories]
                if its:
                    subgroups.append((cat, its))
            if subgroups:
                g = dict(letter="A", car=car, category=None, part_type=None,
                         items=[it for _, its in subgroups for it in its],
                         subgroups=subgroups)
                out.append(g)
                car_groups[car] = g
        return out

    def groups_for_section_b():
        out = []
        for cat in data.categories:
            items_cat = data.items_by_category(cat)
            if data.part_types:
                for pt_ in data.part_types:
                    its = [it for it in items_cat if it.part_type == pt_]
                    if its:
                        out.append(dict(letter="B", car=None, category=cat, part_type=pt_, items=its))
                rest = [it for it in items_cat if not it.part_type]
                if rest:
                    out.append(dict(letter="B", car=None, category=cat, part_type="", items=rest))
            else:
                out.append(dict(letter="B", car=None, category=cat, items=items_cat))
        return out

    sections: list[dict] = []
    if mode in ("A", "both"):
        sections.append(dict(letter="A", title="بخش الف — بر اساس خودرو",
                             groups=groups_for_section_a()))
    if mode in ("B", "both"):
        sections.append(dict(letter="B", title="بخش ب — بر اساس دسته‌بندی",
                             groups=groups_for_section_b()))
    return sections, car_groups


def first_product_page(pages: list[dict], car_groups: dict,
                       section_letter: str, car=None, category=None, part_type=None):
    """شماره‌ی صفحه‌ی ۰-مبنای اولین صفحه‌ی محصولات منطبق (برای لینک فهرست‌ها)."""
    if section_letter == "A":
        g = car_groups.get(car or "")
        if g is None:
            return None
        sp = g.get("sub_pages") or {}
        return sp.get(category) if category else g.get("intro_page")
    for i, pg in enumerate(pages):
        if pg.get("kind") != "products":
            continue
        g = pg["group"]
        if g["letter"] != section_letter:
            continue
        if category is not None and g["category"] != category:
            continue
        if part_type is not None and g.get("part_type") != part_type:
            continue
        return i
    return None


def build_page_plan(data, values: dict, mode: str, layout: dict) -> dict:
    """نقشه‌ی همه‌ی صفحات کاتالوگ به‌صورت dict های داخلی (قبل از رندر قالب).

    خروجی: dict(pages=[…], sections=…, car_groups=…, page_by_code=…, warnings=…)
    صفحات: kind = cover | toc_cars | toc_cats | intro | products | styleguide
    """
    rows = int(mm(values.get("layout.rows_per_page"), 3))
    cols = int(mm(values.get("layout.cols_per_page"), 4))
    industrial = values.get("layout.template", "grid_cards") == "industrial_rows"
    # قالب جدولی: هر کالا یک سطر جدول است؛ ظرفیت صفحه = تعداد سطر (cols بی‌معنی است)
    per_page = rows if industrial else rows * cols
    flow_cols = 1 if industrial else cols

    sections, car_groups = build_groups(data, mode)

    pages: list[dict] = [dict(kind="cover")]
    pages.append(dict(kind="toc_cars"))
    if data.categories or data.part_types:
        pages.append(dict(kind="toc_cats"))
    for sec in sections:
        sec["intro_idx"] = {}
        for gi, g in enumerate(sec["groups"]):
            intro_idx = len(pages)
            g["intro_page"] = intro_idx
            if g["letter"] == "A":
                g["intro_id"] = html_id(g["car"], "car")
            else:
                g["intro_id"] = html_id(f"{g['category']}-{g.get('part_type') or ''}", "cat")
            pages.append(dict(kind="intro", section=sec, group=g))
            sec["intro_idx"][gi] = intro_idx
            g["product_pages"] = []
            start = len(pages)
            for chunk in _flow(g, per_page, flow_cols):
                g["product_pages"].append(len(pages))
                pages.append(dict(kind="products", section=sec, group=g,
                                  blocks=chunk["blocks"], label=chunk["label"]))
            g["sub_pages"] = {lbl: start + relp for lbl, relp in (g.get("_sub_rel") or {}).items()}
        ids = [g["intro_id"] for g in sec["groups"]]
        for gi, g in enumerate(sec["groups"]):
            g["prev_id"] = ids[gi - 1] if gi > 0 else None
            g["next_id"] = ids[gi + 1] if gi < len(ids) - 1 else None

    # صفحه‌ی استایل‌گاید (اختیاری؛ در انتهای کاتالوگ) — فقط وقتی layout.json بخواهد
    styleguide_tpl = layout.get("templates", {}).get("styleguide")
    if styleguide_tpl:
        pages.append(dict(kind="styleguide"))

    page_by_code: dict[str, list[int]] = {}
    for i, pg in enumerate(pages):
        if pg.get("kind") != "products":
            continue
        for block in pg["blocks"]:
            if block and block[0] == "card":
                item = block[1]
                page_by_code.setdefault(item.code, []).append(i + 1)
    for it in data.items:
        it.page_numbers = page_by_code.get(it.code, [])

    return dict(pages=pages, sections=sections, car_groups=car_groups,
                page_by_code=page_by_code)


def build_outline(pages: list[dict], sections: list[dict], car_groups: dict, data) -> list[tuple]:
    """Outline سلسله‌مراتبی: (level, title, page0)."""
    outline = [(0, "جلد", 0), (0, "انتخاب خودرو", 1)]
    if data.categories or data.part_types:
        outline.append((0, "انتخاب دسته‌بندی", 2))
    for sec in sections:
        if sec["letter"] == "A":
            for g in sec["groups"]:
                outline.append((1, f"بخش الف — {g['car']}", g["intro_page"]))
                for lbl, relp in (g.get("sub_pages") or {}).items():
                    if relp != g["intro_page"]:
                        outline.append((2, lbl, relp))
        else:
            for g in sec["groups"]:
                label = g["category"] + (f" — {g['part_type']}" if g.get("part_type") else "")
                outline.append((1, f"بخش ب — {label}", g["intro_page"]))
                fp = first_product_page(pages, car_groups, "B",
                                        g.get("car"), g["category"], g.get("part_type"))
                if fp is not None and fp != g["intro_page"]:
                    outline.append((2, label, fp))
    return outline


# ------------------------------------------------------------------ context
def _item_ctx(item, values: dict, image_sink) -> dict:
    img = ""
    if image_sink is not None:
        try:
            img = file_url(image_sink.get(item.code))
        except Exception:  # noqa: BLE001
            img = ""
    return dict(
        code=item.code,
        name=item.name,
        cars=list(item.cars or []),
        categories=list(item.categories or []),
        part_type=item.part_type or "",
        price_raw=item.price,
        price=format_price(item.price, values),
        price_changed=bool(item.changed),
        image=img,
        fields=dict(item.fields or {}),
        pages=list(item.page_numbers or []),
    )


def _intro_info(values: dict, g: dict, fpp) -> dict:
    """متن‌ها و چیپ‌های مشترک هر دو سبک صفحه ورودی."""
    if g["letter"] == "A":
        label = values.get("secintro.label_a", "بخش الف: بر اساس خودرو")
        title = g["car"]
        chips = []
        subs = g.get("subgroups") or []
        sub_pages = g.get("sub_pages") or {}
        for cat, its in subs:
            target = sub_pages.get(cat)
            if target is not None:
                chips.append((cat, f"#pg{target}", len(its)))
    else:
        label = values.get("secintro.label_b", "بخش ب: بر اساس دسته")
        title = g["category"]
        names = []
        for it in g["items"]:
            for c in it.cars:
                if c not in names:
                    names.append(c)
        names.sort(key=_fa_key)
        chips = []
        for car in names:
            target = fpp("A", car=car, category=g["category"])
            if target is not None:
                cnt = sum(1 for it in g["items"] if car in it.cars)
                chips.append((car, f"#pg{target}", cnt))
    count = len(g["items"])
    pp = g.get("product_pages") or []
    p1 = pp[0] + 1 if pp else (g.get("intro_page") or 0) + 1
    p2 = pp[-1] + 1 if pp else p1
    meta = values.get("secintro.meta_format", "قطعات {name} — {count} کالا — صفحه {p1} تا {p2}")
    meta = (meta.replace("{name}", str(title))
                .replace("{count}", str(count))
                .replace("{p1}", str(p1)).replace("{p2}", str(p2)))
    return dict(label=label, title=title, meta=meta, chips=chips, g=g)


def _find_car_logo(car_dir: str, car: str):
    """جستجوی لوگوی خودرو: اول تطبیق دقیق، بعد تطبیق شامل (نام فایل = نام خودرو)."""
    if not car_dir or not os.path.isdir(car_dir):
        return None
    s = (car or "").strip().lower().replace("\u200c", "").replace("ي", "ی") \
        .replace("ك", "ک").replace("ة", "ه")
    target = " ".join(s.split())
    best = None
    for fn in os.listdir(car_dir):
        base, ext = os.path.splitext(fn)
        if ext.lower() not in (".jpg", ".jpeg", ".png", ".webp"):
            continue
        b = (base or "").strip().lower().replace("\u200c", "").replace("ي", "ی") \
            .replace("ك", "ک").replace("ة", "ه")
        b = " ".join(b.split())
        if b == target:
            return os.path.join(car_dir, fn)
        if best is None and (target in b or b in target):
            best = os.path.join(car_dir, fn)
    return best


def build_context(data, values: dict, layout: dict, plan: dict, image_sink,
                  cover_title: str | None = None, cover_subtitle: str | None = None) -> dict:
    """ساخت context کامل برای قالب‌ها (بدون رندر)."""
    total = len(plan["pages"])
    car_dir = values.get("logo.car_logo_dir", "")

    nav_cars = []
    for car in data.cars:
        g = plan["car_groups"].get(car)
        nav_cars.append(dict(name=car, count=len(data.items_by_car(car)),
                             page=(g.get("intro_page", 0) + 1) if g else None,
                             anchor=g.get("intro_id") if g else html_id(car, "car")))
    nav_cats = []
    for cat in data.categories:
        t = first_product_page(plan["pages"], plan["car_groups"], "B", category=cat)
        nav_cats.append(dict(name=cat, count=len(data.items_by_category(cat)),
                             page=(t + 1) if t is not None else None, anchor=f"pg{t}" if t is not None else ""))
    nav_pts = []
    for pt_ in data.part_types:
        t = first_product_page(plan["pages"], plan["car_groups"], "B", part_type=pt_)
        nav_pts.append(dict(name=pt_, page=(t + 1) if t is not None else None,
                            anchor=f"pg{t}" if t is not None else ""))

    catalog_ctx = dict(
        title=cover_title or values.get("texts.cover_title", ""),
        subtitle=cover_subtitle or values.get("texts.cover_subtitle", ""),
        date=jalali_today(),
        contact=dict(phone=values.get("footer.phone", ""),
                     address=values.get("footer.address", ""),
                     register=values.get("footer.register", "")),
        theme_name=values.get("meta.theme_name", ""),
        car_logos={car: _find_car_logo(car_dir, car) for car in data.cars} if car_dir else {},
        fpp=lambda letter, car=None, category=None, part_type=None:
            first_product_page(plan["pages"], plan["car_groups"], letter, car, category, part_type),
    )

    pages_ctx: list[dict] = []
    for i, pg in enumerate(plan["pages"]):
        kind = pg["kind"]
        ctx = dict(kind=kind, number=i + 1, total=total, anchor0=i,
                   id={"cover": "cover", "toc_cars": "toc",
                       "toc_cats": "toc-cats"}.get(kind, f"pg{i}"))
        if kind == "products":
            g = pg["group"]
            if g["letter"] == "A":
                crumb = f"بخش الف › {g['car']} › {pg.get('label') or ''}".rstrip(" ›")
            else:
                crumb = (f"بخش ب › {g['category']}"
                         + (f" › {g['part_type']}" if g.get("part_type") else ""))
            ctx["breadcrumb"] = crumb
            ctx["prev"] = dict(anchor=g["prev_id"], page=None) if g.get("prev_id") else None
            ctx["next"] = dict(anchor=g["next_id"], page=None) if g.get("next_id") else None
            blocks = []
            cells = []
            for block in pg["blocks"]:
                if block is None:
                    cells.append(dict(type="empty"))
                    continue
                if block[0] == "head":
                    blocks.append(dict(title=block[1], count=block[2], items=[], is_continue=False))
                    cells.append(dict(type="head", title=block[1], count=block[2]))
                else:
                    it = _item_ctx(block[1], values, image_sink)
                    # ادغام کالاهای پیوسته در یک بلوک (همان زیرگروه جاری)
                    last = blocks[-1] if blocks else None
                    # هر زیرگروه از صفحه تازه شروع می‌شود؛ پس همه‌ی کالاهای
                    # صفحه به همان زیرگروه برچسب‌خورده تعلق دارند
                    if last is not None and last["title"] == (pg.get("label") or ""):
                        last["items"].append(it)
                    else:
                        blocks.append(dict(title=pg.get("label") or "", count=None,
                                           items=[it], is_continue=False))
                    cells.append(dict(type="card", item=it))
            if blocks and blocks[0]["items"]:
                blocks[0]["is_continue"] = True
            ctx["blocks"] = blocks
            ctx["cells"] = cells
            ctx["label"] = pg.get("label") or ""
            ctx["group"] = g
        elif kind == "intro":
            g = pg["group"]
            info = _intro_info(values, g, catalog_ctx["fpp"])
            ctx.update(info)
            ctx["intro_id"] = g["intro_id"]
            ctx["letter"] = g["letter"]
            ctx["sub_pages"] = g.get("sub_pages") or {}
        elif kind in ("cover", "toc_cars", "toc_cats", "styleguide"):
            ctx["breadcrumb"] = ""
            ctx["prev"] = ctx["next"] = None
        pages_ctx.append(ctx)

    return dict(catalog=catalog_ctx, nav=dict(cars=nav_cars, categories=nav_cats,
                                              part_types=nav_pts),
                pages=pages_ctx, total=total)


# ------------------------------------------------------------------ هندسه
def image_box_mm(values: dict) -> tuple[float, float]:
    """اندازه‌ی واقعی کادر تصویر بر حسب میلی‌متر (برای پردازنده‌ی تصویر)."""
    pw, _ph = page_size_mm(values)
    cols = max(1, int(mm(values.get("layout.cols_per_page"), 4)))
    gap_x = mm(values.get("layout.card_gap_x"), 4)
    pad = mm(values.get("card.padding"), 2) * 2
    content_w = pw - mm(values.get("layout.margin_left"), 12) - mm(values.get("layout.margin_right"), 12)
    box_w = content_w / cols - gap_x - pad
    box_h = mm(values.get("card.image_height"), 34)
    return max(10.0, box_w), max(5.0, box_h)


def validate_layout(values: dict) -> list[str]:
    """بررسی جا شدن سطرها/ستون‌ها در صفحه؛ هشدار فارسی با پیشنهاد اصلاح."""
    warnings = []
    pw, ph = page_size_mm(values)
    m_top, m_bottom = mm(values.get("layout.margin_top"), 12), mm(values.get("layout.margin_bottom"), 12)
    rows = int(mm(values.get("layout.rows_per_page"), 3))
    gap_y = mm(values.get("layout.card_gap_y"), 4)
    footer_h = mm(values.get("layout.footer_height"), 12)
    nav_h = mm(values.get("layout.nav_height"), 11)
    img_h = mm(values.get("card.image_height"), 34)
    pad = mm(values.get("card.padding"), 2) * 2
    fs = values.get("font.size_text", 8.5)
    pt = 0.3528  # mm per pt

    content_h = ph - m_top - m_bottom - footer_h - nav_h
    min_card = pad + img_h + 5.5 + mm(values.get("card.desc_max_lines"), 2) * fs * pt * 1.45 \
        + (4.0 if values.get("card.show_car", True) else 0) + 7.0
    needed = rows * min_card + (rows - 1) * gap_y
    if needed > content_h:
        extra = needed - content_h
        sug_img = max(10, img_h - extra / rows)
        sug_rows = max(1, int((content_h + gap_y) // (min_card - img_h + 10 + gap_y)))
        warnings.append(
            f"با تنظیمات فعلی {rows} سطر کارت در صفحه جا نمی‌شود؛ حدود {extra:.0f} میلی‌متر کمبود است. "
            f"پیشنهاد: ارتفاع تصویر را به حدود {sug_img:.0f} میلی‌متر کم کنید، یا سطرها را {sug_rows} کنید، "
            "یا حاشیه/فاصله‌ها را کم کنید."
        )
    cols = int(mm(values.get("layout.cols_per_page"), 4))
    gap_x = mm(values.get("layout.card_gap_x"), 4)
    content_w = pw - mm(values.get("layout.margin_left"), 12) - mm(values.get("layout.margin_right"), 12)
    needed_w = cols * 22 + (cols - 1) * gap_x
    if needed_w > content_w:
        warnings.append(
            f"{cols} ستون با این فاصله‌ها در عرض صفحه جا نمی‌شود "
            f"(حداقل {needed_w:.0f}mm از {content_w:.0f}mm). پیشنهاد: تعداد ستون را کم کنید یا فاصله افقی را کم کنید."
        )
    return warnings
