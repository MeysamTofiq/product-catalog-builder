# -*- coding: utf-8 -*-
"""
catalog_worker — ساخت کاتالوگ در thread جدا (GUI قفل نمی‌شود).

مراحل: بارگذاری بسته‌ی تم فعال + سفارشی‌سازی → خواندن اکسل → اسکن تصاویر →
کش عکس‌ها → رندر HTML با موتور قالب‌ها (engine) → رندر PDF → پس‌پردازش pypdf →
اکسل خروجی. پیشرفت و لاگ با سیگنال به GUI می‌آید.
"""

from __future__ import annotations

import os
import traceback

import threading

from PySide6.QtCore import QObject, Signal

from catalog_maker import data_loader, excel_output, image_cache, pdf_renderer
from catalog_maker.utils import jalali_date_slug


class BuildSignals(QObject):
    log = Signal(str)
    progress = Signal(int, int, str)     # مقدار، حداکثر، پیام
    done = Signal(dict)
    error = Signal(str)


class CatalogBuilder(QObject):
    """منطق ساخت؛ مستقل از Qt استفاده هم می‌شود (برای تست)."""

    def __init__(self, paths: dict, options: dict, signals: BuildSignals | None = None,
                 theme_package=None, theme_values: dict | None = None):
        self.paths = paths          # excel, images_dir, out_dir, prev_output
        self.options = options      # sheet, mapping, mode, cover_title, cover_subtitle, make_html
        self.signals = signals or BuildSignals()
        self._cancel = False
        # تم: بسته‌ی فعال + مقادیر نهایی (اگر از GUI نیامده، همین‌جا بارگذاری می‌شود)
        self._pkg = theme_package
        self._values = theme_values

    def cancel(self):
        self._cancel = True

    # ------------------------------------------------------------ ابزارها
    def _log(self, msg: str):
        self.signals.log.emit(msg)

    def _prog(self, value: int, total: int, msg: str):
        self.signals.progress.emit(value, total, msg)
        if self._cancel:
            raise InterruptedError("ساخت کاتالوگ توسط کاربر لغو شد.")

    # ------------------------------------------------------------- اجرا
    def run(self) -> dict:
        try:
            return self._run_inner()
        except InterruptedError as e:
            self.signals.error.emit(str(e))
            return dict(cancelled=True)
        except PermissionError as e:
            self.signals.error.emit(f"دسترسی به فایل ممکن نیست: {e}")
            return dict(error=True)
        except pdf_renderer.RendererUnavailable as e:
            self.signals.error.emit(str(e))
            return dict(error=True)
        except Exception as e:  # noqa: BLE001
            self._log("خطای غیرمنتظره: " + traceback.format_exc(limit=6))
            self.signals.error.emit(f"خطای غیرمنتظره: {e}")
            return dict(error=True)

    def _run_inner(self) -> dict:
        # ۱) بارگذاری بسته‌ی تم فعال + مقادیر
        from catalog_maker.engine.migration import load_active_theme
        from catalog_maker.engine.render import render_catalog, theme_summary
        from catalog_maker.engine.context import image_box_mm, validate_layout
        self._prog(1, 100, "بارگذاری تم…")
        if self._pkg is None or self._values is None:
            self._pkg, self._values = load_active_theme()
        pkg, values = self._pkg, self._values
        summ = theme_summary(pkg, values)
        self._log(f"تم فعال: «{summ['name']}» (شناسه: {summ['id']}) | قالب: {summ['template']}"
                  f" | {summ['rows']}×{summ['cols']} | {summ['page_size']}")
        for w in validate_layout(values):
            self._log("هشدار چیدمان: " + w)

        # ۲) خواندن اکسل قیمت
        self._prog(5, 100, "خواندن اکسل قیمت…")
        data = data_loader.load_items(
            self.paths["excel"], self.options["sheet"], self.options["mapping"],
            image_dir=self.paths.get("images_dir") or None)
        for w in data.warnings:
            self._log("هشدار داده: " + w)
        self._log("ساختار تشخیص‌داده‌شده: " + data.summary())

        # ۳) مقایسه با خروجی قبلی (قیمت جدید)
        prev_path = self.paths.get("prev_output")
        if prev_path and os.path.isfile(prev_path):
            self._prog(10, 100, "مقایسه با خروجی قبلی…")
            from catalog_maker.excel_output import _read_prev_prices
            old = _read_prev_prices(prev_path)
            n = 0
            for it in data.items:
                if it.code in old and it.price and abs(old[it.code] - it.price) > 0.5:
                    it.changed = True
                    n += 1
            self._log(f"تعداد کالای با قیمت تغییر کرده نسبت به خروجی قبلی: {n}")

        # ۴) پردازش تصاویر (تریم آلفا، سایه‌ی پخته، کیفیت از تم)
        box_w, box_h = image_box_mm(values)
        processor = image_cache.ImageProcessor(values, box_w, box_h)
        img_dir = self.paths.get("images_dir") or ""
        total_imgs = len(data.image_map)
        self._prog(12, 100, f"آماده‌سازی {total_imgs} تصویر…")
        raw_paths: dict[str, str] = {}
        for i, (code, path) in enumerate(list(data.image_map.items())):
            raw_paths[code] = processor.process(path)
            if i % 25 == 0 or i == total_imgs - 1:
                self._prog(12 + int(40 * (i + 1) / max(1, total_imgs)), 100,
                           f"پردازش تصاویر… ({i + 1}/{total_imgs})")
        placeholder = processor.placeholder()

        class _ImageSink:
            def get(self, code):
                return raw_paths.get(code, placeholder)

        # ۵) ساخت HTML با موتور قالب‌ها
        self._prog(55, 100, "ساخت صفحات HTML…")
        result = render_catalog(
            data, pkg, values, dict(mode=self.options.get("mode", "both"),
                                    cover_title=self.options.get("cover_title"),
                                    cover_subtitle=self.options.get("cover_subtitle")),
            image_sink=_ImageSink())
        self._log(f"صفحات محاسبه‌شده: {result['page_count']} | "
                  f"کالا: {len(data.items)} | خودرو: {len(data.cars)} | دسته: {len(data.categories)}")
        for w in result.get("warnings", []):
            self._log("هشدار: " + w)

        out_dir = self.paths["out_dir"] or os.path.dirname(self.paths["excel"]) or "."
        os.makedirs(out_dir, exist_ok=True)
        pdf_path = os.path.join(out_dir, f"Catalog_{jalali_date_slug()}.pdf")

        # ۶) رندر PDF (نام تم در Keywords برای شناسایی در Acrobat)
        self._prog(60, 100, "تبدیل به PDF (ممکن است چند ثانیه طول بکشد)…")
        pdf_info = pdf_renderer.render_pdf(
            result["html"], pdf_path,
            expected_pages=result["page_count"], outline=result["outline"],
            title=self.options.get("cover_title") or values.get("texts.cover_title", "کاتالوگ catalog"),
            keywords=f"theme={pkg.id}; template={values.get('layout.template', '')}")
        for w in pdf_info["warnings"]:
            self._log("هشدار PDF: " + w)
        if not pdf_info["pages_match"]:
            self._log("⚠️ تعداد صفحات واقعی با محاسبه ما فرق دارد؛ لطفاً تم را بررسی کنید.")
        self._log(f"PDF ذخیره شد: {pdf_path}")

        # ۷) نسخه HTML تعاملی (اختیاری)
        html_path = None
        if self.options.get("make_html"):
            self._prog(90, 100, "ذخیره نسخه HTML تعاملی…")
            html_path = os.path.join(out_dir, f"Catalog_{jalali_date_slug()}.html")
            with open(html_path, "w", encoding="utf-8") as f:
                f.write(result["html"])
            self._log(f"HTML ذخیره شد: {html_path}")

        # ۸) اکسل خروجی
        self._prog(94, 100, "ساخت اکسل خروجی…")
        xlsx_path = os.path.join(out_dir, f"Catalog_{jalali_date_slug()}.xlsx")
        excel_info = excel_output.write_output_excel(data, xlsx_path, prev_output_path=prev_path)
        self._log(f"اکسل خروجی ذخیره شد: {xlsx_path}")
        if excel_info["changed_count"]:
            self._log(f"تعداد قیمت جدید (نشان‌دار): {excel_info['changed_count']}")

        self._prog(100, 100, "تمام شد ✔")
        return dict(pdf=pdf_path, excel=xlsx_path, html=html_path,
                    page_count=pdf_info["page_count"], data=data,
                    theme=pkg.id, theme_name=pkg.fa_name)


def build_in_background(paths, options, signals: BuildSignals, on_finish=None,
                        theme_package=None, theme_values: dict | None = None) -> threading.Thread:
    """اجرای CatalogBuilder در thread معمولی پایتون (نه QThread).

    نکته‌ی حیاتی: رندر PDF با Playwright همگام مبتنی بر greenlet است؛ استفاده از آن
    داخل QThread باعث خرابی پشته و کرش بی‌صدا می‌شود. در thread معمولی امن است.
    signals یک QObject ساکن thread اصلی است؛ emit از thread دیگر صف می‌شود.
    """
    builder = CatalogBuilder(paths, options, signals,
                             theme_package=theme_package, theme_values=theme_values)

    def _run():
        try:
            result = builder.run()
            try:
                signals.done.emit(result)
            except Exception:  # noqa: BLE001
                pass
        except Exception as e:  # noqa: BLE001
            try:
                signals.error.emit(str(e))
            except Exception:  # noqa: BLE001
                pass

    t = threading.Thread(target=_run, daemon=True)
    t.start()
    return t
