# -*- coding: utf-8 -*-
"""
engine.packages — مدل «بسته‌ی تم» (فاز ۱ قرارداد تم و موتور).

بسته‌ی تم = پوشه یا فایل zip با پسوند .tkt شامل:
  theme.json    → هویت تم (شناسه، نام فارسی، ورژن، والد، توضیح)
  schema.json   → گروه‌ها و کلیدهای قابل تنظیم (منبع یکتای فرم تنظیمات)
  layout.json   → طرح صفحات کاتالوگ و نگاشت نوع صفحه → قالب jinja2
  templates/    → قالب‌های HTML (Jinja2)
  assets/       → css، تصاویر، فونت (همه‌چیز محلی؛ هیچ منبع آنلاینی مجاز نیست)
  sample_data.json → داده‌ی نمونه برای پیش‌نمایش سریع و استایل‌گاید

وراثت: theme.json.extends = شناسه‌ی والد؛ قالب‌ها و CSS فرزند جایگزین/مکمل والد می‌شوند.
"""
from __future__ import annotations

import json
import os
import shutil
import zipfile

from catalog_maker.utils import normalize_text

# API موتور: اگر ساختار context یا schema تغییر کند این عدد بالا می‌رود و
# بسته‌های قدیمی هنگام بارگذاری هشدار می‌دهند.
ENGINE_API = 1
THEME_API_MIN = 1
THEME_API_MAX = 1

THEMES_ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                           "themes")
BUILTIN_IDS = ("catalog-base", "catalog-industrial", "catalog-soft")


class ThemeError(Exception):
    """خطای فارسیِ قابل نمایش به کاربر."""


def themes_root() -> str:
    return THEMES_ROOT


def list_packages() -> list["ThemePackage"]:
    """همه‌ی بسته‌های تم موجود (پوشه‌های معتبر در themes/) مرتب بر اساس نام فارسی."""
    out = []
    if os.path.isdir(THEMES_ROOT):
        for name in sorted(os.listdir(THEMES_ROOT)):
            p = os.path.join(THEMES_ROOT, name)
            if os.path.isdir(p) and os.path.isfile(os.path.join(p, "theme.json")):
                try:
                    out.append(ThemePackage(p))
                except ThemeError:
                    continue  # بسته‌ی ناقص نادیده گرفته می‌شود
    out.sort(key=lambda t: normalize_text(t.fa_name))
    return out


def get_package(theme_id: str) -> "ThemePackage":
    """یافتن بسته با شناسه (theme.json.id) یا نام پوشه؛ خطای فارسی اگر نبود."""
    root = os.path.join(THEMES_ROOT, theme_id)
    if os.path.isfile(os.path.join(root, "theme.json")):
        return ThemePackage(root)
    for pkg in list_packages():
        if pkg.id == theme_id or normalize_text(pkg.fa_name) == normalize_text(theme_id):
            return pkg
    raise ThemeError(f"تم «{theme_id}» پیدا نشد. تم‌های نصب‌شده: "
                     + "، ".join(p.fa_name for p in list_packages()))


class ThemePackage:
    """یک بسته‌ی تم؛ زنجیره‌ی وراثت (خودش → والد → …) در self.chain."""

    def __init__(self, path: str):
        self.path = os.path.abspath(path)
        self._load()

    # ------------------------------------------------------------- بارگذاری
    def _load(self):
        meta_path = os.path.join(self.path, "theme.json")
        if not os.path.isfile(meta_path):
            raise ThemeError(f"پوشه «{self.path}» بسته‌ی تم معتبری نیست: theme.json ندارد.")
        try:
            with open(meta_path, encoding="utf-8") as f:
                meta = json.load(f)
        except Exception as e:  # noqa: BLE001
            raise ThemeError(f"theme.json نامعتبر است: {e}")
        self.meta = meta
        self.id = meta.get("id") or os.path.basename(self.path)
        self.fa_name = meta.get("fa_name") or self.id
        self.version = str(meta.get("version", "1"))
        self.parent_id = meta.get("extends") or None
        self.description = meta.get("description", "")
        api = int(meta.get("engine_api", 0))
        if api < THEME_API_MIN or api > THEME_API_MAX:
            raise ThemeError(
                f"تم «{self.fa_name}» برای engine_api {api} ساخته شده ولی این برنامه API {ENGINE_API} دارد.")
        # زنجیره‌ی وراثت (حلقه تشخیص داده می‌شود)
        self.chain: list[ThemePackage] = [self]
        seen = {self.id}
        parent = self.parent_id
        while parent:
            if parent in seen:
                raise ThemeError(f"وراثت تم «{self.fa_name}» حلقه ساخته است (extends={parent}).")
            try:
                pp = get_package(parent)
            except ThemeError as e:
                raise ThemeError(f"تم «{self.fa_name}» به تم والد «{parent}» نیاز دارد که نصب نیست.")
            self.chain.append(pp)
            seen.add(pp.id)
            parent = pp.parent_id

    def __repr__(self):
        return f"<ThemePackage {self.id} v{self.version}>"

    # ------------------------------------------------------------- فایل‌ها
    @staticmethod
    def _first_existing(chain, sub: str):
        for pkg in chain:
            p = os.path.join(pkg.path, sub)
            if os.path.isfile(p):
                return p
        return None

    def file_path(self, *parts: str) -> str | None:
        """مسیر فایل asset/قالب: فرزند اول، بعد والدین."""
        return self._first_existing(self.chain, os.path.join(*parts))

    def read_json(self, name: str) -> dict:
        """خواندن layout.json / schema.json / sample_data.json (با وراثت)."""
        for pkg in self.chain:
            p = os.path.join(pkg.path, name)
            if os.path.isfile(p):
                with open(p, encoding="utf-8") as f:
                    return json.load(f)
        raise ThemeError(f"فایل «{name}» در زنجیره‌ی تم «{self.fa_name}» پیدا نشد.")

    def json_has(self, name: str) -> bool:
        return self.file_path(name) is not None

    @property
    def schema(self) -> dict:
        return self.read_json("schema.json")

    @property
    def layout(self) -> dict:
        return self.read_json("layout.json")

    @property
    def sample_data(self) -> dict:
        try:
            return self.read_json("sample_data.json")
        except ThemeError:
            return {}

    # --------------------------------------------------------- قالب‌ها و CSS
    def template_path(self, name: str) -> str:
        """مسیر قالب jinja2 با پسوند .html (جستجو در زنجیره‌ی وراثت)."""
        if not name:
            raise ThemeError("نوع صفحه‌ای در layout.json نگاشت قالب ندارد.")
        rel = f"templates/{name}.html"
        p = self.file_path(rel)
        if not p:
            raise ThemeError(f"قالب «{name}.html» در تم «{self.fa_name}» پیدا نشد (templates/{name}.html).")
        return p

    def css_paths(self) -> list[str]:
        """CSS های تم به ترتیب: والدین اول، بعد override فرزند."""
        out = []
        for pkg in reversed(self.chain):
            main = os.path.join(pkg.path, "assets", "css", "main.css")
            if os.path.isfile(main):
                out.append(main)
            ov = os.path.join(pkg.path, "assets", "css", "override.css")
            if os.path.isfile(ov):
                out.append(ov)
        return out

    def asset(self, *parts: str) -> str | None:
        return self.file_path(os.path.join("assets", *parts))

    # ------------------------------------------------------------- اعتبارسنجی
    def validate(self) -> list[dict]:
        """فهرست ایرادهای بسته (level: error|warning، file، line، message)."""
        issues: list[dict] = []

        def err(file, msg):
            issues.append(dict(level="error", file=file, line=0, message=msg))

        def warn(file, msg, line=0):
            issues.append(dict(level="warning", file=file, line=line, message=msg))

        # ۱) layout.json: نگاشت‌ها به قالب‌های موجود
        layout = self.layout
        for key, tpl in (layout.get("templates") or {}).items():
            if not self.file_path(f"templates/{tpl}.html"):
                err("layout.json", f"نوع صفحه «{key}» به قالب گم‌شده «{tpl}.html» اشاره می‌کند.")
        for pg in layout.get("pages", []):
            if pg.get("kind") == "styleguide":
                continue
            tpl = pg.get("template") or (layout.get("templates") or {}).get(pg.get("kind"))
            if tpl and not self.file_path(f"templates/{tpl}.html"):
                err("layout.json", f"صفحه «{pg.get('kind')}» به قالب گم‌شده «{tpl}.html» اشاره می‌کند.")

        # ۲) schema.json: ساختار گروه‌ها و کلیدها
        schema = self.schema
        groups = schema.get("groups", [])
        seen_keys = {}
        for g in groups:
            gid = g.get("id")
            if not gid:
                err("schema.json", f"گروهی بدون شناسه (id) وجود دارد: {g.get('fa_name', '?')}")
            for k in g.get("keys", []):
                kid = k.get("id")
                if not kid:
                    err("schema.json", f"در گروه «{gid}» کلیدی بدون id هست.")
                    continue
                if kid in seen_keys:
                    warn("schema.json", f"کلید «{kid}» دو بار تعریف شده "
                         f"(در گروه «{seen_keys[kid]}» و «{gid}»)؛ دفعه‌ی آخر برنده است.")
                seen_keys[kid] = gid
                if k.get("type") == "enum" and not k.get("options"):
                    warn("schema.json", f"کلید «{kid}» از نوع enum است ولی گزینه‌ای ندارد.")

        # ۳) values پیش‌فرض: کلید ناشناخته؟
        defaults = schema.get("defaults", {})
        for kid in defaults:
            if kid not in seen_keys:
                warn("schema.json", f"در defaults کلید «{kid}» هست که در هیچ گروهی تعریف نشده.")

        # ۴) asset های اشاره‌شده در theme.json/layout.json
        for key in ("cover_image", "logo", "logo_car"):
            v = (self.meta or {}).get("assets", {}).get(key) or ""
            if v and not self.asset(v) and not os.path.isfile(v):
                err("theme.json", f"فایل asset «{v}» (theme.json.assets.{key}) پیدا نشد.")

        # ۵) قالب‌ها: سینتکس Jinja2 و متغیرهای ناشناخته (سطح هشدار)
        try:
            from catalog_maker.engine.render import check_template_syntax
            issues.extend(check_template_syntax(self))
        except ThemeError:
            pass

        return issues


# ------------------------------------------------------------------ افزودن تم
def import_package(src: str, new_id: str | None = None) -> "ThemePackage":
    """افزودن بسته‌ی تم از پوشه یا .tkt به پوشه‌ی themes/ و برگرداندن بسته."""
    os.makedirs(THEMES_ROOT, exist_ok=True)
    if zipfile.is_zipfile(src) and src.lower().endswith(".tkt"):
        with zipfile.ZipFile(src) as z:
            names = z.namelist()
            # theme.json می‌تواند در ریشه یا زیر یک پوشه باشد
            base = ""
            if "theme.json" not in names:
                for n in names:
                    if n.endswith("theme.json"):
                        base = os.path.dirname(n)
                        break
            if not any(n.endswith("theme.json") for n in names):
                raise ThemeError("فایل .tkt داخلش theme.json ندارد.")
            with z.open([n for n in names if n.endswith("theme.json")][0]) as f:
                meta = json.load(f)
            tid = new_id or meta.get("id") or os.path.splitext(os.path.basename(src))[0]
            dest = os.path.join(THEMES_ROOT, _safe_dirname(tid))
            if os.path.exists(dest):
                raise ThemeError(f"تمی با شناسه «{tid}» از قبل هست؛ اول آن را حذف یا نام دیگری بدهید.")
            os.makedirs(dest)
            for n in names:
                rel = os.path.relpath(n, base) if base else n
                if rel.startswith("..") or n.endswith("/"):
                    continue
                target = os.path.join(dest, rel)
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with z.open(n) as fsrc, open(target, "wb") as fdst:
                    shutil.copyfileobj(fsrc, fdst)
        return ThemePackage(dest)
    # پوشه
    meta_path = os.path.join(src, "theme.json")
    if not os.path.isfile(meta_path):
        raise ThemeError("پوشه‌ی انتخاب‌شده بسته‌ی تم نیست: theme.json داخلش نیست.")
    with open(meta_path, encoding="utf-8") as f:
        meta = json.load(f)
    tid = new_id or meta.get("id") or os.path.basename(os.path.normpath(src))
    dest = os.path.join(THEMES_ROOT, _safe_dirname(tid))
    if os.path.abspath(dest) == os.path.abspath(src):
        return ThemePackage(src)
    if os.path.exists(dest):
        raise ThemeError(f"تمی با شناسه «{tid}» از قبل هست؛ اول آن را حذف یا نام دیگری بدهید.")
    shutil.copytree(src, dest)
    return ThemePackage(dest)


def remove_package(theme_id: str):
    """حذف بسته‌ی تم (فقط اگر جزو سه بسته‌ی داخلی نباشد)."""
    if theme_id in BUILTIN_IDS:
        raise ThemeError("تم‌های داخلی برنامه حذف نمی‌شوند.")
    root = os.path.join(THEMES_ROOT, theme_id)
    if os.path.isdir(root):
        shutil.rmtree(root)


def _safe_dirname(tid: str) -> str:
    return "".join(c for c in tid if c not in "\\/:*?\"<>|").strip() or "theme"


def export_package(theme_id: str, dest_tkt: str):
    """بسته‌ی تم به فایل .tkt (zip)."""
    pkg = get_package(theme_id)
    with zipfile.ZipFile(dest_tkt, "w", zipfile.ZIP_DEFLATED) as z:
        for root, _dirs, files in os.walk(pkg.path):
            for fn in files:
                full = os.path.join(root, fn)
                rel = os.path.relpath(full, pkg.path)
                z.write(full, rel)
