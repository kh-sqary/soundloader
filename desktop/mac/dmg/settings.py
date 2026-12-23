# إعدادات dmgbuild — شكل شباك الـDMG (خلفية بالخطوات + أماكن الأيقونات)
# بيتشغّل كده: dmgbuild -s settings.py -D app=<path.app> -D bg=<background.tiff> "ساوند لودر" out.dmg
import os.path
app = defines["app"]  # noqa: F821
appname = os.path.basename(app)

format = "ULMO"
filesystem = "HFS+"
size = None
files = [app]
symlinks = {"Applications": "/Applications"}
hide_extension = [appname]

background = defines["bg"]  # noqa: F821
window_rect = ((200, 120), (660, 468))  # 440 للمحتوى + 28 لشريط العنوان
default_view = "icon-view"
show_status_bar = False
show_tab_view = False
show_toolbar = False
show_pathbar = False
show_sidebar = False
arrange_by = None
icon_size = 112
text_size = 13
label_pos = "bottom"
icon_locations = {
    appname: (480, 165),
    "Applications": (180, 165),
}
