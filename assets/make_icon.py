import cairocffi as cairo, math
S=1024
surf=cairo.ImageSurface(cairo.FORMAT_ARGB32,S,S); c=cairo.Context(surf)
def rrect(x,y,w,h,r):
    # squircle-ish: rounded rect with smoother corners
    k=0.62
    c.new_path()
    c.move_to(x+r,y)
    c.line_to(x+w-r,y); c.curve_to(x+w-r*(1-k),y, x+w,y+r*(1-k), x+w,y+r)
    c.line_to(x+w,y+h-r); c.curve_to(x+w,y+h-r*(1-k), x+w-r*(1-k),y+h, x+w-r,y+h)
    c.line_to(x+r,y+h); c.curve_to(x+r*(1-k),y+h, x,y+h-r*(1-k), x,y+h-r)
    c.line_to(x,y+r); c.curve_to(x,y+r*(1-k), x+r*(1-k),y, x+r,y)
    c.close_path()
X,Y,W,R=100,92,824,200
# shadow
for i in range(24,0,-1):
    c.set_source_rgba(0,0,0,0.018)
    rrect(X-i*0.5,Y+14-i*0.2,W+i,W+i,R+i*0.5); c.fill()
# background gradient
rrect(X,Y,W,W,R)
g=cairo.LinearGradient(X,Y,X+W,Y+W)
g.add_color_stop_rgb(0,1.0,0.60,0.05); g.add_color_stop_rgb(0.55,1.0,0.33,0.0); g.add_color_stop_rgb(1,0.93,0.16,0.08)
c.set_source(g); c.fill_preserve()
# top glossy highlight
c.save(); c.clip()
rg=cairo.RadialGradient(X+W*0.3,Y-60,40,X+W*0.3,Y-60,W*0.95)
rg.add_color_stop_rgba(0,1,1,1,0.30); rg.add_color_stop_rgba(1,1,1,1,0)
c.set_source(rg); c.paint()
# subtle bottom darkening
lg=cairo.LinearGradient(0,Y+W*0.55,0,Y+W); lg.add_color_stop_rgba(0,0,0,0,0); lg.add_color_stop_rgba(1,0,0,0,0.16)
c.set_source(lg); c.paint()
c.restore()
# inner hairline
rrect(X+1.5,Y+1.5,W-3,W-3,R-1.5); c.set_source_rgba(1,1,1,0.18); c.set_line_width(3); c.stroke()

cx, cy = S/2, Y+W*0.40
heights=[0.22,0.40,0.62,0.44,None,0.44,0.62,0.40,0.22]
bw, gap = 44, 30
total=len(heights)*bw+(len(heights)-1)*gap
x0=cx-total/2
maxh=W*0.56
def bar(x,h):
    r=bw/2
    c.new_path(); c.arc(x+r,cy-h/2+r,r,math.pi,0); c.arc(x+r,cy+h/2-r,r,0,math.pi); c.close_path(); c.fill()
# soft shadow for glyphs
for pas in (1,0):
    for i,hh in enumerate(heights):
        x=x0+i*(bw+gap)
        if pas: c.set_source_rgba(0.45,0.08,0,0.22); dy=10
        else: c.set_source_rgb(1,1,1); dy=0
        c.save(); c.translate(0,dy)
        if hh is None:
            # download arrow in the centre slot
            ax=x+bw/2; top=cy-maxh*0.5; tip=cy+maxh*0.5+60
            c.set_line_cap(cairo.LINE_CAP_ROUND); c.set_line_join(cairo.LINE_JOIN_ROUND)
            c.set_line_width(bw); c.move_to(ax,top+bw/2); c.line_to(ax,tip-10); c.stroke()
            c.set_line_width(bw*0.92)
            c.move_to(ax-92,tip-92); c.line_to(ax,tip); c.line_to(ax+92,tip-92); c.stroke()
        else:
            bar(x,maxh*hh)
        c.restore()
# tray line
c.set_line_cap(cairo.LINE_CAP_ROUND)
for pas in (1,0):
    c.set_source_rgba(0.45,0.08,0,0.22) if pas else c.set_source_rgb(1,1,1)
    yy=cy+maxh*0.5+60+78+(10 if pas else 0)
    c.set_line_width(40); c.move_to(cx-210,yy); c.line_to(cx+210,yy); c.stroke()
surf.write_to_png("icon_1024.png")
