"""Versioned card-layer definitions and adapter to the existing part canvas."""

from __future__ import annotations

import copy
import math
import re
import uuid
import hashlib
from pathlib import Path

from .parts import effective_values, key
from .svg_assets import asset_path, inspect_svg

COMMON = {"rotation": 0, "opacity": 1, "visible": True, "locked": False, "keep_ratio": True,
          "allow_overlap": False, "anchor": {"x": "left", "y": "top"}, "fit": "contain"}
NUMERIC_FIELDS = {"x", "y", "w", "h", "rotation", "opacity", "font-size", "line-height", "pad-top", "pad-bottom"}
SCOPE_LABELS = {"card": "کارت کالا", "section_header": "سرگروه", "page_header": "سربرگ صفحه",
                "page_footer": "پابرگ صفحه", "cover": "جلد", "back": "پشت جلد"}
PART_SCOPES = {"card": "cards", "section_header": "section", "page_header": "products",
               "page_footer": "products", "cover": "cover", "back": "back"}
BRAND_BINDINGS = {"brand.name", "brand.cover_title", "brand.cover_sub", "brand.footer", "brand.logo"}
BINDINGS = {"card": {"item.name", "item.code", "item.price", "item.image",
                      "item.extra.extra1", "item.extra.extra2", "item.extra.extra3"},
            "section_header": {"group.title", "group.image", "group.path"}}
for _scope in SCOPE_LABELS:
    BINDINGS.setdefault(_scope, set()).update(BRAND_BINDINGS)
    if _scope != "card":
        BINDINGS[_scope].update({"page.number", "page.total"})


def layout_layers(theme, scope="card"):
    return theme.design.get("layouts", {}).get(scope, {}).get("layers", [])


def all_layers(theme):
    return [layer for scope in theme.design.get("layouts", {}) for layer in layout_layers(theme, scope)]


def layer_scope(theme, layer):
    return next(scope for scope in theme.design["layouts"] if layer in layout_layers(theme, scope))


def content_kind(theme, layer):
    if layer["type"] == "svg":
        return "shape"
    if layer["type"] == "image" or (layer["type"] == "binding" and
            current(theme, layer, "binding") in ("item.image", "group.image", "brand.logo")):
        return "image"
    return "text"


def scope_size(geom, scope):
    width = geom.page_w - geom.margin_left - geom.margin_right
    return {"card": (geom.card_w, geom.card_h), "section_header": (width, geom.header_h),
            "page_header": (width, geom.page_header_h), "page_footer": (width, geom.page_footer_h),
            "cover": (geom.page_w, geom.page_h), "back": (geom.page_w, geom.page_h)}[scope]


def anchor_offset(theme, layer, geom):
    scope = layer_scope(theme, layer)
    reference = theme.design["layouts"][scope]["reference_size_mm"]
    width, height = scope_size(geom, scope)
    anchor = current(theme, layer, "anchor")
    return ((width-reference["w"])*{"left":0,"center":.5,"right":1}[anchor["x"]],
            (height-reference["h"])*{"top":0,"center":.5,"bottom":1}[anchor["y"]])


def import_image(folder, path):
    from PIL import Image
    source = Path(path)
    if source.stat().st_size > 16*1024*1024:
        raise ValueError("حجم تصویر محلی بیش از ۱۶ MiB است.")
    with Image.open(source) as image:
        if image.format not in ("PNG", "JPEG") or image.width*image.height > 16_000_000:
            raise ValueError("تصویر باید PNG/JPEG و حداکثر ۱۶ میلیون پیکسل باشد.")
        extension = ".png" if image.format == "PNG" else ".jpg"
        image.verify()
    data = source.read_bytes()
    relative = "assets/images/"+hashlib.sha256(data).hexdigest()+extension
    target = Path(folder)/relative
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        target.write_bytes(data)
    return relative


def layer_key(identifier, prop):
    return f"layer-{identifier}-{prop}"


def current(theme, layer, prop):
    return theme.controls.get(layer_key(layer["id"], prop),
                              layer.get("defaults", {}).get(prop, layer.get(prop, COMMON.get(prop))))


def card_layers(theme):
    return layout_layers(theme)


def ordered_layers(theme, scope="card"):
    layers = layout_layers(theme, scope)
    order = theme.controls.get(f"layout-{scope}-order", [layer["id"] for layer in layers])
    by_id = {layer["id"]: layer for layer in layers}
    return [by_id[identifier] for identifier in order]


def adapted_parts(theme):
    parts = []
    for scope in theme.design.get("layouts", {}):
        for layer in ordered_layers(theme, scope):
            kind = content_kind(theme, layer)
            defaults = {**COMMON, **{prop:layer[prop] for prop in COMMON if prop in layer}, **layer["defaults"]}
            parts.append({"id": "layer-"+layer["id"], "layer_id": layer["id"],
                          "name": current(theme, layer, "name"), "page": PART_SCOPES[scope], "scope": scope, "type": kind,
                          "role": layer.get("role", "decoration" if kind == "shape" else "content"),
                          "allow_overlap": current(theme, layer, "allow_overlap"),
                          "lines": current(theme, layer, "lines") or 2, "defaults": defaults,
                          "constraints": {"min": {"x": -1000, "y": -1000}, **layer.get("constraints", {})}})
            if scope in ("page_header","page_footer"):
                parts[-1]["affects"] = theme.controls.get(f"layout-{scope}-page_types",
                    theme.design["layouts"][scope].get("page_types",["products"]))
    return parts


def layer_values(theme):
    values = {}
    from .parts import fields
    for part in adapted_parts(theme):
        for prop in fields(part):
            values[key(part["id"], prop)] = part["defaults"][prop]
        for prop, default in COMMON.items():
            values[key(part["id"], prop)] = part["defaults"].get(prop, default)
    values.update(theme.controls)
    return values


def validate_design(design, values, folder):
    if design == {}:
        return
    if not isinstance(values, dict):
        raise ValueError("مقدارهای طراحی باید نگاشت باشند.")
    if not isinstance(design, dict) or isinstance(design.get("version"),bool) or design.get("version") != 1:
        raise ValueError("نسخه‌ی قرارداد طراحی پشتیبانی نمی‌شود.")
    layouts = design.get("layouts")
    if not isinstance(layouts, dict) or not layouts or set(layouts)-set(SCOPE_LABELS):
        raise ValueError("محدوده‌ی طراحی نامعتبر است؛ آغاز دسته‌بندی در زیرمرحله‌ی چهارم فعال می‌شود.")
    seen = set()
    for scope, layout in layouts.items():
        _validate_layout(scope, layout, values, folder, seen)
    known_props = {"x","y","w","h","rotation","opacity","visible","locked","keep_ratio", "name", "asset", "binding", "fit", "font-size", "line-height", "align", "pad-top", "pad-bottom", "color", "anchor", "allow_overlap", "text", "lines"}
    known_keys = {layer_key(identifier, prop) for identifier in seen for prop in known_props}
    known_keys.update(f"layout-{scope}-{prop}" for scope in layouts for prop in ("order", "page_types"))
    if any(k.startswith(("layer-","layout-")) and k not in known_keys for k in values):
        raise ValueError("کلید مقدار لایه ناشناخته است.")


def _validate_layout(scope, layout, values, folder, seen):
    if not isinstance(layout, dict):
        raise ValueError("تعریف طرح باید نگاشت باشد.")
    if layout.get("clip", "bounds") != "bounds":
        raise ValueError("برش محدوده باید bounds باشد.")
    targets = values.get(f"layout-{scope}-page_types", layout.get("page_types", ["products"]))
    if scope in ("page_header", "page_footer") and (not isinstance(targets, list) or not targets
            or any(kind not in ("cover", "back", "products", "index", "static") for kind in targets)
            or len(set(targets)) != len(targets)):
        raise ValueError("نوع صفحه‌های سربرگ/پابرگ نامعتبر است.")
    size = layout.get("reference_size_mm", {})
    if not isinstance(size, dict):
        raise ValueError("اندازه‌ی مرجع طرح باید نگاشت باشد.")
    if any(not isinstance(size.get(k), (int, float)) or isinstance(size.get(k), bool)
           or not math.isfinite(size[k]) or not 0 < size[k] <= 1000 for k in ("w", "h")):
        raise ValueError("اندازه‌ی مرجع طرح نامعتبر است.")
    layers = layout.get("layers")
    if not isinstance(layers, list) or len(layers) > 100:
        raise ValueError("فهرست لایه‌ها نامعتبر است یا بیش از ۱۰۰ لایه دارد.")
    local_ids = set()
    for layer in layers:
        if not isinstance(layer, dict) or not isinstance(layer.get("defaults"), dict):
            raise ValueError("تعریف و پیش‌فرض‌های لایه باید نگاشت باشند.")
        identifier = layer.get("id", "")
        if not isinstance(identifier, str) or not re.fullmatch(r"[a-z][a-z0-9-]*", identifier) or identifier in seen:
            raise ValueError("شناسه‌ی لایه نامعتبر یا تکراری است.")
        seen.add(identifier)
        local_ids.add(identifier)
        constraints = layer.get("constraints", {})
        if (not isinstance(constraints, dict) or constraints.get("locked_axis", "") not in ("", "x", "y", "both")
                or not isinstance(constraints.get("resizable", True), bool)):
            raise ValueError("قیدهای لایه نامعتبرند.")
        if any(not isinstance(constraints.get(bound, {}), dict) for bound in ("min", "max")):
            raise ValueError("کران قید لایه باید نگاشت باشد.")
        for bound in ("min", "max"):
            limits = constraints.get(bound, {})
            for prop, value in limits.items():
                if (prop not in NUMERIC_FIELDS or isinstance(value, bool) or not isinstance(value,(int,float))
                        or not math.isfinite(value)):
                    raise ValueError("کران قید لایه نامعتبر است.")
        for prop in set(constraints.get("min",{})) & set(constraints.get("max",{})):
            if constraints["min"][prop] > constraints["max"][prop]:
                raise ValueError("کمینه‌ی قید از بیشینه بزرگ‌تر است.")
        get = lambda prop: values.get(layer_key(identifier, prop), layer.get("defaults", {}).get(prop, layer.get(prop, COMMON.get(prop))))
        if not isinstance(get("name"), str) or not get("name").strip():
            raise ValueError("نام لایه لازم است.")
        if layer.get("type") not in ("svg", "binding", "text", "image"):
            raise ValueError("نوع لایه در این زیرمرحله پشتیبانی نمی‌شود.")
        if layer.get("role", "content") not in ("decoration", "content"):
            raise ValueError("نقش لایه نامعتبر است.")
        if (get("fit") or "contain") not in ("contain", "cover"):
            raise ValueError("روش قرارگیری لایه نامعتبر است.")
        if layer["type"] != "svg" and get("fit") != "contain":
            raise ValueError("تصویر و جایگاه داده با contain نمایش داده می‌شوند.")
        for prop in ("x", "y", "w", "h", "rotation", "opacity"):
            value = get(prop)
            if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value):
                raise ValueError(f"مقدار {identifier}.{prop} نامعتبر است.")
            low, high = ((.5, 1000) if prop in ("w", "h") else (0, 1) if prop == "opacity"
                         else (-360, 360) if prop == "rotation" else (-1000, 1000))
            if not low <= value <= high:
                raise ValueError(f"مقدار {identifier}.{prop} خارج از بازه است.")
            default = layer["defaults"].get(prop, COMMON.get(prop))
            if isinstance(default, bool) or not isinstance(default, (int, float)) or not math.isfinite(default) or not low <= default <= high:
                raise ValueError(f"پیش‌فرض {identifier}.{prop} نامعتبر است.")
        for prop in ("visible", "locked", "keep_ratio", "allow_overlap"):
            if not isinstance(get(prop), bool):
                raise ValueError(f"مقدار {prop} باید روشن/خاموش باشد.")
        for anchor in (layer.get("anchor", COMMON["anchor"]), get("anchor")):
            if (not isinstance(anchor, dict) or set(anchor) != {"x", "y"}
                    or anchor["x"] not in ("left", "center", "right")
                    or anchor["y"] not in ("top", "center", "bottom")):
                raise ValueError("اتصال لایه به لبه نامعتبر است.")
        if layer["type"] == "svg":
            inspect_svg(asset_path(folder, layer.get("asset")))
            inspect_svg(asset_path(folder, get("asset")))
        elif layer["type"] == "image":
            from PIL import Image
            for relative in (layer.get("asset"), get("asset")):
                path = asset_path(folder, relative)
                if Path(path).stat().st_size > 16*1024*1024:
                    raise ValueError("حجم تصویر بیش از سقف مجاز است.")
                with Image.open(path) as image:
                    if image.format not in ("PNG", "JPEG") or image.width*image.height > 16_000_000:
                        raise ValueError("نوع یا ابعاد تصویر محلی نامعتبر است.")
                    image.verify()
        elif layer["type"] == "binding" and (get("binding") not in BINDINGS[scope]
                or layer.get("binding") not in BINDINGS[scope]):
            raise ValueError("اتصال داده در این محدوده نامعتبر است.")
        if layer["type"] == "text" and (not isinstance(get("text"), str) or len(get("text")) > 10000):
            raise ValueError("متن ثابت نامعتبر است یا بیش از ۱۰۰۰۰ نویسه دارد.")
        is_text = layer["type"] == "text" or (layer["type"] == "binding" and get("binding") not in ("item.image", "group.image", "brand.logo"))
        if is_text:
            if get("align") not in ("left", "center", "right"):
                raise ValueError("تراز متن نامعتبر است.")
            for prop in ("font-size", "line-height", "pad-top", "pad-bottom"):
                value = get(prop)
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not (0 if prop.startswith("pad-") else .5) <= value <= 1000:
                    raise ValueError(f"ویژگی متنی {prop} نامعتبر است.")
            lines = 2 if get("lines") is None else get("lines")
            if isinstance(lines,bool) or not isinstance(lines,int) or not 1 <= lines <= 100:
                raise ValueError("تعداد سطر نامعتبر است.")
        if get("color") is not None and not re.fullmatch(r"#[0-9a-fA-F]{6}", str(get("color"))):
            raise ValueError("رنگ متن باید کد شش‌رقمی باشد.")
    order = values.get(f"layout-{scope}-order", [layer["id"] for layer in layers])
    if not isinstance(order, list) or any(not isinstance(identifier,str) for identifier in order) or len(order) != len(local_ids) or set(order) != local_ids:
        raise ValueError("ترتیب لایه‌های کارت ناقص یا تکراری است.")


def convert_card(theme, width, height):
    """Convert explicitly on a copy; preserve all effective legacy card geometry."""
    result = copy.deepcopy(theme)
    values = effective_values(theme)
    layers = []
    for part in theme.parts:
        if part["page"] != "cards":
            continue
        if part["id"] not in ("image", "name", "code", "price"):
            raise ValueError("تبدیل خودکار این بخش سفارشی پشتیبانی نمی‌شود.")
        defaults = {prop: values.get(key(part["id"], prop), val) for prop, val in part["defaults"].items()}
        if "align" in defaults:
            defaults["align"] = {"راست": "right", "چپ": "left", "وسط": "center"}[defaults["align"]]
        defaults.update(COMMON)
        defaults["keep_ratio"] = part["type"] != "text"
        defaults["locked"] = part["id"] in theme.locked_parts
        layers.append({"id": part["id"], "name": part["name"], "type": "binding", "role": "content",
                       "binding": "item."+part["id"], "fit": "contain", "defaults": defaults,
                       "lines": part.get("lines", 2), "constraints": copy.deepcopy(part.get("constraints", {}))})
    if not layers:
        raise ValueError("تم کارت قابل تبدیل ندارد.")
    result.parts = [part for part in result.parts if part["page"] != "cards"]
    result.controls = {cid: value for cid, value in result.controls.items()
                       if not any(cid.startswith("part-"+layer["id"]+"-") for layer in layers)}
    result.locked_parts = [pid for pid in result.locked_parts if pid not in {layer["id"] for layer in layers}]
    result.api = 2
    result.design = {"version": 1, "layouts": {"card": {"reference_size_mm": {"w": width, "h": height},
                                                        "clip": "bounds", "layers": layers}}}
    result.controls = layer_values(result)
    return result


def new_svg(info, asset, name, width, height):
    scale = min(1, width/info.width, height/info.height)
    if min(info.width*scale, info.height*scale) < .5:
        raise ValueError("نسبت SVG در کادر پیشنهادی به بُعد کمتر از ۰٫۵mm می‌رسد؛ کادر SVG را در ابزار طراحی اصلاح کنید.")
    return {"id": "svg-"+uuid.uuid4().hex[:12], "name": name, "type": "svg", "role": "decoration",
            "asset": asset, "fit": "contain", "anchor": {"x": "left", "y": "top"},
             "defaults": {"x": 0, "y": 0, "w": info.width*scale, "h": info.height*scale, **COMMON}}


def new_content(kind, name, width, height, *, binding="", text="", asset=""):
    image = kind == "image" or binding in ("item.image", "group.image", "brand.logo")
    defaults = {"x":0, "y":0, "w":min(width, 40), "h":min(height, 25 if image else 8),
                **copy.deepcopy(COMMON)}
    defaults["keep_ratio"] = image
    if not image:
        defaults.update({"font-size":2.8,"line-height":3.6,"align":"right","pad-top":0,"pad-bottom":0})
    layer = {"id":"content-"+uuid.uuid4().hex[:12],"name":name,"type":kind,
             "role":"content","defaults":defaults,"lines":2}
    if kind == "binding":
        layer["binding"] = binding
    elif kind == "text":
        layer["text"] = text
    else:
        layer["asset"] = asset
    return layer
