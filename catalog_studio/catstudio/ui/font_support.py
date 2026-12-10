# -*- coding: utf-8 -*-
"""Make installed local fonts available to Qt in GUI and offscreen runs."""

from __future__ import annotations

import os

from PySide6.QtGui import QFontDatabase

_REGISTERED = False


def ensure_font_database() -> list[str]:
    global _REGISTERED
    families = QFontDatabase.families()
    if families or _REGISTERED:
        return families
    _REGISTERED = True
    fonts_dir = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    for filename in ("IRANSans.ttf", "IRANSans_Bold.ttf", "IRANSans_Medium.ttf", "IRANSans_Light.ttf",
                     "tahoma.ttf", "tahomabd.ttf", "arial.ttf", "arialbd.ttf",
                     "segoeui.ttf", "segoeuib.ttf"):
        path = os.path.join(fonts_dir, filename)
        if os.path.isfile(path):
            QFontDatabase.addApplicationFont(path)
    return QFontDatabase.families()


def preferred_font_family() -> str:
    families = set(ensure_font_database())
    for family in ("IRANSans", "IRANSansX", "Vazirmatn", "Vazir", "B Nazanin",
                   "Segoe UI", "Tahoma", "Arial"):
        if family in families:
            return family
    return ""
