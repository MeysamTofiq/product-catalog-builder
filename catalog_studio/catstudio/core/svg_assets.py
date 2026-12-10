"""Bounded, static SVG import. Assets are immutable and content addressed."""

from __future__ import annotations

import base64
import hashlib
import io
import math
from pathlib import Path
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass

from PIL import Image

MAX_BYTES = 2 * 1024 * 1024
MAX_NODES = 5000
MAX_PATH_CHARS = 500000
MAX_DEPTH = 64
MAX_IMAGE_PIXELS = 16000000
TAGS = set("svg g defs path rect circle ellipse line polyline polygon linearGradient radialGradient stop clipPath use image title desc".split())
ATTRS = set("id width height viewBox preserveAspectRatio x y x1 y1 x2 y2 cx cy r rx ry d points transform fill fill-opacity fill-rule stroke stroke-width stroke-opacity stroke-linecap stroke-linejoin stroke-miterlimit stroke-dasharray stroke-dashoffset opacity clip-path clip-rule gradientUnits gradientTransform spreadMethod offset stop-color stop-opacity fx fy fr href style version".split())
STYLE = set("fill fill-opacity fill-rule stroke stroke-width stroke-opacity stroke-linecap stroke-linejoin stroke-miterlimit stroke-dasharray stroke-dashoffset opacity clip-path clip-rule stop-color stop-opacity".split())


@dataclass(frozen=True)
class SvgInfo:
    data: bytes
    width: float
    height: float
    nodes: int
    images: int

    @property
    def report(self):
        return (f"SVG معتبر: {self.width:.2f} × {self.height:.2f} mm؛ "
                f"{self.nodes} گره؛ {self.images} تصویر جاسازی‌شده؛ {len(self.data)} بایت")


def _length(raw):
    match = re.fullmatch(r"\s*(\d+(?:\.\d+)?|\.\d+)\s*(mm|cm|in|pt|pc|px)?\s*", raw or "")
    if not match:
        return None
    value = float(match[1]) * {"mm": 1, "cm": 10, "in": 25.4,
                               "pt": 25.4/72, "pc": 25.4/6, "px": 25.4/96, None: 25.4/96}[match[2]]
    return value if math.isfinite(value) and 0 < value <= 10000 else None


def inspect_svg(path):
    path = Path(path)
    if path.stat().st_size > MAX_BYTES:
        raise ValueError(f"{path.name}: حجم SVG بیشتر از ۲ MiB است.")
    data = path.read_bytes()
    try:
        text = data.decode("utf-8-sig")
        if re.search(r"<!DOCTYPE|<!ENTITY|<\?xml-stylesheet|\x00", text, re.I):
            raise ValueError("DTD، موجودیت و stylesheet خارجی مجاز نیست.")
        root = ET.fromstring(text)
        if root.tag != "{http://www.w3.org/2000/svg}svg":
            raise ValueError("ریشه باید svg با فضای نام استاندارد باشد.")
        nodes = list(root.iter())
        if len(nodes) > MAX_NODES:
            raise ValueError("بیش از ۵۰۰۰ گره در SVG وجود دارد.")
        stack = [(root, 0)]
        while stack:
            node, depth = stack.pop()
            if depth > MAX_DEPTH:
                raise ValueError("عمق SVG بیش از ۶۴ است.")
            stack.extend((child, depth+1) for child in node)
        ids, refs, images, complexity = set(), [], 0, 0
        for node in nodes:
            tag = node.tag.removeprefix("{http://www.w3.org/2000/svg}")
            if tag not in TAGS:
                raise ValueError(f"عنصر {tag} پشتیبانی نمی‌شود؛ متن را به مسیر تبدیل و افکت را ساده کنید.")
            if node.get("id"):
                if node.get("id") in ids:
                    raise ValueError("شناسه‌ی داخلی SVG تکراری است.")
                ids.add(node.get("id"))
            for attr, value in node.attrib.items():
                attr = attr.removeprefix("{http://www.w3.org/1999/xlink}")
                if attr not in ATTRS:
                    raise ValueError(f"ویژگی {attr} پشتیبانی نمی‌شود.")
                if attr in ("d", "points"):
                    complexity += len(value)
                if attr == "style":
                    for declaration in value.split(";"):
                        if declaration.strip() and declaration.split(":", 1)[0].strip() not in STYLE:
                            raise ValueError("ویژگی style خارج از فهرست ایستا است.")
                if "\\" in value or "@" in value or re.search(r"expression|javascript:|https?://|file:|/\*", value, re.I):
                    raise ValueError("منبع بیرونی یا CSS اجرایی مجاز نیست.")
                urls = re.findall(r"url\(\s*['\"]?#([^)'\"\s]+)['\"]?\s*\)", value, re.I)
                refs.extend(urls)
                if len(re.findall(r"url\s*\(", value, re.I)) != len(urls):
                    raise ValueError("فقط ارجاع داخلی url(#id) مجاز است.")
                if attr == "href":
                    if value.startswith("#") and tag in ("use", "linearGradient", "radialGradient"):
                        refs.append(value[1:])
                    elif tag == "image":
                        match = re.fullmatch(r"data:image/(png|jpeg);base64,([A-Za-z0-9+/=\s]+)", value)
                        if not match:
                            raise ValueError("تصویر باید PNG/JPEG جاسازی‌شده باشد.")
                        raw = base64.b64decode(re.sub(r"\s", "", match[2]), validate=True)
                        with Image.open(io.BytesIO(raw)) as image:
                            if image.format not in ("PNG", "JPEG") or image.width*image.height > MAX_IMAGE_PIXELS:
                                raise ValueError("نوع یا ابعاد تصویر جاسازی‌شده مجاز نیست.")
                            image.verify()
                        images += 1
                    else:
                        raise ValueError("ارجاع بیرونی مجاز نیست.")
        if complexity > MAX_PATH_CHARS:
            raise ValueError("مجموع طول مسیرها بیش از ۵۰۰٬۰۰۰ نویسه است.")
        if any(ref not in ids for ref in refs):
            raise ValueError("ارجاع داخلی SVG شکسته است.")
        # Reject recursive use/gradient/clip references before a browser expands them.
        graph = {}
        for node in nodes:
            if node.get("id"):
                graph[node.get("id")] = []
                for child in node.iter():
                    for attr, value in child.attrib.items():
                        graph[node.get("id")].extend(re.findall(r"url\(['\"]?#([^)'\"\s]+)", value))
                        if attr.endswith("href") and value.startswith("#"):
                            graph[node.get("id")].append(value[1:])
        visits = 0
        def visit(identifier, trail):
            nonlocal visits
            visits += 1
            if visits > 50000:
                raise ValueError("پیچیدگی ارجاع‌های SVG بیش از حد است.")
            if identifier in trail or len(trail) > MAX_DEPTH:
                raise ValueError("ارجاع بازگشتی SVG مجاز نیست.")
            for target in graph.get(identifier, ()):
                visit(target, trail | {identifier})
        for identifier in graph:
            visit(identifier, set())
        width, height = _length(root.get("width")), _length(root.get("height"))
        viewbox = root.get("viewBox", "").replace(",", " ").split()
        if len(viewbox) == 4:
            vx, vy, vw, vh = map(float, viewbox)
            if not all(math.isfinite(v) for v in (vx, vy, vw, vh)) or vw <= 0 or vh <= 0:
                raise ValueError("viewBox نامعتبر است.")
            if width is None and height is None:
                width, height = 40.0, 40.0*vh/vw
            elif width is None:
                width = height*vw/vh
            elif height is None:
                height = width*vh/vw
        if width is None or height is None or not 0 < width <= 10000 or not 0 < height <= 10000:
            raise ValueError("ابعاد قابل تشخیص نیست؛ width/height یا viewBox معتبر لازم است.")
        return SvgInfo(data, width, height, len(nodes), images)
    except (ET.ParseError, UnicodeError, ValueError, OSError) as exc:
        raise ValueError(f"{path.name}: {exc}") from exc


def asset_path(folder, relative):
    root = Path(folder).resolve()
    if not isinstance(relative, str) or "\\" in relative or ":" in relative:
        raise ValueError("مسیر دارایی باید نسبی و داخل تم باشد.")
    path = (root / relative).resolve()
    if not relative.startswith("assets/") or not path.is_relative_to(root) or not path.is_file():
        raise ValueError(f"دارایی داخل تم پیدا نشد یا مسیر نامعتبر است: {relative}")
    return path


def import_svg(folder, info):
    relative = "assets/svg/" + hashlib.sha256(info.data).hexdigest() + ".svg"
    target = Path(folder) / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        target.write_bytes(info.data)
    return relative


def inline_svg(info, identifier, unique, fit="contain"):
    """Embed validated vectors without Chromium's replaced-image pixel snapping."""
    root = ET.fromstring(info.data.decode("utf-8-sig"))
    for node in root.iter():
        node.tag = node.tag.removeprefix("{http://www.w3.org/2000/svg}")
        for attr, value in list(node.attrib.items()):
            name = attr.removeprefix("{http://www.w3.org/1999/xlink}")
            if name == "id":
                value = unique+value
            elif name == "href" and value.startswith("#"):
                value = "#"+unique+value[1:]
            else:
                value = re.sub(r"url\(\s*['\"]?#([^)'\"\s]+)['\"]?\s*\)",
                               lambda match:"url(#"+unique+match[1]+")", value, flags=re.I)
            if name != attr:
                del node.attrib[attr]
            node.set(name,value)
    if not root.get("viewBox"):
        root.set("viewBox",f"0 0 {info.width*96/25.4:g} {info.height*96/25.4:g}")
    root.set("xmlns","http://www.w3.org/2000/svg")
    root.set("preserveAspectRatio","xMidYMid slice" if fit=="cover" else "xMidYMid meet")
    # Keep the artwork's own root transform/opacity separate from layer edits.
    root.set("style",root.get("style","").rstrip(";")+";width:100%;height:100%;display:block")
    wrapper = ET.Element("div",{"data-part":identifier,"data-layer-decoration":"true"})
    wrapper.append(root)
    return ET.tostring(wrapper,encoding="unicode")
