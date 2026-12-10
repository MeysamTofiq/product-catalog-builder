"""Bounded declarative theme packages; publish only a fully validated new copy."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import stat
import tempfile
import uuid
import zipfile

from PIL import Image

from .svg_assets import inspect_svg, asset_path

MAX_FILES = 512
MAX_TOTAL_BYTES = 64 * 1024 * 1024
MAX_FILE_BYTES = 16 * 1024 * 1024
MAX_MANIFEST_BYTES = 1024 * 1024
MAX_ARCHIVE_BYTES = 32 * 1024 * 1024
SCHEMA = Path(__file__).resolve().parents[1] / "schemas/theme-v2.schema.json"


def validate_manifest(data):
    from jsonschema import Draft202012Validator
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    errors = sorted(Draft202012Validator(schema).iter_errors(data),
                    key=lambda error: "/".join(map(str, error.absolute_path)))
    if errors:
        error = errors[0]
        location = "/".join(map(str, error.absolute_path)) or "theme.json"
        raise ValueError(f"قرارداد بسته در {location} نامعتبر است: {error.message}")
    from .theme_engine import default_controls
    supported = {control.id: control for control in default_controls()}
    for control in data["controls"]:
        expected = supported.get(control["id"])
        if expected and control["type"] != expected.type:
            raise ValueError(f"نوع کنترل {control['id']} باید {expected.type} باشد.")
        candidates = [control["default"]]
        if control["id"] in data.get("values", {}):
            candidates.append(data["values"][control["id"]])
        for value in candidates:
            kind = expected.type if expected else control["type"]
            choices = expected.choices if expected else control.get("options", [])
            minimum = expected.minimum if expected else control.get("min", 0)
            maximum = expected.maximum if expected else control.get("max", 1)
            if ((kind == "color" and not re.fullmatch(r"#[0-9A-Fa-f]{6}", str(value)))
                    or (kind == "bool" and not isinstance(value, bool))
                    or (kind in ("number", "integer") and (isinstance(value, bool) or not isinstance(value, (int, float))
                        or not math.isfinite(value) or not minimum <= value <= maximum
                        or (kind == "integer" and int(value) != value)))
                    or (kind in ("choice",) and value not in choices)
                    or (kind in ("text", "font", "image") and not isinstance(value, str))):
                raise ValueError(f"مقدار کنترل {control['id']} نامعتبر یا خارج از بازه‌ی استاندارد است.")
        if expected and expected.type == "choice" and control.get("options", expected.choices) != expected.choices:
            raise ValueError(f"گزینه‌های کنترل {control['id']} باید مطابق گزینه‌های استاندارد باشند.")


def _relative(raw):
    if (not isinstance(raw, str) or not raw or "\\" in raw or ":" in raw
            or raw.startswith("/") or len(raw) > 240):
        raise ValueError(f"مسیر بسته نامعتبر است: {raw}")
    parts = raw.rstrip("/").split("/")
    for part in parts:
        if (part in ("", ".", "..") or part.rstrip(" .") != part
                or re.search(r'[<>"|?*\x00-\x1f]', part)
                or part.split(".")[0].upper() in {"CON", "PRN", "AUX", "NUL", *[f"{p}{i}" for p in ("COM", "LPT") for i in range(1, 10)]}):
            raise ValueError(f"مسیر بسته نامعتبر است: {raw}")
    return PurePosixPath(*parts).as_posix()


def _allowed(relative):
    if relative in ("theme.json", "preview.png", "README.md", "LICENSE.txt"):
        return True
    path = PurePosixPath(relative)
    return (len(path.parts) >= 3 and
            ((path.parts[:2] == ("assets", "svg") and path.suffix.lower() == ".svg")
             or (path.parts[:2] == ("assets", "images") and path.suffix.lower() in (".png", ".jpg", ".jpeg"))))


def _check_entries(entries):
    seen, total = set(), 0
    if len(entries) > MAX_FILES:
        raise ValueError("بسته بیش از ۵۱۲ فایل/پوشه دارد.")
    for relative, size, directory in entries:
        name = _relative(relative)
        if name.casefold() in seen:
            raise ValueError(f"مسیر تکراری در بسته: {name}")
        seen.add(name.casefold())
        limit = MAX_MANIFEST_BYTES if name == "theme.json" else MAX_FILE_BYTES
        if size < 0 or size > limit:
            raise ValueError(f"حجم فایل بسته بیش از سقف مجاز است: {name}")
        total += size
        if total > MAX_TOTAL_BYTES:
            raise ValueError("حجم بازشده‌ی بسته بیش از ۶۴ MiB است.")
        if not directory and not _allowed(name):
            raise ValueError(f"فایل بسته پشتیبانی نمی‌شود: {name}")


def _copy_folder(source, staging):
    entries, files = [], []
    for root, dirs, names in os.walk(source, followlinks=False):
        for name in dirs + names:
            path = Path(root) / name
            if path.is_symlink() or path.is_junction() or not (path.is_file() or path.is_dir()):
                raise ValueError(f"پیوند یا فایل ویژه در بسته مجاز نیست: {name}")
            relative = path.relative_to(source).as_posix()
            directory = path.is_dir()
            entries.append((relative, 0 if directory else path.stat().st_size, directory))
            if len(entries) > MAX_FILES:
                raise ValueError("بسته بیش از ۵۱۲ فایل/پوشه دارد.")
            if not directory:
                files.append((path, relative))
    _check_entries(entries)
    for path, relative in files:
        target = staging / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        with path.open("rb") as stream, target.open("xb") as output:
            _copy_stream(stream, output, path.stat().st_size)


def _copy_stream(source, target, expected):
    copied = 0
    while block := source.read(64 * 1024):
        copied += len(block)
        if copied > min(expected, MAX_FILE_BYTES):
            raise ValueError("اندازه‌ی واقعی فایل بسته با فهرست آن سازگار نیست.")
        target.write(block)
    if copied != expected:
        raise ValueError("فایل بسته ناقص است.")


def _unpack(source, staging):
    if source.suffix.lower() != ".tkt" or source.stat().st_size > MAX_ARCHIVE_BYTES:
        raise ValueError("بسته باید .tkt و حداکثر ۳۲ MiB باشد.")
    with zipfile.ZipFile(source) as archive:
        infos = archive.infolist()
        entries = []
        for info in infos:
            mode = info.external_attr >> 16
            if ((stat.S_IFMT(mode) not in (0, stat.S_IFREG, stat.S_IFDIR))
                    or info.flag_bits & 1 or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)):
                raise ValueError(f"فایل ویژه، رمزدار یا فشرده‌سازی نامعتبر: {info.filename}")
            if info.file_size > max(1, info.compress_size) * 200:
                raise ValueError(f"نسبت فشرده‌سازی بیش از ۲۰۰ است: {info.filename}")
            entries.append((info.filename, info.file_size, info.is_dir()))
        _check_entries(entries)
        for info in infos:
            if info.is_dir():
                continue
            target = staging / _relative(info.filename)
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as stream, target.open("xb") as output:
                _copy_stream(stream, output, info.file_size)


def _inspect_files(folder):
    for path in sorted(folder.rglob("*")):
        if not path.is_file():
            continue
        try:
            if path.suffix.lower() == ".svg":
                inspect_svg(path)
            elif path.suffix.lower() in (".png", ".jpg", ".jpeg"):
                with Image.open(path) as image:
                    expected = "PNG" if path.suffix.lower() == ".png" else "JPEG"
                    if image.format != expected or image.width * image.height > 16_000_000:
                        raise ValueError("نوع تصویر با پسوند سازگار نیست یا بیش از ۱۶ میلیون پیکسل دارد.")
                    image.verify()
        except (OSError, ValueError, Image.DecompressionBombError) as exc:
            raise ValueError(f"{path.relative_to(folder).as_posix()}: {exc}") from exc


def _validate_package(folder):
    manifest = folder / "theme.json"
    if not manifest.is_file():
        raise ValueError("theme.json باید در ریشه‌ی بسته باشد.")
    try:
        data = json.loads(manifest.read_text(encoding="utf-8-sig"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"خواندن theme.json ناموفق بود: {exc}") from exc
    validate_manifest(data)
    if data.get("preview") and not (folder / data["preview"]).is_file():
        raise ValueError("تصویر preview.png اعلام‌شده در بسته پیدا نشد.")
    # Definitions must also remain usable after resetting current values.
    from .layers import validate_design
    validate_design(data["design"], {}, str(folder))
    _inspect_files(folder)
    for metadata in (data.get("brand", {}), data.get("meta", {})):
        if metadata.get("logo"):
            asset_path(folder, metadata["logo"])
    from .theme_engine import load_theme
    theme, warnings = load_theme(str(folder))
    if warnings:
        raise ValueError("؛ ".join(warnings))
    return theme


def import_theme_package(source, destination):
    """Import a folder or root-level .tkt into a unique, atomically published folder."""
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if not source.exists():
        raise ValueError("پوشه یا بسته‌ی تم پیدا نشد.")
    if source.is_dir() and destination.is_relative_to(source):
        raise ValueError("گالری مقصد نباید داخل پوشه‌ی ورودی باشد.")
    destination.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".theme-import-", dir=destination) as temporary:
        staging = Path(temporary) / "theme"
        staging.mkdir()
        try:
            if source.is_dir():
                _copy_folder(source, staging)
            else:
                _unpack(source, staging)
            theme = _validate_package(staging)
            from .theme_engine import _atomic_json, load_theme
            data = json.loads((staging / "theme.json").read_text(encoding="utf-8-sig"))
            identifier = "import-" + uuid.uuid4().hex
            data["id"] = identifier
            _atomic_json(str(staging), data)
            target = destination / identifier
            # os.rename fails for an existing directory on Windows; the random
            # id also prevents imported metadata from choosing a destination.
            if target.exists():
                raise ValueError("شناسه‌ی تازه با تم موجود تداخل دارد؛ ورود را تکرار کنید.")
            theme, warnings = load_theme(str(staging))
            os.rename(staging, target)
            theme.folder = str(target)
            return theme, warnings
        except (zipfile.BadZipFile, RuntimeError, UnicodeError, OSError) as exc:
            raise ValueError(f"ورود بسته‌ی تم ناموفق بود: {exc}") from exc


def export_theme_package(folder, target):
    """Create a portable archive without replacing an existing output file."""
    folder, target = Path(folder).resolve(), Path(target).absolute()
    if target.suffix.lower() != ".tkt":
        raise ValueError("پسوند خروجی بسته باید .tkt باشد.")
    with tempfile.TemporaryDirectory(prefix="cs-theme-export-") as temporary:
        staging = Path(temporary)
        _copy_folder(folder, staging)
        _validate_package(staging)
        with zipfile.ZipFile(target, "x", compression=zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(staging.rglob("*")):
                if path.is_file():
                    archive.write(path, path.relative_to(staging).as_posix())
