"""Phase 3.5 acceptance through Qt events, Chromium DOM and actual print PDF."""

import json
import os
import shutil
import sys
import tempfile
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QEvent, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
from catstudio.core.session import Session  # noqa: E402
from catstudio.core.theme_engine import load_theme, save_theme, theme_rows, theme_soft_cards, validate_theme  # noqa: E402
from catstudio.gui.part_editor import PartEditor  # noqa: E402
from catstudio.gui.preview import preview_session  # noqa: E402
from catstudio.ui.softui import apply_app  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOTS = os.path.join(ROOT, "tests", "shots")
RESULTS = []
app = QApplication.instance() or QApplication([])
apply_app(app)


def check(name, condition, detail=""):
    RESULTS.append(bool(condition))
    print(("PASS " if condition else "FAIL ") + name + " " + str(detail), flush=True)


def wait(predicate, timeout=90):
    deadline = time.monotonic()+timeout
    while time.monotonic()<deadline:
        app.processEvents()
        if predicate():
            return True
        QTest.qWait(15)
    raise AssertionError("Timed out: " + str(predicate))


def stable(editor):
    try:
        def ready():
            if editor.status.text().startswith("خطا در ویرایشگر:"):
                raise AssertionError(editor.status.text())
            return (editor.last_result is not None and editor.last_result["revision"]==editor._revision
                    and bool(editor.last_result.get("pdf")))
        wait(ready)
    except AssertionError:
        import faulthandler
        faulthandler.dump_traceback()
        print("EDITOR STATUS",editor.status.text(),flush=True)
        editor.close()
        raise


def part_box(editor,pid):
    return next(part["box"] for part in editor.canvas.boxes if part["id"]==pid)


def pdf_glyph_bounds(editor, pid):
    import pypdfium2 as pdfium
    metrics = editor.last_result["metrics"]
    frame = dict(next(p["rect"] for p in metrics["parts"] if p["id"] == pid))
    frame["x"] -= metrics["page"]["x"]
    frame["y"] -= metrics["page"]["y"]
    with pdfium.PdfDocument(editor.last_result["pdf"]) as pdf:
        page = pdf[0]
        text = page.get_textpage()
        boxes = []
        for index in range(text.count_chars()):
            if not text.get_text_range(index, 1).strip():
                continue
            left, bottom, right, top = text.get_charbox(index)
            box = (left*25.4/72, (page.get_height()-top)*25.4/72,
                   right*25.4/72, (page.get_height()-bottom)*25.4/72)
            if (frame["x"] <= (box[0]+box[2])/2 <= frame["x"]+frame["w"]
                    and frame["y"] <= (box[1]+box[3])/2 <= frame["y"]+frame["h"]):
                boxes.append(box)
        text.close()
        page.close()
    if not boxes:
        raise AssertionError("No printed glyphs for "+pid)
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))


def sample_product_image(folder):
    from PIL import Image, ImageDraw
    path=os.path.join(folder,"bearing.png")
    sample=Image.new("RGBA",(300,300),(0,0,0,0))
    pen=ImageDraw.Draw(sample)
    for box,color in (((25,25,275,275),"#6b7686"),((35,35,265,265),"#c3cbd3"),
                      ((58,58,242,242),"#45515f"),((88,88,212,212),"#dce1e6"),
                      ((105,105,195,195),"#ffffff")):
        pen.ellipse(box,fill=color)
    sample.save(path)
    return path


def drag(editor,start,delta,modifiers=Qt.KeyboardModifier.AltModifier,steps=4,delay=20):
    canvas=editor.canvas
    begin=canvas.mapFromScene(start)
    QTest.mousePress(canvas.viewport(),Qt.MouseButton.LeftButton,modifiers,begin)
    for index in range(1,steps+1):
        point=canvas.mapFromScene(start+delta*(index/steps))
        event=QMouseEvent(QEvent.Type.MouseMove,QPointF(point),QPointF(canvas.viewport().mapToGlobal(point)),
                          Qt.MouseButton.NoButton,Qt.MouseButton.LeftButton,modifiers)
        app.sendEvent(canvas.viewport(),event)
        QTest.qWait(delay)
    end=canvas.mapFromScene(start+delta)
    QTest.mouseRelease(canvas.viewport(),Qt.MouseButton.LeftButton,modifiers,end)
    stable(editor)


def main():
    os.makedirs(SHOTS,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="cs_parts_acceptance_") as folder:
        sample_image=sample_product_image(folder)
        theme_folder=os.path.join(folder,"theme")
        save_theme(theme_soft_cards(),theme_folder)
        theme,_=load_theme(theme_folder)
        source=open(os.path.join(theme_folder,"theme.json"),encoding="utf-8").read()
        data=json.loads(source)
        check("auto_controls_not_duplicated", len(theme.control_defs)==21
              and len(theme.all_control_defs())>len(theme.control_defs)
              and all(not c["id"].startswith("part-") for c in data["controls"]))
        invalid=os.path.join(folder,"invalid")
        shutil.copytree(theme_folder,invalid)
        path=os.path.join(invalid,"templates","partials","card.html")
        with open(path,encoding="utf-8") as stream:
            template=stream.read()
        with open(path,"w",encoding="utf-8") as stream:
            stream.write(template.replace('data-part="price"','data-removed="price"'))
        try:
            validate_theme(invalid)
            rejected=False
        except ValueError as exc:
            rejected="price" in str(exc)
        check("declared_part_requires_template_marker",rejected)
        with open(path,"w",encoding="utf-8") as stream:
            stream.write(template)
        document=os.path.join(invalid,"templates","document.html")
        with open(document,encoding="utf-8") as stream:
            markup=stream.read()
        with open(document,"w",encoding="utf-8") as stream:
            stream.write(markup.replace("{{ parts_css }}", ""))
        try:
            validate_theme(invalid)
            rejected=False
        except ValueError as exc:
            rejected="image" in str(exc)
        check("declared_part_requires_css_variables",rejected)
        session,_=preview_session(Session())
        session.data.image_map={item.code:sample_image for item in session.data.items}
        session.theme=theme
        editor=PartEditor(session,theme,persist=True)
        editor.show()
        editor.activateWindow()
        stable(editor)
        editor.grab().save(os.path.join(SHOTS,"phase3_5_card.png"))
        original=theme.v("part-price-x")
        original_rect=next(p["local"] for p in editor.last_result["metrics"]["parts"] if p["id"]=="price")
        original_glyphs=pdf_glyph_bounds(editor,"price")
        drag(editor,part_box(editor,"price").center(),QPointF(5,0))
        rendered=next(p["local"] for p in editor.last_result["metrics"]["parts"] if p["id"]=="price")
        check("price_drag_5mm",abs(theme.v("part-price-x")-original-5)<.2,theme.v("part-price-x"))
        check("dom_moves_5mm",abs(rendered["x"]-original_rect["x"]-5)<.2,rendered)
        printed_glyphs=pdf_glyph_bounds(editor,"price")
        check("actual_pdf_glyphs_move_5mm",all(
            abs(printed_glyphs[index]-original_glyphs[index]-(5 if index in (0,2) else 0))<.2
            for index in range(4)),printed_glyphs)
        check("mouse_updates_numeric_panel",abs(editor.editors["part-price-x"].value()-theme.v("part-price-x"))<.01)
        width=theme.num("part-price-w")
        drag(editor,part_box(editor,"price").bottomRight(),QPointF(-3,2))
        check("eight_handle_resize",abs(theme.num("part-price-w")-width+3)<.2)
        old_y=theme.num("part-price-y")
        drag(editor,part_box(editor,"price").center(),QPointF(3,1),
             Qt.KeyboardModifier.ShiftModifier|Qt.KeyboardModifier.AltModifier)
        check("shift_locks_drag_axis",abs(theme.num("part-price-y")-old_y)<.1)
        editor.canvas.select_part("price")
        before=theme.num("part-price-x")
        editor.canvas.setFocus()
        QTest.keyClick(editor.canvas,Qt.Key.Key_Right)
        stable(editor)
        check("arrow_half_mm",abs(theme.num("part-price-x")-before-.5)<.01)
        QTest.keyClick(editor.canvas,Qt.Key.Key_Left,Qt.KeyboardModifier.ShiftModifier)
        stable(editor)
        check("shift_arrow_two_mm",abs(theme.num("part-price-x")-before+1.5)<.01)
        before_undo=theme.num("part-price-x")
        QTest.keyClick(editor.canvas,Qt.Key.Key_Z,Qt.KeyboardModifier.ControlModifier)
        stable(editor)
        check("ctrl_z",abs(theme.num("part-price-x")-before_undo-2)<.01)
        QTest.keyClick(editor.canvas,Qt.Key.Key_Y,Qt.KeyboardModifier.ControlModifier)
        stable(editor)
        check("ctrl_y",abs(theme.num("part-price-x")-before_undo)<.01)
        editor.editors["part-price-x"].setValue(1.5)
        stable(editor)
        check("numeric_panel_updates_dom",abs(next(p["local"]["x"] for p in editor.last_result["metrics"]["parts"] if p["id"]=="price")-1.5)<.1)
        editor.editors["part-price-y"].setValue(theme.num("part-name-y"))
        stable(editor)
        check("both_collision_frames_red",{"price","name"}<=editor.canvas.collisions
              and "برخورد" in editor.warning.text())
        editor.grab().save(os.path.join(SHOTS,"phase3_5_collision.png"))
        editor.canvas.select_part("price")
        editor.lock_button.setChecked(True)
        stable(editor)
        locked_x=theme.num("part-price-x")
        QTest.keyClick(editor.canvas,Qt.Key.Key_Right)
        check("locked_part_does_not_move",theme.num("part-price-x")==locked_x)
        editor.lock_button.setChecked(False)
        stable(editor)
        editor.reset_part()
        stable(editor)
        check("reset_part",theme.num("part-price-y")==45)
        fixed_height=editor.canvas.card_boxes[0].height()
        editor.editors["part-price-font-size"].setValue(10)
        editor.editors["part-price-line-height"].setValue(13)
        stable(editor)
        check("large_price_clips_without_growing_card",abs(editor.canvas.card_boxes[0].height()-fixed_height)<.05
              and any(p["id"]=="price" and p["clipped"] for p in editor.canvas.boxes))
        editor.grab().save(os.path.join(SHOTS,"phase3_5_large_text.png"))
        editor.reset_part()
        stable(editor)
        price_part=next(p for p in theme.parts if p["id"]=="price")
        price_part["constraints"]["locked_axis"]="x"
        initial_x=theme.num("part-price-x")
        drag(editor,part_box(editor,"price").center(),QPointF(3,1))
        check("theme_axis_constraint_is_enforced",theme.num("part-price-x")==initial_x)
        price_part["constraints"]["locked_axis"]=""
        editor.reset_part()
        stable(editor)
        # A nearby left edge snaps to the name's left edge without Alt.
        drag(editor,part_box(editor,"price").center(),QPointF(.4,0),Qt.KeyboardModifier.NoModifier)
        check("snap_to_peer_edge",abs(theme.num("part-price-x")-theme.num("part-name-x"))<.15)
        editor.canvas.select_part("name")
        distance=next(d for d in editor.canvas.distances if d["target"]=="price")
        before_distance=theme.num("part-price-y")
        drag(editor,distance["label"].center(),QPointF(0,2))
        check("distance_label_drag_changes_mm",abs(theme.num("part-price-y")-before_distance-2)<.2)
        editor.canvas.select_part("price")
        editor.reset_part()
        stable(editor)
        rows=session.geom.rows_capacity()
        height=session.geom.card_h
        card=editor.canvas.card_boxes[0]
        drag(editor,QPointF(card.left()+card.width()/2,card.bottom()),QPointF(0,15))
        check("card_edge_changes_fixed_height",abs(session.geom.card_h-height-15)<.2)
        check("card_edge_changes_row_count",session.geom.rows_capacity()<rows)
        check("replan_does_not_overflow",not any("سرریز" in warning or "بیرون" in warning
                                                for warning in editor.last_result.get("warnings",[])))
        # Restore height before benchmarking a sequence of live card drags.
        editor.editors["engine:card_h"].setValue(height)
        stable(editor)
        editor.live_times.clear()
        editor.live_arrivals.clear()
        wait(lambda:editor.live.ready)
        live_images=[]
        capture_live=lambda result:live_images.append(result["image"])
        editor.live.frame.connect(capture_live)
        drag(editor,part_box(editor,"price").center(),QPointF(2,0),steps=48,delay=35)
        check("live_webengine_frames_arrive",len(editor.live_times)>=3,len(editor.live_times))
        editor.live.frame.disconnect(capture_live)
        check("live_pixels_change_while_dragging",len(set(live_images))>=3)
        if live_images:
            with open(os.path.join(SHOTS,"phase3_5_live_clip.png"),"wb") as stream:
                stream.write(live_images[-1])
        if editor.live_times:
            import statistics
            median=statistics.median(editor.live_times)
            check("live_target_10fps",median<=.1,f"{1/median:.1f} fps")
            arrivals=editor.live_arrivals
            fps=(len(arrivals)-1)/(arrivals[-1]-arrivals[0]) if len(arrivals)>1 else 0
            check("displayed_live_target_10fps",fps>=10,f"{fps:.1f} fps")
        # The committed image comes from the exact one-page print PDF.
        from pypdf import PdfReader
        pdf=editor.last_result["pdf"]
        check("committed_preview_is_real_pdf",os.path.isfile(pdf) and len(PdfReader(pdf).pages)==1
              and editor.last_result.get("pdf_image") is not None)
        shutil.copy2(pdf,os.path.join(SHOTS,"phase3_5_edited.pdf"))
        reloaded,_=load_theme(theme_folder)
        check("values_survive_reload",reloaded.v("part-price-x")==theme.v("part-price-x")
              and reloaded.parts==data["parts"] and reloaded.control_defs==data["controls"])
        editor.mode.setCurrentIndex(editor.mode.findData("all"))
        wait(lambda:editor.last_result["mode"]=="all")
        price_boxes=[p for p in editor.last_result["metrics"]["parts"] if p["id"]=="price"]
        check("all_cards_share_layout",len(price_boxes)>1
              and all(abs(p["local"]["x"]-theme.num("part-price-x"))<.1 for p in price_boxes))
        editor.grab().save(os.path.join(SHOTS,"phase3_5_all_cards.png"))
        editor.page_combo.setCurrentIndex(editor.page_combo.findData(0))
        wait(lambda:editor.last_result["mode"]=="page" and any(
            p["id"]=="cover-title" for p in editor.last_result["metrics"]["parts"]))
        check("page_parts_editable",any(p["id"]=="cover-title" for p in editor.canvas.boxes))
        editor.grab().save(os.path.join(SHOTS,"phase3_5_cover.png"))
        editor.close()
        app.processEvents()
        check("editor_worker_stops",not editor.worker.isRunning())
        metrics={"live_frames":len(editor.live_times),"live_seconds":editor.live_times,
                 "displayed_fps":fps if editor.live_times else 0,
                 "backend":"QtWebEngine live clips; Chromium print PDF after release",
                 "tests_passed":sum(RESULTS),"tests_total":len(RESULTS)}
        with open(os.path.join(SHOTS,"phase3_5_metrics.json"),"w",encoding="utf-8") as stream:
            json.dump(metrics,stream,ensure_ascii=False,indent=2)
        row_folder=os.path.join(folder,"rows")
        save_theme(theme_rows(),row_folder)
        rows_theme,_=load_theme(row_folder)
        # The user's installed rows theme can contain saved edits; this isolated
        # fixture needs the declared starting values to test the preset's undo.
        from catstudio.core.parts import control_definitions
        rows_theme.controls.update({definition["id"]:definition["default"]
                                    for definition in control_definitions(rows_theme.parts)})
        session,_=preview_session(Session())
        session.data.image_map={item.code:sample_image for item in session.data.items}
        session.theme=rows_theme
        row_editor=PartEditor(session,rows_theme,persist=False)
        row_editor.show()
        stable(row_editor)
        check("rows_theme_keeps_user_geometry",session.geom.cols==4)
        QTest.mouseClick(row_editor.row_layout_button,Qt.MouseButton.LeftButton)
        stable(row_editor)
        check("explicit_rows_preset_is_full_width",session.geom.cols==1
              and abs(row_editor.canvas.card_boxes[0].width()-session.geom.card_w)<.1
              and session.geom.card_w>180)
        check("rows_preset_parts_do_not_collide",not row_editor.canvas.collisions)
        row_editor.mode.setCurrentIndex(row_editor.mode.findData("all"))
        stable(row_editor)
        row_editor.grab().save(os.path.join(SHOTS,"phase3_5_rows.png"))
        row_editor.last_result["pdf_image"].save(os.path.join(SHOTS,"phase3_5_rows_pdf.png"))
        shutil.copy2(row_editor.last_result["pdf"],os.path.join(SHOTS,"phase3_5_rows.pdf"))
        row_editor.undo_stack.undo()
        stable(row_editor)
        check("rows_geometry_preset_undo",session.geom.cols==4 and rows_theme.num("part-image-w")==18)
        row_editor.close()
        app.processEvents()
        check("rows_editor_worker_stops",not row_editor.worker.isRunning())
        metrics.update(tests_passed=sum(RESULTS),tests_total=len(RESULTS))
        with open(os.path.join(SHOTS,"phase3_5_metrics.json"),"w",encoding="utf-8") as stream:
            json.dump(metrics,stream,ensure_ascii=False,indent=2)
    print(f"Result {sum(RESULTS)}/{len(RESULTS)}",flush=True)
    return 0 if all(RESULTS) else 1


if __name__=="__main__":
    sys.exit(main())
