# -*- coding: utf-8 -*-
"""Render page plans through Jinja2 HTML and installed Chromium for every output."""

from __future__ import annotations

import os
import re
import tempfile
import json
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup

from .session import Session
from .structure import PlanPage
from .textutils import to_persian_digits
from .theme_engine import Theme
from .parts import effective_values, stylesheet
from .layers import ordered_layers, current, validate_design, content_kind
from .svg_assets import asset_path, inspect_svg, inline_svg


def fa_digits(text: str, on: bool) -> str:
    return to_persian_digits(text) if on else text


def fmt_price(price: float, proj) -> str:
    body = f"{price:,.0f}".replace(",", "\u066c")
    body = fa_digits(body, proj.persian_digits)
    sym = proj.currency_symbol
    return f"{sym} {body}" if proj.currency_position == "before" else f"{body} {sym}"


def card_size(g) -> tuple[float, float]:
    """Card size in mm; width is computed and height is the user's fixed value."""
    width = (g.page_w - g.margin_left - g.margin_right
             - (max(1, g.cols) - 1) * g.gap_x) / max(1, g.cols)
    return width, g.card_h


def _file_uri(path: str) -> str:
    return Path(os.path.abspath(path)).as_uri()


def _prepare_image(path: str | None, target_dir: str, *, trim_alpha: bool = True,
                   max_size: int | None = 900) -> str | None:
    if not path or not os.path.isfile(path):
        return None
    path = os.fspath(path)
    from PIL import Image, ImageOps

    safe_name = re.sub(r"[^A-Za-z0-9_-]", "_", Path(path).stem)[:48]
    option_key = f"{int(trim_alpha)}_{max_size or 0}"
    output = os.path.join(target_dir, safe_name + "_" + str(abs(hash(path + option_key))) + ".png")
    with Image.open(path) as source:
        image = ImageOps.exif_transpose(source)
        has_alpha = image.mode in ("RGBA", "LA") or "transparency" in image.info
        image = image.convert("RGBA" if has_alpha else "RGB")
        if has_alpha and trim_alpha:
            alpha = image.getchannel("A")
            bounds = alpha.getbbox()
            if bounds:
                image = image.crop(bounds)
        if max_size:
            image.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
        image.save(output, format="PNG", optimize=True)
    return _file_uri(output)


def _number(value: float, unit: str = "mm") -> str:
    return f"{float(value):g}{unit}"


def _css_theme_values(theme: Theme) -> str:
    definitions = {c.get("id"): c for c in theme.all_control_defs()}
    values = effective_values(theme)
    if theme.api == 2 and not os.path.exists(os.path.join(theme.folder, "templates")):
        from .theme_engine import theme_soft_cards
        fallback = theme_soft_cards()
        definitions = {**{c["id"]: c for c in fallback.all_control_defs()}, **definitions}
        values = {**effective_values(fallback), **values}
    props = []
    for key, raw in values.items():
        if key.startswith(("layer-", "layout-")) and key not in definitions:
            continue
        definition = definitions.get(key, {})
        value = raw
        if key == "name_bold":
            value = "bold" if raw else "normal"
        elif key == "header_align":
            value = {"وسط": "center", "راست": "flex-start", "کاشی": "center"}.get(
                raw, "center")
        elif key.startswith(("part-", "layer-")) and key.endswith("-align"):
            value = {"وسط": "center", "راست": "right", "چپ": "left"}.get(raw, raw)
        elif key == "font_family":
            value = {
                "IRANSans": "'IRANSans', Tahoma, sans-serif",
                "Tahoma": "Tahoma, sans-serif",
                "Segoe UI": "'Segoe UI', Tahoma, sans-serif",
            }.get(raw, "'IRANSans', Tahoma, sans-serif")
        elif definition.get("type") == "image":
            path = str(raw or "")
            if path and not os.path.isabs(path):
                path = os.path.join(theme.folder, path)
            if path and not os.path.isfile(path):
                raise ValueError(f"تصویر کنترل {key} پیدا نشد: {path}")
            props.append(f"--{key}:url({json.dumps(_file_uri(path))})" + ";"
                         if path else f"--{key}:none;")
            continue
        elif definition.get("type") in ("text", "font"):
            if re.search(r"[;{}<>\x00-\x1f]", str(raw)):
                raise ValueError(f"مقدار کنترل تم برای CSS امن نیست: {key}")
            props.append(f"--{key}:{json.dumps(str(raw), ensure_ascii=False)};")
            continue
        if isinstance(value, bool):
            value = "1" if value else "0"
        elif isinstance(value, (int, float)) and definition.get("type") == "number":
            value = _number(value, definition.get("unit", "mm"))
        else:
            value = str(value).strip()
            if re.search(r"[;{}<>\x00-\x1f]", value) or "url(" in value.lower():
                raise ValueError(f"مقدار کنترل تم برای CSS امن نیست: {key}")
        props.append(f"--{key}:{value};")
    return "".join(props)


def _engine_css(session: Session, theme: Theme) -> str:
    g = session.geom
    card_w, _ = card_size(g)
    values = {
        "page-w": _number(g.page_w), "page-h": _number(g.page_h),
        "card-w": _number(card_w), "card-h": _number(g.card_h),
        "gap-x": _number(g.gap_x), "gap-y": _number(g.gap_y),
        "margin-left": _number(g.margin_left), "margin-right": _number(g.margin_right),
        "margin-top": _number(g.margin_top), "margin-bottom": _number(g.margin_bottom),
        "header-h": _number(g.header_h), "cols": str(max(1, int(g.cols))),
        "content-w": _number(g.page_w - g.margin_left - g.margin_right),
        "text-area": _number(max(5, theme.num("name_size") * 1.25
                                  + theme.num("price_size") * 1.4 + 2.5)),
        "name-area": _number(theme.num("name_size") * 1.25),
        "price-area": _number(theme.num("price_size") * 1.4),
        "image-w": _number(max(1, card_w - 2 * theme.num("img_pad"))),
        "image-h": _number(max(1, g.card_h - max(
            5, theme.num("name_size") * 1.25 + theme.num("price_size") * 1.4 + 2.5)
            - 2 * theme.num("img_pad"))),
    }
    return "".join(f"--{key}:{value};" for key, value in values.items())


def _text_area(theme: Theme) -> tuple[float, float, float]:
    name_h = theme.num("name_size") * 1.25
    price_h = theme.num("price_size") * 1.4
    return name_h + price_h + 2.5, name_h, price_h


def _template_item(item, session: Session, temp_dir: str) -> dict:
    image_map = session.data.image_map if session.data else {}
    image_path = image_map.get(item.code)
    return {
        "code": fa_digits(item.code, session.proj.persian_digits),
        "name": fa_digits(item.name or item.code, session.proj.persian_digits),
        "price": fmt_price(item.price, session.proj) if item.price is not None else "",
        "price_value": item.price,
        "extra": {k:fa_digits(str(v), session.proj.persian_digits) for k,v in (getattr(item, "extra", {}) or {}).items()},
        "image": _prepare_image(image_path, temp_dir) if image_path else None,
        "groups": {"dim1": list(getattr(item, "dim1", []) or []),
                   "dim1b": list(getattr(item, "dim1b", []) or []),
                   "dim2": list(getattr(item, "dim2", []) or [])},
    }


def _page_context(session: Session, theme: Theme, page: PlanPage,
                  page_no: int, total: int, temp_dir: str) -> dict:
    g, proj, plan = session.geom, session.proj, session.plan
    width, _ = card_size(g)
    cw_text, name_h, price_h = _text_area(theme)
    ctx = {"kind": page.kind, "id": f"page-{page_no}", "number": page_no,
           "index": page.index, "section": page.section}
    if page.kind == "cover":
        logo_path = ""
        if theme.folder and theme.meta.get("logo"):
            candidate = os.path.join(theme.folder, theme.meta["logo"])
            logo_path = _prepare_image(candidate, temp_dir) or ""
        logo_w = min(g.page_w * .5, 120.0)
        ctx.update(logo=logo_path, logo_x=(g.page_w - logo_w) / 2,
                   logo_y=g.page_h * .30, logo_w=logo_w,
                   title=str(theme.meta.get("cover_title") or "کاتالوگ محصولات"),
                   title_size=theme.num("header_size") * 2.2,
                   sub=str(theme.meta.get("cover_sub") or ""))
    elif page.kind == "static":
        images = [im for im in (session.statics.static_images or [])[:5] if im]
        index = sum(1 for prev in plan.pages[:page.index] if prev.kind == "static")
        path = images[index] if index < len(images) else ""
        ctx["image"] = _prepare_image(path, temp_dir, trim_alpha=False,
                                      max_size=3000) if path else ""
        ctx["fit"] = session.statics.static_fit if session.statics.static_fit in (
            "contain", "cover") else "contain"
    elif page.kind == "back":
        ctx.update(title=str(theme.meta.get("cover_title") or "کاتالوگ محصولات"),
                   foot=str(theme.meta.get("footer") or ""))
    elif page.kind == "index":
        section_title = next((s["title"] for s in plan.sections
                              if s["key"] == page.section), "")
        blocks = [b for b in plan.blocks if b.section == page.section and b.pages]
        entries = []
        count = len(blocks)
        columns = 2 if count > 18 else 1
        per_col = (count + columns - 1) // columns if count else 1
        top = g.margin_top + 16
        row_h = theme.num("name_size") * 2.2
        content_w = g.page_w - g.margin_left - g.margin_right
        col_w = (content_w - 6 * (columns - 1)) / columns
        for i, block in enumerate(blocks):
            col, row = divmod(i, per_col)
            x = g.margin_left + col * (col_w + 6)
            y = top + row * row_h
            entries.append({
                "title": block.title, "pn": fa_digits(str(block.pages[0] + 1), proj.persian_digits),
                "target": block.pages[0] + 1, "x": x, "y": y,
                "w": col_w, "h": row_h, "size": theme.num("name_size") + .4,
                "line": row < per_col - 1, "line_y": y + row_h - .5,
            })
        ctx.update(title="فهرست " + section_title, title_y=g.margin_top,
                   entries=entries)
    elif page.kind == "products":
        blocks_by_id = {block.bid: block for block in plan.blocks}
        slices: dict[str, list[tuple[int, int]]] = {}
        for bid, start, take in page.slices:
            slices.setdefault(bid, []).append((start, take))
        block_contexts = []
        y = g.products_top
        for bid in page.blocks:
            block = blocks_by_id.get(bid)
            if block is None:
                continue
            continued = bool(block.pages and page.index != block.pages[0])
            title = block.title + (" … (ادامه)" if continued else "")
            align = theme.v("header_align") or "وسط"
            justify = {"وسط": "center", "راست": "flex-start", "کاشی": "center"}.get(
                align, "center")
            mode = align == "کاشی"
            inset = 4.0 if mode else 0.0
            line_w = theme.num("deco_line_w")
            header = {
                "title": title, "hx": g.margin_left + inset, "y": y,
                "hw": g.page_w - g.margin_left - g.margin_right - 2 * inset,
                "radius": theme.num("card_radius") if mode else 0.0,
                "justify": justify, "line": line_w > 0,
                "line_x": g.margin_left,
                "line_y": y + g.header_h + line_w,
                "line_w": min((g.page_w - g.margin_left - g.margin_right) * .28, 60)
                if align == "راست" else g.page_w - g.margin_left - g.margin_right,
            }
            from .image_finder import scan_images, find_image
            image_dir = session.struct.dim1_image_dir if block.section == "dim1" else session.struct.dim2_image_dir
            group_path = block.bid.split("|", 1)[-1]
            group_name = group_path.split("›")[-1]
            image_path = None if block.merged else find_image(scan_images(image_dir), group_name)
            header["group"] = {"title":fa_digits(title, proj.persian_digits),
                               "path":fa_digits(group_path, proj.persian_digits),
                               "image":_prepare_image(image_path, temp_dir) if image_path else None}
            y_cards = y + g.header_h + g.gap_y
            cards = []
            for start, take in slices.get(bid, []):
                for offset in range(take):
                    item = block.items[start + offset]
                    col = offset
                    x = (g.page_w - g.margin_right - width - col * (width + g.gap_x)
                         if proj.rtl else g.margin_left + col * (width + g.gap_x))
                    card_data = _template_item(item, session, temp_dir)
                    cards.append({"item": card_data, "x": x, "y": y_cards,
                                  "w": width, "h": g.card_h,
                                  "inner_radius": theme.num("card_radius"),
                                  "column": col + 1})
                y_cards += g.card_h + g.gap_y
            block_contexts.append({**header, "cards": cards, "cards_y": y + g.header_h + g.gap_y})
            y = y_cards
        fh = theme.num("footer_size") * 1.6 + 2
        foot = str(theme.meta.get("footer") or "")
        page_label = (f"صفحه {fa_digits(str(page_no), proj.persian_digits)} "
                      f"از {fa_digits(str(total), proj.persian_digits)}")
        ctx.update(blocks=block_contexts, foot=foot, fy=g.page_h - g.margin_bottom,
                   fh=fh, foot_align="left" if proj.rtl else "right",
                   page_align="right" if proj.rtl else "left", page_label=page_label,
                   rule=theme.num("deco_line_w") > 0,
                   rule_y=g.page_h - g.margin_bottom - fh - theme.num("deco_line_w"),
                   footer_size=theme.num("footer_size"),
                   text_area=cw_text, name_area=name_h, price_area=price_h)
    return ctx


def _prepare_theme_css(theme: Theme) -> str:
    if not theme.folder:
        raise ValueError("تم فاقد پوشه‌ی templates و assets است.")
    path = os.path.join(theme.folder, "assets", "style.css")
    if theme.api == 2 and not os.path.exists(os.path.join(theme.folder, "templates")):
        return ""
    with open(path, encoding="utf-8") as fh:
        css = fh.read()
    if "card" in theme.design.get("layouts", {}):
        for binding in ("image", "name", "code", "price"):
            css = re.sub(r'\[data-part\s*=\s*([\'"])'+binding+r'\1\s*\]',
                         f'[data-binding="item.{binding}"]', css)
    if re.search(r"@import\b|https?://|javascript:", css, re.I):
        raise ValueError("CSS تم نباید منبع آنلاین یا @import داشته باشد.")
    if re.search(r"\bblur\s*\(|backdrop-filter\s*:", css, re.I):
        # This remains a warning in validation; runtime never disables the theme.
        css = re.sub(r"backdrop-filter\s*:[^;}]+;?", "", css, flags=re.I)
        css = re.sub(r"filter\s*:\s*blur\s*\([^;}]+\);?", "", css, flags=re.I)
    def local_url(match):
        raw = match.group(1).strip("'\" ")
        if raw.startswith(("data:", "#")):
            return f"url({raw})"
        return f'url("{_file_uri(os.path.join(theme.folder, "assets", raw))}")'
    css = re.sub(r"url\(\s*([^)]*)\)", local_url, css, flags=re.I)
    return css


def _template_filters(session: Session, theme: Theme):
    def asset(relative_path: str) -> str:
        root = os.path.realpath(os.path.join(theme.folder, "assets"))
        full = os.path.realpath(os.path.join(root, str(relative_path)))
        if os.path.commonpath((root, full)) != root or not os.path.isfile(full):
            raise ValueError(f"دارایی تم پیدا نشد یا مسیر آن نامعتبر است: {relative_path}")
        return _file_uri(full)

    def money(value) -> str:
        return "" if value is None or value == "" else fmt_price(float(value), session.proj)

    def millimeters(value) -> str:
        return _number(float(value))

    return {"fa": lambda value: fa_digits(str(value), session.proj.persian_digits),
            "money": money, "mm": millimeters, "asset": asset}


def _render_html(session: Session, theme: Theme, temp_dir: str,
                 page_indices: list[int] | None = None) -> str:
    if not theme.folder:
        raise ValueError("پوشه‌ی تم انتخاب نشده است.")
    from .theme_engine import template_folder
    template_dir = template_folder(theme.folder, theme.api)
    render_parts = theme.editor_parts
    if theme.api == 2 and not os.path.exists(os.path.join(theme.folder, "templates")):
        from dataclasses import replace
        from .theme_engine import theme_soft_cards
        render_parts = replace(theme, parts=theme_soft_cards().parts).editor_parts
    from jinja2 import ChoiceLoader, DictLoader
    validate_design(theme.design, theme.controls, theme.folder)
    overrides = {}
    layer_css = []
    svg_sources = {}
    layouts = theme.design.get("layouts", {})
    if theme.design:
        if "card" in layouts:
            with open(os.path.join(os.path.dirname(__file__), "card_layers.html"), encoding="utf-8") as stream:
                overrides["partials/card.html"] = stream.read()
        document = Path(template_dir, "document.html").read_text(encoding="utf-8")
        document = document.replace("{% include page.kind + '.html' %}",
            "{{ page_scope('page_header', page) }}{% include page.kind + '.html' %}{{ page_scope('page_footer', page) }}")
        overrides["document.html"] = document
        for scope in ("cover", "back"):
            if scope in layouts:
                overrides[scope+".html"] = "{{ render_scope('"+scope+"', {'page':page}, 0, 0, page_w, page_h) }}"
        if "section_header" in layouts:
            overrides["partials/header.html"] = "{{ render_scope('section_header', {'group':block.group, 'page':page}, geom.margin_left, block.y, geom.page_w-geom.margin_left-geom.margin_right, geom.header_h) }}"
        footer_targets = theme.controls.get("layout-page_footer-page_types",layouts.get("page_footer",{}).get("page_types",["products"]))
        if "page_footer" in layouts and "products" in footer_targets:
            products = Path(template_dir, "products.html").read_text(encoding="utf-8")
            overrides["products.html"] = products.split('<div data-part="footer"', 1)[0]
    for scope, layout in layouts.items():
        for index, layer in enumerate(ordered_layers(theme, scope)):
            pid = "layer-"+layer["id"]
            if layer["type"] == "svg":
                svg_sources[layer["id"]] = inspect_svg(asset_path(theme.folder,current(theme,layer,"asset")))
            reference = layout["reference_size_mm"]
            anchor = current(theme, layer, "anchor")
            fx = {"left":0,"center":.5,"right":1}[anchor["x"]]
            fy = {"top":0,"center":.5,"bottom":1}[anchor["y"]]
            x = f'calc(var(--{pid}-x) + (var(--scope-w) - {reference["w"]}mm) * {fx})'
            y = f'calc(var(--{pid}-y) + (var(--scope-h) - {reference["h"]}mm) * {fy})'
            layer_css.append(f'[data-part="{pid}"]'+'{'+
                             f'z-index:{index};left:0;top:0;transform-origin:center;'
                             f'transform:translate({x},{y}) rotate(var(--{pid}-rotation));'
                             f'opacity:var(--{pid}-opacity);object-fit:{current(theme, layer, "fit") or "contain"};'+
                             (f'color:{current(theme, layer, "color")} !important;' if current(theme, layer, "color") else '')+
                             ('display:none;' if not current(theme, layer, "visible") else '')+'}')
    env = Environment(loader=ChoiceLoader([DictLoader(overrides), FileSystemLoader(template_dir)]),
                      autoescape=select_autoescape(("html", "xml")),
                      trim_blocks=True, lstrip_blocks=True)
    env.filters.update(_template_filters(session, theme))
    from itertools import count
    svg_counter = count()
    def svg_content(layer):
        html = inline_svg(svg_sources[layer["id"]],"layer-"+layer["id"],
                         f"cs-svg-{next(svg_counter)}-",current(theme,layer,"fit") or "contain")
        overlap = "true" if current(theme,layer,"allow_overlap") else "false"
        return Markup(html.replace('<div ',f'<div data-content-kind="shape" data-overlap="{overlap}" ',1))
    layer_template = env.from_string(Path(__file__).with_name("scope_layers.html").read_text(encoding="utf-8"))
    brand = {key:fa_digits(str(theme.meta.get(key) or ""),session.proj.persian_digits)
             for key in ("name", "cover_title", "cover_sub", "footer")}
    brand["logo"] = None
    if theme.design and theme.meta.get("logo"):
        brand["logo"] = _prepare_image(asset_path(theme.folder,theme.meta["logo"]),temp_dir)
    missing_data = set()
    def render_layers(scope, data):
        rendered = []
        data = {**data, "brand":brand}
        for layer in ordered_layers(theme, scope):
            kind = content_kind(theme, layer)
            binding = current(theme, layer, "binding") if layer["type"] == "binding" else ""
            content = ""
            if layer["type"] == "binding":
                value = data
                for field in binding.split("."):
                    value = value.get(field) if isinstance(value,dict) else None
                content = value if value is not None else ""
                if binding in ("page.number", "page.total"):
                    content = fa_digits(str(content), session.proj.persian_digits)
                if content == "" and current(theme,layer,"visible"):
                    missing_data.add(f"جایگاه {current(theme,layer,'name')}: داده‌ی {binding} در یک یا چند نمونه موجود نیست.")
            elif layer["type"] == "text":
                content = fa_digits(current(theme, layer, "text"), session.proj.persian_digits)
            elif layer["type"] == "image":
                content = _prepare_image(asset_path(theme.folder, current(theme,layer,"asset")), temp_dir, trim_alpha=False)
            rendered.append({**layer, "name":current(theme,layer,"name"), "binding":binding, "content":content, "kind":kind,
                             "overlap":"true" if current(theme,layer,"allow_overlap") else "false"})
        return Markup(layer_template.render(layers=rendered, svg_content=svg_content))

    container_template = env.from_string('<div data-part-container="{{ scope }}" style="position:absolute;left:{{ x }}mm;top:{{ y }}mm;width:{{ w }}mm;height:{{ h }}mm;--scope-w:{{ w }}mm;--scope-h:{{ h }}mm;overflow:hidden;isolation:isolate;{% if scope in ("page_header","page_footer") %}z-index:1000{% endif %}">{{ body }}</div>')
    def render_scope(scope, data, x, y, w, h):
        if h <= 0 or w <= 0:
            missing_data.add(f"ارتفاع ناحیه‌ی {scope} صفر است؛ ابتدا در هندسه‌ی پروژه ارتفاع تعیین کنید.")
            return ""
        return Markup(container_template.render(scope=scope,x=x,y=y,w=w,h=h,body=render_layers(scope,data)))

    def page_scope(scope, page):
        if scope not in layouts:
            return ""
        targets = theme.controls.get(f"layout-{scope}-page_types",layouts[scope].get("page_types",["products"]))
        if page["kind"] not in targets:
            return ""
        g = session.geom
        h = g.page_header_h if scope == "page_header" else g.page_footer_h
        y = g.margin_top if scope == "page_header" else g.products_bottom
        return render_scope(scope,{"page":page},g.margin_left,y,g.page_w-g.margin_left-g.margin_right,h)
    source_pages = session.plan.pages
    if page_indices is not None:
        source_pages = [source_pages[index] for index in page_indices]
    pages = [_page_context(session, theme, page, page.index + 1,
                           len(session.plan.pages), temp_dir)
              for page in source_pages]
    for page in pages:
        page["total"] = len(session.plan.pages)
    selected_block_ids = {bid for page in source_pages for bid in page.blocks}
    selected_item_indexes: dict[str, set[int]] = {}
    if page_indices is not None:
        for page in source_pages:
            for bid, start, take in page.slices:
                selected_item_indexes.setdefault(bid, set()).update(
                    range(start, start + take))
    values = {
        "dir": "rtl" if session.proj.rtl else "ltr", "title": theme.name,
        "page_w": session.geom.page_w, "page_h": session.geom.page_h,
        "pages": pages, "brand": theme.meta,
        "nav": [{"page": p.index + 1, "kind": p.kind} for p in session.plan.pages],
        "controls": theme.controls, "theme_css": Markup(_css_theme_values(theme)),
        "parts_css": Markup(stylesheet(render_parts)+"\n"+"\n".join(layer_css)),
        "card_layers": [{**layer, "binding":current(theme,layer,"binding")} for layer in ordered_layers(theme)],
        "svg_content": svg_content,
        "render_layers": render_layers, "render_scope": render_scope, "page_scope": page_scope,
        "engine_css": Markup(_engine_css(session, theme)),
        "blocks": [{
            "bid": block.bid, "section": block.section,
            "section_title": block.section_title, "title": block.title,
            "parent": block.parent, "merged": block.merged,
            "merged_from": block.merged_from, "pages": block.pages,
            "items": [_template_item(item, session, temp_dir)
                      for index, item in enumerate(block.items)
                      if page_indices is None
                      or index in selected_item_indexes.get(block.bid, set())],
        } for block in session.plan.blocks
            if page_indices is None or block.bid in selected_block_ids],
        "project": {"rtl": session.proj.rtl,
                    "persian_digits": session.proj.persian_digits,
                    "currency_symbol": session.proj.currency_symbol,
                    "currency_position": session.proj.currency_position},
        "geom": {name: getattr(session.geom, name) for name in (
            "page_w", "page_h", "cols", "card_h", "gap_x", "gap_y",
             "header_h", "margin_top", "margin_bottom", "margin_left", "margin_right", "page_header_h", "page_footer_h")},
    }
    css = Markup(_prepare_theme_css(theme))
    doc = env.get_template("document.html").render(**values)
    messages = env.from_string('{% for message in messages %}<span hidden data-design-warning="{{ message }}"></span>{% endfor %}').render(messages=sorted(missing_data))
    doc = doc.replace("</body>", messages+"</body>")
    return doc.replace("</style>", str(css) + "</style>", 1)


LAYOUT_METRICS_JS = """() => {
 const mm = 96 / 25.4;
 const rect = r => ({x:r.x/mm,y:r.y/mm,w:r.width/mm,h:r.height/mm});
 const cards = [...document.querySelectorAll('.card')];
 const page = document.querySelector('.page');
 const parts = [...document.querySelectorAll('[data-part]')].filter(el=>getComputedStyle(el).display!=='none').map((el, i) => {
   const r = el.getBoundingClientRect(), p = el.offsetParent || el.parentElement;
   const pr = p.getBoundingClientRect(), cs = getComputedStyle(el);
   const bx = parseFloat(getComputedStyle(p).borderLeftWidth)||0;
   const by = parseFloat(getComputedStyle(p).borderTopWidth)||0;
   const range = document.createRange(); range.selectNodeContents(el);
   const lines = [...range.getClientRects()];
   const clipped = el.scrollHeight > el.clientHeight + 1 || el.scrollWidth > el.clientWidth + 1 ||
       lines.some(t => t.bottom > r.bottom + 1 || t.right > r.right + 1 || t.left < r.left - 1);
    const angle = parseFloat(cs.getPropertyValue('--'+el.dataset.part+'-rotation'))||0;
     const matrix = new DOMMatrix(cs.transform==='none'?undefined:cs.transform);
     const frame = el.dataset.part.startsWith('layer-') ?
       {x:(pr.x+bx+matrix.e)/mm,
        y:(pr.y+by+matrix.f)/mm,
       w:parseFloat(cs.width)/mm,h:parseFloat(cs.height)/mm} : rect(r);
    return {id:el.dataset.part,instance:i,rect:frame, rotation:angle,
       local:{x:(r.x-pr.x-bx)/mm,y:(r.y-pr.y-by)/mm,w:r.width/mm,h:r.height/mm},
       parent:rect(pr), card:el.closest('.card') ? cards.indexOf(el.closest('.card')) : -1,
       scope:el.closest('[data-part-container]')?.dataset.partContainer ||
             (el.closest('.card')?'cards':page.dataset.kind),
       clipped:clipped && cs.display!=='none' && el.textContent.trim().length>0};
 });
 return {parts,cards:cards.map(el=>rect(el.getBoundingClientRect())),page:rect(page.getBoundingClientRect())};
}"""


def _dom_overflow(page) -> list[str]:
    result = page.evaluate("""() => {
      const errors = [...document.querySelectorAll('[data-design-warning]')].map(el=>el.dataset.designWarning);
      const pages = [...document.querySelectorAll('.page')];
      for (const container of document.querySelectorAll('[data-part-container]')) {
        const parts=[...container.children].filter(el=>el.dataset.contentKind && getComputedStyle(el).display!=='none');
        for(let i=0;i<parts.length;i++) for(let j=i+1;j<parts.length;j++) {
          const a=parts[i],b=parts[j],at=a.dataset.contentKind==='text',bt=b.dataset.contentKind==='text';
          if (!(at&&bt ? a.dataset.overlap!=='true'&&b.dataset.overlap!=='true' : at&&b.dataset.overlap!=='true')) continue;
          const x=a.getBoundingClientRect(),y=b.getBoundingClientRect();
          if(Math.min(x.right,y.right)-Math.max(x.left,y.left)>.4 && Math.min(x.bottom,y.bottom)-Math.max(x.top,y.top)>.4)
            errors.push('برخورد لایه‌های محتوایی: '+a.dataset.part+' / '+b.dataset.part);
        }
      }
      pages.forEach((p, index) => {
        const r = p.getBoundingClientRect();
         for (const el of p.querySelectorAll('*')) {
           if (el.closest('[data-layer-decoration]')) continue;
          const b = el.getBoundingClientRect();
          if (b.width <= 0 || b.height <= 0) continue;
          if (b.left < r.left - 1 || b.top < r.top - 1 ||
              b.right > r.right + 1 || b.bottom > r.bottom + 1) {
            errors.push(`صفحه ${index + 1}: ${el.tagName.toLowerCase()} از محدوده بیرون زده`);
            break;
          }
        }
      });
      return [...new Set(errors)];
    }""")
    return result


def build_pdf(session: Session, theme: Theme, out_path: str, dpi: int = 300,
              progress_cb=None, page_indices: list[int] | None = None,
              browser_session=None, layout_cb=None
              ) -> tuple[list[str], list[tuple[int, str]]]:
    """Build final PDF from the same HTML used for page previews.

    ``dpi`` remains accepted for public API compatibility; Chromium resolves the
    physical dimensions from CSS mm and uses vector text in print output.
    """
    del dpi
    if session.plan is None or not session.plan.pages:
        raise ValueError("برنامه‌ی صفحه خالی است؛ ابتدا داده و ساختار را آماده کنید.")
    from .theme_engine import validate_theme
    warnings = list(session.plan.warnings)
    warnings.extend(validate_theme(theme.folder))
    total = len(session.plan.pages)
    if page_indices is None:
        selected_indices = list(range(total))
    else:
        selected_indices = list(dict.fromkeys(page_indices))
        if any(index < 0 or index >= total for index in selected_indices):
            raise ValueError("شماره‌ی یکی از صفحه‌های پیش‌نمایش معتبر نیست.")
        if not selected_indices:
            raise ValueError("هیچ صفحه‌ای برای پیش‌نمایش انتخاب نشده است.")
    selected_positions = {index: position
                          for position, index in enumerate(selected_indices)}
    outline: list[tuple[int, str]] = []
    for page in (session.plan.pages[index] for index in selected_indices):
        if page.kind == "index":
            section = next((s["title"] for s in session.plan.sections
                            if s["key"] == page.section), "فهرست")
            outline.append((selected_positions[page.index], "فهرست " + section))
        elif page.kind == "products" and page.blocks:
            block = next((b for b in session.plan.blocks if b.bid == page.blocks[0]), None)
            if block:
                outline.append((selected_positions[page.index], block.title))
    with tempfile.TemporaryDirectory(prefix="catalog-studio-") as temp_dir:
        html = _render_html(session, theme, temp_dir, page_indices=selected_indices
                            if page_indices is not None else None)
        from .pdf_tools import render_pdf
        def preflight(page):
            if layout_cb:
                layout_cb(page)
            return _dom_overflow(page)
        result = render_pdf(
            html, out_path,
            outline=[(0, title, index) for index, title in outline],
            title=theme.name,
            preflight_cb=preflight,
            progress_cb=progress_cb,
            expected_pages=len(selected_indices),
            browser_session=browser_session,
        )
    warnings.extend(result["warnings"])
    if result["page_count"] != len(selected_indices):
        warnings.append(
            f"تعداد صفحه‌ی PDF ({result['page_count']}) با تعداد انتخابی "
            f"({len(selected_indices)}) برابر نیست.")
    return warnings, outline
