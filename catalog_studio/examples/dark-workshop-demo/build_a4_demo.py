"""Generate a separate 52 mm card variant and verify a full 16-product A4 page."""

from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from openpyxl import Workbook  # noqa: E402
import pypdfium2 as pdfium  # noqa: E402

from catstudio.core.excel_io import load_items, read_rows  # noqa: E402
from catstudio.core.renderer import build_pdf  # noqa: E402
from catstudio.core.session import Session  # noqa: E402
from catstudio.core.structure import build_page_plan  # noqa: E402
from catstudio.core.theme_package import export_theme_package, import_theme_package  # noqa: E402


ROOT = Path(__file__).resolve().parent
SOURCE = ROOT.parent / "dark-workshop"
TARGET = ROOT.parent / "dark-workshop-a4"


def create_theme():
    TARGET.mkdir(exist_ok=False)
    shutil.copytree(SOURCE / "assets", TARGET / "assets")
    shutil.copy2(SOURCE / "LICENSE.txt", TARGET / "LICENSE.txt")
    data = json.loads((SOURCE / "theme.json").read_text(encoding="utf-8"))
    data.pop("preview", None)
    data["id"] = "dark-workshop-a4"
    data["name"] = "کارگاه تیره A4 | چهار در چهار"
    data["description"] = "نسخه A4 با کارت ۴۴٫۲۵×۵۲ میلی‌متر؛ چهار ستون و چهار ردیف برای یک گروه پر. هندسه پروژه باید جداگانه تنظیم شود."
    card = data["design"]["layouts"]["card"]
    card["reference_size_mm"]["h"] = 52
    for layer in card["layers"]:
        defaults = layer["defaults"]
        if layer["id"] == "workshop-card-surface":
            defaults["h"] = 52
        elif layer["id"] == "workshop-item-image":
            defaults["h"] += 12
        elif layer["id"] in {"workshop-item-name", "workshop-item-subtitle", "workshop-item-code", "workshop-item-price"}:
            defaults["y"] += 12
    artwork = TARGET / "assets/svg/card.svg"
    svg = artwork.read_text(encoding="utf-8")
    for old, new in (("height=\"40mm\"", "height=\"52mm\""), ("442.5 400", "442.5 520"),
                     ("height=\"386\"", "height=\"506\""), ("height=\"385\"", "height=\"505\""),
                     ("L7 283", "L7 403")):
        svg = svg.replace(old, new)
    artwork.write_text(svg, encoding="utf-8")
    (TARGET / "theme.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (TARGET / "README.md").write_text(
        "# Dark Workshop A4 — 4 columns × 4 rows\n\n"
        "Project geometry: A4 portrait 210×297 mm; all margins 12 mm; 4 columns; card height 52 mm; "
        "horizontal/vertical gaps 3 mm; group header 9 mm; page header 0 mm; page footer 6 mm. "
        "Card width: 44.25 mm. One group with at least 16 products fills four rows. "
        "Importing this theme preserves current project settings: apply the geometry explicitly in Structure.\n\n"
        "Dynamic product photo/name/code; extra1 is the subtitle. Price is initially hidden and can be enabled. "
        "Hide the subtitle layer if extra1 is unmapped. Transparent PNG photos are recommended. "
        "The original 40 mm card package is unchanged. The preview uses 16 distinct demo products in one group.\n",
        encoding="utf-8")


def demo_session():
    session = Session()
    headers, _ = read_rows(str(ROOT / "sample-tools.xlsx"), "Tools")
    session.data = load_items(str(ROOT / "sample-tools.xlsx"), "Tools",
                              dict(zip(["code", "name", "price", "extra1", "dim1a"], headers)))
    session.data.image_map = {item.code: str((ROOT / "images" / (item.code + ".png")).resolve())
                              for item in session.data.items}
    for index, item in enumerate(list(session.data.items[:4]), 13):
        code = f"TOOL-{index:02}"
        session.data.items.append(replace(item, code=code, name=item.name + " حرفه‌ای", price=item.price * 1.2))
        session.data.image_map[code] = session.data.image_map[item.code]
    session.geom.page_footer_h = 6
    session.struct.merge_threshold = 1
    session.statics.cover_enabled = session.statics.index_enabled = False
    session.plan = build_page_plan(session.data, session.struct, session.geom, session.statics)
    assert len(session.plan.pages) == 1 and session.plan.pages[0].cards == 16
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Tools"
    sheet.append(headers)
    for item in session.data.items:
        sheet.append([item.code, item.name, item.price, item.extra["extra1"], item.dim1[0]])
    workbook.save(ROOT / "sample-tools-16.xlsx")
    return session


def main():
    create_theme()
    session = demo_session()
    archive = ROOT.parent / "dark-workshop-a4.tkt"
    export_theme_package(TARGET, archive)
    with tempfile.TemporaryDirectory(prefix="cs-workshop-a4-") as temporary:
        theme, warnings = import_theme_package(archive, Path(temporary) / "gallery")
        assert not warnings, warnings
        metrics = {}
        def verify(page):
            result = page.evaluate("""() => ({cards:[...document.querySelectorAll('.card')].map(e=>{
                const r=e.getBoundingClientRect();return {code:e.dataset.code,x:r.x,y:r.y,w:r.width,h:r.height};})})""")
            cards = result["cards"]
            assert len(cards) == 16
            assert len({round(card["x"], 1) for card in cards}) == 4
            assert len({round(card["y"], 1) for card in cards}) == 4
            metrics.update(result)
        warnings, _ = build_pdf(session, theme, str(ROOT / "a4-4x4.pdf"), layout_cb=verify)
        assert all("Bookmarks" in warning for warning in warnings), warnings
        with pdfium.PdfDocument(str(ROOT / "a4-4x4.pdf")) as document:
            assert len(document) == 1
            page = document[0]
            page.render(scale=1.4).to_pil().save(TARGET / "preview.png")
            page.close()
        # Export again to a fresh target now that the true PDF thumbnail exists.
        data = json.loads((TARGET / "theme.json").read_text(encoding="utf-8"))
        data["preview"] = "preview.png"
        (TARGET / "theme.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        archive.unlink()  # Only the incomplete archive generated above by this run.
        export_theme_package(TARGET, archive)
        report = {"grid":"4 columns x 4 rows", "products":16, "pages":1, "card_mm":[44.25,52],
                  "warnings":warnings,"metrics":metrics,"imported_render_verified":True}
        (ROOT / "a4-4x4-verification.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("PASS imported A4 theme: 16 distinct products, 4 columns, 4 rows, 1 PDF page; no layout warnings")
    doc = Path(__file__).resolve().parents[2] / "docs/AI_THEME_AUTHORING_EN.md"
    # The companion starter is extracted verbatim so the documented example itself is checked.
    guide = doc.read_text(encoding="utf-8")
    starter = doc.parent / "ai-theme-authoring-kit/starter"
    (starter / "assets/svg").mkdir(parents=True, exist_ok=True)
    manifest = re.search(r'\*\*`theme.json`\*\*\s+```json\n(.*?)\n```', guide, re.S)[1]
    svg = re.search(r'\*\*`assets/svg/card.svg`\*\*\s+```xml\n(.*?)\n```', guide, re.S)[1]
    (starter / "theme.json").write_text(manifest + "\n", encoding="utf-8")
    (starter / "assets/svg/card.svg").write_text(svg + "\n", encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="cs-authoring-starter-") as temporary:
        theme, warnings = import_theme_package(starter, Path(temporary) / "gallery")
        assert not warnings, warnings
        warnings, _ = build_pdf(session, theme, str(Path(temporary) / "starter.pdf"))
        assert all("Bookmarks" in warning for warning in warnings), warnings
    print("PASS standalone guide starter: application import and 16-product PDF render")


if __name__ == "__main__":
    main()
