# -*- coding: utf-8 -*-
"""
engine.render — موتور رندر کاتالوگ (فاز ۱ بند ۱ و ۲).

- همه‌ی ظاهر از بسته‌ی تم: قالب‌ها Jinja2 در templates/ و CSS در assets/css/.
- موتور فقط مقادیر تم را به CSS variables تبدیل و در :root تزریق می‌کند و
  context (catalog/nav/page/item) را می‌سازد؛ هیچ رنگ/اندازه/مسیری در پایتون نیست.
- متغیرهای مشتق (گرادیان نوار، کاشی هاشور، کادر کارت، سایه، فونت) هم از مقادیر
  تم محاسبه می‌شوند — محل محاسبه‌شان موتور است، نه مقدار.
- قالب‌ها SandboxedEnvironment با جستجو در زنجیره‌ی وراثت (فرزند ← والد).
"""
from __future__ import annotations

import os
from urllib.parse import quote

from jinja2 import Environment, StrictUndefined
from jinja2.loaders import BaseLoader as _BaseLoader
from jinja2.sandbox import SandboxedEnvironment

from catalog_maker.engine import context as ctxmod
from catalog_maker.engine.context import (PAGE_SIZES, fa_digits, image_box_mm,
                                          page_size_mm, validate_layout)
from catalog_maker.engine.packages import ThemePackage, ThemeError
from catalog_maker.utils import file_url, mm

# کلیدهایی که فقط سمت موتور/پردازنده مصرف می‌شوند و نباید متغیر CSS شوند
_NO_CSS_PREFIX = ("meta.", "texts.", "images.", "excel.")
_NO_CSS_KEYS = {"font.digits", "logo.car_logo_dir", "layout.template", "layout.mode",
                "secintro.style", "texts.price_unit"}


def _rgba(hex_color: str, opacity: float) -> str:
    h = (hex_color or "#000000").lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6:
        h = "000000"
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"rgba({r},{g},{b},{max(0.0, min(1.0, float(opacity))):.3f})"


def _svg_datauri(svg: str) -> str:
    return quote(svg, safe="")


# --------------------------------------------------------- متغیرهای مشتق تم
def _derived(values: dict, schema: dict) -> dict[str, str]:
    """متغیرهای CSS ای که از ترکیب مقادیر تم ساخته می‌شوند (محل محاسبه: موتور)."""
    out: dict[str, str] = {}

    def unit_of(key: str) -> str:
        for g in schema.get("groups", []):
            for k in g.get("keys", []):
                if k.get("id") == key:
                    u = k.get("unit") or ""
                    return u if u in ("mm", "px", "pt") else ""
        return ""

    def u(key: str, default: float) -> str:
        return f"{mm(values.get(key), default):.2f}{unit_of(key) or 'mm'}"

    # فونت
    font_file = values.get("font.file", "")
    stack = f"'{values.get('font.family', 'Vazirmatn')}','Vazirmatn','Segoe UI',Tahoma,sans-serif"
    if font_file and os.path.isfile(font_file):
        stack = f"'catalogFont',{stack}"
    out["--font-stack"] = stack
    pw, ph = page_size_mm(values)
    out["--page-width"] = f"{pw}mm"
    out["--page-height"] = f"{ph}mm"

    # کادر و سایه‌ی کارت — سایه بدون blur (0) تا Chromium آن را وکتور کند؛
    # سایه‌ی blur دار در نسخه‌های جدید Edge به‌صورت بیت‌مپ per-card رستر می‌شود
    # و حجم PDF را چند برابر می‌کند (بیت‌مپ کارت + SMask آلفا).
    bstyle = values.get("card.border_style", "solid")
    bw, bc = u("card.border_width", 0.3), values.get("card.border_color", "#D5DCE4")
    out["--card-border"] = "none" if bstyle == "none" else f"{bw} {bstyle} {bc}"
    if values.get("card.shadow", True):
        strength = mm(values.get("card.shadow_strength"), 0.15)
        out["--card-shadow"] = (f"0 1mm 0 rgba(33,42,58,{strength:.2f}),"
                                f"0 0.3mm 0 rgba(255,255,255,0.8)")
    else:
        out["--card-shadow"] = "none"
    r = mm(values.get("card.corner_radius"), 3)
    out["--card-soft-offset"] = f"{round(r * 0.4, 2)}mm"
    out["--card-soft-blur"] = "0mm"  # بدون blur: رستر نشود (بیت‌مپ سنگین)

    # نوارها: لایه‌های براقی/هاشور/رنگ (رنگ خام در background-image معتبر نیست)
    gloss = _rgba("#FFFFFF", mm(values.get("bars.title_gloss_opacity"), 0.10))
    shade = _rgba("#000000", mm(values.get("bars.title_shade_opacity"), 0.28))
    bg = values.get("bars.title_bg", "#0F141D")
    out["--bars-layers"] = (f"linear-gradient(180deg,{gloss},transparent 45%,{shade}),"
                            f"linear-gradient(0deg,{bg},{bg})")
    out["--bars-tag-grad"] = (f"linear-gradient({int(mm(values.get('bars.tag_gradient_angle'), 100))}deg,"
                              f"{values.get('bars.tag_gradient_start', '#4DB6D2')},"
                              f"{values.get('bars.tag_gradient_end', '#1AA5BE')})")
    out["--bars-thead-grad"] = (f"linear-gradient({int(mm(values.get('bars.thead_gradient_angle'), 90))}deg,"
                                f"{values.get('bars.thead_gradient_start', '#0F141D')},"
                                f"{values.get('bars.thead_gradient_end', '#212A3A')})")
    cut = (mm(values.get("bars.cut_width"), 12) if values.get("bars.cut_mode", "auto45") == "manual"
           else mm(values.get("bars.bar_height"), 12))
    out["--bars-cut"] = f"{cut:.2f}mm"
    out["--bars-cols"] = (f"{mm(values.get('bars.col_img_width'), 26)}mm 1fr "
                          f"{mm(values.get('bars.col_code_width'), 30)}mm "
                          f"{mm(values.get('bars.col_price_width'), 28)}mm")

    # کاشی‌های SVG هاشور
    s = max(2, int(mm(values.get("bars.hatch_spacing"), 6)))
    light = _rgba(values.get("bars.hatch_light_color", "#FFFFFF"),
                  mm(values.get("bars.hatch_light_opacity"), 0.07))
    dark = _rgba(values.get("bars.hatch_dark_color", "#000000"),
                 mm(values.get("bars.hatch_dark_opacity"), 0.30))
    hatch = (f"<svg xmlns='http://www.w3.org/2000/svg' width='{s}' height='{s}'>"
             f"<line x1='0' y1='{s}' x2='{s}' y2='0' stroke='{light}' stroke-width='1'/>"
             f"<line x1='{-s / 2}' y1='{s}' x2='{s / 2}' y2='0' stroke='{dark}' stroke-width='1'/>"
             f"<line x1='{s / 2}' y1='{2 * s}' x2='{3 * s / 2}' y2='{s}' stroke='{dark}' stroke-width='1'/>"
             f"</svg>")
    out["--bars-hatch-tile"] = f"url(\"data:image/svg+xml,{_svg_datauri(hatch)}\")"
    op = mm(values.get("bars.thead_hatch_opacity"), 0.16)
    white = _rgba("#FFFFFF", op)
    thead = (f"<svg xmlns='http://www.w3.org/2000/svg' width='{s}' height='{s}'>"
             f"<line x1='0' y1='{s}' x2='{s}' y2='0' stroke='{white}' stroke-width='1'/></svg>")
    out["--bars-thead-tile"] = f"url(\"data:image/svg+xml,{_svg_datauri(thead)}\")"
    col = values.get("bars.bottom_hatch_color", "#1AA5BE")
    ss = 4
    strip = (f"<svg xmlns='http://www.w3.org/2000/svg' width='{ss}' height='{ss}'>"
             f"<line x1='0' y1='{ss}' x2='{ss}' y2='0' stroke='{col}' stroke-width='1.5'/></svg>")
    out["--bars-bottom-hatch-strip"] = f"url(\"data:image/svg+xml,{_svg_datauri(strip)}\")"

    # خط‌های پس‌زمینه‌ی صفحه ورودی بخش
    lc = values.get("secintro.lines_color", "#E8EBEF")
    lt = mm(values.get("secintro.lines_thickness"), 0.5)
    ls = mm(values.get("secintro.lines_spacing"), 7)
    out["--secintro-lines-bg"] = (f"repeating-linear-gradient(180deg,{lc} 0 {lt:.2f}mm,"
                                  f"transparent {lt:.2f}mm {ls:.2f}mm)")
    return out


def build_css_vars(values: dict, pkg: ThemePackage) -> str:
    """بلوک :root با همه‌ی متغیرهای تم + متغیرهای مشتق + @font-face."""
    schema = pkg.schema
    specs: dict[str, dict] = {}
    for g in schema.get("groups", []):
        for k in g.get("keys", []):
            if k.get("id"):
                specs[k["id"]] = k

    def unit_of(key: str) -> str:
        u = (specs.get(key) or {}).get("unit") or ""
        return u if u in ("mm", "px", "pt") else ""

    lines: list[str] = []
    for key, val in sorted(values.items()):
        if key.startswith(_NO_CSS_PREFIX) or key in _NO_CSS_KEYS:
            continue
        if val is None or isinstance(val, bool):
            continue  # bool ها فقط سمت موتور/قالب مصرف می‌شوند
        if isinstance(val, str) and not val.strip():
            continue
        v = val
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            if (specs.get(key) or {}).get("css") is False:
                continue
            v = f"{val}{unit_of(key)}"
        elif (specs.get(key) or {}).get("css") is False:
            continue
        # شناسه CSS: نقطه و زیرخط → خط‌تیره (مثل bars.bar_height → --bars-bar-height)
        lines.append(f"--{key.replace('.', '-').replace('_', '-')}:{v};")

    for k, v in _derived(values, schema).items():
        lines.append(f"{k}:{v};")

    # @page باید مقدار خام داشته باشد (var() در @page از Chromium پشتیبانی نمی‌شود)
    pw, ph = page_size_mm(values)
    at_page = f"@page{{size:{pw}mm {ph}mm;margin:0;}}"

    font_face = ""
    font_file = values.get("font.file", "")
    if font_file and os.path.isfile(font_file):
        font_face = (f"@font-face{{font-family:'catalogFont';"
                     f"src:url('{file_url(font_file)}');font-weight:normal;}}")
    return f"{font_face}\n:root{{{''.join(lines)}}}\n{at_page}"


# ------------------------------------------------------------------- Jinja2
class _PassUndefined(StrictUndefined):
    """Undefined ای که خطا نمی‌دهد؛ متن خالی برمی‌گرداند (خطا در پوشش پیش‌نمایش مدیریت می‌شود)."""
    def __str__(self):
        return ""
    def __iter__(self):
        return iter([])
    def __getattr__(self, name):  # noqa: N805
        return self


def create_env(pkg: ThemePackage) -> SandboxedEnvironment:
    """محیط Jinja2 sandbox با جستجوی قالب در زنجیره‌ی وراثت تم."""
    search = []
    for p in pkg.chain:
        td = os.path.join(p.path, "templates")
        if td not in search and os.path.isdir(td):
            search.append(td)
    if not search:
        raise ThemeError(f"پوشه‌ی templates در تم «{pkg.fa_name}» پیدا نشد.")
    env = SandboxedEnvironment(loader=_ChainLoader(search), undefined=_PassUndefined,
                               autoescape=False, trim_blocks=True, lstrip_blocks=True)
    env.filters["anchor"] = _filter_anchor
    return env


class _ChainLoader(_BaseLoader):
    def __init__(self, dirs: list[str]):
        self._dirs = dirs

    def get_source(self, environment, template):
        for d in self._dirs:
            p = os.path.join(d, template)
            if os.path.isfile(p):
                with open(p, encoding="utf-8") as f:
                    src = f.read()
                mtime = os.path.getmtime(p)
                from jinja2.loaders import split_template_path
                return src, p, lambda: os.path.getmtime(p) == mtime
        from jinja2 import TemplateNotFound
        raise TemplateNotFound(template)

    def list_templates(self):
        out = []
        for d in self._dirs:
            for fn in os.listdir(d):
                if fn.endswith(".html"):
                    out.append(fn)
        return out


def _filter_anchor(text, prefix="x"):
    from catalog_maker.utils import html_id
    return html_id(str(text), prefix)


def check_template_syntax(pkg: ThemePackage) -> list[dict]:
    """پارس همه‌ی قالب‌های بسته (با وراثت)؛ خطای سینتکس = error با نام فایل و خط."""
    issues: list[dict] = []
    env = create_env(pkg)
    for tpl in env.loader.list_templates():
        try:
            env.parse(env.loader.get_source(env, tpl)[0])
        except Exception as e:  # noqa: BLE001
            line = getattr(e, "lineno", 0)
            issues.append(dict(level="error", file=f"templates/{tpl}", line=line,
                               message=f"خطای سینتکس قالب: {e}"))
    return issues


def template_for_kind(pkg: ThemePackage, kind: str, values: dict) -> str:
    """نام قالب jinja2 برای یک نوع صفحه از layout.json (یا انتخاب پیش‌فرض)."""
    tpls = pkg.layout.get("templates") or {}
    if kind in tpls:
        return tpls[kind]
    if kind == "products":
        t = values.get("layout.template", "grid_cards")
        return {"grid_cards": "products_grid", "soft_cards": "products_grid",
                "industrial_rows": "products_industrial"}.get(t, "products_grid")
    if kind == "intro":
        return "divider_brand" if values.get("secintro.style", "brand") == "brand" else "divider_simple"
    return kind  # cover / toc_cars / toc_cats / styleguide


# ------------------------------------------------------------------- payloads
def _prepare(value_keys: dict, values: dict) -> dict:
    """آماده‌سازی مسیر تصاویر تم (لوگو، جلد) با تصویر کوچک‌شده برای حجم کم."""
    from catalog_maker.image_cache import prepare_downscaled
    out = {}
    for name, (key, cap, fmt) in value_keys.items():
        p = values.get(key, "")
        if p and os.path.isfile(p):
            out[name] = file_url(prepare_downscaled(p, cap_px=cap, fmt=fmt or "png") or p)
        else:
            out[name] = ""
    return out


def payload_cover(page: dict, values: dict, pkg: ThemePackage) -> dict:
    assets = _prepare(dict(logo=("logo.path", 600, "png"), bg=("logo.cover_bg_image", 1000, "jpg")), values)
    return dict(logo=assets["logo"], bg=assets["bg"],
                title=page.get("ctx", {}).get("catalog", {}).get("title", "")
                if isinstance(page, dict) else "",
                )


def _brand_svg(values: dict, g_id: str) -> dict:
    """هندسه‌ی SVG صفحه ورودی برند (مثلث آسمان + نوار پایین) — مقادیر همه از تم."""
    pw, ph = page_size_mm(values)
    uid = str(g_id).replace("-", "")
    top = mm(values.get("secintro.tri_top"), 0.13) * ph
    ax = mm(values.get("secintro.tri_apex_x"), 0.58) * pw
    ay = mm(values.get("secintro.tri_apex_y"), 0.57) * ph
    tri = f"0,{top:.1f} {ax:.1f},{ay:.1f} 0,{ph:.1f}"
    o = mm(values.get("secintro.inner_line_offset"), 7)
    inner = f"0,{top + o:.1f} {ax - o:.1f},{ay:.1f} 0,{ph - o:.1f}"
    bh = mm(values.get("secintro.bar_height"), 22)
    bsx = mm(values.get("secintro.bar_start_x"), 0.37) * pw
    bar = f"{bsx:.1f},{ph - bh:.1f} {pw},{ph - bh:.1f} {pw},{ph:.1f} {bsx - bh:.1f},{ph:.1f}"
    rule_t = mm(values.get("secintro.rule_thickness"), 2)
    rule_x = mm(values.get("secintro.rule_start_x"), 0.4) * pw
    import math
    rad = math.radians(int(mm(values.get("secintro.bar_gradient_angle"), 0)) % 360)
    gx2 = round((math.cos(rad) + 1) / 2, 3)
    gy2 = round((-math.sin(rad) + 1) / 2, 3)
    return dict(uid=uid, pw=pw, ph=ph, tri=tri, inner=inner, bar=bar,
                bar_h=bh, rule_t=rule_t, rule_x=rule_x, top=top, ax=ax, ay=ay,
                gx1=0.0, gy1=0.5, gx2=gx2, gy2=gy2, bar_start_x=bsx)


def payload_intro(page: dict, values: dict, pkg: ThemePackage) -> dict:
    info = page  # page ctx از build_context شامل info ها هست
    out = dict(label=info.get("label", ""), title=info.get("title", ""),
               meta=info.get("meta", ""),
               chips=[dict(text=t, href=h, count=c) for t, h, c in info.get("chips", [])],
               intro_id=info.get("intro_id"), back_anchor="toc")
    if values.get("secintro.style", "brand") == "brand":
        svg = _brand_svg(values, info.get("intro_id") or "x")
        pw, ph = svg["pw"], svg["ph"]
        from catalog_maker.image_cache import resolve_path, prepare_sky_page
        sky = resolve_path(values.get("secintro.sky_image", ""))
        if sky and os.path.isfile(sky):
            w_px, h_px = round(pw * 96 / 25.4), round(ph * 96 / 25.4)
            baked = prepare_sky_page(sky, w_px, h_px,
                                     tri=(svg["top"] / ph, svg["ax"] / pw, svg["ay"] / ph),
                                     page_bg=values.get("secintro.page_bg", "#FFFFFF"),
                                     opacity=mm(values.get("secintro.tri_opacity"), 1.0))
            svg["sky_image"] = file_url(baked)
        svg["logo"], svg["fallback"] = "", False
        from catalog_maker.image_cache import prepare_downscaled
        lp = values.get("secintro.logo_path", "") or values.get("logo.path", "")
        if lp and os.path.isfile(lp):
            svg["logo"] = file_url(prepare_downscaled(lp, cap_px=500, fmt="png") or lp)
        else:
            svg["fallback"] = True
        out["svg"] = svg
    return out


def payload_toc_cars(page: dict, values: dict, pkg: ThemePackage, data) -> dict:
    from catalog_maker.image_cache import prepare_downscaled
    car_dir = values.get("logo.car_logo_dir", "")
    missing: list[str] = []
    cards = []
    for nav in page.get("_nav_cars", []):
        car = nav["name"]
        lp = page.get("_car_logos", {}).get(car)
        logo = ""
        if lp:
            try:
                logo = file_url(prepare_downscaled(lp, cap_px=400, fmt="png") or lp)
            except Exception:  # noqa: BLE001
                missing.append(car)
        else:
            missing.append(car)
        cards.append(dict(name=car, count=nav["count"], anchor=nav["anchor"], logo=logo))
    return dict(cars=cards, missing_logos=missing, anchor_prefix="car")


def payload_toc_cats(page: dict, values: dict, pkg: ThemePackage, data) -> dict:
    cats, pts = [], []
    for nav in page.get("_nav_cats", []):
        if nav["page"] is None:
            continue
        cats.append(dict(name=nav["name"], count=nav["count"], anchor=nav["anchor"]))
    for nav in page.get("_nav_pts", []):
        if nav["page"] is None:
            continue
        pts.append(dict(name=nav["name"], anchor=nav["anchor"]))
    return dict(cats=cats, part_types=pts)


def payload_products(page: dict, values: dict, pkg: ThemePackage) -> dict:
    """payload قالب محصولات: ارتفاع سطر جدولی از تم محاسبه می‌شود."""
    pw, ph = page_size_mm(values)
    hatch_enabled = bool(values.get("bars.bottom_hatch_enabled", True))
    avail = (ph - mm(values.get("layout.margin_top"), 12) - mm(values.get("layout.margin_bottom"), 12)
             - mm(values.get("layout.nav_height"), 11) - mm(values.get("layout.footer_height"), 12)
             - mm(values.get("bars.bar_height"), 12) - mm(values.get("bars.thead_height"), 8)
             - (mm(values.get("bars.bottom_hatch_height"), 2) + 1.0 if hatch_enabled else 0))
    rows_n = int(mm(values.get("layout.rows_per_page"), 3))
    row_h = max(8.0, avail / max(1, rows_n))
    out = dict(page)
    out["ir_row_h"] = f"{row_h:.2f}mm"
    out["capacity"] = rows_n * int(mm(values.get("layout.cols_per_page"), 4))
    return out


def payload_styleguide(pkg: ThemePackage, values: dict) -> dict:
    """داده‌ی نمونه از sample_data.json بسته برای صفحه‌ی استایل‌گاید."""
    sd = pkg.sample_data or {}
    items = []
    for i, it in enumerate(sd.get("items", [])):
        price = it.get("price")
        items.append(dict(
            code=it.get("code", f"TS-{i}"),
            name=it.get("name", ""),
            cars=it.get("cars", []),
            categories=it.get("categories", []),
            part_type="",
            price_raw=price,
            price=(fa_digits(f"{price:,.0f}".replace(",", "٬"), values) + " " +
                   values.get("texts.price_unit", "تومان")) if price else "",
            price_changed=it.get("price_changed", i % 4 == 0),
            image="",
            fields={},
            pages=[],
        ))
    colors = [{k: v} for k, v in
              [(kk, values.get(kk)) for kk in
               ("colors.primary", "colors.secondary", "colors.accent", "colors.light",
                "colors.page_bg", "colors.text", "colors.text_muted", "colors.price",
                "colors.new_price_bg", "colors.new_price_text")] if v]
    return dict(items=items, colors=colors,
                palette=[dict(name=n.split(".")[-1], value=v) for n, v in
                         [(kk, values.get(kk)) for kk in
                          ("colors.primary", "colors.secondary", "colors.accent",
                           "colors.light", "colors.price")] if v],
                ratios=sd.get("image_ratios", ["افقی", "عمودی", "مربع"]),
                font=values.get("font.family", "Vazirmatn"),
                sg_price_example=(fa_digits(f"{1234567:,.0f}".replace(",", "٬"), values)
                                  + " " + values.get("texts.price_unit", "تومان")),
                blocks_industrial=values.get("layout.template", "grid_cards") == "industrial_rows")


# ------------------------------------------------------------------- رندر
def render_catalog(data, pkg: ThemePackage, values: dict, options: dict | None = None,
                   image_sink=None) -> dict:
    """ساخت HTML کامل کاتالوگ از داده + بسته‌ی تم + سفارشی‌سازی کاربر.

    options: mode («A»|«B»|«both»)، cover_title، cover_subtitle
    خروجی: dict(html, page_count, outline, page_by_code, warnings, image_box)
    """
    options = options or {}
    env = create_env(pkg)
    layout = pkg.layout

    plan = ctxmod.build_page_plan(data, values, options.get("mode", "both"), layout)
    catalog_ctx = ctxmod.build_context(data, values, layout, plan, image_sink,
                                       cover_title=options.get("cover_title"),
                                       cover_subtitle=options.get("cover_subtitle"))

    # دسترسی nav ها در payload ها
    for i, pc in enumerate(catalog_ctx["pages"]):
        pc["_nav_cars"] = catalog_ctx["nav"]["cars"]
        pc["_nav_cats"] = catalog_ctx["nav"]["categories"]
        pc["_nav_pts"] = catalog_ctx["nav"]["part_types"]
        if pc["kind"] == "toc_cars":
            pc["_car_logos"] = catalog_ctx["catalog"]["car_logos"]

    css_vars = build_css_vars(values, pkg)
    css_body = "\n".join(_read_css(pkg))

    body_parts: list[str] = []
    for i, pc in enumerate(catalog_ctx["pages"]):
        kind = pc["kind"]
        tpl_name = template_for_kind(pkg, kind, values)
        payload = {"toc_logo": "", "cover": dict(logo="", bg="")}
        if kind == "intro":
            payload.update(payload_intro(pc, values, pkg))
        elif kind == "toc_cars":
            payload.update(payload_toc_cars(pc, values, pkg, data))
        elif kind == "toc_cats":
            payload.update(payload_toc_cats(pc, values, pkg, data))
        elif kind == "products":
            payload.update(payload_products(pc, values, pkg))
        elif kind == "styleguide":
            payload.update(payload_styleguide(pkg, values))
        if kind == "cover":
            payload["cover"] = _prepare(dict(logo=("logo.path", 600, "png"),
                                             bg=("logo.cover_bg_image", 1000, "jpg")), values)
        elif kind in ("toc_cars", "toc_cats"):
            payload["toc_logo"] = _prepare(dict(logo=("logo.path", 300, "png")), values)["logo"]
        payload["page"] = pc
        payload["catalog"] = catalog_ctx["catalog"]
        payload["nav"] = catalog_ctx["nav"]
        payload["values"] = values
        payload["fa_digits"] = lambda t: fa_digits(t, values)
        payload["money"] = lambda v: ctxmod.money(v, values)
        payload["p"] = lambda t: fa_digits(t, values)
        try:
            tpl = env.get_template(tpl_name + ".html")
            html_page = tpl.render(**payload)
        except ThemeError:
            raise
        except Exception as e:  # noqa: BLE001 — خطای قالب: پیام فارسی با نام قالب
            raise ThemeError(
                f"خطا در قالب «{tpl_name}.html» تم «{pkg.fa_name}»: {type(e).__name__}: {e}")
        body_parts.append(html_page)

    title = options.get("cover_title") or values.get("texts.cover_title", "")
    pw, ph = page_size_mm(values)
    html = (f'<!DOCTYPE html><html dir="rtl" lang="fa"><head><meta charset="utf-8">'
            f'<title>{title}</title>'
            f'<style>{css_vars}\n{css_body}</style></head><body>'
            f'{"".join(body_parts)}</body></html>')

    outline = ctxmod.build_outline(plan["pages"], plan["sections"], plan["car_groups"], data)
    warnings: list[str] = []
    if values.get("secintro.style", "brand") == "brand":
        from catalog_maker.image_cache import resolve_path
        sky = resolve_path(values.get("secintro.sky_image", ""))
        if not sky or not os.path.isfile(sky):
            warnings.append("عکس آسمان (SKY.jpg) برای صفحه‌ی ورودی بخش‌ها پیدا نشد؛ "
                            "از گرادیان جایگزین استفاده شد. فایل را در پوشه‌ی برنامه بگذارید.")
    car_dir = values.get("logo.car_logo_dir", "")
    miss = catalog_ctx["catalog"]["car_logos"]
    if car_dir and os.path.isdir(car_dir):
        no_logo = [c for c in data.cars if not miss.get(c)]
        if no_logo:
            warnings.append("لوگوی این خودروها در پوشه‌ی لوگوی خودروها پیدا نشد « "
                            + "، ".join(no_logo[:12])
                            + " »؛ نام فایل باید دقیقاً همان نام خودرو باشد (مثلاً پراید.png). "
                              "کارت‌ها بدون لوگو ساخته شدند.")
    for w in validate_layout(values):
        warnings.append(w)
    return dict(html=html, page_count=len(catalog_ctx["pages"]), outline=outline,
                page_by_code=plan["page_by_code"], warnings=warnings,
                image_box=image_box_mm(values), theme_name=pkg.fa_name)


def _read_css(pkg: ThemePackage) -> list[str]:
    out = []
    for p in pkg.css_paths():
        with open(p, encoding="utf-8") as f:
            out.append(f.read())
    return out


# ------------------------------------------------------------ پیش‌نمایش تم
def build_preview_pages(pkg: ThemePackage, values: dict) -> list[str]:
    """سه صفحه‌ی نمونه (محصول، ورودی بخش، انتخاب خودرو) با sample_data.json تم.

    خروجی: فهرست HTML مستقل (هر کدام یک صفحه) برای پیش‌نمایش سریع.
    """
    from types import SimpleNamespace

    from catalog_maker.engine.context import _item_ctx

    sd = pkg.sample_data or {}
    sample_items = sd.get("items") or []
    rows = int(mm(values.get("layout.rows_per_page"), 3))
    cols = int(mm(values.get("layout.cols_per_page"), 4))
    industrial = values.get("layout.template", "industrial_rows") == "industrial_rows"
    per_page = rows if industrial else rows * cols

    # تصاویر نمونه با نسبت‌های مختلف از خود بسته (یا ساخت داینامیک در کش)
    cache_dir = _preview_cache_dir(pkg)
    img_map = _sample_images(pkg, cache_dir, sd)

    items = [SimpleNamespace(code=it.get("code", f"TS-{i}"),
                             name=it.get("name", ""), cars=it.get("cars", []),
                             categories=it.get("categories", []), part_type="",
                             price=it.get("price"), row=i,
                             fields={}, changed=it.get("price_changed", False),
                             page_numbers=[])
             for i, it in enumerate(sample_items)]

    _items = items

    class _Data:  # noqa: N801 — نمونه‌ی سبک CatalogData
        items = _items
        cars = sorted({c for it in _items for c in it.cars})
        categories = sorted({c for it in _items for c in it.categories})
        part_types = []

        @staticmethod
        def items_by_car(car):
            return [it for it in _items if car in it.cars]

        @staticmethod
        def items_by_category(cat):
            return [it for it in _items if cat in it.categories]

    class _Sink:
        def get(self, code):
            return img_map.get(code, "")

    values = dict(values)
    values.setdefault("texts.cover_title", "کاتالوگ نمونه")
    values.setdefault("texts.cover_subtitle", "پیش‌نمایش تم")
    if not values.get("logo.car_logo_dir"):
        pass

    plan = ctxmod.build_page_plan(_Data(), values, "both", pkg.layout)
    plan["pages"] = plan["pages"][:4] + ([pg for pg in plan["pages"][4:] if pg["kind"] == "products"][:1]) \
        if len(plan["pages"]) > 4 else plan["pages"]
    # کوتاه کردن: جلد + انتخاب خودرو + (انتخاب دسته) + یک صفحه‌ی محصول + یک ورودی
    sel = [pg for pg in plan["pages"] if pg["kind"] in ("cover", "toc_cars")]
    intro = next((pg for pg in plan["pages"] if pg["kind"] == "intro"), None)
    prod = next((pg for pg in plan["pages"] if pg["kind"] == "products"), None)
    chosen = sel[:]
    if intro:
        chosen.append(intro)
    if prod:
        chosen.append(prod)
    if pkg.json_has("styleguide") or pkg.file_path("templates/styleguide.html"):
        chosen.append(dict(kind="styleguide"))
    plan["pages"] = chosen
    ctx = ctxmod.build_context(_Data(), values, pkg.layout, plan, _Sink(),
                               cover_title=values.get("texts.cover_title"))
    for pc in ctx["pages"]:
        pc["_nav_cars"] = ctx["nav"]["cars"]
        pc["_nav_cats"] = ctx["nav"]["categories"]
        pc["_nav_pts"] = ctx["nav"]["part_types"]
        if pc["kind"] == "toc_cars":
            pc["_car_logos"] = ctx["catalog"]["car_logos"]

    env = create_env(pkg)
    css_vars = build_css_vars(values, pkg)
    css_body = "\n".join(_read_css(pkg))
    out = []
    for pc in ctx["pages"]:
        kind = pc["kind"]
        tpl_name = template_for_kind(pkg, kind, values)
        payload = dict(page=pc, catalog=ctx["catalog"], nav=ctx["nav"], values=values,
                       toc_logo="", cover=dict(logo="", bg=""))
        if kind == "intro":
            payload.update(payload_intro(pc, values, pkg))
        elif kind == "toc_cars":
            payload.update(payload_toc_cars(pc, values, pkg, _Data()))
        elif kind == "products":
            payload.update(payload_products(pc, values, pkg))
        elif kind == "styleguide":
            payload.update(payload_styleguide(pkg, values))
        if kind == "cover":
            payload["cover"] = _prepare(dict(logo=("logo.path", 600, "png"),
                                             bg=("logo.cover_bg_image", 1000, "jpg")), values)
        elif kind in ("toc_cars", "toc_cats"):
            payload["toc_logo"] = _prepare(dict(logo=("logo.path", 300, "png")), values)["logo"]
        try:
            html_page = env.get_template(tpl_name + ".html").render(
                fa_digits=lambda t: fa_digits(t, values),
                money=lambda v: ctxmod.money(v, values),
                p=lambda t: fa_digits(t, values),
                **payload)
        except Exception as e:  # noqa: BLE001 — خطای قالب: پوشش خطا روی پیش‌نمایش
            html_page = _error_page(pkg, tpl_name, e)
        out.append(_wrap_preview(html_page, css_vars, css_body))
    return out


def _error_page(pkg: ThemePackage, tpl_name: str, e: Exception) -> str:
    line = getattr(e, "lineno", 0)
    return (f'<div class="page" style="display:flex;align-items:center;justify-content:center;">'
            f'<div style="text-align:center;max-width:80%;border:1mm solid #C0392B;padding:6mm;'
            f'border-radius:4mm;background:#FDEDEC;color:#6E2C00;">'
            f'<div style="font-weight:900;font-size:12pt;margin-bottom:3mm;">خطا در رندر قالب</div>'
            f'<div style="font-size:9pt;">قالب: <b dir="ltr">{tpl_name}.html</b>'
            f'{f" — خط {line}" if line else ""}</div>'
            f'<div style="font-size:8pt;margin-top:2mm;direction:ltr;text-align:left;">'
            f'{type(e).__name__}: {e}</div></div></div>')


def _wrap_preview(body: str, css_vars: str, css_body: str) -> str:
    return (f'<!DOCTYPE html><html dir="rtl" lang="fa"><head><meta charset="utf-8">'
            f'<style>{css_vars}\n{css_body}</style></head>'
            f'<body style="background:#9aa5b1;">{body}</body></html>')


def _preview_cache_dir(pkg: ThemePackage) -> str:
    import hashlib
    import tempfile
    h = hashlib.md5(pkg.id.encode()).hexdigest()[:8]
    d = os.path.join(tempfile.gettempdir(), f"catalog_prev_{h}")
    os.makedirs(d, exist_ok=True)
    return d


def _sample_images(pkg: ThemePackage, cache_dir: str, sd: dict) -> dict[str, str]:
    """تصاویر نمونه با نسبت افقی/عمودی/مربع: از assets تم اگر باشد، وگرنه ساخته می‌شوند."""
    from PIL import Image, ImageDraw
    m = {}
    for it in sd.get("items", []):
        code = it.get("code")
        asset = pkg.asset("img", f"sample_{code}.png")
        if asset and os.path.isfile(asset):
            m[code] = asset
            continue
        kind = it.get("ratio", "landscape")
        size = {"landscape": (480, 300), "portrait": (300, 480), "square": (360, 360)}.get(kind, (360, 360))
        fp = os.path.join(cache_dir, f"sample_{code}.png")
        if not os.path.isfile(fp):
            c1 = (26, 165, 190, 255)
            c2 = (33, 42, 58, 255)
            c3 = (77, 182, 210, 255)
            w, h = size
            img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            if kind == "landscape":
                d.rounded_rectangle([20, h * 0.40, w - 20, h * 0.72], radius=30, fill=c1)
                d.rounded_rectangle([50, h * 0.72, 100, h * 0.94], radius=10, fill=c2)
                d.rounded_rectangle([w - 100, h * 0.72, w - 50, h * 0.94], radius=10, fill=c2)
            elif kind == "portrait":
                d.rounded_rectangle([w * 0.25, 20, w * 0.75, h - 20], radius=40, fill=c3)
                d.rounded_rectangle([w * 0.38, h * 0.35, w * 0.62, h * 0.60], radius=16, fill=c2)
            else:
                d.ellipse([20, 20, w - 20, h - 20], fill=c1)
                d.ellipse([w * 0.35, h * 0.35, w * 0.65, h * 0.65], fill=c2)
            img.save(fp, "PNG")
        m[code] = fp
    return m


# -------------------------------------------------------- خلاصه تم برای دیالوگ
def theme_summary(pkg: ThemePackage, values: dict) -> dict:
    """خلاصه‌ی تم برای نمایش قبل از ساخت کاتالوگ (فاز ۱ بند ۹)."""
    from catalog_maker.image_cache import resolve_path
    sky = resolve_path(values.get("secintro.sky_image", ""))
    return dict(
        id=pkg.id,
        name=pkg.fa_name,
        version=pkg.version,
        parent=pkg.chain[-1].fa_name if len(pkg.chain) > 1 else "",
        description=pkg.description,
        template=values.get("layout.template", "grid_cards"),
        rows=int(mm(values.get("layout.rows_per_page"), 3)),
        cols=int(mm(values.get("layout.cols_per_page"), 4)),
        page_size=values.get("layout.page_size", "A4"),
        font=values.get("font.family", "Vazirmatn"),
        font_file=values.get("font.file", ""),
        logo=values.get("logo.path", ""),
        sky_ok=bool(sky and os.path.isfile(sky)),
        car_logo_dir=values.get("logo.car_logo_dir", ""),
        values_count=len(values),
    )
