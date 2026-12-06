"""Render a saying onto base.png -> JPEG 1080x1350 (Instagram 4:5)."""
import re, tempfile, pathlib
from playwright.sync_api import sync_playwright
from PIL import Image

BASE = pathlib.Path(__file__).parent
W, H = 1638, 2048

HTML = """<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8">
<link href="https://fonts.googleapis.com/css2?family=Amiri:wght@400;700&family=Noto+Naskh+Arabic:wght@400;500&display=swap" rel="stylesheet">
<style>
html,body{margin:0;padding:0;background:#101010}
#c{position:relative;width:%(W)dpx;height:%(H)dpx;background:url('%(base)s') no-repeat;background-size:100%% 100%%}
#q{position:absolute;left:560px;width:518px;top:850px;height:340px;display:flex;align-items:center;justify-content:center;text-align:center}
#qt{font-family:'Amiri',serif;font-weight:400;color:#d9bf85;line-height:1.55;
    background:linear-gradient(180deg,#e9d6a4,#c9a965);-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent}
#s{position:absolute;left:0;width:%(W)dpx;top:1262px;text-align:center;font-family:'Noto Naskh Arabic',serif;font-size:34px;color:#efe6d2;letter-spacing:.5px}
</style></head><body><div id="c"><div id="q"><div id="qt">%(q)s</div></div><div id="s">%(s)s</div></div>
<script>
Promise.all([document.fonts.load("92px Amiri", document.getElementById('qt').textContent),
 document.fonts.load("34px 'Noto Naskh Arabic'", document.getElementById('s').textContent)]).then(r=>{window.__fonts_ok=r[0].length>0&&r[1].length>0;return document.fonts.ready;}).then(()=>{
 const box=document.getElementById('q'), t=document.getElementById('qt');
 let size=92; t.style.fontSize=size+'px';
 while((t.scrollHeight>box.clientHeight||t.scrollWidth>box.clientWidth)&&size>34){size-=2;t.style.fontSize=size+'px';}
 window.__ready=true;
});
</script></body></html>"""


def short_source(s: str) -> str:
    s = re.sub(r"\s*\(.*?\)", "", s)
    return s.replace(" — ", " · ")


def esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def render_image(text: str, source: str, require_fonts: bool = True, bare: bool = False) -> Image.Image:
    """Render the design; bare=True renders the template without quote/source text."""
    q = "" if bare else "\u00ab%s\u00bb" % esc(text)
    s_ = "" if bare else esc(short_source(source))
    html = HTML % dict(W=W, H=H, base=(BASE / "base.png").as_uri(), q=q, s=s_)
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d) / "page.html"
        tmp.write_text(html, encoding="utf-8")
        png = pathlib.Path(d) / "shot.png"
        with sync_playwright() as p:
            b = p.chromium.launch()
            pg = b.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
            pg.goto(tmp.as_uri())
            pg.wait_for_function("window.__ready===true", timeout=30000)
            fonts_ok = pg.evaluate("window.__fonts_ok")
            pg.wait_for_timeout(300)
            pg.screenshot(path=str(png), clip={"x": 0, "y": 0, "width": W, "height": H})
            b.close()
        if require_fonts and not bare and not fonts_ok:
            raise RuntimeError("Amiri font failed to load; refusing to publish a fallback-font image")
        return Image.open(png).convert("RGB").resize((1080, 1350), Image.LANCZOS)


def render(text: str, source: str, out_jpg: pathlib.Path, require_fonts: bool = True):
    render_image(text, source, require_fonts).save(out_jpg, "JPEG", quality=95, optimize=True)
    return out_jpg
