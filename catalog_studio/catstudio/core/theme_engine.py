# -*- coding: utf-8 -*-
"""Theme folder contract and loading for Catalog Studio."""

from __future__ import annotations

import json
import os
import re
import shutil
import copy
import tempfile
from dataclasses import dataclass, field
from typing import Any
from functools import lru_cache

from .parts import control_definitions, validate_parts, validate_values
from .layers import adapted_parts, layer_values, validate_design

CONTROLS_MAX = 25
T_COLOR = "color"
T_NUMBER = "number"
T_BOOL = "bool"
T_CHOICE = "choice"
T_TEXT = "text"
T_IMAGE = "image"
T_FONT = "font"
CONTROL_TYPES = {T_COLOR, T_NUMBER, T_BOOL, T_CHOICE, T_TEXT, T_IMAGE, T_FONT,
                 "integer"}
PAGE_TYPES = ("cover", "index", "products", "back", "static")
ENGINE_VARS = {
    "--page-w", "--page-h", "--card-w", "--card-h", "--gap-x", "--gap-y",
    "--margin-left", "--margin-right", "--margin-top", "--margin-bottom",
    "--header-h", "--cols", "--content-w", "--text-area", "--name-area",
    "--price-area", "--image-w", "--image-h",
}
GEOMETRY_VARS = {
    "--page-w", "--page-h", "--card-w", "--card-h", "--gap-x", "--gap-y",
}
REQUIRED_TEMPLATES = (
    "document.html", "cover.html", "index.html", "products.html", "back.html",
    "static.html", "partials/card.html", "partials/header.html",
)

G_COLORS = "رنگ‌ها"
G_CARD = "کارت"
G_TEXT = "متن"
G_DECO = "تزئین و سربرگ"


@dataclass
class Control:
    id: str
    label: str
    type: str
    value: Any
    group: str
    css: str
    minimum: float = 0.0
    maximum: float = 1.0
    step: float = 0.1
    unit: str = "mm"
    choices: list[str] = field(default_factory=list)
    help: str = ""
    affects: list[str] = field(default_factory=list)


def _c(cid, label, value, group, t=T_COLOR, *, affects=None, help_text="", **kw) -> Control:
    return Control(id=cid, label=label, type=t, value=value, group=group,
                   css="--" + cid, affects=list(affects or PAGE_TYPES),
                   help=help_text or label, **kw)


def default_controls() -> list[Control]:
    """Built-in soft-cards controls, each mapped to its CSS custom property."""
    return [
        _c("accent", "رنگ اصلی/تأکید", "#12839B", G_COLORS,
           affects=["cover", "index", "products", "back"]),
        _c("page_bg", "پس‌زمینه صفحه", "#F6F7F9", G_COLORS,
           affects=["cover", "index", "products", "back", "static"]),
        _c("header_bg", "زمینه سرگروه", "#12839B", G_COLORS,
           affects=["products"]),
        _c("header_text", "متن سرگروه", "#FFFFFF", G_COLORS,
           affects=["products"]),
        _c("card_bg", "زمینه کارت", "#FFFFFF", G_COLORS,
           affects=["products"]),
        _c("card_text", "متن کالا", "#25303B", G_COLORS,
           affects=["cover", "index", "products"]),
        _c("card_sub", "قیمت/زیرمتن", "#6B7686", G_TEXT,
           affects=["cover", "products", "back"]),
        _c("toc_text", "متن فهرست", "#25303B", G_COLORS,
           affects=["index"]),
        _c("footer_text", "متن پابرگ", "#8A94A4", G_COLORS,
           affects=["products"]),
        _c("card_radius", "گردی گوشه کارت", 2.5, G_CARD, T_NUMBER,
           affects=["products"],
           minimum=0, maximum=10, step=0.5),
        _c("card_border_w", "ضخامت قاب کارت", 0.3, G_CARD, T_NUMBER,
           affects=["products"],
           minimum=0, maximum=2, step=0.1),
        _c("card_border_color", "رنگ قاب کارت", "#DDE3EA", G_CARD,
           affects=["index", "products"]),
        _c("img_pad", "فاصله تصویر از قاب", 1.5, G_CARD, T_NUMBER,
           affects=["products"],
           minimum=0, maximum=6, step=0.5),
        _c("name_size", "اندازه نام کالا", 2.8, G_TEXT, T_NUMBER,
           affects=["index", "products"],
           minimum=1.5, maximum=6, step=0.1),
        _c("name_bold", "نام کالا پررنگ", True, G_TEXT, T_BOOL,
           affects=["products"]),
        _c("price_size", "اندازه قیمت", 2.6, G_TEXT, T_NUMBER,
           affects=["products"],
           minimum=1.5, maximum=6, step=0.1),
        _c("header_size", "اندازه متن سرگروه", 4.2, G_TEXT, T_NUMBER,
           affects=["cover", "index", "products", "back"],
           minimum=2, maximum=9, step=0.2),
        _c("footer_size", "اندازه پابرگ", 2.2, G_TEXT, T_NUMBER,
            affects=["products", "back"],
            minimum=1.5, maximum=4, step=0.1),
        _c("font_family", "فونت نوشته‌ها", "IRANSans", G_TEXT, T_CHOICE,
           affects=["cover", "index", "products", "back"],
           choices=["IRANSans", "Tahoma", "Segoe UI"],
           help_text="فونت محلی برای نوشته‌های چاپی"),
        _c("deco_line_w", "ضخامت خط تزئینی", 0.4, G_DECO, T_NUMBER,
           affects=["products"],
           minimum=0, maximum=2, step=0.1),
        _c("header_align", "چینش سرگروه", "وسط", G_DECO, T_CHOICE,
           affects=["products"],
           choices=["وسط", "راست", "کاشی"]),
    ]


@dataclass
class Theme:
    id: str
    name: str
    controls: dict[str, Any]
    meta: dict[str, Any] = field(default_factory=dict)
    folder: str = ""
    control_defs: list[dict[str, Any]] = field(default_factory=list)
    version: str = "1.0.0"
    api: int = 1
    description: str = ""
    parts: list[dict[str, Any]] = field(default_factory=list)
    layout_geometry: dict[str, Any] = field(default_factory=dict)
    locked_parts: list[str] = field(default_factory=list)
    design: dict[str, Any] = field(default_factory=dict)

    @property
    def editor_parts(self):
        layouts = self.design.get("layouts", {})
        footer_targets = self.controls.get("layout-page_footer-page_types",layouts.get("page_footer",{}).get("page_types",["products"]))
        legacy = [part for part in self.parts if not (
            (part["page"] == "cards" and "card" in layouts)
            or (part["page"] == "section" and "section_header" in layouts)
            or (part["page"] in ("cover", "back") and part["page"] in layouts)
            or (part["id"] in ("footer", "page-number") and "page_footer" in layouts and "products" in footer_targets))]
        return legacy + adapted_parts(self)

    def all_control_defs(self):
        return self.control_defs + control_definitions(self.editor_parts)

    def v(self, cid: str) -> Any:
        if cid not in self.controls and self.api == 2 and not os.path.exists(os.path.join(self.folder, "templates")):
            return builtin_controls().get(cid)
        return self.controls.get(cid)

    def color(self, cid: str) -> str:
        return str(self.v(cid) or "#000000")

    def num(self, cid: str) -> float:
        try:
            return float(self.v(cid) or 0)
        except (TypeError, ValueError):
            return 0.0

    def css_values(self) -> dict[str, str]:
        out = {}
        for key, value in self.controls.items():
            if key.startswith(("layer-", "layout-")):
                continue
            if key == "name_bold":
                value = "bold" if value else "normal"
            elif key == "header_align":
                value = {"وسط": "center", "راست": "start", "کاشی": "center"}.get(
                    value, "center")
            out["--" + key] = _css_value(value)
        return out


def _css_value(value: Any) -> str:
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (int, float)):
        return str(value)
    text = str(value).strip()
    if re.search(r"[;{}<>\x00-\x1f]", text) or "url(" in text.lower():
        raise ValueError(f"مقدار کنترل تم برای CSS امن نیست: {text[:40]}")
    return text


def builtin_controls() -> dict[str, Any]:
    return {c.id: c.value for c in default_controls()}


def _control_dict(control: Control) -> dict[str, Any]:
    return {
        "id": control.id, "name": control.label, "type": control.type,
        "default": control.value, "group": control.group, "help": control.help,
        "affects": control.affects, "min": control.minimum, "max": control.maximum,
        "step": control.step, "unit": control.unit, "options": control.choices,
    }


def _validate_css(css_path: str, folder: str, definitions: list[dict[str, Any]]) -> list[str]:
    warnings: list[str] = []
    if not os.path.isfile(css_path):
        raise ValueError("فایل assets/style.css در پوشه‌ی تم پیدا نشد.")
    with open(css_path, encoding="utf-8") as fh:
        css = fh.read()
    if re.search(r"\bblur\s*\(|backdrop-filter\s*:", css, re.IGNORECASE):
        warnings.append("CSS تم از blur یا backdrop-filter استفاده می‌کند؛ در چاپ پشتیبانی نمی‌شود.")
    if re.search(r"object-fit\s*:\s*(?!contain\b)[\w-]+", css, re.I):
        raise ValueError("تصاویر تم باید با object-fit: contain نمایش داده شوند.")
    if re.search(r"@import\b|https?://|javascript:", css, re.IGNORECASE):
        raise ValueError("CSS تم نباید منبع آنلاین یا @import داشته باشد.")
    known_vars = ENGINE_VARS | {"--" + str(c.get("id", "")) for c in definitions}
    for var_name in re.findall(r"var\(\s*(--[\w-]+)", css):
        if var_name not in known_vars:
            raise ValueError(f"متغیر CSS ناشناخته در تم: {var_name}")
    for path in re.findall(r"url\(\s*['\"]?([^)'\"]+)", css, re.IGNORECASE):
        if path.startswith(("data:", "#")):
            continue
        full = os.path.realpath(os.path.join(folder, "assets", path))
        if os.path.commonpath((os.path.realpath(folder), full)) != os.path.realpath(folder):
            raise ValueError(f"مسیر دارایی از پوشه‌ی تم بیرون می‌رود: {path}")
        if not os.path.isfile(full):
            raise ValueError(f"دارایی CSS پیدا نشد: {path}")
    return warnings


@lru_cache(maxsize=256)
def _template_names(source: str) -> frozenset[str]:
    from jinja2 import Environment, meta
    env = Environment(autoescape=True)
    ast = env.parse(source)
    env.from_string(source)
    return frozenset(meta.find_undeclared_variables(ast))


def _validate_templates(template_dir: str, definitions: list[dict[str, Any]]) -> None:
    try:
        from jinja2 import Environment, FileSystemLoader
    except ImportError as exc:
        raise ValueError("برای قالب‌های تم، Jinja2 باید نصب باشد.") from exc
    env = Environment(loader=FileSystemLoader(template_dir), autoescape=True)
    allowed = {
        "dir", "title", "page_w", "page_h", "brand", "nav", "pages",
        "controls", "theme_css", "engine_css", "page", "item", "block",
        "entry", "card", "section", "loop", "geom", "blocks", "entries", "parts_css",
    }
    known_vars = ENGINE_VARS | {"--" + str(c.get("id", "")) for c in definitions}
    used: set[str] = set()
    for filename in REQUIRED_TEMPLATES:
        source, _, _ = env.loader.get_source(env, filename)
        used.update(_template_names(source))
    unknown = sorted(used - allowed)
    if unknown:
        raise ValueError("متغیر قالب ناشناخته است: " + "، ".join(unknown))
    for root, _, files in os.walk(template_dir):
        for name in files:
            if not name.lower().endswith((".html", ".j2")):
                continue
            path = os.path.join(root, name)
            with open(path, encoding="utf-8") as fh:
                source = fh.read()
            if re.search(r"<\s*script\b|\bon[a-z]+\s*=|https?://", source, re.I):
                raise ValueError(f"قالب {name} دارای JavaScript یا منبع آنلاین است.")
            for var_name in re.findall(r"var\(\s*(--[\w-]+)", source):
                if var_name not in known_vars:
                    raise ValueError(f"متغیر CSS ناشناخته در قالب {name}: {var_name}")
            fit_pattern = (r"object-fit\s*:\s*(?!contain\b)(?!cover\b)[\w-]+"
                           if name == "static.html" else
                           r"object-fit\s*:\s*(?!contain\b)[\w-]+")
            if re.search(fit_pattern, source, re.I):
                raise ValueError(f"قالب {name} باید تصویرها را با object-fit: contain نمایش دهد.")


def validate_theme(folder: str) -> list[str]:
    """Validate required files and return user-facing warnings."""
    theme_file = os.path.join(folder, "theme.json")
    if not os.path.isfile(theme_file):
        raise ValueError("فایل theme.json در پوشه‌ی تم پیدا نشد.")
    try:
        with open(theme_file, encoding="utf-8-sig") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"خواندن theme.json ناموفق بود: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("ریشه‌ی theme.json باید نگاشت باشد.")
    declarative = data.get("api") == 2 and not os.path.exists(os.path.join(folder, "templates"))
    if declarative:
        from .theme_package import validate_manifest
        validate_manifest(data)
    template_dir = template_folder(folder, data.get("api", 1))
    missing = [name for name in REQUIRED_TEMPLATES
               if not os.path.isfile(os.path.join(template_dir, name))]
    if missing:
        raise ValueError("قالب‌های تم پیدا نشدند: " + "، ".join(missing))
    definitions = data.get("controls")
    if not isinstance(definitions, list):
        raise ValueError("فهرست کنترل‌ها در theme.json باید آرایه باشد.")
    if len(definitions) > CONTROLS_MAX:
        raise ValueError(f"تعداد کنترل‌های تم از سقف {CONTROLS_MAX} بیشتر است.")
    ids = [c.get("id") for c in definitions if isinstance(c, dict)]
    if len(ids) != len(definitions) or any(not isinstance(x, str) or not x for x in ids):
        raise ValueError("هر کنترل تم باید شناسه‌ی متنی داشته باشد.")
    if len(set(ids)) != len(ids):
        raise ValueError("شناسه‌ی کنترل در theme.json تکراری است.")
    values = data.get("values") or {}
    if data.get("api", 1) not in (1, 2):
        raise ValueError("نسخه‌ی API تم پشتیبانی نمی‌شود.")
    if data.get("design") and data.get("api", 1) != 2:
        raise ValueError("طرح لایه‌ای به API ۲ نیاز دارد.")
    validate_design(data.get("design", {}), values, folder)
    parts = data.get("parts", [])
    validate_parts(parts)
    generated = control_definitions(parts)
    generated_ids = {definition["id"] for definition in generated}
    if generated_ids.intersection(ids):
        raise ValueError("کنترل بخش نباید دوباره در controls تعریف شود.")
    validate_values(parts, values)
    layer_ids = {k for k in values if k.startswith(("layer-", "layout-"))} if data.get("design") else set()
    unknown = sorted(set(values) - set(ids) - generated_ids - layer_ids)
    warnings = [f"کنترل ناشناخته در تم: {key}" for key in unknown]
    for control in definitions:
        for field_name in ("name", "type", "default", "group", "help", "affects"):
            if field_name not in control:
                raise ValueError(f"مشخصه‌ی {field_name} برای کنترل {control['id']} موجود نیست.")
        if not isinstance(control["affects"], list) or any(
                p not in PAGE_TYPES for p in control["affects"]):
            raise ValueError(f"فهرست affects کنترل {control['id']} نامعتبر است.")
        if control["type"] not in CONTROL_TYPES:
            raise ValueError(f"نوع کنترل {control['id']} شناخته‌شده نیست: {control['type']}")
        if not re.fullmatch(r"[a-z][a-z0-9_-]*", control["id"]):
            raise ValueError(f"شناسه‌ی کنترل {control['id']} باید انگلیسی و مناسب CSS باشد.")
    preview = data.get("preview")
    if preview and not os.path.isfile(os.path.join(folder, preview)):
        warnings.append(f"تصویر پیش‌نمایش تم پیدا نشد: {preview}")
    if declarative:
        return warnings
    warnings.extend(_validate_css(os.path.join(folder, "assets", "style.css"),
                                  folder, definitions + generated))
    _validate_templates(template_dir, definitions + generated)
    sources = []
    for root, _dirs, filenames in os.walk(template_dir):
        for filename in filenames:
            if filename.endswith((".html", ".j2")):
                with open(os.path.join(root, filename), encoding="utf-8") as stream:
                    sources.append(stream.read())
    source = "\n".join(sources)
    with open(os.path.join(folder, "assets", "style.css"), encoding="utf-8") as stream:
        style_source = stream.read()
    generated_style = re.search(r"<style\b[^>]*>[\s\S]*?{{\s*parts_css\s*}}[\s\S]*?</style\s*>", source, re.I)
    for part in parts:
        pid = part["id"]
        if not re.search(r'data-part\s*=\s*[\'"]' + re.escape(pid) + r'[\'"]', source):
            raise ValueError(f"قالب بخش data-part={pid} پیدا نشد.")
        if not generated_style:
            from .parts import fields, key
            if any(not re.search(r"var\(\s*--"+re.escape(key(pid, field))+r"\s*[,)]", source+style_source)
                   for field in fields(part)):
                raise ValueError(f"متغیرهای مکان/اندازه‌ی بخش {pid} در قالب مصرف نشده‌اند.")
    return warnings


def template_folder(folder: str, api: int) -> str:
    custom = os.path.join(folder, "templates")
    if api == 2 and not os.path.exists(custom):
        return os.path.join(os.path.dirname(os.path.dirname(__file__)), "themes", "soft-cards", "templates")
    return custom


def load_theme(folder: str) -> tuple[Theme, list[str]]:
    warnings = validate_theme(folder)
    with open(os.path.join(folder, "theme.json"), encoding="utf-8-sig") as fh:
        data = json.load(fh)
    definitions = data["controls"]
    parts = data.get("parts", [])
    values = {control["id"]: control["default"]
              for control in definitions + control_definitions(parts)}
    values.update(data.get("values") or {})
    try:
        for cid, value in values.items():
            if cid.startswith(("layer-", "layout-")) and data.get("design"):
                continue
            _css_value(value)
    except ValueError as exc:
        raise ValueError(f"مقدار تم نامعتبر است: {exc}") from exc
    meta = dict(data.get("brand") or {})
    meta.update(data.get("meta") or {})
    theme = Theme(
        id=data.get("id") or os.path.basename(os.path.abspath(folder)),
        name=data.get("name") or os.path.basename(os.path.abspath(folder)),
        controls=values, meta=meta, folder=os.path.abspath(folder),
        control_defs=definitions, version=str(data.get("version", "1.0.0")),
        api=int(data.get("api", 1)), description=str(data.get("description", "")),
        parts=parts, layout_geometry=dict(data.get("layout_geometry") or {}),
        locked_parts=list(data.get("locked_parts") or []), design=data.get("design", {}))
    theme.controls = layer_values(theme)
    validate_values(theme.editor_parts, theme.controls)
    return theme, warnings


def save_theme(theme: Theme, folder: str) -> None:
    validate_design(theme.design, theme.controls, theme.folder)
    folder = os.path.abspath(folder)
    os.makedirs(folder, exist_ok=True)
    if theme.folder and os.path.isdir(theme.folder) and os.path.abspath(theme.folder) != folder:
        for name in ("templates", "assets"):
            src, dst = os.path.join(theme.folder, name), os.path.join(folder, name)
            if os.path.isdir(src):
                shutil.copytree(src, dst, dirs_exist_ok=True)
        preview = os.path.join(theme.folder, "preview.png")
        if os.path.isfile(preview):
            shutil.copy2(preview, os.path.join(folder, "preview.png"))
    definitions = copy.deepcopy(theme.control_defs if theme.api == 2 else
                                theme.control_defs or [_control_dict(c) for c in default_controls()])
    data = {
        "id": theme.id, "name": theme.name, "version": theme.version,
        "api": theme.api, "description": theme.description,
        "preview": "preview.png" if os.path.isfile(os.path.join(theme.folder, "preview.png")) else None,
        "controls": definitions,
        "values": theme.controls, "meta": theme.meta,
        "parts": theme.parts, "layout_geometry": theme.layout_geometry,
        "locked_parts": theme.locked_parts, "design": theme.design,
    }
    _atomic_json(folder, data)


def save_values(theme: Theme) -> None:
    """Persist current values atomically, preserving templates and declared defaults."""
    validate_values(theme.editor_parts, theme.controls)
    validate_design(theme.design, theme.controls, theme.folder)
    if os.environ.get("CATSTUDIO_NO_AUTOSAVE") == "1":
        return
    path = os.path.join(theme.folder, "theme.json")
    with open(path, encoding="utf-8-sig") as stream:
        data = json.load(stream)
    if (data.get("values") == theme.controls and data.get("layout_geometry", {}) == theme.layout_geometry
            and data.get("locked_parts", []) == theme.locked_parts
            and data.get("design", {}) == theme.design):
        return
    data["values"] = theme.controls
    data["layout_geometry"] = theme.layout_geometry
    data["locked_parts"] = theme.locked_parts
    data["design"] = theme.design
    data["api"] = theme.api
    data["parts"] = theme.parts
    _atomic_json(theme.folder, data)


def _atomic_json(folder, data):
    path = os.path.join(folder, "theme.json")
    fd, temporary = tempfile.mkstemp(prefix="values-", suffix=".json", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)


def _builtin_theme(theme_id: str) -> Theme:
    folder = os.path.join(os.path.dirname(os.path.dirname(__file__)), "themes", theme_id)
    if os.path.isfile(os.path.join(folder, "theme.json")):
        return load_theme(folder)[0]
    values = builtin_controls()
    return Theme(theme_id, theme_id, values, folder=folder,
                 control_defs=[_control_dict(c) for c in default_controls()])


def theme_soft_cards() -> Theme:
    return _builtin_theme("soft-cards")


def theme_rows() -> Theme:
    return _builtin_theme("rows")


def builtin_themes() -> list[Theme]:
    return [theme_soft_cards(), theme_rows()]
