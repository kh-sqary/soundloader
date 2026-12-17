"""يولّد أيقونات الأندرويد (adaptive + legacy) من نفس تصميم أيقونة الماك."""
import cairocffi as cairo, math, os
from PIL import Image
OUT = os.path.join(os.path.dirname(__file__), "..", "android", "app", "src", "main", "res")
D = {"mdpi": 1, "hdpi": 1.5, "xhdpi": 2, "xxhdpi": 3, "xxxhdpi": 4}

def glyph(c, cx, cy, scale):
    heights = [0.22, 0.40, 0.62, 0.44, None, 0.44, 0.62, 0.40, 0.22]
    bw, gap, maxh = 44*scale, 30*scale, 461*scale
    total = len(heights)*bw + (len(heights)-1)*gap
    x0 = cx - total/2
    c.set_source_rgb(1, 1, 1)
    c.set_line_cap(cairo.LINE_CAP_ROUND); c.set_line_join(cairo.LINE_JOIN_ROUND)
    for i, hh in enumerate(heights):
        x = x0 + i*(bw+gap)
        if hh is None:
            ax = x + bw/2; top = cy - maxh*0.5; tip = cy + maxh*0.5 + 60*scale
            c.set_line_width(bw); c.move_to(ax, top+bw/2); c.line_to(ax, tip-10*scale); c.stroke()
            c.set_line_width(bw*0.92); c.move_to(ax-92*scale, tip-92*scale); c.line_to(ax, tip); c.line_to(ax+92*scale, tip-92*scale); c.stroke()
        else:
            h = maxh*hh; r = bw/2
            c.new_path(); c.arc(x+r, cy-h/2+r, r, math.pi, 0); c.arc(x+r, cy+h/2-r, r, 0, math.pi); c.close_path(); c.fill()
    yy = cy + maxh*0.5 + 60*scale + 78*scale
    c.set_line_width(40*scale); c.move_to(cx-210*scale, yy); c.line_to(cx+210*scale, yy); c.stroke()

for name, k in D.items():
    d = os.path.join(OUT, f"mipmap-{name}"); os.makedirs(d, exist_ok=True)
    # adaptive foreground: 108dp, glyph داخل المنطقة الآمنة (66dp)
    S = int(108*k)
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, S, S); c = cairo.Context(s)
    sc = (60*k) / 620          # عرض الرسمة الأصلية تقريبًا 620
    glyph(c, S/2, S/2 - 34*sc, sc)
    s.write_to_png(os.path.join(d, "ic_launcher_foreground.png"))
    # legacy: مربع مدوّر كامل
    L = int(48*k)
    full = Image.open(os.path.join(os.path.dirname(__file__), "icon_1024.png")).crop((100, 92, 924, 916))
    full.resize((L, L), Image.LANCZOS).save(os.path.join(d, "ic_launcher.png"))
print("ok")
