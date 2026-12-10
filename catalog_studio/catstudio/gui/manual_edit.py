# -*- coding: utf-8 -*-
"""Small, identity-based product corrections for the structure step."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QLabel,
                               QListWidget, QListWidgetItem, QMessageBox,
                               QPushButton, QTabWidget, QVBoxLayout, QWidget)

from catstudio.core.overrides import item_move_key, item_page_key
from catstudio.ui.softui import NeuButton


class ManualEditsDialog(QDialog):
    def __init__(self, session, save_callback, parent=None):
        super().__init__(parent)
        self.session = session
        self.save_callback = save_callback
        self.setWindowTitle("ویرایش محدود کالاها و صفحه‌ها")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.resize(760, 560)
        self.setMinimumSize(620, 440)

        root = QVBoxLayout(self)
        root.addWidget(QLabel(
            "اصلاح‌ها بر اساس کد کالا ذخیره می‌شوند؛ اندازه‌ی کارت و صفحه تغییر نمی‌کند."))
        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)

        active = QWidget()
        active_layout = QVBoxLayout(active)
        self.block_combo = QComboBox()
        self.block_combo.currentIndexChanged.connect(self._refresh_active)
        active_layout.addWidget(QLabel("بلوک کالا:"))
        active_layout.addWidget(self.block_combo)
        self.product_list = QListWidget()
        self.product_list.currentRowChanged.connect(self._selection_changed)
        active_layout.addWidget(self.product_list, 1)

        self.target_combo = QComboBox()
        self.btn_move_block = NeuButton("انتقال به این بلوک")
        self.btn_move_block.clicked.connect(self._move_to_block)
        self.btn_restore_group = NeuButton("بازگشت به گروه‌بندی خودکار")
        self.btn_restore_group.clicked.connect(self._restore_group)
        move_row = QHBoxLayout()
        move_row.addWidget(QLabel("گروه مقصد:"))
        move_row.addWidget(self.target_combo, 1)
        move_row.addWidget(self.btn_move_block)
        move_row.addWidget(self.btn_restore_group)
        active_layout.addLayout(move_row)

        controls = QHBoxLayout()
        for text, callback in (
                ("⬆ یک ردیف بالا", lambda: self._swap_product(-1)),
                ("⬇ یک ردیف پایین", lambda: self._swap_product(1)),
                ("صفحهٔ قبلی", lambda: self._move_page(-1)),
                ("صفحهٔ بعدی", lambda: self._move_page(1)),
                ("صفحهٔ تازه از این کالا", self._toggle_page_break),
                ("🙈 مخفی‌کردن کالا", self._hide_product)):
            button = NeuButton(text)
            button.clicked.connect(callback)
            controls.addWidget(button)
        active_layout.addLayout(controls)
        self.tabs.addTab(active, "کالاهای فعال")

        hidden = QWidget()
        hidden_layout = QVBoxLayout(hidden)
        hidden_layout.addWidget(QLabel("کالای انتخاب‌شده در خروجی نمایش داده نمی‌شود."))
        self.hidden_list = QListWidget()
        hidden_layout.addWidget(self.hidden_list, 1)
        self.btn_unhide = NeuButton("نمایش دوباره‌ی کالای انتخاب‌شده")
        self.btn_unhide.clicked.connect(self._unhide_product)
        hidden_layout.addWidget(self.btn_unhide)
        self.tabs.addTab(hidden, "کالاهای مخفی")

        self.status = QLabel("")
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        close = QPushButton("بستن")
        close.clicked.connect(self.accept)
        root.addWidget(close, 0, Qt.AlignmentFlag.AlignLeft)
        self.refresh()

    def refresh(self) -> None:
        plan = self.session.plan
        keep = self.block_combo.currentData()
        self.block_combo.blockSignals(True)
        self.block_combo.clear()
        if plan:
            for block in plan.blocks:
                self.block_combo.addItem(
                    f"{block.title} — {len(block.items)} کالا", block.bid)
        index = self.block_combo.findData(keep)
        self.block_combo.setCurrentIndex(index if index >= 0 else 0)
        self.block_combo.blockSignals(False)
        self._refresh_active()
        self._refresh_hidden()

    def _selected_block(self):
        bid = self.block_combo.currentData()
        return next((b for b in (self.session.plan.blocks if self.session.plan else [])
                     if b.bid == bid), None)

    def _current_code(self) -> str:
        item = self.product_list.currentItem()
        return str(item.data(Qt.ItemDataRole.UserRole) or "") if item else ""

    def _refresh_active(self, *_args) -> None:
        block = self._selected_block()
        keep = self._current_code()
        self.product_list.clear()
        self.target_combo.clear()
        if not block:
            self._selection_changed(-1)
            return
        page_by_item: dict[int, int] = {}
        for page in self.session.plan.pages:
            for bid, start, take in page.slices:
                if bid == block.bid:
                    for index in range(start, start + take):
                        page_by_item[index] = page.index
        for index, product in enumerate(block.items):
            page = page_by_item.get(index)
            page_text = f" — صفحه {page + 1}" if page is not None else ""
            row = QListWidgetItem(f"{product.code} — {product.name}{page_text}")
            row.setData(Qt.ItemDataRole.UserRole, product.code)
            self.product_list.addItem(row)
            if product.code == keep:
                self.product_list.setCurrentItem(row)
        if self.product_list.currentRow() < 0 and self.product_list.count():
            self.product_list.setCurrentRow(0)
        targets = [candidate for candidate in self.session.plan.blocks
                   if candidate.section == block.section and candidate.bid != block.bid]
        for target in targets:
            self.target_combo.addItem(target.title, target.bid)
        self.target_combo.setEnabled(bool(targets))
        self._selection_changed(self.product_list.currentRow())

    def _refresh_hidden(self) -> None:
        keep = self.hidden_list.currentItem().data(Qt.ItemDataRole.UserRole) \
            if self.hidden_list.currentItem() else None
        hidden = self.session.overrides.hidden_codes if self.session.overrides else set()
        names = {item.code: item.name for item in self.session.data.items}
        self.hidden_list.clear()
        for code in sorted(hidden):
            row = QListWidgetItem(f"{code} — {names.get(code, 'کالای ناموجود')}")
            row.setData(Qt.ItemDataRole.UserRole, code)
            self.hidden_list.addItem(row)
            if code == keep:
                self.hidden_list.setCurrentItem(row)
        self.btn_unhide.setEnabled(self.hidden_list.count() > 0)

    def _selection_changed(self, _row: int) -> None:
        code = self._current_code()
        block = self._selected_block()
        selected = bool(code and block)
        for button in self.findChildren(NeuButton):
            if button not in (self.btn_move_block, self.btn_restore_group, self.btn_unhide):
                button.setEnabled(selected)
        self.btn_move_block.setEnabled(selected and self.target_combo.count() > 0)
        self.btn_restore_group.setEnabled(selected)

    def _save_and_refresh(self, message: str) -> None:
        saved = self.save_callback()
        if saved is False:
            self.status.setText("ذخیره در فایل انجام نشد؛ اصلاح در همین جلسه اعمال شده است.")
        else:
            self.status.setText(message)
        self.refresh()

    def _mutate_order(self, block, codes: list[str]) -> None:
        self.session.overrides.item_order[block.bid] = codes
        self._save_and_refresh("ترتیب دستی ذخیره شد.")

    def _swap_product(self, delta: int) -> None:
        block = self._selected_block()
        code = self._current_code()
        if not block or not code:
            return
        codes = [item.code for item in block.items]
        current = codes.index(code)
        target = current + delta
        if not 0 <= target < len(codes):
            return
        codes[current], codes[target] = codes[target], codes[current]
        self._mutate_order(block, codes)
        self.product_list.setCurrentRow(target)

    def _page_ranges(self, block) -> list[tuple[int, int, int]]:
        ranges: dict[int, list[int]] = {}
        for page in self.session.plan.pages:
            for bid, start, take in page.slices:
                if bid == block.bid:
                    bounds = ranges.setdefault(page.index, [start, start + take])
                    bounds[0] = min(bounds[0], start)
                    bounds[1] = max(bounds[1], start + take)
        return [(page, bounds[0], bounds[1])
                for page, bounds in sorted(ranges.items())]

    def _move_page(self, direction: int) -> None:
        block = self._selected_block()
        code = self._current_code()
        if not block or not code:
            return
        codes = [item.code for item in block.items]
        current = codes.index(code)
        ranges = self._page_ranges(block)
        current_page = next((i for i, (_p, start, end) in enumerate(ranges)
                             if start <= current < end), -1)
        target_page = current_page + direction
        overrides = self.session.overrides
        key = item_page_key(block.section, block.bid, code)
        if target_page < 0:
            self.status.setText("این کالا از قبل در نخستین صفحه‌ی بلوک است.")
            return
        if target_page >= len(ranges):
            if direction < 0:
                self.status.setText("صفحه‌ی قبلی برای این بلوک وجود ندارد.")
                return
            overrides.item_page_breaks.add(key)
            self._save_and_refresh("کالا از صفحه‌ی تازه آغاز می‌شود.")
            return
        target_start = ranges[target_page][1]
        moved = codes.pop(current)
        codes.insert(target_start, moved)
        overrides.item_page_breaks.discard(key)
        self._mutate_order(block, codes)
        self.product_list.setCurrentRow(min(target_start, self.product_list.count() - 1))

    def _toggle_page_break(self) -> None:
        block = self._selected_block()
        code = self._current_code()
        if not block or not code:
            return
        key = item_page_key(block.section, block.bid, code)
        breaks = self.session.overrides.item_page_breaks
        if key in breaks:
            breaks.remove(key)
            text = "شکست صفحه برای کالا برداشته شد."
        else:
            breaks.add(key)
            text = "این کالا از صفحه‌ی تازه آغاز می‌شود."
        self._save_and_refresh(text)

    def _hide_product(self) -> None:
        code = self._current_code()
        if not code:
            return
        if sum(item.code == code for item in self.session.data.items) != 1:
            QMessageBox.warning(self, "کد تکراری", "برای کدهای تکراری ویرایش تکی ممکن نیست.")
            return
        self.session.overrides.hidden_codes.add(code)
        self._save_and_refresh("کالا از همه‌ی بخش‌های خروجی مخفی شد.")

    def _unhide_product(self) -> None:
        row = self.hidden_list.currentItem()
        if not row:
            return
        code = str(row.data(Qt.ItemDataRole.UserRole))
        self.session.overrides.hidden_codes.discard(code)
        self._save_and_refresh("کالا دوباره در خروجی نمایش داده می‌شود.")

    def _move_to_block(self) -> None:
        block = self._selected_block()
        code = self._current_code()
        target = self.target_combo.currentData()
        if not block or not code or not target:
            return
        if sum(item.code == code for item in self.session.data.items) != 1:
            QMessageBox.warning(self, "کد تکراری", "برای کدهای تکراری ویرایش تکی ممکن نیست.")
            return
        overrides = self.session.overrides
        for key in list(overrides.item_moves):
            parts = key.split("\x1f", 2)
            if len(parts) == 3 and parts[0] == block.section and parts[2] == code:
                overrides.item_moves.pop(key)
        overrides.item_moves[item_move_key(block.section, block.bid, code)] = str(target)
        for bid, codes in list(overrides.item_order.items()):
            overrides.item_order[bid] = [entry for entry in codes if entry != code]
        overrides.item_page_breaks = {
            key for key in overrides.item_page_breaks
            if not (key.startswith(f"{block.section}\x1f{block.bid}\x1f")
                    and key.endswith(f"\x1f{code}"))
        }
        self._save_and_refresh("کالا به بلوک مقصد منتقل شد.")

    def _restore_group(self) -> None:
        block = self._selected_block()
        code = self._current_code()
        if not block or not code:
            return
        for key in list(self.session.overrides.item_moves):
            parts = key.split("\x1f", 2)
            if len(parts) == 3 and parts[:1] == [block.section] and parts[2] == code:
                self.session.overrides.item_moves.pop(key)
        self._save_and_refresh("عضویت کالا به گروه‌بندی اکسل بازگردانده شد.")
