"""Phase 3.6-2: repeated scope data, anchors, real Qt edits and print PDFs."""

import copy
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from dataclasses import replace

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8")

from PySide6.QtCore import QPointF  # noqa: E402
from pypdf import PdfReader  # noqa: E402
import pypdfium2 as pdfium  # noqa: E402
from catstudio.core.layers import (convert_card, validate_design,
                                   current, all_layers, anchor_offset)  # noqa: E402
from catstudio.core.renderer import build_pdf, _render_html  # noqa: E402
from catstudio.core.session import Session  # noqa: E402
from catstudio.core.structure import build_page_plan  # noqa: E402
from catstudio.core.theme_engine import theme_soft_cards, save_theme, load_theme  # noqa: E402
from catstudio.gui.part_editor import PartEditor  # noqa: E402
from catstudio.gui.preview import preview_session  # noqa: E402
from part_editor_test import app, stable, drag, part_box, pdf_glyph_bounds, sample_product_image  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SHOTS = ROOT/"tests/shots"
RESULTS = []


def check(name, condition, detail=""):
    RESULTS.append({"name":name,"passed":bool(condition),"detail":detail})
    print(("PASS " if condition else "FAIL ")+name+" "+str(detail),flush=True)
    if not condition:
        raise AssertionError(name)


def set_layer(editor, identifier, **changes):
    before = editor.snapshot()
    editor.theme.controls.update({"layer-"+identifier+"-"+key:value for key,value in changes.items()})
    editor._push_layer_change(before,"آزمون مشخصات")
    stable(editor)


def word_left(editor, word):
    with pdfium.PdfDocument(editor.last_result["pdf"]) as document:
        page = document[0]
        text = page.get_textpage()
        search = text.search(word)
        found = search.get_next()
        if found is None:
            raise AssertionError("Printed word missing: "+word)
        left = min(text.get_charbox(index)[0] for index in range(found[0],found[0]+found[1]))
        search.close()
        text.close()
        page.close()
        return left*25.4/72-editor.last_result["metrics"]["cards"][0]["x"]


def main():
    SHOTS.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="cs_template_layers_") as temporary:
        folder = Path(temporary)
        session,_ = preview_session(Session())
        session.statics.back_cover_enabled = True
        session.geom.page_header_h = 10
        session.geom.page_footer_h = 10
        session.struct.merge_threshold = 1
        session.struct.dim2_enabled = False
        source = session.data.items
        session.data.items = [replace(source[index%len(source)],code=f"ITEM-{index}",
                                     dim1=["ParentA" if index<48 else "ParentB"],dim1b=["Shared"])
                              for index in range(50)]
        session.data.dim1_values = ["ParentA","ParentB"]
        session.data.dim1b_values = ["Shared"]
        image = sample_product_image(str(folder))
        # Distinct names, extra values and one missing price exercise real bindings.
        for index,item in enumerate(session.data.items):
            item.extra = {"extra1":"SIZE-"+chr(65+index%26)}
        session.data.items[0].price = None
        session.data.image_map = {item.code:image for item in session.data.items}
        session.plan = build_page_plan(session.data,session.struct,session.geom,session.statics)
        original_geometry = copy.deepcopy(vars(session.geom))
        theme = convert_card(theme_soft_cards(),session.geom.card_w,session.geom.card_h)
        theme.controls["layer-code-visible"] = False
        save_theme(theme,str(folder/"theme"))
        theme,_ = load_theme(str(folder/"theme"))
        editor = PartEditor(session,theme,persist=True)
        editor.show()
        try:
            stable(editor)
            identifier = editor.add_content("binding",binding="item.extra.extra1",name="مشخصات")
            stable(editor)
            set_layer(editor,identifier,x=2,y=38,w=35,h=5,**{"font-size":2,"line-height":2.7})
            check("extra_binding_printed",bool(pdf_glyph_bounds(editor,"layer-"+identifier)))
            check("all_item_values_in_html","SIZE-A" in editor.last_result["html"] and "SIZE-B" in editor.last_result["html"])
            editor.canvas.select_part("layer-"+identifier)
            editor.change_layer("anchor",{"x":"right","y":"bottom"})
            stable(editor)
            glyph_before = word_left(editor,"SIZE-A")
            raw_x = current(theme,editor.selected_layer(),"x")
            before = editor.snapshot()
            after = copy.deepcopy(before)
            after["geometry"]["margin_right"] -= 8
            editor.apply_snapshot(after,commit=True)
            stable(editor)
            offset = anchor_offset(theme,editor.selected_layer(),session.geom)
            glyph_after = word_left(editor,"SIZE-A")
            check("anchor_moves_actual_pdf_text",abs(glyph_after-glyph_before-offset[0])<.2,
                  {"movement":glyph_after-glyph_before,"offset":offset,"glyph_before":glyph_before,"glyph_after":glyph_after})
            check("anchor_keeps_reference_values",current(theme,editor.selected_layer(),"x")==raw_x)
            check("anchor_panel_effective_position",abs(editor.layer_editors["x"].value()-raw_x-offset[0])<.02)
            old_x = current(theme,editor.selected_layer(),"x")
            drag(editor,part_box(editor,"layer-"+identifier).center(),QPointF(5,0))
            check("anchor_drag_updates_reference",abs(current(theme,editor.selected_layer(),"x")-old_x-5)<.2)
            editor.undo_stack.undo()
            stable(editor)
            check("anchor_drag_undo",abs(current(theme,editor.selected_layer(),"x")-old_x)<.01)
            editor.grab().save(str(SHOTS/"phase3_6_2_card_editor.png"))

            editor.scope.setCurrentIndex(editor.scope.findData("section_header"))
            stable(editor)
            group_id = editor.add_content("binding",binding="group.title",name="عنوان گروه")
            stable(editor)
            set_layer(editor,group_id,x=2,y=1,w=150,h=7,**{"font-size":4,"line-height":5})
            check("group_text_in_pdf",bool(pdf_glyph_bounds(editor,"layer-"+group_id)))
            check("legacy_header_replaced",not any(p["id"]=="header" for p in editor.last_result["metrics"]["parts"]))
            editor.zoom.setValue(6)
            drag(editor,part_box(editor,"layer-"+group_id).center(),QPointF(5,0))
            check("group_mouse_move",abs(current(theme,editor.selected_layer(),"x")-7)<.2,current(theme,editor.selected_layer(),"x"))
            editor.zoom.setValue(3)

            editor.scope.setCurrentIndex(editor.scope.findData("page_footer"))
            stable(editor)
            footer_id = editor.add_content("binding",binding="page.number",name="شماره صفحه")
            stable(editor)
            set_layer(editor,footer_id,x=3,y=1,w=20,h=7)
            check("page_number_real_pdf_text",bool(pdf_glyph_bounds(editor,"layer-"+footer_id)))
            check("no_duplicate_legacy_footer",not any(p["id"] in ("footer","page-number") for p in editor.last_result["metrics"]["parts"]))
            editor.grab().save(str(SHOTS/"phase3_6_2_footer_editor.png"))
            editor.last_result["pdf_image"].save(str(SHOTS/"phase3_6_2_products_print.png"))

            editor.scope.setCurrentIndex(editor.scope.findData("page_header"))
            stable(editor)
            header_id = editor.add_content("text",text="CATALOG 2026",name="عنوان ثابت")
            stable(editor)
            set_layer(editor,header_id,x=5,y=1,w=130,h=7)

            editor.scope.setCurrentIndex(editor.scope.findData("cover"))
            stable(editor)
            cover_id = editor.add_content("text",text="Collection <safe> 2026",name="جلد")
            stable(editor)
            set_layer(editor,cover_id,x=15,y=25,w=160,h=20,**{"font-size":7,"line-height":9})
            check("fixed_text_escaped","&lt;safe&gt;" in editor.last_result["html"])
            image_id = editor.add_content("image",path=image,name="عکس ثابت")
            stable(editor)
            set_layer(editor,image_id,x=60,y=65,w=80,h=80)
            check("image_copied_locally",current(theme,editor.selected_layer(),"asset").startswith("assets/images/"))
            editor.grab().save(str(SHOTS/"phase3_6_2_cover_editor.png"))
            editor.last_result["pdf_image"].save(str(SHOTS/"phase3_6_2_cover_print.png"))
            set_layer(editor,image_id,x=15,y=25,w=80,h=20)
            check("foreground_image_collision","layer-"+cover_id in editor.canvas.collisions)
            editor.change_layer("allow_overlap",True)
            stable(editor)
            check("explicit_overlap_permission","layer-"+cover_id not in editor.canvas.collisions)
            editor.change_layer("visible",False)
            stable(editor)
            check("hidden_image_excluded",not any(part["id"]=="layer-"+image_id for part in editor.canvas.boxes))
            set_layer(editor,image_id,x=60,y=65,w=80,h=80,visible=True)
            editor.canvas.select_part("layer-"+cover_id)
            set_layer(editor,cover_id,text="A very long catalog description "*30,w=30,h=10,lines=1)
            clipped = next(p for p in editor.last_result["metrics"]["parts"] if p["id"]=="layer-"+cover_id)
            check("long_text_clamped",clipped["clipped"] and clipped["rect"]["h"]<10.1)
            editor.undo_stack.undo()
            stable(editor)

            editor.scope.setCurrentIndex(editor.scope.findData("back"))
            stable(editor)
            back_id = editor.add_content("text",text="Contact catalog",name="پشت جلد")
            stable(editor)
            set_layer(editor,back_id,x=15,y=30,w=150,h=15)
            check("back_scope_printed",bool(pdf_glyph_bounds(editor,"layer-"+back_id)))
            check("page_regions_reserved",session.geom.products_top==22 and session.geom.products_bottom==275)
            check("content_fits_reserved_area",all(p.used_h<=session.geom.products_bottom+.01 for p in session.plan.product_pages()))
            check("user_sizes_preserved",all(getattr(session.geom,k)==v for k,v in original_geometry.items() if k!="margin_right"))
        finally:
            editor.close()
            app.processEvents()
        reloaded,_ = load_theme(theme.folder)
        check("all_scopes_roundtrip",reloaded.design==theme.design and reloaded.controls==theme.controls)
        portable = folder/"portable"
        shutil.copytree(theme.folder,portable)
        moved,_ = load_theme(str(portable))
        pdf = SHOTS/"phase3_6_2_catalog.pdf"
        warnings,_ = build_pdf(session,moved,str(pdf))
        check("missing_price_reported",any("item.price" in warning for warning in warnings))
        reader = PdfReader(str(pdf))
        check("complete_pdf_page_count",len(reader.pages)==len(session.plan.pages))
        product_text = "\n".join(page.extract_text() for page in reader.pages)
        check("distinct_values_in_actual_pdf","SIZE-A" in product_text and "SIZE-B" in product_text)
        check("continued_and_sparse_pages",any(len(b.pages)>1 for b in session.plan.blocks) and bool(session.plan.sparse_pages()))
        with pdfium.PdfDocument(str(pdf)) as document:
            page=document[0]
            page.render(scale=1.5).to_pil().save(str(SHOTS/"phase3_6_2_final_cover.png"))
        check("stable_layer_ids",len({layer["id"] for layer in all_layers(moved)})==len(all_layers(moved)))
        invalid = copy.deepcopy(moved.design)
        invalid["layouts"]["page_footer"]["layers"][0]["binding"]="item.name"
        try:
            validate_design(invalid,moved.controls,moved.folder)
        except ValueError:
            check("reject_cross_scope_binding",True)
        else:
            check("reject_cross_scope_binding",False)
        with tempfile.TemporaryDirectory() as html_folder:
            html = _render_html(session,moved,html_folder)
            check("all_distinct_data_repeated","SIZE-A" in html and "SIZE-B" in html)
    (SHOTS/"phase3_6_2_results.json").write_text(json.dumps(RESULTS,ensure_ascii=False,indent=2),encoding="utf-8")
    print(f"PASS {len(RESULTS)} checks",flush=True)


if __name__=="__main__":
    main()
