# -*- coding: utf-8 -*-
"""
preview_engine — مرورگر Edge/Chrome که یک بار باز می‌ماند و برای پیش‌نمایش زنده
تب «ساخت تم» استفاده می‌شود (بدون QtWebEngine).

این کلاس باید فقط در یک thread مشخص (worker پیش‌نمایش) استفاده شود، چون
Playwright همگام است. هر درخواست رندر → اسکرین‌شات دو صفحه نمونه → PNG.
"""

from __future__ import annotations

import os


class PreviewEngine:
    def __init__(self):
        self._pw = None
        self._browser = None
        self._page = None

    def start(self):
        if self._browser is not None:
            return
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        last_err = None
        for kwargs in (dict(channel="msedge"), dict(channel="chrome"), dict()):
            try:
                self._browser = self._pw.chromium.launch(headless=True, **kwargs)
                break
            except Exception as e:  # noqa: BLE001
                last_err = e
        if self._browser is None:
            self._pw.stop()
            self._pw = None
            raise RuntimeError(
                "مرورگری برای پیش‌نمایش پیدا نشد. لطفاً Microsoft Edge یا Chrome نصب کنید.\n"
                f"جزئیات: {last_err}")
        self._page = self._browser.new_page(viewport=dict(width=794, height=1123),
                                            device_scale_factor=1.6)

    def render_pages(self, html_pages: list[str], out_dir: str) -> list[str]:
        """رندر هر صفحه نمونه و ذخیره PNG در out_dir؛ برگرداندن مسیرها (به ترتیب).

        خروجی به‌صورت مسیر فایل است تا داده‌ی سنگین بین thread ها رد و بدل نشود.
        مسیر سریع: نمونه‌ی مرورگر یک بار باز می‌ماند و HTML هر صفحه با
        page.set_content (تصاویر با URL مطلق file://) رندر و اسکرین‌شات می‌شود
        — بدون ساخت PDF کامل و بدون فایل HTML موقت.
        """
        self.start()
        os.makedirs(out_dir, exist_ok=True)
        out = []
        for i, html in enumerate(html_pages):
            try:
                self._page.set_content(html, wait_until="load", timeout=60_000)
                self._page.wait_for_timeout(120)
                png_path = os.path.join(out_dir, f"shot{i}.png")
                self._page.screenshot(path=png_path, type="png")
                out.append(png_path)
            except Exception:  # noqa: BLE001 — یک صفحه خطا بدهد بقیه ادامه یابند
                continue
        return out

    def stop(self):
        for closer in (lambda: self._page and self._page.close(),
                       lambda: self._browser and self._browser.close(),
                       lambda: self._pw and self._pw.stop()):
            try:
                closer()
            except Exception:  # noqa: BLE001
                pass
        self._page = self._browser = self._pw = None
