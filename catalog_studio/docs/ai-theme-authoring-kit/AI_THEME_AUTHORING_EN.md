# Catalog Studio: image-to-theme authoring contract

Contract: **theme API 2, design version 1**. This document is self-contained: give it to an AI together with a reference image. The AI needs image understanding and the ability to write JSON/SVG files; an AI that only generates a single raster image cannot deliver an editable theme package.

## Copy-and-paste request

> Use the attached image as the visual reference and follow this entire document. Create a complete, portable Catalog Studio API 2 theme. Rebuild the visual style as editable static SVG decorations and dynamic product bindings. Deliver the source folder, a root-level ZIP archive named `<theme-id>.tkt`, and a README with exact project geometry. Do not modify the application. Do not bake product names, prices, codes, or product photos into a flattened page. Match the requested grid: **4 columns × 4 rows, 16 distinct products**, unless I specify another grid. Use A4 portrait, 12 mm margins, 3 mm horizontal/vertical gaps, a 9 mm group header, and 52 mm cards unless I provide different project settings. The theme must use those card dimensions; it cannot change project geometry automatically. Keep all text editable. If the reference lacks prices, include a hidden price binding. Explain any approximation. Validate against this contract and the supplied JSON Schema if available. If you cannot run Catalog Studio, say exactly which checks you performed and which remain unverified. Never claim that an image mockup proves application compatibility. If attachments cannot be generated, output every required file with its relative path and full contents, plus instructions to ZIP the files into a `.tkt` with `theme.json` at the archive root.

You can change the grid, paper size, language and branding in that request. A picture with 12 products is a 4-column × 3-row reference, not evidence of a 16-product layout. Distinguish the picture's styling from the requested grid.

## 1. Deliverables and folder contract

```text
my-theme/
  theme.json
  preview.png                 # optional; declare only when the file exists
  README.md                   # project geometry, bindings and known limitations
  LICENSE.txt                 # asset provenance and permitted use
  assets/
    svg/
      card.svg
      section-header.svg
    images/
      decoration.png          # optional, local PNG/JPEG only
my-theme.tkt
```

A `.tkt` is a normal, unencrypted ZIP containing the **contents** of `my-theme/`. Opening it must show `theme.json` immediately, not `my-theme/theme.json`. Do not put the archive inside the source folder. Use UTF-8 JSON, preferably without a BOM, and actual Unicode text. Do not replace non-ASCII labels with question marks.

Only these root files are allowed: `theme.json`, `preview.png`, `README.md`, `LICENSE.txt`. Other files must be SVG under `assets/svg/` or PNG/JPG/JPEG under `assets/images/`. No HTML, CSS files, Jinja templates, Python, JavaScript, executable files, fonts, remote URLs, symlinks or junctions. Keep build scripts, sample spreadsheets and demo product images outside the importable package. Decorative images belong inside it.

If `preview` is declared, its only accepted value is `"preview.png"`, and the PNG must exist. Otherwise omit the property entirely. An existing preview may be a clearly identified mockup; a verified application preview must come from the actual print PDF. Never call a mockup a tested render.

## 2. Separate project geometry from theme design

The application owns page size, margins, columns, card height, gaps and pagination. A declarative theme **does not change those values when selected or imported**. Omit `layout_geometry` or leave it empty; writing geometry there is not a way to apply a grid.

The theme describes **one reusable card**. The application repeats it for each product and places group headers outside the card grid. Do not encode 16 fixed card positions in the theme. Rows are calculated from available height and data, not from a `rows` property. There is no supported `rows` manifest field.

All layer coordinates, dimensions, font sizes and line heights are in **millimeters**, not CSS pixels. Rotation is degrees; opacity is 0–1. `reference_size_mm` is the coordinate reference for anchoring. It is **not automatic scaling**. If a 40 mm design is loaded into a 52 mm card, it does not become a proportionally stretched 52 mm design. Make the reference and assets match the target geometry.

Card width:

```text
card_w = (page_w - margin_left - margin_right - (cols - 1) * gap_x) / cols
```

For one group with enough products, the current pagination engine reserves one group header and a gap, and then one card height plus a vertical gap for each row, including the last row:

```text
usable_h = page_h - margin_top - margin_bottom - page_header_h - page_footer_h
group_slot = header_h + gap_y
row_slot = card_h + gap_y
rows_for_one_group = floor((usable_h - group_slot) / row_slot)
```

Additional groups consume additional header slots and start fresh rows. A short group, the last page, manual page breaks, hidden products and a sparse preview can show fewer products than the geometric maximum. A full 4×4 demonstration needs **at least 16 products in one group**, with no manual break. Do not invent or duplicate products in the user's real catalog to fill empty cells.

### Verified geometry targets

| Setting | A4, four rows | Compact reference, three rows |
| --- | ---: | ---: |
| Paper width × height | 210 × 297 mm | 210 × 160 mm |
| Left/right margins | 12 / 12 mm | 12 / 12 mm |
| Top/bottom margins | 12 / 12 mm | 5 / 5 mm |
| Columns | 4 | 4 |
| Card width × height | 44.25 × 52 mm | 44.25 × 40 mm |
| Horizontal/vertical gaps | 3 / 3 mm | 3 / 3 mm |
| Group header height | 9 mm | 9 mm |
| Page header height | 0 mm | 0 mm |
| Page footer height | 6 mm | 6 mm |
| Rows with one group | 4 | 3 |
| Products in a full grid | 16 | 12 |

The A4 calculation is `floor((267 - 12) / 55) = 4`. Design a footer layout only if you document a positive project footer region. With a zero region height it is omitted and a warning is reported. The same applies to page headers. The small starter below does not declare a page footer and works with either a zero or positive reserved footer region.

## 3. Root manifest

Required keys: `id`, `name`, `version`, `api`, `controls`, `design`.

| Key | Contract |
| --- | --- |
| `id` | English CSS-safe identifier: `[a-z][a-z0-9_-]*`, at most 100 characters |
| `name` | Nonempty display name, at most 160 characters; any language |
| `version` | Three numeric components, e.g. `1.0.0` |
| `api` | Exactly `2` |
| `controls` | Array, at most 25 entries; `[]` is valid |
| `design.version` | Exactly `1` |
| `design.layouts` | At least one supported scope |
| `description` | Optional, at most 4000 characters |
| `preview` | Optional, exactly `preview.png` when the file exists |
| `meta` | Optional branding: `name`, `cover_title`, `cover_sub`, `footer`, `logo` |
| `values` | Optional saved overrides; prefer omitting for a new theme |
| `parts`, `locked_parts` | Omit or use empty arrays in this package format |

`$schema: "urn:catalog-studio:theme:v2"` is an optional contract identifier, not a downloadable URL. Unknown root keys are rejected. The application assigns a fresh import ID and retains an independent copy of all package assets.

`meta.logo`, when provided, is an empty string or a local `assets/...` path. For a usable logo binding choose a PNG/JPEG. Brand metadata fills brand bindings; it does not replace actual product data.

## 4. Layout scopes and allowed data

| Scope | Container size | Additional bindings beyond branding |
| --- | --- | --- |
| `card` | Actual engine card width/height | `item.name`, `item.code`, `item.price`, `item.image`, `item.extra.extra1`, `item.extra.extra2`, `item.extra.extra3` |
| `section_header` | Content width × project `header_h` | `group.title`, `group.image`, `group.path`, `page.number`, `page.total` |
| `page_header` | Content width × project `page_header_h` | `page.number`, `page.total` |
| `page_footer` | Content width × project `page_footer_h` | `page.number`, `page.total` |
| `cover` | Full project page | `page.number`, `page.total` |
| `back` | Full project page | `page.number`, `page.total` |

Every scope can also bind `brand.name`, `brand.cover_title`, `brand.cover_sub`, `brand.footer`, `brand.logo`. Product bindings are only valid in `card`. Group bindings are only valid in `section_header`. Page bindings are invalid in a card.

These are the only layout scopes. `category_intro`, a custom `products` layout, HTML templates and JavaScript expressions are unsupported in a declarative package. A missing scope falls back to the application's standard template for that scope. The application supplies the standard `soft-cards` print template; there is no need to include it.

Each layout requires:

```json
{
  "reference_size_mm": {"w": 44.25, "h": 52},
  "clip": "bounds",
  "layers": []
}
```

There may be at most 100 layers per layout. Reference dimensions must be positive and at most 1000 mm. Header/footer layouts can optionally set `page_types` to a nonempty unique list drawn from `products`, `cover`, `back`, `index`, `static`; the default is `["products"]`. Page headers/footers are positioned inside the top/bottom margins' inner boundaries, and their height reduces space available to products.

## 5. Layers

Layers appear back-to-front in array order. IDs must be **globally unique across all scopes**, lowercase English matching `[a-z][a-z0-9-]*`, at most 100 characters. Layer IDs cannot contain underscores.

Every layer requires `id`, nonempty `name`, `type`, and `defaults.x/y/w/h`. Types:

| Type | Required field | Use |
| --- | --- | --- |
| `svg` | `asset` | Editable vector decoration; prefer `role: "decoration"` |
| `image` | `asset` | Local PNG/JPEG decoration or fixed picture |
| `binding` | `binding` | A whitelisted dynamic value from section 4 |
| `text` | `text` | A fixed, editable slogan or label |

`asset` uses a forward-slash relative path such as `assets/svg/card.svg`. Use ASCII letters, digits, underscores, dots, slashes and hyphens in asset paths. Never use `..`, absolute paths or backslashes.

Default properties:

| Property | Valid values / default |
| --- | --- |
| `x`, `y` | -1000 to 1000 mm, relative to the current scope |
| `w`, `h` | 0.5 to 1000 mm |
| `rotation` | -360 to 360 degrees; default 0 |
| `opacity` | 0 to 1; default 1 |
| `visible` | Boolean; default true |
| `locked` | Boolean; default false |
| `keep_ratio` | Boolean; default true; use false for text |
| `allow_overlap` | Boolean; default false |
| `anchor` | `{"x":"left","y":"top"}` by default; x: left/center/right, y: top/center/bottom |
| `fit` | `contain` by default; `cover` is only allowed for SVG layers |
| `color` | Optional six-digit hex color, e.g. `#FFFFFF` |

For **every text layer or text binding**, supply all five additional defaults: `font-size`, `line-height`, `align`, `pad-top`, `pad-bottom`. Font size and line height are 0.5–1000 mm, padding is 0–1000 mm, and alignment is `left`, `center` or `right`. `lines` is a top-level layer integer, 1–100, default 2. Text is clipped/line-clamped to its box: provide enough height for actual font metrics and test long names. There is no layer-level `font-weight`, `font-style`, font family, auto-fit or arbitrary CSS property. Use the standard global controls for font family and bold product names.

Anchoring offsets the layer when the actual scope size differs from the reference; it does not resize its width or height. For example, bottom anchoring keeps a label the same distance from the bottom. Design the background at the actual intended size rather than depending on anchors to stretch it.

`item.image`, `group.image` and `brand.logo` are image bindings. Images use contain, preserve their aspect ratio and do not automatically remove an opaque white background. Recommend transparent PNG product photos when matching a dark reference. Keep product images dynamic; do not place a different fixed tool in each theme cell.

`item.price` is already formatted by the application with project currency and digit settings. Do not append a fixed currency to it. `extra1/extra2/extra3` need mapped spreadsheet columns. If an optional field is absent, hide its layer or document the expected warning. Missing values never create replacement sample data.

Prefer no constraints for initial themes. Advanced layers may use `constraints.locked_axis` (`""`, `x`, `y`, `both`), `resizable`, `min`, `max`; these do not implement automatic responsive layout.

## 6. Controls and values

For a minimal package use `controls: []`. To set the page background, fonts, base card colors and related standard appearance, declare matching standard controls with defaults. Merely adding an undeclared value creates an unknown-control warning, which package import rejects.

Every control requires `id`, `name`, `type`, `default`, `group`, `help`, `affects`. `affects` is a nonempty unique list of page types from section 4. Use the correct standard type and bounds:

| Standard IDs | Type / bounds |
| --- | --- |
| `accent`, `page_bg`, `header_bg`, `header_text`, `card_bg`, `card_text`, `card_sub`, `toc_text`, `footer_text`, `card_border_color` | `color`, six-digit hex |
| `card_radius` | `number`, 0–10 mm |
| `card_border_w`, `deco_line_w` | `number`, 0–2 mm |
| `img_pad` | `number`, 0–6 mm |
| `name_size`, `price_size` | `number`, 1.5–6 mm |
| `header_size` | `number`, 2–9 mm |
| `footer_size` | `number`, 1.5–4 mm |
| `name_bold` | `bool` |
| `font_family` | `choice`, options exactly `["IRANSans", "Tahoma", "Segoe UI"]` |
| `header_align` | `choice`, options exactly `["وسط", "راست", "کاشی"]` |

Declare numeric controls with `min`, `max`, `step`, `unit: "mm"`. Choose defaults within the ranges. The built-in renderer supplies omitted standard defaults. Layer font sizes are controlled by their own defaults, not automatically by `name_size` or `price_size`. A layer's explicit color overrides the base text color. SVG fills are literal SVG artwork: declaring `accent` does not recolor a fixed yellow SVG. Do not promise arbitrary custom controls will affect rendering; there is no general declarative expression system connecting them to layers.

For saved layer overrides use keys such as `layer-product-name-x`, `layer-product-name-visible`, `layer-product-name-color`. Order override: `layout-card-order`, an array containing every card layer ID exactly once. It is easier and safer to put the intended initial design into layer defaults and omit `values`. Do not serialize generated runtime controls blindly into a fresh manifest.

## 7. SVG and image requirements

Use `<svg xmlns="http://www.w3.org/2000/svg" width="44.25mm" height="52mm" viewBox="0 0 442.5 520">`. Physical dimensions and viewBox aspect ratio should agree. A viewBox-only SVG is accepted but inferred at a suggested 40 mm width, so explicit units are preferable.

Allowed SVG elements are: `svg`, `g`, `defs`, `path`, `rect`, `circle`, `ellipse`, `line`, `polyline`, `polygon`, `linearGradient`, `radialGradient`, `stop`, `clipPath`, `use`, `image`, `title`, `desc`. Use static shapes, transforms, gradients and local clip paths. References must be internal `url(#id)` / `href="#id"`, must resolve, and must not be recursive. Use direct presentation attributes instead of arbitrary stylesheet code.

Unsupported: SVG `<text>` (convert decorative lettering to paths), `filter`/blur/drop-shadow filters, masks, patterns, animation, scripts, event handlers, foreignObject, external links, CSS imports, DTDs and entities. Simulate shadows with extra translucent shapes or gradients. Keep actual product text as text bindings, not paths. Do not use `currentColor`, CSS variables or unsupported SVG attributes as a substitute for the contract. All colors and references should be self-contained. Embedded raster images are limited to valid PNG/JPEG data URIs; an SVG wrapping a flattened page is not an editable reconstruction.

Package limits: at most 512 entries; archive up to 32 MiB; expanded total up to 64 MiB; any file up to 16 MiB; manifest up to 1 MiB. Each SVG up to 2 MiB, 5000 nodes, depth 64, total path/points length 500,000 characters. PNG/JPEG images must decode and have at most 16 million pixels. Archive compression ratios above 200 are rejected. Avoid extreme whitespace/padding repetition that produces excessive compression. Case-insensitive duplicate paths and Windows reserved names are rejected.

## 8. Complete minimal starter (two files)

This is a valid starting point for an A4 four-column design with 52 mm cards. Replace the decoration and adapt the positions to the reference. The starter includes a hidden price layer and no subtitle requirement.

**`theme.json`**

```json
{
  "$schema": "urn:catalog-studio:theme:v2",
  "id": "reference-theme",
  "name": "Reference Theme",
  "version": "1.0.0",
  "api": 2,
  "controls": [
    {"id":"page_bg","name":"Page background","type":"color","default":"#202B34","group":"Colors","help":"Background of printed pages","affects":["products","cover","back","index","static"]},
    {"id":"card_bg","name":"Card base","type":"color","default":"#303940","group":"Colors","help":"Background underneath the vector card","affects":["products"]},
    {"id":"card_text","name":"Text color","type":"color","default":"#F2F4F5","group":"Colors","help":"Default text color","affects":["products","cover","index"]},
    {"id":"card_sub","name":"Secondary text","type":"color","default":"#C3CCD1","group":"Colors","help":"Default code and price color","affects":["products"]},
    {"id":"card_border_w","name":"Extra border","type":"number","default":0,"min":0,"max":2,"step":0.1,"unit":"mm","group":"Card","help":"The SVG already draws the border","affects":["products"]}
  ],
  "design": {
    "version": 1,
    "layouts": {
      "card": {
        "reference_size_mm": {"w":44.25,"h":52},
        "clip":"bounds",
        "layers": [
          {"id":"card-surface","name":"Vector card","type":"svg","role":"decoration","asset":"assets/svg/card.svg","defaults":{"x":0,"y":0,"w":44.25,"h":52}},
          {"id":"product-image","name":"Product photo","type":"binding","role":"content","binding":"item.image","defaults":{"x":4,"y":3,"w":36.25,"h":32}},
          {"id":"product-name","name":"Product name","type":"binding","role":"content","binding":"item.name","lines":2,"defaults":{"x":3,"y":36,"w":38.25,"h":9,"font-size":2.8,"line-height":4,"align":"center","pad-top":0,"pad-bottom":0,"keep_ratio":false}},
          {"id":"product-code","name":"Product code","type":"binding","role":"content","binding":"item.code","lines":1,"defaults":{"x":3,"y":46,"w":16,"h":4,"font-size":2,"line-height":3,"align":"left","pad-top":0,"pad-bottom":0,"keep_ratio":false,"color":"#B9C4CB"}},
          {"id":"product-price","name":"Optional price","type":"binding","role":"content","binding":"item.price","lines":1,"defaults":{"x":20,"y":46,"w":21.25,"h":4,"font-size":2,"line-height":3,"align":"right","pad-top":0,"pad-bottom":0,"keep_ratio":false,"visible":false}}
        ]
      }
    }
  }
}
```

**`assets/svg/card.svg`**

```xml
<svg xmlns="http://www.w3.org/2000/svg" width="44.25mm" height="52mm" viewBox="0 0 442.5 520">
  <defs>
    <linearGradient id="metal" x1="0" y1="0" x2="1" y2="1">
      <stop stop-color="#63717B"/>
      <stop offset="1" stop-color="#2C3339"/>
    </linearGradient>
  </defs>
  <rect x="3" y="3" width="436.5" height="514" rx="24" fill="url(#metal)" stroke="#96A2AB" stroke-width="3"/>
  <path d="M28 9H414" stroke="#FFFFFF" stroke-opacity=".15" stroke-width="2"/>
</svg>
```

Do not include Markdown fences in the actual files. Do not declare a preview before creating it. The supplied `starter/` folder in the companion authoring kit contains these two files verbatim and has been checked by the application's importer.

## 9. Packaging without the application

If you have Python but not Catalog Studio, this is enough to produce the archive after creating the folder. Run it outside the package folder; it refuses to overwrite an existing archive:

```python
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

source = Path("my-theme")
assert (source / "theme.json").is_file()
with ZipFile("my-theme.tkt", "x", compression=ZIP_DEFLATED) as archive:
    for path in sorted(source.rglob("*")):
        if path.is_file():
            archive.write(path, path.relative_to(source).as_posix())
```

If the companion `theme-v2.schema.json` is available, validate the manifest using `jsonschema.Draft202012Validator`. Schema validation alone does not prove SVG validity, scope bindings, control limits or application rendering. Report these limits honestly.

## 10. Verification with Catalog Studio available

Run from the application project root with its existing dependencies:

```python
from pathlib import Path
import tempfile
from catstudio.core.theme_package import export_theme_package, import_theme_package

export_theme_package("my-theme", "my-theme.tkt")
with tempfile.TemporaryDirectory() as temporary:
    theme, warnings = import_theme_package("my-theme.tkt", Path(temporary) / "gallery")
    assert not warnings, warnings
    assert theme.api == 2
```

Use `export_theme_package` instead of ordinary ZIP creation when the application is available: it validates before exporting. Existing archives are never silently overwritten. Import validates SVGs/images, file limits and manifest semantics, assigns a new ID, and publishes only after successful validation.

For a complete visual check, import through **Appearance → Import .tkt package** (`ظاهر ← ورود بستهٔ .tkt`), configure the documented project geometry, load a fixture with 16 distinct products in one group, and build the real PDF. Check all four rows, names, image positions, long text, prices when enabled, page boundaries and group continuation. Also test a second page with different products. Never replace the user's real catalog with the fixture. Save fixtures separately.

The final print path is HTML → Chromium → PDF. PNG evidence should be rendered from this PDF, for example with the application's `pypdfium2` dependency. Verify the **imported** package after moving it away from its source directory so no absolute source paths accidentally mask missing assets. UI import warnings must be empty; render-time warnings must be reported and understood. A message about added PDF bookmarks is informational.

## 11. Completion checklist for the AI

- Deliver actual source files and a `.tkt`, or complete file contents if file attachments are unavailable.
- Match the agreed card size and reference style. State visual approximations.
- Use dynamic, distinct product data; no fixed grid screenshot or baked-in product labels.
- Keep JSON, SVG and assets local and within limits; no application modifications needed.
- Describe exact page geometry and optional spreadsheet mappings in the README.
- Explain that selecting the theme preserves the project's existing geometry.
- Confirm whether a full 4×4/16-product print test was performed; do not substitute a 12-product preview.
- Identify whether preview.png is an application PDF render or an unverified mockup.
- State schema/import/render/UI checks separately, including any unavailable checks.

This contract is for the currently implemented declarative importer. If a future application version changes it, use the schema and validator from that installed version.
