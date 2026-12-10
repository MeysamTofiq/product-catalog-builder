# -*- coding: utf-8 -*-
"""smoke_test.py — تست دودی قاعده‌ی ۴ (فاز ۰).

اجرا:  python tests/smoke_test.py   (خودش offscreen می‌شود)
گام‌ها: اجرای برنامه، باز کردن هر ۴ گام، grab() روی همه‌ی ویجت‌ها،
ذخیره‌ی PNG در tests/shots/ و بررسی crash.log خالی.
"""

import os
import sys
import time
import faulthandler
import json

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["CATSTUDIO_NO_AUTOSAVE"] = "1"
sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOTS = os.path.join(ROOT, "tests", "shots")
os.makedirs(SHOTS, exist_ok=True)
CRASH_LOG = os.path.join(ROOT, "crash.log")

sys.path.insert(0, ROOT)

RESULTS: list[tuple[str, bool, str]] = []


def check(name, cond, extra=""):
    RESULTS.append((name, bool(cond)))
    print(("✅" if cond else "❌") + f" {name}" + (f" — {extra}" if extra and not cond else ""))


def main() -> int:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QWidget

    from catstudio import APP_NAME
    from catstudio.gui.main_window import MainWindow
    from catstudio.ui.softui import NeuButton, apply_app

    crash_stream = open(CRASH_LOG, "a", encoding="utf-8")
    faulthandler.enable(crash_stream)

    QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    app = QApplication.instance() or QApplication([])
    def wait_until(predicate, timeout=120):
        from PySide6.QtTest import QTest
        deadline = time.monotonic() + timeout
        while not predicate() and time.monotonic() < deadline:
            app.processEvents()
            QTest.qWait(20)
        app.processEvents()
        return predicate()
    app.setApplicationName(APP_NAME)
    apply_app(app)

    w = MainWindow()
    w.resize(1240, 800)
    w.show()
    app.processEvents()

    check("s1_window", w.isVisible() and w.windowTitle().startswith(APP_NAME))
    check("s1b_default_page_geometry", w.session.geom.page_w == 210.0
          and w.session.geom.page_h == 297.0,
          f"{w.session.geom.page_w}x{w.session.geom.page_h}mm")

    # هر ۴ گام باز شود و روی همه‌ی ویجت‌ها grab() بزنیم
    for key in w.step_keys:
        w.goto(key)
        app.processEvents()
        pm = w.grab()
        ok = not pm.isNull() and pm.width() > 400
        check(f"s2_step_{key}", ok, f"{pm.width()}x{pm.height()}")
        pm.save(os.path.join(SHOTS, f"step_{key}.png"))
        # grab تک‌تک ویجت‌های قابل‌مشاهده — ناورین: همه باید بدون خطا رندر شوند
        visible, n_grabbed, n_failed = 0, 0, 0
        for child in w.findChildren(QWidget):
            try:
                if child.isVisible() and child.width() > 5 and child.height() > 5:
                    visible += 1
                    cpm = child.grab()
                    if not cpm.isNull():
                        n_grabbed += 1
                    else:
                        n_failed += 1
            except Exception:  # noqa: BLE001 — grab ویجت نباید تست را بترکاند
                n_failed += 1
        check(f"s3_grabs_{key}", visible > 0 and n_failed == 0 and n_grabbed == visible,
              f"visible={visible} grabbed={n_grabbed} failed={n_failed}")

    # ناوبری کامل چند باره (رفت‌وبرگشت)
    for key in reversed(w.step_keys):
        w.goto(key)
    w.goto(w.step_keys[0])
    app.processEvents()
    check("s4_nav_roundtrip", w.stack.currentIndex() == 0)

    # Appearance renders selected page samples; the explicit build-preview
    # action renders the entire preview catalog on a worker.
    # Drain both workers before application shutdown so Playwright can close
    # its driver process cleanly and the thumbnails have reached the widgets.
    wait_until(lambda: w.steps["style"].preview_panel.gallery.count() > 0)
    w.steps["build"].btn_preview.click()
    wait_until(lambda: not w.steps["build"].preview_panel.page_view._pixmap.isNull())
    style_preview = w.steps["style"].preview_panel
    from catstudio.gui.preview import appearance_samples, preview_session
    style_sample_session, _ = preview_session(w.session)
    sample_indexes, _sample_labels = appearance_samples(style_sample_session)
    check("s4a_appearance_preview", style_preview.gallery.count() > 0
          and not style_preview.page_view.pixmap().isNull(),
          f"{style_preview.gallery.count()} نمونه")
    check("s4a1_appearance_is_sample_only",
          style_preview.gallery.count() == len(sample_indexes)
          and style_preview.gallery.count() < len(style_sample_session.plan.pages))
    style_step = w.steps["style"]
    check("s4a2_theme_content_editors",
          len(style_step._editors) >= 21
          and all(hasattr(style_step, name) for name in
                  ("e_cover_title", "e_cover_sub", "e_footer", "e_logo")))
    check("s4a3_sample_icons", all(not style_preview.gallery.item(index).icon().isNull()
          for index in range(style_preview.gallery.count())))
    w.goto("style")
    app.processEvents()
    w.grab().save(os.path.join(SHOTS, "phase3_appearance.png"))
    wait_until(lambda: style_step._thread is not None
               and not style_step._thread.isRunning())
    before_cache = {index: pixmap.cacheKey()
                    for index, (_key, pixmap) in style_step._preview_cache.items()}
    before_product = {index: pixmap.toImage()
                      for index, (_key, pixmap) in style_step._preview_cache.items()
                      if style_sample_session.plan.pages[index].kind == "products"}
    renderer_pid = style_step._render_process.process.pid
    changed_at = time.monotonic()
    style_step._editors["name_bold"].click()
    wait_until(lambda: not style_step._debounce.isActive()
               and style_step._thread is not None and not style_step._thread.isRunning()
               and style_step.btn_rebuild.isEnabled())
    warm_elapsed = time.monotonic() - changed_at
    check("s4a7_renderer_reused", style_step._render_process.process.pid == renderer_pid)
    print(f"Appearance control response including debounce: {warm_elapsed:.2f}s", flush=True)
    with open(os.path.join(SHOTS, "phase3_metrics.json"), "w", encoding="utf-8") as stream:
        json.dump({"warm_control_seconds_with_debounce": round(warm_elapsed, 3),
                   "status": style_step.status.text()}, stream, ensure_ascii=False, indent=2)
    changed_indices = set(style_step._thread.page_indices)
    check("s4a4_affects_renders_only_products", bool(changed_indices)
          and all(style_sample_session.plan.pages[index].kind == "products"
                  for index in changed_indices)
          and all(style_step._preview_cache[index][1].cacheKey() == key
                  for index, key in before_cache.items() if index not in changed_indices))
    check("s4a5_control_changes_pdf_pixels", any(
          image != style_step._preview_cache[index][1].toImage()
          for index, image in before_product.items()))
    product_row = next((row for row, index in enumerate(sample_indexes)
                        if style_sample_session.plan.pages[index].kind == "products"), 0)
    style_preview.gallery.setCurrentRow(product_row)
    style_preview._select_page(style_preview.gallery.item(product_row))
    w.grab().save(os.path.join(SHOTS, "phase3_control_changed.png"))
    previous_worker = style_step._thread
    style_step.combo.setCurrentIndex(style_step.combo.findData("builtin:rows"))
    wait_until(lambda: not style_step._debounce.isActive()
               and style_step._thread is not previous_worker
               and not style_step._thread.isRunning()
               and style_step.btn_rebuild.isEnabled())
    check("s4a9_theme_gallery_switch", style_step.theme.id == "rows"
          and style_step.theme_gallery.currentRow() == style_step.combo.currentIndex()
          and style_step.preview_panel.gallery.count() == len(sample_indexes))
    w.grab().save(os.path.join(SHOTS, "phase3_rows.png"))
    from catstudio.gui.preview import PreviewThread
    probe = PreviewThread(style_sample_session, style_step.theme,
                          page_indices=sample_indexes[:1], timeout_seconds=0.01)
    retries, failures = [], []
    probe.retrying.connect(retries.append)
    probe.failed.connect(failures.append)
    probe.start()
    timeout_finished = wait_until(lambda: not probe.isRunning(), timeout=15)
    check("s4a6_timeout_restarts_worker", timeout_finished
          and len(retries) == 1 and len(failures) == 1)
    if probe.isRunning():
        probe.cancel()
        probe.wait(5000)
    build_preview = w.steps["build"].preview_panel
    check("s4b_build_preview", build_preview.gallery.count() > 0
          and not build_preview.page_view.pixmap().isNull(),
          f"{build_preview.gallery.count()} صفحه")
    check("s4b1_build_preview_is_complete",
          build_preview.gallery.count() == len(w.steps["build"]._preview_thread.session.plan.pages))
    build_preview.gallery.setCurrentRow(1)
    build_preview.gallery.item(1).setSelected(True)
    build_preview._select_page(build_preview.gallery.item(1))
    wait_until(lambda: w.steps["build"]._page_thread is not None
               and not w.steps["build"]._page_thread.isRunning())
    check("s4c_build_preview_page_selection",
          not build_preview.page_view.pixmap().isNull())
    w.goto("build")
    app.processEvents()
    w.grab().save(os.path.join(SHOTS, "phase3_build_regression.png"))

    # گام ۲ با داده‌ی نمونه: درخت برنامه‌ی صفحه باید پر شود
    from catstudio.core.excel_io import Item
    from catstudio.core.session import Session
    sess = Session()
    sess.data = type("D", (), {})()
    sess.data.items = [Item(code=f"X-{i}", name=f"کالا {i}", dim1=["دسته A"], dim2=["گ Z"])
                       for i in range(25)]
    sess.data.dim1_values = ["دسته A"]
    sess.data.dim1b_values = []
    sess.data.dim2_values = ["گ Z"]
    sess.data.image_map = {}
    st2 = w.steps["structure"]
    st2.session = sess
    st2.refresh()
    app.processEvents()
    check("s6_plan_tree", st2.tree.topLevelItemCount() > 0
          and "تعداد صفحه" in st2.stats_label.text(),
          f"items={st2.tree.topLevelItemCount()} stats={st2.stats_label.text()[:60]}")
    st2.cb_static_fit.setCurrentIndex(st2.cb_static_fit.findData("cover"))
    app.processEvents()
    fit_selected = sess.statics.static_fit == "cover"
    st2.cb_static_fit.setCurrentIndex(st2.cb_static_fit.findData("contain"))
    app.processEvents()
    check("s6a_static_fit_control", fit_selected
          and sess.statics.static_fit == "contain")
    pm2 = st2.grab()
    pm2.save(os.path.join(SHOTS, "step_structure_filled.png"))
    pm2.save(os.path.join(SHOTS, "phase5_structure.png"))
    # End-to-end sample build exercises Jinja2, installed Chromium, PDF print,
    # and the PDF-to-PNG preview path (never a browser screenshot).
    from catstudio.core.renderer import build_pdf
    from catstudio.core.structure import build_page_plan
    from catstudio.core.theme_engine import builtin_themes
    sess.struct.dim2_enabled = False
    sess.plan = build_page_plan(sess.data, sess.struct, sess.geom, sess.statics)
    sess.theme = builtin_themes()[0]
    sample_pdf = os.path.join(SHOTS, "phase2_sample.pdf")
    build_warnings, _ = build_pdf(sess, sess.theme, sample_pdf, dpi=120)
    from catstudio.core.pdf_tools import render_pdf_pages
    sample_pages = render_pdf_pages(sample_pdf, page_indices=[0, len(sess.plan.pages) - 1],
                                    scale=1.0)
    for index, image in enumerate(sample_pages):
        image.save(os.path.join(SHOTS, f"phase2_sample_{index + 1}.png"))
    check("s6b_full_catalog_build", os.path.isfile(sample_pdf)
          and len(sample_pages) == 2
          and not any("سرریز" in warning for warning in build_warnings),
          f"pages={len(sess.plan.pages)} warnings={build_warnings}")
    os.remove(sample_pdf)
    del sess, st2

    # Product-level overrides through real Qt controls (not direct core calls).
    from catstudio.core.overrides import Overrides
    from catstudio.core.structure import build_page_plan
    from catstudio.gui.manual_edit import ManualEditsDialog
    edit_session = Session()
    edit_session.data = type("D", (), {})()
    edit_session.data.items = [
        Item(code=f"M-{i:02}", name=f"نمونه {i}", dim1=["دسته"],
             dim2=["گروه الف" if i < 20 else "گروه ب"])
        for i in range(25)]
    edit_session.data.dim1_values = ["دسته"]
    edit_session.data.dim1b_values = []
    edit_session.data.dim2_values = ["گروه الف", "گروه ب"]
    edit_session.data.image_map = {}
    edit_session.struct.dim1_enabled = False
    edit_session.struct.dim2_enabled = True
    edit_session.statics.cover_enabled = False
    edit_session.overrides = Overrides()

    def _replan():
        edit_session.plan = build_page_plan(
            edit_session.data, edit_session.struct, edit_session.geom,
            edit_session.statics, ov=edit_session.overrides)

    _replan()
    dialog = ManualEditsDialog(edit_session, _replan, w)
    dialog.show()
    app.processEvents()
    dpm = dialog.grab()
    check("s7_manual_dialog_visible", dialog.isVisible() and not dpm.isNull())
    dpm.save(os.path.join(SHOTS, "phase5_manual_edit.png"))

    def _button(text):
        return next((button for button in dialog.findChildren(
            __import__("catstudio.ui.softui", fromlist=["NeuButton"]).NeuButton)
                     if button.text() == text), None)

    # Move a product to the next product page, hide it, then restore it.
    first_block = edit_session.plan.blocks[0]
    moved_code = first_block.items[0].code
    dialog.block_combo.setCurrentIndex(dialog.block_combo.findData(first_block.bid))
    dialog.product_list.setCurrentRow(0)
    def _page_of(code):
        block = dialog._selected_block()
        index = next(i for i, product in enumerate(block.items) if product.code == code)
        return next(page.index for page in edit_session.plan.pages
                    for bid, start, take in page.slices
                    if bid == block.bid and start <= index < start + take)
    old_page = _page_of(moved_code)
    next_button = _button("صفحهٔ بعدی")
    if next_button:
        next_button.click()
    app.processEvents()
    new_page = _page_of(moved_code)
    check("s8_move_product_page", new_page > old_page,
          f"page {old_page} → {new_page}")
    hide_button = _button("🙈 مخفی‌کردن کالا")
    if hide_button:
        hide_button.click()
    app.processEvents()
    check("s9_hide_product", moved_code in edit_session.overrides.hidden_codes)
    dialog.tabs.setCurrentIndex(1)
    app.processEvents()
    dialog.hidden_list.setCurrentRow(0)
    dialog.btn_unhide.click()
    app.processEvents()
    check("s10_restore_hidden_product", moved_code not in edit_session.overrides.hidden_codes)
    dialog.tabs.setCurrentIndex(0)
    app.processEvents()
    source = edit_session.plan.blocks[0]
    target = next(block for block in edit_session.plan.blocks
                  if block.section == source.section and block.bid != source.bid)
    transfer_code = source.items[0].code
    dialog.block_combo.setCurrentIndex(dialog.block_combo.findData(source.bid))
    app.processEvents()
    transfer_row = next((i for i in range(dialog.product_list.count())
                         if dialog.product_list.item(i).data(
                             Qt.ItemDataRole.UserRole) == transfer_code), -1)
    dialog.product_list.setCurrentRow(transfer_row)
    dialog.target_combo.setCurrentIndex(dialog.target_combo.findData(target.bid))
    next(button for button in dialog.findChildren(NeuButton)
         if button.text() == "انتقال به این بلوک").click()
    app.processEvents()
    moved_blocks = {block.bid: {item.code for item in block.items}
                    for block in edit_session.plan.blocks}
    check("s11_move_product_group", transfer_code not in moved_blocks[source.bid]
          and transfer_code in moved_blocks[target.bid])
    dialog.block_combo.setCurrentIndex(dialog.block_combo.findData(target.bid))
    app.processEvents()
    transfer_row = next((i for i in range(dialog.product_list.count())
                         if dialog.product_list.item(i).data(
                             Qt.ItemDataRole.UserRole) == transfer_code), -1)
    dialog.product_list.setCurrentRow(transfer_row)
    next(button for button in dialog.findChildren(NeuButton)
         if button.text() == "بازگشت به گروه‌بندی خودکار").click()
    app.processEvents()
    restored_blocks = {block.bid: {item.code for item in block.items}
                       for block in edit_session.plan.blocks}
    check("s12_restore_product_group", transfer_code in restored_blocks[source.bid])
    dialog.close()
    app.processEvents()

    from PySide6.QtTest import QTest
    w.goto("style")
    wait_until(lambda:not style_step._thread or not style_step._thread.isRunning())
    QTest.mouseClick(style_step.btn_mouse_edit,Qt.MouseButton.LeftButton)
    style_editor=style_step.part_editor
    opened=wait_until(lambda:style_editor.last_result is not None and bool(style_editor.last_result.get("pdf")))
    check("s13_style_mouse_editor_button",opened and style_editor.isVisible())
    old_x=style_editor.theme.num("part-price-x")
    style_editor.editors["part-price-x"].setValue(old_x+.5)
    synced=wait_until(lambda:style_editor.last_result is not None
                      and style_editor.last_result["revision"]==style_editor._revision
                      and bool(style_editor.last_result.get("pdf")))
    check("s14_mouse_editor_syncs_appearance_panel",synced
          and abs(style_step._editors["part-price-x"].value()-old_x-.5)<.01)
    style_editor.close()
    check("s15_style_editor_worker_stops",not style_editor.worker.isRunning())
    wait_until(lambda:not style_step._thread or not style_step._thread.isRunning())
    w.goto("build")
    build_step=w.steps["build"]
    QTest.mouseClick(build_step.btn_mouse_edit,Qt.MouseButton.LeftButton)
    build_editor=build_step.part_editor
    opened=wait_until(lambda:build_editor.last_result is not None and bool(build_editor.last_result.get("pdf")))
    check("s16_build_mouse_editor_button",opened and build_editor.isVisible()
          and build_editor.theme is w.session.theme)
    build_editor.close()
    check("s17_build_editor_worker_stops",not build_editor.worker.isRunning())

    # crash.log باید خالی بماند (اگر برنامه‌ی در حال اجرا فایل را قفل کرده،
    # مقایسه‌ی اندازه‌ی قبل/بعد از اجرای تست)
    for step_key, worker_name in (("style", "_thread"),
                                  ("build", "_preview_thread"),
                                  ("build", "_page_thread"),
                                  ("build", "_thread")):
        worker = getattr(w.steps[step_key], worker_name, None)
        if worker and worker.isRunning():
            worker.wait(120000)
            app.processEvents()
    renderer_process = style_step._render_process.process
    w.close()
    app.processEvents()
    check("s4a8_renderer_stops_on_close", renderer_process.poll() is not None)
    crash_stream.flush()
    crash_size = os.path.getsize(CRASH_LOG) if os.path.isfile(CRASH_LOG) else 0
    check("s5_crashlog_empty", crash_size == 0, f"size={crash_size}")
    faulthandler.disable()
    crash_stream.close()

    bad = [n for n, ok in RESULTS if not ok]
    print(f"\n— نتیجه دودی: {len(RESULTS) - len(bad)}/{len(RESULTS)} سبز")
    if bad:
        print("خطاها:", bad)
    return 1 if bad else 0


if __name__ == "__main__":
    # مبنا: اندازه‌ی crash.log قبل از تست (پاک‌سازی فقط اگر قفل نیست)
    try:
        if os.path.isfile(CRASH_LOG):
            os.remove(CRASH_LOG)
    except PermissionError:
        pass
    _crash_size0 = os.path.getsize(CRASH_LOG) if os.path.isfile(CRASH_LOG) else 0
    sys.exit(main())
