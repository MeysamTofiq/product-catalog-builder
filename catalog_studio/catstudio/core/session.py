# -*- coding: utf-8 -*-
"""session — وضعیت مشترک گام‌های ویزارد (داده + تنظیمات + برنامه‌ی صفحه)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .overrides import Overrides
from .structure import (GeometryConfig, StaticPagesConfig, StructureConfig,
                        ProjectSettings)


@dataclass
class Session:
    data: Any = None                             # CatalogData (فاز ۱: از excel_io)
    struct: StructureConfig = field(default_factory=StructureConfig)
    geom: GeometryConfig = field(default_factory=GeometryConfig)
    statics: StaticPagesConfig = field(default_factory=StaticPagesConfig)
    proj: ProjectSettings = field(default_factory=ProjectSettings)
    plan: Any = None                             # PagePlan
    mapping: dict = field(default_factory=dict)  # کلید → نام ستون
    extra_labels: dict = field(default_factory=dict)  # extra1..3 → برچسب فارسی
    overrides: Overrides | None = None

    def ready(self) -> bool:
        return self.data is not None
