"""Phase 3.6-1: actual Qt gestures, immutable assets and print PDF vectors."""

import copy
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
import platform
from dataclasses import replace

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QPointF, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QPushButton  # noqa: E402
from pypdf import PdfReader  # noqa: E402
import pypdfium2 as pdfium  # noqa: E402
from catstudio.core.layers import card_layers, current, layer_key, ordered_layers, convert_card  # noqa: E402
from catstudio.core.parts import key  # noqa: E402
from catstudio.core.renderer import build_pdf  # noqa: E402
from catstudio.core.session import Session  # noqa: E402
from catstudio.core.structure import build_page_plan  # noqa: E402
from catstudio.core.svg_assets import inspect_svg  # noqa: E402
from catstudio.core.theme_engine import theme_soft_cards, theme_rows, load_theme, save_theme  # noqa: E402
from catstudio.gui.part_editor import PartEditor  # noqa: E402
from catstudio.gui.preview import preview_session  # noqa: E402
from part_editor_test import app, wait, stable, drag, part_box, sample_product_image, pdf_glyph_bounds  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SHOTS = ROOT / "tests/shots"
RED = ROOT / "examples/svg-layers/red-accent.svg"
GRAY = ROOT / "examples/svg-layers/gray-accent.svg"
RESULTS = []
METRICS = {}


def check(name, condition, detail=""):
    RESULTS.append({"name":name,"passed":bool(condition),"detail":detail})
    print(("PASS " if condition else "FAIL ")+name+" "+str(detail),flush=True)
    if not condition:
        raise AssertionError(name)


def reject(path, source):
    path.write_text(source,encoding="utf-8")
    try:
        inspect_svg(path)
        return False
    except ValueError:
        return True


def red_paths(pdf):
    """Get actual PDF path coordinates for the red demo, recursively in forms."""
    with pdfium.PdfDocument(pdf) as document:
        page = document[0]
        matches = []
        def walk(form=None, parent=None):
            parent = parent or pdfium.PdfMatrix()
            for obj in page.get_objects(form=form,max_depth=1):
                if obj.type == pdfium.raw.FPDF_PAGEOBJ_PATH:
                    r,g,b,a = (__import__('ctypes').c_uint() for _ in range(4))
                    pdfium.raw.FPDFPageObj_GetStrokeColor(obj.raw,r,g,b,a)
                    if abs(r.value-213)<3 and abs(g.value-43)<3:
                        matches.append(parent.on_rect(*obj.get_bounds()))
                elif obj.type == pdfium.raw.FPDF_PAGEOBJ_FORM:
                    walk(obj,obj.get_matrix().multiply(parent))
        walk()
        return matches


def main():
    SHOTS.mkdir(exist_ok=True)
    METRICS.update(system=platform.platform(),processor=os.environ.get("PROCESSOR_IDENTIFIER",""),
                   python=platform.python_version(),svg_bytes=RED.stat().st_size,
                   svg_nodes=inspect_svg(RED).nodes,live_all_scale=.6)
    with tempfile.TemporaryDirectory(prefix="cs_svg_layers_") as temporary:
        folder = Path(temporary)
        invalid = folder/"invalid.svg"
        prefix = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">'
        for title, body in (("script","<script>alert(1)</script>"),
                ("event",'<path onload="alert(1)"/>'),
                ("external",'<image href="https://example.com/x.png"/>'),
                ("filter",'<filter id="blur"/>'),("text",'<text>ABC</text>'),
                ("broken_reference",'<path fill="url(#missing)"/>'),
                ("recursive",'<g id="x"><use href="#x"/></g>'),
                ("foreign",'<foreignObject/>')):
            check("reject_"+title,reject(invalid,prefix+body+"</svg>"))
        check("reject_xxe",reject(invalid,'<!DOCTYPE svg [<!ENTITY x SYSTEM "file:///C:/Windows/win.ini">]>'+prefix+'<desc>&x;</desc></svg>'))
        check("reject_oversize",reject(invalid,prefix+" "*(2*1024*1024)+"</svg>"))
        check("reject_many_nodes",reject(invalid,prefix+"<path/>"*5001+"</svg>"))
        expansion = '<path id="g0" d="M0 0H1V1Z"/>'
        for i in range(1,9):
            expansion += f'<g id="g{i}">' + f'<use href="#g{i-1}"/>'*10 + '</g>'
        check("reject_reference_expansion",reject(invalid,prefix+expansion+"</svg>"))
        check("reject_missing_size",reject(invalid,'<svg xmlns="http://www.w3.org/2000/svg"/>'))
        info = inspect_svg(RED)
        check("physical_dimensions",info.width==25 and info.height==18,info.report)
        invalid.write_text(prefix+'<defs><linearGradient id="a"><stop offset="0" stop-color="red"/></linearGradient></defs><path fill="url(#a)" d="M0 0H10V10Z"/></svg>',encoding="utf-8")
        check("accept_gradient_viewbox",inspect_svg(invalid).width==40)
        original = theme_soft_cards()
        source = Path(original.folder,"theme.json").read_bytes()
        save_theme(original,str(folder/"legacy"))
        theme,_ = load_theme(str(folder/"legacy"))
        session,_ = preview_session(Session())
        base_items = session.data.items
        session.data.items = [replace(base_items[i%len(base_items)],code=f"SVG-{i:03}") for i in range(100)]
        image = sample_product_image(str(folder))
        session.data.image_map = {item.code:image for item in session.data.items}
        session.plan = build_page_plan(session.data,session.struct,session.geom,session.statics,ov=session.overrides)
        session.theme = theme
        editor = PartEditor(session,theme,persist=True)
        editor.show()
        try:
            stable(editor)
            geometry = copy.deepcopy(vars(session.geom))
            editor.save_as(str(folder/"design"),"آزمون لایه‌ها",convert=True)
            stable(editor)
            check("explicit_conversion_keeps_original",Path(original.folder,"theme.json").read_bytes()==source)
            check("conversion_keeps_geometry",vars(session.geom)==geometry)
            check("conversion_api2",theme.api==2 and len(card_layers(theme))==4)
            check("data_text_is_real_pdf_text",bool(pdf_glyph_bounds(editor,"layer-price")))
            editor.canvas.select_part("layer-name")
            font_size = theme.num("layer-name-font-size")
            editor.layer_editors["font-size"].setValue(font_size+.2)
            stable(editor)
            check("converted_text_controls_remain_editable",abs(theme.num("layer-name-font-size")-font_size-.2)<.01)
            editor.undo_stack.undo()
            stable(editor)
            red_id = editor.insert_svg(str(RED),"خط و مثلث قرمز")
            stable(editor)
            pid = "layer-"+red_id
            editor.change_layer("x",3)
            editor.change_layer("y",12)
            stable(editor)
            printed_before = red_paths(editor.last_result["pdf"])
            check("svg_printed_as_vector",len(printed_before)>=2,len(printed_before))
            undo_count = editor.undo_stack.count()
            drag(editor,part_box(editor,pid).center(),QPointF(5,0))
            check("svg_drag_5mm",abs(theme.num(layer_key(red_id,"x"))-8)<.2)
            check("drag_is_one_undo",editor.undo_stack.count()==undo_count+1)
            printed_after = red_paths(editor.last_result["pdf"])
            check("actual_pdf_paths_move_5mm",len(printed_after)==len(printed_before) and all(
                abs((after[0]-before[0])*25.4/72-5)<.2 for before,after in zip(printed_before,printed_after)),
                sorted({round((after[0]-before[0])*25.4/72,3) for before,after in zip(printed_before,printed_after)}))
            layer = editor.selected_layer()
            ratio = current(theme,layer,"w")/current(theme,layer,"h")
            drag(editor,editor.canvas.handles(part_box(editor,pid),pid)[4].center(),QPointF(3,2))
            check("resize_preserves_ratio",abs(current(theme,layer,"w")/current(theme,layer,"h")-ratio)<.01)
            editor.layer_editors["rotation"].setValue(25)
            editor.layer_editors["opacity"].setValue(65)
            stable(editor)
            check("rotation_opacity_panel",theme.num(key(pid,"rotation"))==25 and theme.num(key(pid,"opacity"))==.65)
            check("rotation_in_print_geometry",any(p["id"]==pid and p["rotation"]==25 for p in editor.last_result["metrics"]["parts"]))
            handle = editor.canvas.handles(part_box(editor,pid),pid)[4].center()
            check("rotated_handle_matches_polygon",abs(handle.x()-part_box(editor,pid).right())>1)
            drag(editor,handle,QPointF(2,2))
            check("rotated_resize_keeps_ratio",abs(theme.num(key(pid,"w"))/theme.num(key(pid,"h"))-ratio)<.01)
            editor.duplicate_layer()
            stable(editor)
            duplicate = editor.selected_layer()
            check("duplicate_independent_id",duplicate["id"]!=red_id)
            asset_before = current(theme,card_layers(theme)[4],"asset")
            editor.replace_svg(str(GRAY))
            editor.change_layer("w",37)
            QTest.mouseClick(next(button for button in editor.findChildren(QPushButton) if button.text()=="آخر"),Qt.MouseButton.LeftButton)
            stable(editor)
            check("replacement_does_not_change_shared_asset",current(theme,card_layers(theme)[4],"asset")==asset_before
                  and current(theme,duplicate,"asset")!=asset_before)
            check("sent_behind_product_image",ordered_layers(theme)[0]["id"]==duplicate["id"])
            editor.canvas.select_part(pid)
            item = next(editor.layer_list.item(i) for i in range(editor.layer_list.count())
                        if editor.layer_list.item(i).data(Qt.ItemDataRole.UserRole)=="layer-"+duplicate["id"])
            editor.layer_list.scrollToItem(item)
            QTest.mouseClick(editor.layer_list.viewport(),Qt.MouseButton.LeftButton,
                             pos=editor.layer_list.visualItemRect(item).center())
            check("select_back_layer_from_panel",editor.canvas.selected=="layer-"+duplicate["id"])
            editor.grab().save(str(SHOTS/"phase3_6_1_editor.png"))
            check("background_decoration_no_false_collision","layer-"+duplicate["id"] not in editor.canvas.collisions)
            # Phase 3.6-2 warns when foreground artwork covers text unless the
            # author explicitly permits that overlap.
            editor.canvas.select_part(pid)
            editor.change_layer("allow_overlap",True)
            stable(editor)
            check("explicit_decoration_overlap",pid not in editor.canvas.collisions)
            editor.canvas.select_part("layer-"+duplicate["id"])
            editor.layer_visible.setChecked(False)
            stable(editor)
            check("hidden_not_in_print_metrics",not any(p["id"]=="layer-"+duplicate["id"] for p in editor.last_result["metrics"]["parts"]))
            editor.layer_visible.setChecked(True)
            editor.lock_button.setChecked(True)
            stable(editor)
            old_x = current(theme,duplicate,"x")
            editor.canvas.setFocus()
            QTest.keyClick(editor.canvas,Qt.Key.Key_Right)
            check("locked_layer_ignores_keys",current(theme,duplicate,"x")==old_x)
            editor.lock_button.setChecked(False)
            stable(editor)
            editor.delete_layer()
            stable(editor)
            check("delete_structure",len(card_layers(theme))==5)
            editor.canvas.setFocus()
            QTest.keyClick(editor.canvas,Qt.Key.Key_Z,Qt.KeyboardModifier.ControlModifier)
            stable(editor)
            check("undo_restores_structure_and_asset",len(card_layers(theme))==6)
            QTest.keyClick(editor.canvas,Qt.Key.Key_Y,Qt.KeyboardModifier.ControlModifier)
            stable(editor)
            check("redo_deletes_structure",len(card_layers(theme))==5)
            editor.undo_stack.undo()
            stable(editor)
            # Exercise both kinds of view with 100 products and 10 SVG decorations.
            for i in range(8):
                editor.insert_svg(str(RED),f"تزئین {i+1}")
            stable(editor)
            editor.canvas.select_part(pid)
            editor.change_layer("rotation",0)
            stable(editor)
            performance = {}
            process_id = editor.worker.renderer.process.pid
            for mode in ("card","all"):
                editor.mode.setCurrentIndex(editor.mode.findData(mode))
                stable(editor)
                wait(lambda:editor.live.ready)
                images = []
                capture = lambda frame:images.append(frame["image"])
                editor.live.frame.connect(capture)
                drag(editor,part_box(editor,pid).center(),QPointF(2,0),steps=48,delay=35)
                editor.live.frame.disconnect(capture)
                arrivals = editor.live_arrivals
                fps = (len(arrivals)-1)/(arrivals[-1]-arrivals[0]) if len(arrivals)>1 else 0
                performance[mode] = {"frames":len(arrivals),"displayed_fps":fps,
                    "different_images":len(set(images)),"pdf_seconds":editor.last_result["seconds"],
                    "frame_seconds":list(editor.live_times),
                    "visible_cards":len(editor.canvas.card_boxes)}
                check("live_frames_change_"+mode,len(set(images))>=3,performance[mode])
            METRICS.update(performance=performance,products=100,svg_layers=10)
            check("one_owned_print_process",editor.worker.renderer.process.pid==process_id)
            editor.grab().save(str(SHOTS/"phase3_6_1_all_cards.png"))
            editor.last_result["pdf_image"].save(str(SHOTS/"phase3_6_1_print.png"))
            shutil.copy2(editor.last_result["pdf"],SHOTS/"phase3_6_1_print.pdf")
            reloaded,_ = load_theme(theme.folder)
            check("reload_structure_and_values",reloaded.design==theme.design and reloaded.controls==theme.controls)
            portable = folder/"portable"
            save_theme(theme,str(portable))
            check("portable_reopen",len(card_layers(load_theme(str(portable))[0]))==14)
            original_json = (portable/"theme.json").read_text(encoding="utf-8")
            for label, mutate in (("bad_order",lambda data:data["values"].update({"layout-card-order":[red_id]})),
                    ("escaping_asset",lambda data:data["values"].update({layer_key(red_id,"asset"):"assets/../../red.svg"})),
                    ("duplicate_id",lambda data:data["design"]["layouts"]["card"]["layers"].append(copy.deepcopy(data["design"]["layouts"]["card"]["layers"][0]))),
                    ("unknown_api",lambda data:data.update({"api":99}))):
                data = json.loads(original_json)
                mutate(data)
                (portable/"theme.json").write_text(json.dumps(data,ensure_ascii=False),encoding="utf-8")
                try:
                    load_theme(str(portable))
                    rejected = False
                except ValueError:
                    rejected = True
                check("reject_theme_"+label,rejected)
            (portable/"theme.json").write_text(original_json,encoding="utf-8")
            # Invalid input must leave the complete document untouched.
            snapshot = editor.snapshot()
            invalid.write_text(prefix+"<script/></svg>",encoding="utf-8")
            try:
                editor.insert_svg(str(invalid))
            except ValueError:
                pass
            check("failed_import_atomic",snapshot==editor.snapshot())
            pdf = folder/"full.pdf"
            started = time.perf_counter()
            build_pdf(session,theme,str(pdf))
            METRICS["full_pdf_seconds"] = time.perf_counter()-started
            check("full_catalog_build",len(PdfReader(pdf).pages)==len(session.plan.pages))
            check("real_text_in_pdf",any(p.extract_text().strip() for p in PdfReader(pdf).pages))
            shutil.copy2(pdf,SHOTS/"phase3_6_1_catalog.pdf")
            rows = convert_card(theme_rows(),session.geom.card_w,session.geom.card_h)
            save_theme(rows,str(folder/"rows-design"))
            check("rows_conversion_loads",load_theme(str(folder/"rows-design"))[0].api==2)
            # Export a clean two-decoration example, separate from the stress fixture.
            for layer in list(card_layers(theme)):
                if layer["type"] == "svg" and layer["id"] not in (red_id,duplicate["id"]):
                    editor.canvas.selected = "layer-"+layer["id"]
                    editor.delete_layer()
            for identifier, width, x, y, opacity in ((red_id,15,2,2,1),(duplicate["id"],37,2,7,.5)):
                editor.canvas.select_part("layer-"+identifier)
                for prop,value in (("rotation",0),("w",width),("x",x),("y",y),("opacity",opacity)):
                    editor.change_layer(prop,value)
            stable(editor)
            editor.mode.setCurrentIndex(editor.mode.findData("card"))
            stable(editor)
            editor.grab().save(str(SHOTS/"phase3_6_1_example_editor.png"))
            editor.last_result["pdf_image"].save(str(SHOTS/"phase3_6_1_example_print.png"))
            example = copy.deepcopy(theme)
            example.id,example.name = "svg-card-demo","نمونه‌ی کارت با SVG"
            save_theme(example,str(ROOT/"examples/svg-card-demo"))
            shutil.copy2(ROOT/"examples/svg-layers/LICENSE.txt",ROOT/"examples/svg-card-demo/LICENSE.txt")
            editor.last_result["pdf_image"].save(str(ROOT/"examples/svg-card-demo/preview.png"))
            check("editable_demo_reopens",len(card_layers(load_theme(str(ROOT/"examples/svg-card-demo"))[0]))==6)
        finally:
            editor.close()
            app.processEvents()
        check("worker_stops",not editor.worker.isRunning())
    return 0


if __name__ == "__main__":
    try:
        status = main()
    finally:
        METRICS["tests"] = RESULTS
        (SHOTS/"phase3_6_1_metrics.json").write_text(json.dumps(METRICS,ensure_ascii=False,indent=2),encoding="utf-8")
    sys.exit(status)
