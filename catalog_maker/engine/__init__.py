# -*- coding: utf-8 -*-
"""
engine — موتور تم و رندر کاتالوگ catalog (فاز ۱).

قرارداد تم: هر ظاهری در «بسته‌ی تم» است (پوشه‌ی themes/<id>/ یا فایل .tkt):
  theme.json / schema.json / layout.json / templates/*.html / assets/ / sample_data.json
موتور فقط مقدار تم را به CSS variables تزریق می‌کند و context می‌سازد.
"""
from __future__ import annotations

from catalog_maker.engine.context import (PAGE_SIZES, image_box_mm, validate_layout)
from catalog_maker.engine.migration import (load_active_theme, migrate_settings,
                                            set_active_theme)
from catalog_maker.engine.packages import (ENGINE_API, BUILTIN_IDS, ThemeError,
                                           ThemePackage, export_package, get_package,
                                           import_package, list_packages, remove_package,
                                           themes_root)
from catalog_maker.engine.render import (build_preview_pages, build_css_vars,
                                         check_template_syntax, create_env,
                                         render_catalog, theme_summary)
from catalog_maker.engine.values import (export_values_xlsx, import_values_xlsx,
                                         load_values, merge_values, save_values)

__all__ = [
    "ENGINE_API", "PAGE_SIZES", "BUILTIN_IDS", "ThemeError", "ThemePackage",
    "list_packages", "get_package", "import_package", "export_package",
    "remove_package", "themes_root",
    "load_active_theme", "migrate_settings", "set_active_theme",
    "merge_values", "load_values", "save_values",
    "export_values_xlsx", "import_values_xlsx",
    "render_catalog", "build_preview_pages", "build_css_vars", "create_env",
    "check_template_syntax", "theme_summary",
    "image_box_mm", "validate_layout",
]
