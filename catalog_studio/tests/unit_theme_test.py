# -*- coding: utf-8 -*-
"""unit_theme_test — آزمون قرارداد تم و اثر هر کنترل در رندر واقعی.

قاعده‌ی ۲ پروژه: هر تنظیم تم باید واقعاً اثر دیداری داشته باشد —
برای هر کنترل، PDF پایه و PDF با مقدار تغییر یافته با هم مقایسه می‌شوند.
"""

import os
import json
import shutil
import sys
import tempfile
import hashlib

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "windows")

from PySide6.QtWidgets import QApplication  # noqa: E402

from catstudio.core.excel_io import Item  # noqa: E402
from catstudio.core.renderer import build_pdf  # noqa: E402
from catstudio.core.session import Session  # noqa: E402
from catstudio.core.structure import (GeometryConfig,  # noqa: E402
                                      ProjectSettings, StaticPagesConfig,
                                      StructureConfig, build_page_plan)
from catstudio.core.pdf_tools import render_pdf_pages  # noqa: E402
from catstudio.core.theme_engine import (CONTROLS_MAX,  # noqa: E402
                                         default_controls, load_theme,
                                         save_theme, theme_rows,
                                         theme_soft_cards)

_app = QApplication.instance() or QApplication([])
_RESULTS: list[tuple[str, bool, str]] = []
_BROWSER = None


def check(name, ok, info=""):
    _RESULTS.append((name, bool(ok), info))
    print(("✅" if ok else "❌"), name, info)


def _make_session(with_images=True):
    sess = Session()
    items = []
    for g, n in (("گروه الف", 4), ("گروه ب", 3)):
        for i in range(n):
            items.append(Item(code=f"T-{g[-1]}{i}", name=f"کالا {i+1} {g}",
                              price=10000 + i * 500,
                              dim1=["دسته‌ی نمونه"], dim2=[g]))
    sess.data = type("D", (), {})()
    sess.data.items = items
    sess.data.dim1_values = ["دسته‌ی نمونه"]
    sess.data.dim1b_values = []
    sess.data.dim2_values = ["گروه الف", "گروه ب"]
    imap = {}
    if with_images:
        tmp = tempfile.mkdtemp(prefix="cs_theme_")
        from PIL import Image
        for k, (code, color) in enumerate((("T-ا0", "#C0392B"), ("T-ب0", "#27AE60"))):
            p = os.path.join(tmp, f"{code}.png")
            Image.new("RGB", (300, 200), color).save(p)
            imap[code] = p
    sess.data.image_map = imap
    sess.struct = StructureConfig()
    sess.geom = GeometryConfig()
    sess.statics = StaticPagesConfig()
    sess.proj = ProjectSettings()
    sess.plan = build_page_plan(sess.data, sess.struct, sess.geom, sess.statics)
    return sess


def _render_all(sess, theme, tag):
    fd, path = tempfile.mkstemp(suffix=".pdf", prefix=f"cs_t_{tag}_")
    os.close(fd)
    build_pdf(sess, theme, path, dpi=110, browser_session=_BROWSER)
    imgs = render_pdf_pages(path, scale=0.7)
    os.remove(path)
    return imgs


def _diff(a_imgs, b_imgs) -> int:
    """تعداد پیکسل‌های متفاوت در کل سند."""
    from PIL import ImageChops
    total = 0
    for a, b in zip(a_imgs, b_imgs):
        d = ImageChops.difference(a.convert("RGB"), b.convert("RGB"))
        red, green, blue = d.split()
        summed = ImageChops.add(ImageChops.add(red, green), blue)
        total += summed.point(lambda value: 255 if value > 24 else 0).histogram()[255]
    return total


def main() -> int:
    print("— آزمون قرارداد تم —")

    # t1: حداکثر ۲۵ کنترل و قرارداد css
    ctrls = default_controls()
    check("t1_controls_max", len(ctrls) <= CONTROLS_MAX, f"{len(ctrls)} کنترل")
    from collections import Counter
    groups = Counter(c.group for c in ctrls)
    check("t2_css_contract", all(c.css == "--" + c.id and c.affects for c in ctrls)
          and max(groups.values()) <= 8)

    # t3: دو تم مرجع واقعاً متفاوت‌اند
    soft, rows = theme_soft_cards(), theme_rows()
    diffs = [k for k in soft.controls if soft.controls[k] != rows.controls[k]]
    check("t3_themes_differ", len(diffs) >= 5, f"{len(diffs)} کنترل متفاوت")

    sess = _make_session()
    for theme in (soft, rows):
        preview_pages = _render_all(sess, theme, "preview_" + theme.id)
        preview_pages[-1].save(os.path.join(theme.folder, "preview.png"))

    # t4: ذخیره/بارگذاری رفت‌و‌برگشت
    tmp = tempfile.mkdtemp(prefix="cs_theme_io_")
    save_theme(soft, tmp)
    loaded, warns = load_theme(tmp)
    check("t4_io_roundtrip",
          loaded.controls == soft.controls and loaded.name == soft.name
          and not warns)

    # t5: کنترل ناشناخته هشدار می‌دهد (بی‌صدا نادیده نمی‌شود)
    tj = os.path.join(tmp, "theme.json")
    data = json.load(open(tj, encoding="utf-8"))
    data["values"]["bogus_var"] = "#000000"
    json.dump(data, open(tj, "w", encoding="utf-8"), ensure_ascii=False)
    _, warns = load_theme(tmp)
    check("t5_unknown_control_warns", any("bogus_var" in w for w in warns))

    # t5b: theme validation points to missing templates and unknown CSS vars.
    broken = tempfile.mkdtemp(prefix="cs_theme_invalid_")
    save_theme(soft, broken)
    os.remove(os.path.join(broken, "templates", "cover.html"))
    try:
        load_theme(broken)
        missing_template_rejected = False
    except ValueError as exc:
        missing_template_rejected = "cover.html" in str(exc)
    check("t5b_missing_template_error", missing_template_rejected)
    shutil.rmtree(broken)

    # t5c: public sample workbooks are readable and exercise both data shapes.
    from catstudio.core.excel_io import load_items
    fixtures = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
    sample1 = load_items(os.path.join(fixtures, "sample_appliances.xlsx"), "Sample", {
        "code": "کد کالا", "name": "شرح کالا", "price": "قیمت",
        "extra1": "رنگ", "dim1a": "دسته‌بندی", "dim1b": None, "dim2": None,
    })
    sample2 = load_items(os.path.join(fixtures, "sample_two_dimensions.xlsx"), "Sample", {
        "code": "کد کالا", "name": "شرح کالا", "price": "قیمت",
        "dim1a": "دسته", "dim1b": "نوع", "dim2": "کاربری",
    })
    check("t5c_sample_workbooks", len(sample1.items) == 8 and len(sample2.items) == 8
          and bool(sample2.dim1b_values) and bool(sample2.dim2_values))

    # t6: slices برنامه‌ی صفحه با تعداد کارت صفحه سازگار است
    ok = all(sum(take for _, _, take in pg.slices) == pg.cards
             for pg in sess.plan.pages if pg.kind == "products")
    check("t6_slices_consistent", ok and sum(p.cards for p in sess.plan.pages) == len(sess.data.items))

    # t7..: هر کنترل اثر دیداری دارد
    print("— آزمون «هر کنترل اثر می‌گذارد» (رندر واقعی) —")
    base_sess = _make_session()
    base_sess.statics.back_cover_enabled = True
    base_sess.plan = build_page_plan(base_sess.data, base_sess.struct,
                                      base_sess.geom, base_sess.statics)
    alt_values = {
        "accent": "#E74C3C", "page_bg": "#FFF7E6", "header_bg": "#8E44AD",
        "header_text": "#111111", "card_bg": "#FFFDE7", "card_text": "#0A7A3D",
        "card_sub": "#C0392B", "toc_text": "#C0392B", "footer_text": "#003366",
        "card_radius": 8.0, "card_border_w": 1.4, "card_border_color": "#E67E22",
        "img_pad": 5.0,
        "name_size": 4.0, "name_bold": False, "price_size": 4.2,
        "header_size": 7.0, "footer_size": 3.6,
        "deco_line_w": 1.6, "header_align": "راست",
        "font_family": "Tahoma",
    }
    def reference_theme(factory):
        theme = factory()
        # Installed themes contain the owner's saved layout. Test each style
        # control from its declared reference layout, without changing that file.
        theme.controls.update({definition["id"]:definition["default"]
                               for definition in theme.all_control_defs()})
        return theme

    for factory in (theme_soft_cards, theme_rows):
        theme = reference_theme(factory)
        base = _render_all(base_sess, theme, "base_" + theme.id)
        check("t7_baseline_" + theme.id, len(base) == len(base_sess.plan.pages))
        misses = []
        for definition in theme.control_defs:
            cid = definition["id"]
            changed_theme = reference_theme(factory)
            value = alt_values[cid]
            if value == changed_theme.v(cid):
                value = not value if isinstance(value, bool) else (
                    value / 2 if isinstance(value, (float, int)) else "#A123BC")
            changed_theme.controls[cid] = value
            imgs = _render_all(base_sess, changed_theme, cid)
            affected = [index for index, page in enumerate(base_sess.plan.pages)
                        if page.kind in definition["affects"]]
            hashes_changed = any(
                hashlib.sha256(base[index].tobytes()).digest()
                != hashlib.sha256(imgs[index].tobytes()).digest()
                for index in affected)
            changed = hashes_changed and _diff([base[index] for index in affected],
                                              [imgs[index] for index in affected]) > 40
            if not changed:
                misses.append(cid)
            print(f"  {theme.id}: {cid}: {'OK' if changed else 'FAIL'}", flush=True)
        check("t8_every_control_affects_render_" + theme.id, not misses,
              f"بی‌اثر: {misses}" if misses else f"{len(alt_values)} کنترل همگی اثر دارند")

    from catstudio.gui.preview import appearance_samples
    selected, labels = appearance_samples(base_sess)
    check("t8b_appearance_uses_page_samples",
          bool(selected) and len(selected) == len(labels)
          and len(selected) <= 6
          and all(0 <= index < len(base_sess.plan.pages) for index in selected))
    fd, sample_pdf = tempfile.mkstemp(suffix=".pdf", prefix="cs_sample_pages_")
    os.close(fd)
    sample_warnings, _ = build_pdf(base_sess, soft, sample_pdf, dpi=100,
                                   page_indices=selected[:1], browser_session=_BROWSER)
    from pypdf import PdfReader
    sample_page_count = len(PdfReader(sample_pdf).pages)
    check("t8c_partial_pdf_page_selection", sample_page_count == 1
          and len(base_sess.plan.pages) >= 1, str(sample_warnings[:2]))
    os.remove(sample_pdf)

    # t9: both folder themes render with the shared plan and print geometry.
    from catstudio.core.theme_engine import builtin_themes
    for theme in builtin_themes():
        rendered = _render_all(base_sess, theme, "folder_" + theme.id)
        check(f"t9_{theme.id}_renders", len(rendered) == len(base_sess.plan.pages),
              f"{len(rendered)} صفحه")

    # t10: Chromium-generated index entries retain internal PDF links.
    fd, link_pdf = tempfile.mkstemp(suffix=".pdf", prefix="cs_links_")
    os.close(fd)
    build_pdf(base_sess, soft, link_pdf, dpi=110, browser_session=_BROWSER)
    reader = PdfReader(link_pdf)
    annotations = reader.pages[1].get("/Annots") or []
    has_link = any(a.get_object().get("/Subtype") == "/Link" for a in annotations)
    check("t10_index_links", has_link, f"{len(annotations)} annotation(s)")
    os.remove(link_pdf)

    # t11: product images are alpha-trimmed, keep alpha, and cap at 900 px.
    from PIL import Image
    from catstudio.core.renderer import _prepare_image
    image_dir = tempfile.mkdtemp(prefix="cs_alpha_")
    input_image = os.path.join(image_dir, "transparent.png")
    source = Image.new("RGBA", (1200, 1100), (0, 0, 0, 0))
    source.paste((200, 30, 20, 255), (100, 200, 1100, 1000))
    source.save(input_image)
    cache = tempfile.mkdtemp(prefix="cs_alpha_cache_")
    _prepare_image(input_image, cache)
    prepared = Image.open(next(os.path.join(cache, name)
                               for name in os.listdir(cache) if name.endswith(".png")))
    check("t11_trim_alpha_and_max_size", max(prepared.size) <= 900
          and prepared.mode == "RGBA" and prepared.getchannel("A").getbbox()
          == (0, 0, *prepared.size))
    prepared.close()
    shutil.rmtree(image_dir)
    shutil.rmtree(cache)

    print(f"— نتیجه: {sum(1 for _, ok, _ in _RESULTS if ok)}/{len(_RESULTS)} —")
    return 0 if all(ok for _, ok, _ in _RESULTS) else 1


if __name__ == "__main__":
    from catstudio.core.pdf_tools import _browser_session
    with _browser_session() as _BROWSER:
        code = main()
    sys.stdout.flush()
    sys.exit(code)
