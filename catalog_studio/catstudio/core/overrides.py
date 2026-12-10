# -*- coding: utf-8 -*-
"""Durable, identity-based manual corrections for generated catalog plans."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field
from typing import Any

_KEY_SEP = "\x1f"


def item_move_key(section: str, source_bid: str, code: str) -> str:
    return f"{section}{_KEY_SEP}{source_bid}{_KEY_SEP}{code}"


def item_page_key(section: str, bid: str, code: str) -> str:
    return f"{section}{_KEY_SEP}{bid}{_KEY_SEP}{code}"


@dataclass
class Overrides:
    """Only explicit user corrections are stored; geometry is never overridden."""

    titles: dict[str, str] = field(default_factory=dict)
    order: list[str] = field(default_factory=list)
    excluded: set[str] = field(default_factory=set)
    hidden_codes: set[str] = field(default_factory=set)
    item_order: dict[str, list[str]] = field(default_factory=dict)
    item_moves: dict[str, str] = field(default_factory=dict)
    item_page_breaks: set[str] = field(default_factory=set)
    break_before: set[str] = field(default_factory=set)
    break_after: set[str] = field(default_factory=set)

    def to_json(self) -> dict[str, Any]:
        return {
            "version": 2,
            "titles": self.titles,
            "order": list(self.order),
            "excluded": sorted(self.excluded),
            "hidden_codes": sorted(self.hidden_codes),
            "item_order": self.item_order,
            "item_moves": self.item_moves,
            "item_page_breaks": sorted(self.item_page_breaks),
            "break_before": sorted(self.break_before),
            "break_after": sorted(self.break_after),
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> "Overrides":
        if not isinstance(data, dict):
            raise ValueError("ساختار فایل ویرایش‌های دستی معتبر نیست.")
        return cls(
            titles=_string_dict(data.get("titles")),
            order=_string_list(data.get("order")),
            excluded=set(_string_list(data.get("excluded"))),
            hidden_codes=set(_string_list(data.get("hidden_codes"))),
            item_order=_list_dict(data.get("item_order")),
            item_moves=_string_dict(data.get("item_moves")),
            item_page_breaks=set(_string_list(data.get("item_page_breaks"))),
            break_before=set(_string_list(data.get("break_before"))),
            break_after=set(_string_list(data.get("break_after"))),
        )

    def is_empty(self) -> bool:
        return not any((self.titles, self.order, self.excluded, self.hidden_codes,
                        self.item_order, self.item_moves, self.item_page_breaks,
                        self.break_before, self.break_after))

    def unused_entries(self, known_blocks: set[str],
                       items_by_block: dict[str, set[str]],
                       known_codes: set[str]) -> list[str]:
        """Return saved edits that no longer match the current input/plan."""
        unused: list[str] = []
        for bid in sorted((set(self.titles) | set(self.order) | self.excluded
                           | self.break_before | self.break_after) - known_blocks):
            unused.append(f"بلوک ناشناخته: {bid}")
        unused.extend(f"کالای مخفیِ ناموجود: {code}"
                      for code in sorted(self.hidden_codes - known_codes))
        for bid, codes in sorted(self.item_order.items()):
            if bid not in known_blocks:
                unused.append(f"ترتیب کالای بلوک ناموجود: {bid}")
                continue
            for code in sorted(set(codes) - items_by_block.get(bid, set())):
                unused.append(f"کالا در بلوک جابه‌جا/ناموجود: {bid} / {code}")
        for key, target in sorted(self.item_moves.items()):
            parts = key.split(_KEY_SEP, 2)
            source_bid = parts[1] if len(parts) == 3 else ""
            code = parts[2] if len(parts) == 3 else ""
            if (len(parts) != 3 or code not in known_codes or source_bid not in known_blocks
                    or target not in known_blocks or code not in items_by_block.get(source_bid, set())):
                unused.append(f"انتقال کالای نامعتبر: {code or key} → {target}")
        for key in sorted(self.item_page_breaks):
            parts = key.split(_KEY_SEP, 2)
            if (len(parts) != 3 or parts[1] not in known_blocks
                    or parts[2] not in items_by_block.get(parts[1], set())):
                unused.append(f"شکست صفحه‌ی نامعتبر برای کالا: {key.replace(_KEY_SEP, ' / ')}")
        return unused


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, (list, tuple, set)):
        return []
    return [str(v) for v in value]


def _string_dict(value: Any) -> dict[str, str]:
    if not isinstance(value, dict):
        return {}
    return {str(key): str(item) for key, item in value.items()}


def _list_dict(value: Any) -> dict[str, list[str]]:
    if not isinstance(value, dict):
        return {}
    return {str(key): _string_list(items) for key, items in value.items()}


def sort_blocks(blocks: list, ov: Overrides | None) -> list:
    """Apply saved order, returning block objects only; unknown IDs are ignored."""
    blocks = list(blocks)
    if not ov or not ov.order:
        return blocks
    by_id = {block.bid: block for block in blocks}
    ordered_ids = list(dict.fromkeys(bid for bid in ov.order if bid in by_id))
    ordered_ids.extend(block.bid for block in blocks if block.bid not in set(ordered_ids))
    return [by_id[bid] for bid in ordered_ids]


def apply_to_block(block, ov: Overrides | None):
    if ov and block.bid in ov.titles:
        block.title = ov.titles[block.bid]
    return block


def load(path: str) -> Overrides:
    if not os.path.isfile(path):
        return Overrides()
    try:
        with open(path, encoding="utf-8") as fh:
            return Overrides.from_json(json.load(fh))
    except (OSError, ValueError, TypeError) as exc:
        raise ValueError(f"فایل ویرایش‌های دستی خوانده نشد: {exc}") from exc


def save(ov: Overrides, path: str) -> None:
    """Write atomically so interruption cannot truncate the last valid edits."""
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".overrides-", suffix=".json", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(ov.to_json(), fh, ensure_ascii=False, indent=2)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)
