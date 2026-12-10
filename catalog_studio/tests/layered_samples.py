"""Create the three local, editable phase 3.6-2 sample themes."""

from pathlib import Path
import sys
import json
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from catstudio.core.layers import convert_card, new_content, layer_values, COMMON  # noqa: E402
from catstudio.core.theme_engine import theme_soft_cards, save_theme  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def artwork(width, height, color, style):
    if style == "green":
        detail = f'<rect x="{width*.5}" y="{-height*.3}" width="{width}" height="{height}" rx="{height*.3}" fill="#FFFFFF" opacity=".10" transform="rotate(25)"/>'
    elif style == "blue":
        detail = ''.join(f'<circle cx="{width*(.6+i*.09)}" cy="{height*.18}" r="{min(width,height)*.025}" fill="#FFFFFF" opacity=".35"/>' for i in range(4))
    else:
        detail = f'<path d="M{width*.64} 0H{width}V{height*.4}Z" fill="#FFFFFF" opacity=".14"/>'
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}mm" height="{height}mm" viewBox="0 0 {width} {height}"><rect width="{width}" height="{height}" rx="{min(width,height)*.08}" fill="{color}"/>{detail}</svg>'


def build_samples(destination=None):
    destination = Path(destination or ROOT/"examples")
    output = []
    for style,color,title in (("red","#D52B2B","کارت قرمز"),("green","#24755A","کارت سبز"),("blue","#225FA5","کارت آبی")):
        theme = theme_soft_cards()
        theme.controls.update({d["id"]:d["default"] for d in theme.all_control_defs()})
        theme = convert_card(theme,44.25,52)
        theme.id,theme.name = "layered-"+style,title
        theme.description = "نمونه‌ی قابل ویرایش: کارت، سرگروه، سربرگ/پابرگ، جلد و پشت جلد."
        theme.layout_geometry = {}
        theme.meta.update(name="Catalog Studio",cover_title="مجموعه محصولات",cover_sub="اطلاعات واقعی از داده‌ی پروژه",footer="Catalog Studio")
        theme.controls["accent"] = color
        theme.controls["header_bg"] = color
        theme.controls["card_border_w"] = 0
        card = theme.design["layouts"]["card"]
        card["layers"] = []
        theme.controls = {key:value for key,value in theme.controls.items() if not key.startswith(("layer-","layout-"))}
        assets = {}


        def svg(scope,width,height,background):
            relative = f"assets/svg/{scope}.svg"
            assets[relative] = artwork(width,height,background,style)
            return {"id":style+"-"+scope.replace("_","-")+"-bg","name":"زمینه "+scope,"type":"svg","role":"decoration",
                    "asset":relative,"defaults":{"x":0,"y":0,"w":width,"h":height,**COMMON}}

        def text(scope,binding,x,y,w,h,size=3,color="#25303B",lines=2):
            layer = new_content("binding",binding,w,h,binding=binding)
            layer["id"] = style+"-"+scope.replace("_","-")+"-"+binding.replace(".","-").replace("_","-")
            layer["lines"] = lines
            layer["defaults"].update(x=x,y=y,w=w,h=h,color=color,**{"font-size":size,"line-height":size*1.3})
            return layer

        card["layers"] = [svg("card",44.25,52,color)]
        card["layers"] += [text("card","item.image",3,3,38.25,29),
                           text("card","item.name",3,33,38.25,8,2.7,"#FFFFFF"),
                           text("card","item.code",3,41,38.25,4,2,"#FFFFFF",1),
                           text("card","item.price",3,46,38.25,5,3,"#FFFFFF",1)]
        for scope,width,height in (("section_header",186,9),("page_header",186,10),
                                   ("page_footer",186,10),("cover",210,297),("back",210,297)):
            layers = [svg(scope,width,height,color)]
            if scope == "section_header":
                layers += [text(scope,"group.title",4,1,178,7,4,"#FFFFFF",1)]
            elif scope == "page_header":
                layers += [text(scope,"brand.cover_title",4,2,178,6,3,"#FFFFFF",1)]
            elif scope == "page_footer":
                layers += [text(scope,"brand.footer",4,2,130,6,2.5,"#FFFFFF",1),
                           text(scope,"page.number",160,2,22,6,2.5,"#FFFFFF",1)]
            else:
                layers += [text(scope,"brand.cover_title",20,95,170,28,10,"#FFFFFF"),
                           text(scope,"brand.cover_sub" if scope=="cover" else "brand.footer",20,132,170,20,4,"#FFFFFF")]
            theme.design["layouts"][scope] = {"reference_size_mm":{"w":width,"h":height},"clip":"bounds","layers":layers}
        target = destination/("layered-"+style)
        # Save first to a private staging folder because asset validation is strict.
        import shutil
        with tempfile.TemporaryDirectory(prefix="cs_layered_sample_") as temporary:
            staging = Path(temporary)
            for name in ("templates","assets"):
                shutil.copytree(Path(theme.folder)/name,staging/name)
            for relative,source in assets.items():
                path = staging/relative
                path.parent.mkdir(parents=True,exist_ok=True)
                path.write_text(source,encoding="utf-8")
            (staging/"assets"/"LICENSE.txt").write_text("Original geometric SVG artwork created for Catalog Studio. CC0 1.0 Universal.\nhttps://creativecommons.org/publicdomain/zero/1.0/\nNo third-party brands or reference assets used.\n",encoding="utf-8")
            theme.folder = str(staging)
            theme.controls = layer_values(theme)
            save_theme(theme,str(target))
        output.append(target)
    return output


if __name__=="__main__":
    if "--render" not in sys.argv:
        for folder in build_samples():
            print(folder)
    else:
        from PIL import Image, ImageDraw
        import pypdfium2 as pdfium
        from catstudio.core.theme_engine import load_theme
        from catstudio.core.renderer import build_pdf
        from catstudio.core.session import Session
        from catstudio.core.structure import build_page_plan
        from catstudio.gui.preview import preview_session
        reports = []
        with tempfile.TemporaryDirectory(prefix="cs_sample_products_") as temporary:
            image_path = Path(temporary)/"sample.png"
            image = Image.new("RGBA",(400,400),(0,0,0,0))
            draw = ImageDraw.Draw(image)
            for box,color in (((25,25,375,375),"#B8C3CB"),((50,50,350,350),"#465B6B"),
                               ((100,100,300,300),"#D5E0E7"),((135,135,265,265),"#FFFFFF")):
                draw.ellipse(box,fill=color)
            image.save(image_path)
            session,_ = preview_session(Session())
            session.geom.page_header_h = session.geom.page_footer_h = 10
            session.data.image_map = {item.code:str(image_path) for item in session.data.items}
            session.plan = build_page_plan(session.data,session.struct,session.geom,session.statics,ov=session.overrides)
            shots = ROOT/"tests/shots"
            for style in ("red","green","blue"):
                folder = ROOT/"examples"/("layered-"+style)
                theme,_ = load_theme(str(folder))
                pdf = shots/f"phase3_6_2_sample_{style}.pdf"
                warnings,_ = build_pdf(session,theme,str(pdf))
                with pdfium.PdfDocument(str(pdf)) as document:
                    first_product = next(p.index for p in session.plan.pages if p.kind=="products")
                    for index in (0,first_product,len(document)-1):
                        page = document[index]
                        page.render(scale=1.5).to_pil().save(shots/f"phase3_6_2_{style}_page_{index+1}.png")
                        page.close()
                    page = document[first_product]
                    page.render(scale=.8).to_pil().save(folder/"preview.png")
                    page.close()
                    reports.append({"theme":style,"pages":len(document),"warnings":warnings})
        (ROOT/"tests/shots/phase3_6_2_sample_previews.json").write_text(json.dumps(reports,ensure_ascii=False,indent=2),encoding="utf-8")
        print(json.dumps(reports,ensure_ascii=False,indent=2))
