# -*- coding: utf-8 -*-
"""catalog Catalog Builder — ساخت کاتالوگ قیمت‌دار PDF از اکسل و تصاویر محصولات."""

from __future__ import annotations

import warnings

__version__ = "2.0.0"
APP_NAME = "سازنده کاتالوگ catalog"

# هشدارهای بی‌ضرر openpyxl (مثل Conditional Formatting) نمایش داده نشوند
warnings.filterwarnings("ignore", message=".*Conditional Formatting extension.*")
warnings.filterwarnings("ignore", category=UserWarning, module="openpyxl")
