# -*- coding: utf-8 -*-
"""
pdf_renderer — تبدیل HTML به PDF با Playwright روی مرورگر نصب‌شده سیستم.

ترتیب اولویت: Edge (msedge) → Chrome → Playwright داخلی.
اگر هیچ‌کدام نبود، خطای فارسی واضح برمی‌گردد.
پس از رندر، با pypdf تعداد صفحات واقعی با تعداد محاسبه‌شده مقایسه و
Outline (Bookmarks) در صورت نبود، ساخته می‌شود.
"""

from __future__ import annotations


class RendererUnavailable(RuntimeError):
    pass


def _launch_browser(sync_playwright):
    """تلاش برای باز کردن مرورگر سیستم؛ خروجی (browser, نام‌کانال)."""
    attempts = [
        dict(channel="msedge"),
        dict(channel="chrome"),
        dict(),  # مرورگر داخلی playwright (در صورت نصب بودن)
    ]
    last_err = None
    for kwargs in attempts:
        try:
            browser = sync_playwright.chromium.launch(headless=True, **kwargs)
            if kwargs.get("channel"):
                return browser, kwargs["channel"]
            return browser, "chromium (playwright)"
        except Exception as e:  # noqa: BLE001
            last_err = e
    raise RendererUnavailable(
        "هیچ مرورگری برای تبدیل PDF پیدا نشد. لطفاً Microsoft Edge یا Google Chrome "
        "را روی ویندوز نصب کنید (Playwright خودش از آن‌ها استفاده می‌کند).\n"
        f"جزئیات فنی: {last_err}"
    )


def render_pdf(html: str, out_path: str, *, expected_pages: int | None = None,
               outline: list[tuple[int, str, int]] | None = None,
               title: str = "کاتالوگ catalog", keywords: str | None = None) -> dict:
    """
    رندر HTML به PDF و پس‌پردازش.
    خروجی: dict(page_count, pages_match, warnings)
    """
    import os

    from playwright.sync_api import sync_playwright

    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
    warnings: list[str] = []

    import tempfile
    fd, tmp_html = tempfile.mkstemp(suffix=".html")
    os.close(fd)
    with open(tmp_html, "w", encoding="utf-8") as f:
        f.write(html)

    with sync_playwright() as pw:
        browser, channel = _launch_browser(pw)
        try:
            page = browser.new_page()
            # فایل موقت با مبدأ file:// باز می‌شود تا تصاویر محلی لود شوند
            page.goto("file:///" + tmp_html.replace("\\", "/"), wait_until="load", timeout=120_000)
            page.wait_for_timeout(600)  # فرصت برای لود کامل تصاویر و فونت
            kwargs = dict(path=out_path, print_background=True, prefer_css_page_size=True,
                          margin=dict(top="0", bottom="0", left="0", right="0"))
            try:
                # اگر نسخه Playwright تازه باشد، Bookmark از روی ساختار صفحه می‌آید
                page.pdf(**kwargs, outline=True, tagged=True)
                has_native_outline = True
            except TypeError:
                page.pdf(**kwargs)
                has_native_outline = False
        finally:
            browser.close()
            try:
                os.remove(tmp_html)
            except OSError:
                pass

    # ------------------------------------------------------------ پس‌پردازش
    from pypdf import PdfReader, PdfWriter

    reader = PdfReader(out_path)

    # --- حذف تکرار تصاویر: هر کالا در چند صفحه تکرار می‌شود؛ در PDF همه‌ی
    # نسخه‌ها به یک شیء تصویر مشترک اشاره می‌کنند و حجم چند برابر کم می‌شود.
    try:
        n_dups = _dedupe_images(reader)
        if n_dups:
            warnings.append(f"{n_dups} تصویر تکراری از PDF حذف شد (کاهش حجم).")
    except Exception as e:  # noqa: BLE001 — حذف تکرار اختیاری است
        warnings.append(f"حذف تصاویر تکراری انجام نشد: {e}")

    real_pages = len(reader.pages)
    pages_match = True
    if expected_pages is not None and real_pages != expected_pages:
        pages_match = False
        warnings.append(
            f"تعداد صفحات واقعی PDF ({real_pages}) با تعداد محاسبه‌شده ({expected_pages}) "
            "متفاوت است؛ ممکن است صفحاتی جا افتاده یا اضافه شده باشند."
        )

    native_outline_empty = has_native_outline is False
    try:
        native_outline_empty = not reader.outline
    except Exception:  # noqa: BLE001
        native_outline_empty = True

    metadata = {"/Title": title, "/Author": "catalog", "/Creator": "catalog Catalog Builder"}
    if keywords:
        metadata["/Keywords"] = keywords
    import contextlib
    with contextlib.redirect_stdout(None):  # پیام‌های بی‌ضرر pypdf (اندازه‌ی Annotation) پنهان شود
        if outline and native_outline_empty:
            writer = PdfWriter()
            writer.append(reader)
            _shrink(writer)
            writer.add_metadata(metadata)
            _add_outline(writer, outline)
            with open(out_path, "wb") as f:
                writer.write(f)
            warnings.append("Bookmarks از طریق pypdf اضافه شدند.")
        else:
            writer = PdfWriter()
            writer.append(reader)
            _shrink(writer)
            writer.add_metadata(metadata)
            with open(out_path, "wb") as f:
                writer.write(f)

    return dict(page_count=real_pages, pages_match=pages_match, warnings=warnings,
                channel=channel)


def _dedupe_images(reader) -> int:
    """تصاویر یکسان (همان محتوا) را به یک شیء مشترک ارجاع می‌دهد.

    PdfWriter هنگام append اگر چند صفحه به یک IndirectObject اشاره کنند، آن را
    فقط یک بار می‌نویسد؛ پس کافی است رفرنس‌های تکراری هر صفحه را به اولین
    نسخه تغییر دهیم.
    """
    import hashlib

    from pypdf.generic import IndirectObject, NameObject

    canon: dict = {}
    dups = 0
    for page in reader.pages:
        res = page.get("/Resources")
        if res is None:
            continue
        try:
            xo = res.get("/XObject")
        except Exception:  # noqa: BLE001
            continue
        if xo is None:
            continue
        xo = xo.get_object()
        for name in list(xo.keys()):
            try:
                raw = xo.raw_get(name)
                obj = raw.get_object()
            except Exception:  # noqa: BLE001
                continue
            try:
                if obj.get("/Subtype") != "/Image":
                    continue
                data = obj.get_data()
            except Exception:  # noqa: BLE001
                continue
            key = (len(data), hashlib.md5(data).hexdigest())
            if key in canon:
                xo[NameObject(name)] = canon[key]
                dups += 1
            elif isinstance(raw, IndirectObject):
                canon[key] = IndirectObject(raw.idnum, raw.generation, reader)
    return dups


def _fix_icc_refs(writer):
    """ترمیم رفرنس‌های خراب ColorSpace (باگ pypdf در فشرده‌سازی).

    اگر شیء ICCBased از بین رفته باشد، هیچ نمایشگری تصویر را رسم نمی‌کند
    (کادر خالی). عکس‌های ما RGB هستند؛ جایگزین امن: /DeviceRGB.
    """
    from pypdf.generic import NameObject
    fixed = 0
    for page in writer.pages:
        try:
            res = page.get("/Resources")
            if res is None:
                continue
            xo = res.get("/XObject")
            if xo is None:
                continue
            xo = xo.get_object()
        except Exception:  # noqa: BLE001
            continue
        for name in list(xo.keys()):
            try:
                obj = xo.raw_get(name).get_object()
            except Exception:  # noqa: BLE001
                continue
            if obj.get("/Subtype") != "/Image":
                continue
            cs = obj.get("/ColorSpace")
            if isinstance(cs, list) and cs and cs[0] == "/ICCBased":
                try:
                    cs[1].get_object()   # آیا آبجکت ICC هنوز وجود دارد؟
                except Exception:  # noqa: BLE001
                    try:
                        obj[NameObject("/ColorSpace")] = NameObject("/DeviceRGB")
                        fixed += 1
                    except Exception:  # noqa: BLE001
                        pass
    return fixed


def _shrink(writer):
    """حذف شیءهای یتیم و یکسان (بازمانده از حذف تکرار تصاویر) — کاهش چشمگیر حجم.

    نکته: گذرِ اول فقط شیءهای بدون ارجاع تودرتو (مثل SMask های مستقل) را ادغام
    می‌کند؛ بعد از آن ارجاع‌های /SMask بازنویسی شده و در گذر بعدی خود بیت‌مپ‌های
    همسان (رستر گرادیان‌ها/سایه‌ها در Edge) هم ادغام می‌شوند. تا ۴ گذر یا تا
    توقف کاهش انجام می‌شود (در تست واقعی: ۲۵MB → ۱۲MB).
    """
    import contextlib
    with contextlib.redirect_stdout(None):  # پیام‌های بی‌ضرر pypdf نمایش داده نشوند
        for _pass in range(3):
            try:
                try:
                    writer.compress_identical_objects(remove_duplicates=True,
                                                      remove_unreferenced=True)
                except TypeError:  # نسخه‌های قدیمی‌تر pypdf
                    try:
                        writer.compress_identical_objects(remove_identicals=True,
                                                          remove_orphans=True)
                        break
                    except Exception:  # noqa: BLE001
                        break
            except Exception:  # noqa: BLE001
                break
    try:
        _fix_icc_refs(writer)
    except Exception:  # noqa: BLE001
        pass


def _add_outline(writer, outline: list[tuple[int, str, int]]):
    """ساخت ساختار درختی Bookmarks از فهرست (سطح، عنوان، شماره صفحه ۰-مبنا)."""
    parents: dict[int, object] = {}
    for level, title, page_index in outline:
        parent = parents.get(level - 1) if level > 0 else None
        node = writer.add_outline_item(title, page_number=max(0, page_index), parent=parent)
        parents[level] = node
        # زیرشاخه‌های عمیق‌تر باید فرزند همین گره شوند
        for deeper in list(parents):
            if deeper > level:
                parents.pop(deeper, None)
