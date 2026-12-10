# -*- coding: utf-8 -*-
"""pdf_tools — خط لوله PDF: HTML→PDF (Edge/Chrome) + Bookmarks + bleed + رندر بررسی.

- یک مسیر رندر: print PDF از همان HTML (رسانه‌ی print) — اسکرین‌شات ممنوع.
- پیش‌نمایش‌ها هم از PDF واقعی با pypdfium2 به تصویر تبدیل می‌شوند.
(منتقل و تمیزشده از برنامه‌ی قدیمی — مستقل.)
"""

from __future__ import annotations

from contextlib import contextmanager


@contextmanager
def _browser_session(reusable=None):
    if reusable is not None:
        yield reusable
        return
    from playwright.sync_api import sync_playwright
    with sync_playwright() as playwright:
        browser, channel = _launch_browser(playwright)
        try:
            yield browser, channel
        finally:
            browser.close()


class RendererUnavailable(RuntimeError):
    pass


def _launch_browser(sync_playwright):
    """Open an installed system browser: Edge first, then Chrome."""
    attempts = [
        dict(channel="msedge"),
        dict(channel="chrome"),
    ]
    errors = []
    for kwargs in attempts:
        try:
            browser = sync_playwright.chromium.launch(headless=True, **kwargs)
            if kwargs.get("channel"):
                return browser, kwargs["channel"]
            return browser, kwargs["channel"]
        except Exception as e:  # noqa: BLE001
            errors.append(f"{kwargs['channel']}: {e}")
    raise RendererUnavailable(
        "راه‌اندازی مرورگر برای تبدیل PDF ناموفق بود. نصب و اجرای Microsoft Edge "
        "یا Google Chrome را بررسی کنید.\n" + "\n".join(errors)
    )


# ------------------------------------------------------------------ bleed
def apply_bleed_boxes(pdf_path: str, bleed_mm: float, crop_marks: bool = False) -> None:
    """TrimBox/BleedBox (+ علامت برش اختیاری) با pikepdf. خروجی RGB."""
    import os
    import pikepdf
    MM = 72 / 25.4
    b = bleed_mm * MM
    if b <= 0:
        return
    ox, oy = 0.5 * MM, 0.5 * MM
    L = 3 * MM
    with pikepdf.open(pdf_path, allow_overwriting_input=True) as pdf:
        for page in pdf.pages:
            mb = [float(x) for x in page.MediaBox]
            x0, y0, x1, y1 = mb
            w, h = x1 - x0, y1 - y0
            page.TrimBox = [float(x0 + b), float(y0 + b), float(x1 - b), float(y1 - b)]
            page.BleedBox = [float(x0), float(y0), float(x1), float(y1)]
            if crop_marks:
                ops = []
                for (cx, cy, dx, dy) in (
                        (b, b, 1, 1), (w - b, b, -1, 1),
                        (b, h - b, 1, -1), (w - b, h - b, -1, -1)):
                    ops.append(f"{cx:.2f} {cy + dy * (oy + L):.2f} m "
                               f"{cx:.2f} {cy + dy * oy:.2f} l S")
                    ops.append(f"{cx + dx * (ox + L):.2f} {cy:.2f} m "
                               f"{cx + dx * ox:.2f} {cy:.2f} l S")
                data = "q 0.25 w 0 G " + " ".join(ops) + " Q"
                page.contents_add(pikepdf.Stream(pdf, data), prepend=False)
        pdf.save(pdf_path + ".tmp")
    os.replace(pdf_path + ".tmp", pdf_path)


# ------------------------------------------------------------------ رندر
def render_pdf(html: str, out_path: str, *, outline: list[tuple[int, str, int]] | None = None,
               title: str = "کاتالوگ", keywords: str | None = None,
               author: str = "Catalog Studio", bleed: float = 0.0,
               crop_marks: bool = False, preflight_cb=None, progress_cb=None,
               expected_pages: int | None = None, browser_session=None) -> dict:
    """HTML → PDF چاپی و پس‌پردازش (متادیتا، Bookmarks، dedupe تصویر، bleed).

    outline: فهرست (سطح، عنوان، شماره صفحه ۰-مبنا).
    خروجی: dict(page_count, warnings, channel)
    """
    import os
    import tempfile

    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
    warnings: list[str] = []

    fd, tmp_html = tempfile.mkstemp(suffix=".html")
    os.close(fd)
    with open(tmp_html, "w", encoding="utf-8") as f:
        f.write(html)

    with _browser_session(browser_session) as (browser, channel):
        page = browser.new_page()
        try:
            # فایل موقت با مبدأ file:// باز می‌شود تا تصاویر محلی لود شوند
            page.goto("file:///" + tmp_html.replace("\\", "/"),
                      wait_until="load", timeout=120_000)
            page.emulate_media(media="print")
            page.evaluate("() => document.fonts.ready.then(() => true)")
            page.evaluate("() => Promise.all([...document.images].map(img => img.decode().catch(() => null)))")
            if preflight_cb:
                warnings.extend(preflight_cb(page) or [])
            if progress_cb:
                progress_cb(0, expected_pages or 1)
            kwargs = dict(path=out_path, print_background=True,
                          prefer_css_page_size=True,
                          margin=dict(top="0", bottom="0", left="0", right="0"))
            try:
                # نسخه‌های تازه‌ی Playwright: Bookmark بومی از ساختار صفحه
                page.pdf(**kwargs, outline=True, tagged=True)
                has_native_outline = True
            except TypeError:
                page.pdf(**kwargs)
                has_native_outline = False
        finally:
            page.close()
            try:
                os.remove(tmp_html)
            except OSError:
                pass

    from pypdf import PdfReader, PdfWriter
    reader = PdfReader(out_path)
    real_pages = len(reader.pages)

    native_empty = True
    try:
        native_empty = not reader.outline
    except Exception:  # noqa: BLE001
        pass

    metadata = {"/Title": title, "/Author": author, "/Creator": "Catalog Studio"}
    if keywords:
        metadata["/Keywords"] = keywords
    import contextlib
    with contextlib.redirect_stdout(None):
        writer = PdfWriter()
        writer.append(reader)
        _dedupe_writer_images(writer)
        _shrink(writer)
        writer.add_metadata(metadata)
        if outline and (not has_native_outline or native_empty):
            _add_outline(writer, outline)
            warnings.append("Bookmarks اضافه شدند.")
        with open(out_path, "wb") as f:
            writer.write(f)

    try:
        apply_bleed_boxes(out_path, bleed, crop_marks)
    except Exception as e:  # noqa: BLE001 — bleed نباید ساخت را متوقف کند
        warnings.append(f"تنظیم TrimBox/BleedBox ناقص ماند: {e}")

    if progress_cb:
        progress_cb(expected_pages or real_pages, expected_pages or real_pages)
    return dict(page_count=real_pages, warnings=warnings, channel=channel)


def _dedupe_writer_images(writer) -> int:
    """تصاویر یکسان در writer به یک شیء مشترک ارجاع می‌شوند (کاهش حجم)."""
    import hashlib
    from pypdf.generic import NameObject

    canon: dict = {}
    dups = 0
    for page in writer.pages:
        try:
            res = page.get("/Resources")
            xo = res.get("/XObject") if res is not None else None
        except Exception:  # noqa: BLE001
            continue
        if xo is None:
            continue
        xo = xo.get_object()
        for name in list(xo.keys()):
            try:
                obj = xo.raw_get(name).get_object()
                if obj.get("/Subtype") != "/Image":
                    continue
                raw = obj._data if hasattr(obj, "_data") else obj.raw_data
            except Exception:  # noqa: BLE001
                continue
            meta_items = sorted((str(k), str(v)) for k, v in obj.items()
                                if k not in ("/SMask",))
            sm_hash = ""
            try:
                sm = obj.get("/SMask")
                if sm is not None:
                    smo = sm.get_object()
                    sm_hash = hashlib.md5(
                        (smo._data if hasattr(smo, "_data") else smo.get_data())
                    ).hexdigest()[:8]
            except Exception:  # noqa: BLE001
                sm_hash = "err"
            key = (len(raw), hashlib.md5(raw).hexdigest(),
                   hashlib.md5("|".join(a for _, a in meta_items).encode()).hexdigest(),
                   sm_hash)
            if key in canon:
                xo[NameObject(name)] = canon[key]
                dups += 1
            else:
                canon[key] = xo.raw_get(name)
    return dups


def _fix_icc_refs(writer):
    """ترمیم رفرنس ColorSpace خراب: ICCBased گم‌شده → /DeviceRGB (عکس‌ها RGB)."""
    from pypdf.generic import NameObject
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
                    cs[1].get_object()
                except Exception:  # noqa: BLE001
                    try:
                        obj[NameObject("/ColorSpace")] = NameObject("/DeviceRGB")
                    except Exception:  # noqa: BLE001
                        pass


def _shrink(writer):
    """حذف شیءهای یتیم و یکسان (تا ۳ گذر یا توقف کاهش)."""
    import contextlib
    with contextlib.redirect_stdout(None):
        for _ in range(3):
            try:
                try:
                    writer.compress_identical_objects(remove_duplicates=True,
                                                      remove_unreferenced=True)
                except TypeError:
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
    """Bookmarks درختی از (سطح، عنوان، شماره صفحه ۰-مبنا)."""
    parents: dict[int, object] = {}
    for level, title, page_index in outline:
        parent = parents.get(level - 1) if level > 0 else None
        node = writer.add_outline_item(title, page_number=max(0, page_index), parent=parent)
        parents[level] = node
        for deeper in list(parents):
            if deeper > level:
                parents.pop(deeper, None)


def merge_pdfs(paths: list[str], out_path: str) -> int:
    """ترکیب چند PDF به یک فایل — خروجی: تعداد صفحه‌ها."""
    import contextlib
    from pypdf import PdfWriter
    writer = PdfWriter()
    for p in paths:
        with contextlib.redirect_stdout(None):
            writer.append(p)
    with open(out_path, "wb") as f:
        writer.write(f)
    return len(writer.pages)


def render_pdf_pages(pdf_path: str, page_indices: list[int] | None = None,
                     scale: float = 1.5) -> list:
    """رندر صفحه‌های PDF به PIL.Image (برای پیش‌نمایش — از PDF واقعی)."""
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(pdf_path)
    try:
        idxs = page_indices if page_indices is not None else range(len(doc))
        return [doc[i].render(scale=scale).to_pil() for i in idxs]
    finally:
        doc.close()
