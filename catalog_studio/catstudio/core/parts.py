"""Declared template parts, generated controls and bounded layout values."""

from __future__ import annotations

import math
import re

SCOPES = {"cards": ["products"], "section": ["products"],
          **{kind: [kind] for kind in ("cover", "products", "index", "back", "static")}}
LABELS = {"x": "مکان افقی", "y": "مکان عمودی", "w": "عرض", "h": "ارتفاع",
          "font-size": "اندازه نوشته", "line-height": "ارتفاع خط",
          "align": "تراز نوشته", "pad-top": "فاصله داخلی بالا",
          "pad-bottom": "فاصله داخلی پایین", "rotation": "چرخش", "opacity": "شفافیت"}
TEXT_FIELDS = ("font-size", "line-height", "align", "pad-top", "pad-bottom")


def fields(part):
    return (("x", "y", "w", "h") + (TEXT_FIELDS if part["type"] == "text" else ())
            + (("rotation", "opacity") if part.get("layer_id") else ()))


def key(part_id, field):
    return f"{part_id}-{field}" if part_id.startswith("layer-") else f"part-{part_id}-{field}"


def limits(part, field):
    if field == "rotation":
        return -360, 360
    if field == "opacity":
        return 0, 1
    constraints = part.get("constraints", {})
    minimum = constraints.get("min", {}).get(field, 0.5 if field in ("w", "h", "font-size", "line-height") else 0)
    maximum = constraints.get("max", {}).get(field, 1000)
    return float(minimum), float(maximum)


def control_definitions(parts):
    result = []
    for part in parts:
        for field in fields(part):
            low, high = limits(part, field)
            result.append({"id": key(part["id"], field), "name": LABELS[field],
                           "type": "choice" if field == "align" else "number",
                           "default": part["defaults"][field], "group": part["name"],
                           "help": f"{LABELS[field]} بخش {part['name']}؛ نسبت به ظرف خودش",
                            "affects": part.get("affects",SCOPES[part["page"]]), "min": low, "max": high,
                            "step": 0.5, "unit": "deg" if field == "rotation" else "" if field == "opacity" else "mm",
                            "options": ["right", "center", "left"] if part.get("layer_id") else ["راست", "وسط", "چپ"],
                           "part": part["id"], "field": field})
    return result


def validate_parts(parts):
    if not isinstance(parts, list):
        raise ValueError("parts باید فهرست باشد.")
    seen = set()
    for part in parts:
        if not isinstance(part, dict) or not re.fullmatch(r"[a-z][a-z0-9-]*", str(part.get("id", ""))):
            raise ValueError("شناسه‌ی بخش نامعتبر است.")
        pid = part["id"]
        if pid in seen:
            raise ValueError(f"شناسه‌ی بخش تکراری است: {pid}")
        seen.add(pid)
        if (not isinstance(part.get("name"), str) or not part["name"].strip()
                or part.get("type") not in ("text", "image", "shape")):
            raise ValueError(f"نام یا نوع بخش {pid} نامعتبر است.")
        if part.get("page") not in SCOPES:
            raise ValueError(f"صفحه‌ی بخش {pid} نامعتبر است.")
        constraints = part.get("constraints", {})
        if not isinstance(part.get("defaults"), dict):
            raise ValueError(f"پیش‌فرض‌های بخش {pid} باید نگاشت باشد.")
        if not isinstance(constraints, dict) or constraints.get("locked_axis", "") not in ("", "x", "y", "both"):
            raise ValueError(f"قید محور بخش {pid} نامعتبر است.")
        if not isinstance(constraints.get("resizable", True), bool):
            raise ValueError(f"قید تغییر اندازه‌ی بخش {pid} نامعتبر است.")
        if (isinstance(part.get("lines", 2), bool) or not isinstance(part.get("lines", 2), int)
                or not 1 <= part.get("lines", 2) <= 100):
            raise ValueError(f"تعداد سطر بخش {pid} نامعتبر است.")
        for bound in ("min", "max"):
            if not isinstance(constraints.get(bound, {}), dict):
                raise ValueError(f"قید {bound} بخش {pid} نامعتبر است.")
            for field, value in constraints.get(bound, {}).items():
                if (field not in fields(part) or field == "align" or isinstance(value, bool)
                        or not isinstance(value, (int, float)) or not math.isfinite(value)):
                    raise ValueError(f"قید {pid}.{field} نامعتبر است.")
        for field in fields(part):
            value = part.get("defaults", {}).get(field)
            if field == "align":
                if value not in ("راست", "وسط", "چپ"):
                    raise ValueError(f"تراز بخش {pid} نامعتبر است.")
            else:
                low, high = limits(part, field)
                if low > high or (field in ("w", "h", "font-size", "line-height") and low <= 0):
                    raise ValueError(f"بازه‌ی بخش {pid}.{field} نامعتبر است.")
                if (isinstance(value, bool) or not isinstance(value, (int, float))
                        or not math.isfinite(value) or not low <= value <= high):
                    raise ValueError(f"پیش‌فرض/قید {pid}.{field} نامعتبر است.")


def validate_values(parts, values):
    if not isinstance(values, dict):
        raise ValueError("values باید نگاشت مقادیر باشد.")
    for definition in control_definitions(parts):
        value = values.get(definition["id"], definition["default"])
        if definition["type"] == "choice":
            valid = value in definition["options"]
        else:
            valid = (isinstance(value, (int, float)) and not isinstance(value, bool)
                     and math.isfinite(value) and definition["min"] <= value <= definition["max"])
        if not valid:
            raise ValueError(f"مقدار بخش نامعتبر است: {definition['id']}")


def stylesheet(parts):
    """Generate declarative styles; validation also requires explicit template variables."""
    rules = []
    for part in parts:
        pid = part["id"]
        props = [f"{css}:var(--{key(pid, field)})" for css, field in
                 (("left", "x"), ("top", "y"), ("width", "w"), ("height", "h"))]
        props.extend(("position:absolute", "box-sizing:border-box", "overflow:hidden", "margin:0"))
        if part["type"] == "text":
            props.extend(f"{('text-align' if field=='align' else 'padding-top' if field=='pad-top' else 'padding-bottom' if field=='pad-bottom' else field)}:var(--{key(pid, field)})" for field in TEXT_FIELDS)
            props.extend(("display:-webkit-box", "-webkit-box-orient:vertical",
                          f"-webkit-line-clamp:{int(part.get('lines', 2))}", "text-overflow:ellipsis"))
        elif part["type"] == "image":
            props.append("object-fit:contain")
        rules.append(f'[data-part="{pid}"]' + "{" + ";".join(props) + "}")
    return "\n".join(rules)


def effective_values(theme):
    values = dict(theme.controls)
    aliases = {"name": "name_size", "price": "price_size", "header": "header_size",
               "footer": "footer_size", "page-number": "footer_size"}
    for part in theme.editor_parts:
        if part.get("layer_id"):
            continue
        pid = part["id"]
        alias = part.get("layer_id", pid)
        if alias in aliases and part["type"] == "text":
            legacy = aliases[alias]
            old = next((definition["default"] for definition in theme.control_defs
                        if definition["id"] == legacy), theme.v(legacy))
            if old != theme.v(legacy):
                for field, factor in (("font-size", 1), ("line-height", 1.3)):
                    cid = key(pid, field)
                    if values.get(cid) == part["defaults"][field]:
                        values[cid] = theme.num(legacy) * factor
        if (pid == "header" and part["type"] == "text" and "header_align" in theme.controls
                and theme.v("header_align") != "وسط"):
            cid = key(pid, "align")
            if values.get(cid) == part["defaults"]["align"]:
                values[cid] = "راست" if theme.v("header_align") == "راست" else "وسط"
        if alias == "image" and "img_pad" in theme.controls and theme.num("img_pad") != 1.5:
            cid = key(pid, "x")
            if values.get(cid) == part["defaults"]["x"]:
                values[cid] = theme.num("img_pad")
    return values
