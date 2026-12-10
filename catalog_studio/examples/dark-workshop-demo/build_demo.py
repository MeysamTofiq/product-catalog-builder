"""Rebuild the original sample illustrations, workbook and actual print preview."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from openpyxl import Workbook  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402
import pypdfium2 as pdfium  # noqa: E402

from catstudio.core.excel_io import CatalogData, Item  # noqa: E402
from catstudio.core.renderer import build_pdf, _render_html  # noqa: E402
from catstudio.core.session import Session  # noqa: E402
from catstudio.core.structure import build_page_plan  # noqa: E402
from catstudio.core.theme_engine import load_theme  # noqa: E402
from catstudio.core.theme_package import export_theme_package, import_theme_package  # noqa: E402


ROOT = Path(__file__).resolve().parent
THEME = ROOT.parent / "dark-workshop"
DEFS = '''<defs>
<linearGradient id="steel" x1="0" y1="0" x2="1" y2=".5"><stop stop-color="#66747e"/><stop offset=".32" stop-color="#f2f4f4"/><stop offset=".5" stop-color="#a7b1b7"/><stop offset=".72" stop-color="#e1e6e8"/><stop offset="1" stop-color="#6e7d87"/></linearGradient>
<linearGradient id="yellow" x1="0" y1="0" x2="1" y2=".7"><stop stop-color="#fff09b"/><stop offset=".26" stop-color="#fbc62c"/><stop offset=".7" stop-color="#d99705"/><stop offset="1" stop-color="#916b16"/></linearGradient>
<linearGradient id="rubber" x1="0" y1="0" x2="1" y2=".4"><stop stop-color="#15212b"/><stop offset=".4" stop-color="#53616b"/><stop offset="1" stop-color="#10171c"/></linearGradient>
<linearGradient id="wood" x1="0" y1="0" x2="1" y2="0"><stop stop-color="#7d552e"/><stop offset=".4" stop-color="#e4c08b"/><stop offset="1" stop-color="#ae7c43"/></linearGradient>
</defs>'''

# Artwork is deliberately separate from the theme's dynamic item.image binding.
TOOLS = [
    ("wrench", "آچار دو سر", "wrench", '''<g transform="rotate(39 160 120)">
<path d="M149 66L146 175Q129 181 132 197Q136 217 156 216Q178 217 181 198Q185 182 169 175L173 68Q197 56 194 32L180 47L162 44L154 28Q135 39 139 53Z" fill="url(#steel)" stroke="#52606b" stroke-width="2"/>
<path d="M155 77L153 170" stroke="#f0f4f7" stroke-width="4" opacity=".5"/><path d="M148 191L159 185L169 192L167 204L155 208L146 201Z" fill="#35424b"/><path d="M155 83L161 163" stroke="#606f79" stroke-width="3"/></g>'''),
    ("pliers", "انبردست", "pliers", '''<g transform="rotate(35 160 120)">
<path d="M141 88L138 36L151 31L156 74L164 74L169 31L182 36L178 88L166 113L145 177L126 198" fill="none" stroke="url(#steel)" stroke-width="15" stroke-linejoin="round"/>
<path d="M152 101L174 155L184 200M159 103L143 157L125 199" fill="none" stroke="url(#yellow)" stroke-width="15" stroke-linecap="round"/>
<path d="M152 117L141 157L128 182M169 126L179 166" fill="none" stroke="#303b42" stroke-width="5"/><circle cx="160" cy="94" r="14" fill="url(#steel)"/><circle cx="160" cy="94" r="4" fill="#53616c"/></g>'''),
    ("screwdriver", "پیچ‌گوشتی", "screwdriver", '''<g transform="rotate(42 160 120)">
<path d="M156 27H164V135H156Z" fill="url(#steel)"/><path d="M155 16H165L164 32H156Z" fill="#b6c0c5"/>
<path d="M149 124Q160 119 171 124L176 146L172 209Q160 222 148 209L144 146Z" fill="url(#yellow)" stroke="#65541f" stroke-width="2"/>
<path d="M151 143L155 204M167 142L165 204" stroke="#2a353d" stroke-width="7" stroke-linecap="round"/><path d="M147 133H173" stroke="#303c44" stroke-width="7"/></g>'''),
    ("hammer", "چکش", "hammer", '''<g transform="rotate(-39 160 120)">
<rect x="151" y="66" width="18" height="133" rx="7" fill="url(#yellow)"/><path d="M151 144H169V206Q160 218 151 206Z" fill="url(#rubber)"/>
<path d="M117 39H148L158 46H178Q199 44 216 64L193 59L175 69H151L142 75H117Z" fill="url(#steel)" stroke="#5d6a73" stroke-width="2"/><rect x="108" y="37" width="13" height="39" rx="4" fill="url(#steel)"/><path d="M158 47V69" stroke="#4d5b66" stroke-width="4"/></g>'''),
    ("pincers", "گازانبر", "pincers", '''<g transform="rotate(34 160 120)">
<path d="M143 78Q123 48 148 32L157 55H164L173 32Q199 48 178 78L165 94L143 157L128 198M155 94L177 157L185 198" fill="none" stroke="url(#steel)" stroke-width="12" stroke-linejoin="round"/>
<path d="M149 121L139 163L126 202M170 122L179 164L187 202" stroke="url(#yellow)" stroke-width="14" fill="none" stroke-linecap="round"/><circle cx="160" cy="88" r="12" fill="url(#steel)"/><circle cx="160" cy="88" r="4" fill="#3f4a52"/></g>'''),
    ("utility-knife", "کاتر صنعتی", "utility knife", '''<g transform="rotate(42 160 120)">
<path d="M149 20H171V80H149Z" fill="url(#steel)" stroke="#69747d" stroke-width="2"/><path d="M149 39L171 31M149 56L171 48M149 73L171 65" stroke="#7f8b94" stroke-width="1.5"/>
<path d="M146 76Q160 69 176 78L181 171L171 211H146L141 171Z" fill="url(#yellow)" stroke="#6c5b23" stroke-width="2"/><rect x="153" y="86" width="13" height="100" rx="5" fill="#29343d"/><rect x="151" y="119" width="18" height="28" rx="4" fill="url(#steel)"/><path d="M172 96L175 171" stroke="#fff0a0" stroke-width="3"/></g>'''),
    ("level", "تراز", "spirit level", '''<g transform="rotate(-33 160 120)">
<rect x="48" y="99" width="224" height="43" rx="5" fill="url(#yellow)" stroke="#8c6c20" stroke-width="3"/><path d="M57 105H262M57 135H262" stroke="#ffe17a" stroke-width="3"/>
<rect x="137" y="106" width="47" height="28" rx="4" fill="#273c3d"/><rect x="144" y="111" width="33" height="18" rx="4" fill="#bce66b"/><path d="M156 112V128M166 112V128" stroke="#437443" stroke-width="2"/><ellipse cx="161" cy="120" rx="4" ry="6" fill="#e7f5bb"/>
<circle cx="75" cy="121" r="11" fill="#253742"/><circle cx="246" cy="121" r="11" fill="#253742"/><circle cx="75" cy="121" r="6" fill="#cfe5a2"/><circle cx="246" cy="121" r="6" fill="#cfe5a2"/></g>'''),
    ("tape", "متر نواری", "measuring tape", '''<path d="M173 165H262V180H174Z" fill="url(#yellow)" stroke="#6b5724" stroke-width="2"/><path d="M185 165V173M195 165V176M205 165V173M215 165V176M225 165V173M235 165V176M245 165V173" stroke="#25343e" stroke-width="2"/><path d="M263 161V183" stroke="url(#steel)" stroke-width="7"/>
<path d="M89 66Q123 42 162 61Q188 77 192 113L186 177Q143 195 96 177L78 140Q75 96 89 66Z" fill="url(#rubber)" stroke="#152028" stroke-width="4"/><circle cx="132" cy="117" r="55" fill="url(#yellow)" stroke="#a57a18" stroke-width="3"/><circle cx="132" cy="117" r="37" fill="#2b3740"/><circle cx="132" cy="117" r="28" fill="url(#yellow)"/><path d="M111 117H153" stroke="#333c41" stroke-width="5"/><path d="M98 72Q130 49 162 72" fill="none" stroke="#eef1df" stroke-opacity=".5" stroke-width="4"/>'''),
    ("saw", "اره دستی", "hand saw", '''<g transform="rotate(-29 160 120)">
<path d="M38 115L207 88L210 146L40 149L43 142L49 145L53 137L59 142L63 134L69 139L73 132L79 137L83 130L89 135L93 128L99 133L103 126L109 131L113 124L119 129L123 122L129 127L133 120L139 125L143 118L149 123L153 116L159 121L163 114L169 119L173 112L179 117L183 110L189 115L193 108L199 113L203 106" fill="url(#steel)" stroke="#677680" stroke-width="1.5"/>
<path d="M207 77H269L275 137L257 152H211L200 135Z" fill="url(#yellow)" stroke="#765d23" stroke-width="4"/><path d="M221 93H253L259 125L248 134H222Z" fill="#2e3942"/><circle cx="211" cy="103" r="3" fill="#72818c"/></g>'''),
    ("drill", "دریل شارژی", "cordless drill", '''<path d="M101 48H196Q208 48 214 60V98Q212 110 198 112H168L161 167H123L125 106H102Z" fill="url(#yellow)" stroke="#786326" stroke-width="3"/>
<path d="M139 108H161L153 167H126Z" fill="url(#rubber)"/><path d="M126 162H165L178 183V202H108V179Z" fill="url(#yellow)" stroke="#766225" stroke-width="3"/><rect x="103" y="192" width="79" height="18" rx="4" fill="url(#rubber)"/>
<path d="M72 53H107V107H72Z" fill="url(#rubber)"/><path d="M56 62H77V98H56Z" fill="url(#steel)"/><path d="M19 77H57V84H19Z" fill="url(#steel)"/><path d="M175 60H201M175 70H201M175 80H201" stroke="#33404b" stroke-width="4"/><path d="M129 117L125 141H116V117Z" fill="#14222d"/><path d="M139 171H153" stroke="#ffeca5" stroke-width="4"/>'''),
    ("brush", "قلم‌مو", "paintbrush", '''<g transform="rotate(34 160 120)">
<path d="M151 22Q160 15 169 22L173 90L189 119H131L147 90Z" fill="url(#yellow)" stroke="#8d6921" stroke-width="2"/><ellipse cx="160" cy="31" rx="4" ry="5" fill="#39454d"/>
<rect x="130" y="113" width="60" height="34" rx="3" fill="url(#steel)" stroke="#79868d" stroke-width="2"/><path d="M131 146H189L195 203Q158 216 125 203Z" fill="url(#wood)"/>
<path d="M135 150L132 202M142 150L139 205M149 150L147 207M156 150V208M164 150L165 208M172 150L174 206M181 150L185 203" stroke="#714c2b" stroke-opacity=".65" stroke-width="1.5"/><path d="M135 120H185" stroke="#f1f5f7" stroke-opacity=".6" stroke-width="2"/></g>'''),
    ("screw", "پیچ", "screw", '''<g transform="rotate(37 160 120)">
<path d="M150 66H170V179L160 211L150 179Z" fill="url(#steel)" stroke="#6d7c85" stroke-width="2"/>
<path d="M144 82L177 73M144 96L177 87M144 110L177 101M144 124L177 115M144 138L177 129M144 152L177 143M144 166L177 157M148 180L173 171" stroke="#b8c3ca" stroke-width="7"/><path d="M144 85L176 76M144 99L176 90M144 113L176 104M144 127L176 118M144 141L176 132M144 155L176 146M144 169L176 160" stroke="#50606b" stroke-width="2"/>
<ellipse cx="160" cy="57" rx="30" ry="12" fill="url(#steel)" stroke="#6b7a85" stroke-width="2"/><ellipse cx="160" cy="50" rx="30" ry="11" fill="url(#steel)"/><path d="M145 50H175M160 44V56" stroke="#53616c" stroke-width="4"/></g>'''),
]


def sample_data():
    image_map, items = {}, []
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Tools"
    sheet.append(["کد کالا", "نام کالا", "قیمت", "نام انگلیسی", "دسته"])
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 320, "height": 240}, device_scale_factor=2)
        for index, (slug, name, subtitle, body) in enumerate(TOOLS, 1):
            code = f"TOOL-{index:02}"
            svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="320" height="240" viewBox="0 0 320 240">{DEFS}{body}</svg>'
            (ROOT / "vectors" / f"{slug}.svg").write_text(svg, encoding="utf-8")
            page.set_content('<style>html,body{margin:0;background:transparent}</style>' + svg)
            image = ROOT / "images" / f"{code}.png"
            page.screenshot(path=str(image), omit_background=True)
            image_map[code] = str(image)
            price = index * 85000
            items.append(Item(code, name, price, {"extra1": subtitle}, ["ابزارآلات کارگاهی"]))
            sheet.append([code, name, price, subtitle, "ابزارآلات کارگاهی"])
        browser.close()
    workbook.save(ROOT / "sample-tools.xlsx")
    return CatalogData(items, [], ["ابزارآلات کارگاهی"], [], [], image_map, [], [], [], [], [])


def render_page(session, theme, pdf_path, image_path):
    warnings, _ = build_pdf(session, theme, str(pdf_path))
    with pdfium.PdfDocument(str(pdf_path)) as document:
        assert len(document) == 1, len(document)
        page = document[0]
        page.render(scale=1.7).to_pil().save(image_path)
        page.close()
    return warnings


def main():
    for name in ("images", "vectors"):
        (ROOT / name).mkdir(parents=True, exist_ok=True)
    session = Session()
    session.data = sample_data()
    session.geom.card_h = 40
    session.geom.page_h = 160
    session.geom.page_footer_h = 6
    session.geom.margin_top = session.geom.margin_bottom = 5
    session.struct.merge_threshold = 0
    session.struct.dim1_index = False
    session.statics.cover_enabled = False
    session.statics.index_enabled = False
    session.statics.back_cover_enabled = False
    session.plan = build_page_plan(session.data, session.struct, session.geom, session.statics)
    theme, warnings = load_theme(str(THEME))
    assert not warnings, warnings
    report = {"theme": theme.name, "cards": 12, "geometry_mm": {"card_w":session.geom.card_w,"card_h":40,"page_w":210,"page_h":160}}
    report["render_warnings"] = render_page(session, theme, ROOT / "preview.pdf", THEME / "preview.png")
    # The thumbnail is declared only after a real print render has created it.
    manifest_path = THEME / "theme.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["preview"] = "preview.png"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    archive = ROOT.parent / "dark-workshop.tkt"
    if archive.exists():
        raise FileExistsError(f"Refusing to replace the existing package: {archive}")
    export_theme_package(THEME, archive)
    with tempfile.TemporaryDirectory(prefix="cs-workshop-check-") as temporary:
        imported, warnings = import_theme_package(archive, Path(temporary) / "gallery")
        assert not warnings, warnings
        render_dir = Path(temporary) / "render"
        render_dir.mkdir()
        html = _render_html(session, imported, str(render_dir))
        assert all(item.name in html for item in session.data.items)
        assert all(item.extra["extra1"] in html for item in session.data.items)
        report["imported_id"] = imported.id
        report["import_render_warnings"] = render_page(session, imported, ROOT / "imported-preview.pdf", ROOT / "imported-preview.png")
        report["data_bindings"] = "12 distinct names, subtitles and images rendered through the imported package"
    (ROOT / "verification.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
