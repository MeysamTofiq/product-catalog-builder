# -*- coding: utf-8 -*-
"""settings — ذخیره تنظیمات آخرین استفاده در settings.json کنار پروژه."""

from __future__ import annotations

import json
import os

_APP_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_SETTINGS_PATH = os.path.join(_APP_DIR, "settings.json")


def load_settings() -> dict:
    try:
        with open(_SETTINGS_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return {}


def save_settings(settings: dict):
    try:
        with open(_SETTINGS_PATH, "w", encoding="utf-8") as f:
            json.dump(settings, f, ensure_ascii=False, indent=2)
    except Exception:  # noqa: BLE001 — نبودن دسترسی نباید برنامه را بترکاند
        pass


def update_settings(**kwargs):
    s = load_settings()
    s.update(kwargs)
    save_settings(s)
