#!/usr/bin/env python3
"""安合惜福長照活動室 長片製作引擎（1920x1080, 25fps）

用法（在含 spec.py 的工作資料夾執行）：
  python3 engine.py lines  spec.py            列出還沒有錄音的旁白句（key<TAB>text）
  python3 engine.py add    KEY file.wav       把錄音存進 voice/KEY.wav（去頭尾靜音、統一音量）
  python3 engine.py stills spec.py out.png    每個場景抽一格拼成總覽圖，先看版面
  python3 engine.py still  spec.py SEC out.png  看某一秒
  python3 engine.py thumb  spec.py out.png    1280x720 縮圖
  python3 engine.py render spec.py out.mp4    完整輸出（含旁白、音樂、SRT、章節）
詳細規格見 GUIDE.md
"""
import sys, os, math, json, hashlib, subprocess, importlib.util, functools
import numpy as np
import cairocffi as cairo

W, H, FPS = 1920, 1080, 25
HERE = os.path.dirname(os.path.abspath(__file__))
VOICE = os.path.join(HERE, 'voice')
EMO = os.path.join(HERE, 'emo/package')
SR = 24000
hexc = lambda s: tuple(int(s[i:i+2], 16)/255 for i in (1, 3, 5))
C = dict(cream=hexc('#FFF7EC'), orange=hexc('#EF7D36'), yellow=hexc('#FFC44D'), brown=hexc('#4A2E20'),
         teal=hexc('#1F7A76'), coral=hexc('#E85A4F'), peach=hexc('#FFDFC9'), skin=hexc('#F8CBA6'),
         skin2=hexc('#F2BD95'), white=(1, 1, 1), wood=hexc('#C07F4A'), wood2=hexc('#96602F'),
         pants=hexc('#5B6E8C'), pants2=hexc('#8A6248'), gray=hexc('#D5D5DC'), wall=hexc('#FDEFD9'),
         floor=hexc('#E9C9A0'), dark=hexc('#3A2A22'), green=hexc('#6BA368'))
BLACK = 'Noto Sans CJK TC Black'
BOLD = 'Noto Sans CJK TC'


# ---------- 基本繪圖 ----------
def font(c, size, fam=BLACK):
    c.select_font_face(fam, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL if 'Black' in fam else cairo.FONT_WEIGHT_BOLD)
    c.set_font_size(size)


def tw(c, s, size, fam=BLACK):
    font(c, size, fam)
    return c.text_extents(s)[4]


def text(c, s, x, y, size, col='brown', fam=BLACK, anchor='m', outline=None, ow=0, maxw=None):
    """y 為文字垂直中心"""
    w = tw(c, s, size, fam)
    if maxw and w > maxw:
        size *= maxw / w
        w = tw(c, s, size, fam)
    x0 = x - w/2 if anchor == 'm' else (x - w if anchor == 'r' else x)
    yb = y + size*0.36
    if outline:
        c.move_to(x0, yb); c.text_path(s)
        c.set_source_rgb(*C[outline]); c.set_line_width(ow); c.set_line_join(cairo.LINE_JOIN_ROUND); c.stroke()
    font(c, size, fam)
    c.set_source_rgb(*C[col]) if isinstance(col, str) else c.set_source_rgba(*col)
    c.move_to(x0, yb); c.show_text(s)
    return w


def rrect(c, x, y, w, h, r):
    r = min(r, w/2, h/2)
    c.new_sub_path()
    c.arc(x+w-r, y+r, r, -math.pi/2, 0); c.arc(x+w-r, y+h-r, r, 0, math.pi/2)
    c.arc(x+r, y+h-r, r, math.pi/2, math.pi); c.arc(x+r, y+r, r, math.pi, 1.5*math.pi)
    c.close_path()


def box(c, x, y, w, h, r=30, fill='white', stroke=None, lw=6, a=1):
    rrect(c, x, y, w, h, r)
    c.set_source_rgba(*C[fill], a)
    if stroke:
        c.fill_preserve(); c.set_source_rgba(*C[stroke]); c.set_line_width(lw); c.stroke()
    else:
        c.fill()


def line(c, pts, w, col):
    c.set_line_cap(cairo.LINE_CAP_ROUND); c.set_line_join(cairo.LINE_JOIN_ROUND)
    c.set_source_rgb(*(C[col] if isinstance(col, str) else col)); c.set_line_width(w)
    c.move_to(*pts[0])
    for p in pts[1:]:
        c.line_to(*p)
    c.stroke()


def circ(c, x, y, r, col, rx=1, ry=1):
    c.save(); c.translate(x, y); c.scale(rx, ry); c.new_sub_path(); c.arc(0, 0, r, 0, 2*math.pi); c.restore()
    c.set_source_rgb(*(C[col] if isinstance(col, str) else col)); c.fill()


def star(c, x, y, r, col, rot=0):
    c.save(); c.translate(x, y); c.rotate(rot)
    for i in range(8):
        rr = r if i % 2 == 0 else r*0.3
        a = i*math.pi/4
        (c.move_to if i == 0 else c.line_to)(rr*math.cos(a), rr*math.sin(a))
    c.close_path(); c.set_source_rgb(*C[col]); c.fill(); c.restore()


@functools.lru_cache(1)
def _icons():
    """Noto Emoji（Apache-2.0）；工作資料夾沒有時自動用 npm 下載"""
    if not os.path.exists(os.path.join(EMO, 'icons.json')):
        os.makedirs(os.path.join(HERE, 'emo'), exist_ok=True)
        subprocess.run('npm pack @iconify-json/noto@1.2.10 >/dev/null 2>&1 && tar xzf *.tgz && rm -f *.tgz', shell=True, check=True, cwd=os.path.join(HERE, 'emo'))
    return json.load(open(os.path.join(EMO, 'icons.json')))['icons'], json.load(open(os.path.join(EMO, 'chars.json')))


@functools.lru_cache(400)
def emoji_surf(ch, px):
    import cairosvg, io
    ic, chars = _icons()
    codes = ['%x' % ord(k) for k in ch]; n = chars.get('-'.join(codes)) or chars.get('-'.join(k for k in codes if k != 'fe0f'))
    if not n: raise SystemExit(f'找不到圖示 {ch}，請換一個')
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 128 128">{ic[n]["body"]}</svg>'
    return cairo.ImageSurface.create_from_png(io.BytesIO(cairosvg.svg2png(bytestring=svg.encode(), output_width=px, output_height=px)))


def emoji(c, ch, x, y, size, a=1.0):
    s = emoji_surf(ch, 256)
    c.save(); c.translate(x-size/2, y-size/2); c.scale(size/256, size/256)
    c.set_source_surface(s, 0, 0); c.paint_with_alpha(a) if a < 1 else c.paint(); c.restore()


def logo(c, x, y, r):
    c.save(); c.translate(x, y); c.scale(r/100, r/100)
    for i in range(12):
        c.save(); c.rotate(i*math.pi/6); c.move_to(-18, -78); c.line_to(0, -104); c.line_to(18, -78)
        c.set_source_rgb(*C['yellow']); c.fill(); c.restore()
    circ(c, 0, 0, 84, 'yellow'); circ(c, 0, 0, 74, 'orange')
    for ch, cx, cy, col, rot in [('安', -34, -32, 'teal', -.1), ('合', 34, -32, 'coral', .12), ('惜', -34, 34, 'orange', .08), ('福', 34, 34, 'teal', -.1)]:
        c.save(); c.translate(cx, cy); c.rotate(rot)
        text(c, ch, 3, 4, 66, 'brown', outline='brown', ow=14)
        text(c, ch, 0, 0, 66, col, outline='cream', ow=12); c.restore()
    c.restore()


# ---------- 人物骨架 ----------
def ik(ax, ay, bx, by, l1, l2, bend):
    dx, dy = bx-ax, by-ay
    d = max(1e-3, math.hypot(dx, dy))
    if d > (l1+l2)*.999:
        k = (l1+l2)*.999/d; bx, by = ax+dx*k, ay+dy*k; dx, dy = bx-ax, by-ay; d = (l1+l2)*.999
    a = math.acos(max(-1, min(1, (l1*l1+d*d-l2*l2)/(2*l1*d))))
    t = math.atan2(dy, dx) + bend*a
    return (ax+l1*math.cos(t), ay+l1*math.sin(t)), (bx, by)


# 正面：左右以「畫面」左(L)右(R)為準。座標原點=椅面中心，y 向上為負
FRONT = dict(lhx=-62, lhy=-8, rhx=62, rhy=-8, lb=1, rb=-1, lkx=-46, lky=26, rkx=46, rky=26, lfx=-48, lfy=176, rfx=48, rfy=176,
             turn=0, tilt=0, lean=0, shrug=0, grip=0, breathe=0, smile=1, front=0)
# 側面（面向右）：knee 抬膝(度) shin 伸小腿(度) ank 腳尖上翹(度,負=踮腳) ; 2=遠側那隻腳
SIDE = dict(hx=95, hy=-40, hb=1, knee=0, shin=0, ank=0, knee2=0, shin2=0, ank2=0, lean=0, nod=0, grip=0, breathe=0)
PEOPLE = {
    'coach': dict(top='orange', top2=hexc('#D96A26'), pants='pants', pants2=hexc('#4B5C77'), hair=hexc('#4A3328'), kind='bun'),
    'grandma': dict(top='teal', top2=hexc('#175F5C'), pants='pants2', pants2=hexc('#71503B'), hair=hexc('#C9C9D2'), kind='curl'),
    'grandpa': dict(top='coral', top2=hexc('#C74A41'), pants='pants', pants2=hexc('#4B5C77'), hair=hexc('#DADAE0'), kind='grandpa'),
}


def polar(p, sd):
    sx = -1 if sd == 'l' else 1
    dx, dy = sx*p[sd+'hx']-60, p[sd+'hy']+178
    a = math.degrees(math.atan2(dy, dx)); a = a+360 if a < -150 else a
    return a, math.hypot(dx, dy)


def mix(a, b, k):
    """姿勢內插；正面的手以肩膀為圓心走弧線，才不會穿過臉"""
    o = {x: a[x] + (b[x]-a[x])*k for x in a}
    if 'lhx' in a:
        for sd, sx in (('l', -1), ('r', 1)):
            (a0, r0), (a1, r1) = polar(a, sd), polar(b, sd)
            t, r = math.radians(a0+(a1-a0)*k), r0+(r1-r0)*k
            o[sd+'hx'], o[sd+'hy'] = sx*(60+r*math.cos(t)), -178+r*math.sin(t)
    return o


def shade(col, k):
    return tuple(v*k for v in C[col]) if isinstance(col, str) else tuple(v*k for v in col)


def hand(c, x, y, ang, grip, s=1):
    c.save(); c.translate(x, y); c.rotate(ang); c.scale(s, s)
    k = 1-grip
    if k > .05:
        for i, a in enumerate((-.42, -.14, .14, .42)):
            L = (34 if i in (1, 2) else 29)*k
            line(c, [(8*math.cos(a), 12*math.sin(a)*1.6), (8+L*math.cos(a*.8), 12*math.sin(a)*1.6+L*math.sin(a*.8))], 9.5, 'skin')
    line(c, [(0, -8), (12+8*k, -18-8*k)], 10, 'skin')
    circ(c, 4, 0, 19, 'skin')
    if grip > .5:
        for i in (-9, 0, 9):
            line(c, [(13, i), (19, i)], 3, hexc('#DDA27A'))
    c.restore()


def shoe_front(c, x, y, lift=0):
    circ(c, x, y+8, 25, 'dark', 1, .72); circ(c, x, y+3, 18, hexc('#6A4A3A'), 1, .6)


def head(c, x, y, P, turn=0, tilt=0, blink=False, smile=1, side=False):
    c.save(); c.translate(x, y); c.rotate(math.radians(tilt)); t = turn*26
    k = P['kind']; hc = P['hair']
    if k == 'bun':
        circ(c, -t*.6 - (40 if side else 0), -70 + (30 if side else 0), 27, hc)
        circ(c, -t*.25, -8, 66, hc, 1, 1.02)
    elif k == 'curl':
        for a in range(150, 391, 24):
            circ(c, -t*.3+58*math.cos(math.radians(a)), -8+56*math.sin(math.radians(a)), 24, hc)
        circ(c, -t*.3, -16, 58, hc)
    else:
        circ(c, -60-t*.3, 2, 14, hc, 1, 1.5); circ(c, 60-t*.3, 2, 14, hc, 1, 1.5)
    for sx in (-1, 1):
        circ(c, sx*59-t*.5, 8, 12, 'skin2')
    circ(c, 0, 4, 59, 'skin', 1, 1.04)
    # 瀏海
    c.save(); c.new_sub_path(); c.arc(0, 3, 63.5, 0, 2*math.pi); c.clip()
    if k == 'bun':
        circ(c, -34+t*.5, -54, 44, hc); circ(c, 38+t*.5, -56, 42, hc)
    elif k == 'curl':
        for dx in (-44, -14, 16, 46):
            circ(c, dx+t*.4, -54, 24, hc)
    c.restore()
    for sx in (-1, 1):
        ex = sx*22+t
        if blink:
            c.new_sub_path(); c.arc(ex, 4, 8, .1*math.pi, .9*math.pi); c.set_source_rgb(*C['dark']); c.set_line_width(4); c.stroke()
        else:
            circ(c, ex, 6, 7.2, 'dark'); circ(c, ex+2.4, 3.6, 2.4, 'white')
        line(c, [(ex-9, -15), (ex+9, -17)], 4, shade(hc, .72))
        circ(c, sx*36+t*.7, 25, 10, hexc('#F7A48F'), 1.1, .7)
        if k in ('grandpa', 'curl'):
            c.new_sub_path(); c.arc(ex, 6, 16, 0, 2*math.pi); c.set_source_rgb(*C['brown']); c.set_line_width(3); c.stroke()
    if k in ('grandpa', 'curl'):
        line(c, [(-6+t, 5), (6+t, 5)], 3, 'brown')
    c.new_sub_path(); c.arc(t*1.1, 22, 17, .12*math.pi, .88*math.pi)
    if smile > .5:
        c.close_path(); c.set_source_rgb(*hexc('#B5473C')); c.fill()
    else:
        c.set_source_rgb(*hexc('#B5473C')); c.set_line_width(4.5); c.stroke()
    c.restore()


def seat_front(c, wheel):
    if wheel:
        for sx in (-1, 1):
            c.new_sub_path(); c.save(); c.translate(sx*112, 70); c.scale(.2, 1); c.arc(0, 0, 112, 0, 2*math.pi); c.restore()
            c.set_source_rgb(*C['dark']); c.set_line_width(13); c.stroke()
            line(c, [(sx*92, -70), (sx*92, 150)], 10, hexc('#7C8794'))
            line(c, [(sx*94, -70), (sx*100, -70)], 22, 'dark')
        box(c, -88, -210, 176, 230, 22, 'dark')
        box(c, -94, -8, 188, 34, 14, 'dark')
        line(c, [(-58, 190), (-30, 190)], 14, hexc('#7C8794')); line(c, [(58, 190), (30, 190)], 14, hexc('#7C8794'))
    else:
        for sx in (-1, 1):
            line(c, [(sx*80, 10), (sx*86, 186)], 18, 'wood2')
        box(c, -94, -214, 188, 220, 26, 'wood2'); box(c, -80, -200, 160, 190, 18, 'wood')
        box(c, -100, -10, 200, 36, 16, 'wood')


def person_front(c, x, y, s, who, p, wheel=False, t=0, blink=False):
    P = PEOPLE[who]; c.save(); c.translate(x, y); c.scale(s, s)
    circ(c, 0, 196, 150, (.78, .63, .46), 1, .13)
    seat_front(c, wheel)
    br = p['breathe']*6; lean = p['lean']
    shx = 60+br*.5; shy = -186-br-p['shrug']*34
    c.save()
    c.translate(0, -6); c.rotate(math.radians(lean)); c.translate(0, 6)
    M = c.get_matrix()
    # 身體
    line(c, [(0, -205), (0, -232-p['shrug']*4)], 34, 'skin2')
    c.move_to(-shx-20, shy+16); c.curve_to(-shx-16, shy-18, -shx+14, shy-22, -24, shy-24)
    c.line_to(24, shy-24); c.curve_to(shx-14, shy-22, shx+16, shy-18, shx+20, shy+16)
    c.line_to(60+br*.4, 4); c.line_to(-60-br*.4, 4); c.close_path()
    c.set_source_rgb(*C[P['top']]); c.fill()
    c.move_to(-22, shy-25); c.line_to(0, shy+8); c.line_to(22, shy-25); c.close_path(); c.set_source_rgb(*C['skin2']); c.fill()
    line(c, [(-24, shy-25), (0, shy+8), (24, shy-25)], 8, 'white' if who == 'coach' else P['top2'])
    if who == 'coach':
        circ(c, 34, shy+54, 13, 'yellow'); text(c, '福', 34, shy+54, 17, 'brown')
    elif who == 'grandma':
        for k in range(3): circ(c, 0, shy+42+k*38, 5, 'cream')
    else:
        line(c, [(-58, -110), (58, -110)], 8, P['top2'])
    arms = [arm_geo(p, sx, shx, shy) for sx in (-1, 1)]
    for A in arms:
        if A['up']: arm(c, A, P, p['grip'], False)
    head(c, p['tilt']*.5, -288-p['breathe']*3, P, p['turn'], p['tilt'], blink, p['smile'])
    c.restore()
    # 腿
    for kx, ky, fx, fy, sx in ((p['lkx'], p['lky'], p['lfx'], p['lfy'], -1), (p['rkx'], p['rky'], p['rfx'], p['rfy'], 1)):
        line(c, [(sx*34, -4), (kx, ky)], 60, P['pants'])
        line(c, [(kx, ky), (fx, fy-22)], 44, P['pants2'])
        circ(c, kx, ky, 30, P['pants']); shoe_front(c, fx, fy)
    if p.get('prop'): prop_back(c, p, t)
    c.save(); c.translate(0, -6); c.rotate(math.radians(lean)); c.translate(0, 6)
    for A in arms:
        if not A['up']: arm(c, A, P, p['grip'])
        else: hand(c, *A['h'], A['an'], p['grip'])
    if p.get('prop'): prop_front(c, p, t)
    c.restore()
    c.restore()


# ---------- 道具（動作名對應 PROPS；桌子、鍋子畫在手的後面，碗、湯圓畫在手的前面） ----------
PINK, RICE = hexc('#F28C9B'), hexc('#FFFDF6')


def ball(c, x, y, r, col):
    circ(c, x, y, r+3, hexc('#C98A78') if col is PINK else hexc('#C9B79C')); circ(c, x, y, r, col); circ(c, x-r*.3, y-r*.35, r*.25, 'white')


def steam(c, x, y, t, n=3):
    for i in range(n):
        k = (t*.45+i/n) % 1; c.new_sub_path(); c.arc(x+(i-(n-1)/2)*26+7*math.sin(6*k+i), y-60*k, 9+7*k, 0, 2*math.pi)
        c.set_source_rgba(1, 1, 1, .75*(1-k)); c.fill()


def table(c):
    for sx in (-1, 1): line(c, [(sx*138, -20), (sx*142, 186)], 16, 'wood2')
    box(c, -172, -42, 344, 28, 12, 'wood')


def pot(c, t, spoon=None):
    circ(c, 0, -112, 82, hexc('#7C8794'), 1, .24); circ(c, 0, -111, 72, hexc('#F3D9A8'), 1, .2)
    for i, (dx, dy) in enumerate(((-44, -112), (-14, -106), (18, -115), (46, -108))): circ(c, dx+4*math.sin(t*2+i), dy, 11, PINK if i % 2 else RICE)
    if spoon: line(c, [spoon, (spoon[0]*.7, -108)], 9, 'wood2')
    c.move_to(-82, -110); c.curve_to(-60, -88, 60, -88, 82, -110); c.line_to(74, -50); c.curve_to(70, -40, -70, -40, -74, -50); c.close_path()
    c.set_source_rgb(*hexc('#9AA5B1')); c.fill()
    for sx in (-1, 1): line(c, [(sx*82, -92), (sx*100, -92)], 13, 'dark')


def bowl(c, x, y, t, s=1.0):
    c.save(); c.translate(x, y); c.scale(s, s); steam(c, 0, -26, t)
    circ(c, 0, -10, 50, 'white', 1, .3); circ(c, 0, -10, 43, hexc('#F3D9A8'), 1, .26)
    for i, dx in enumerate((-24, 0, 24)): ball(c, dx, -15, 11, PINK if i % 2 else RICE)
    c.move_to(-50, -8); c.curve_to(-46, 48, 46, 48, 50, -8); c.curve_to(30, 6, -30, 6, -50, -8); c.close_path(); c.set_source_rgb(*C['coral']); c.fill()
    line(c, [(-30, 16), (30, 16)], 5, 'cream'); c.restore()


def prop_back(c, p, t):
    k = p['prop']; act = 'l' if p['rep'] % 2 else 'r'; ax, ay = p[act+'hx'], p[act+'hy']; sx = -1 if act == 'l' else 1
    if k in ('dough', 'strip', 'ball', 'toss', 'stir', 'scoop'): table(c)
    if k == 'dough':
        q = max(0, min(1, (p['lhy']+132)/42)); circ(c, 0, -62-8*(1-q), 72+26*q, hexc('#D8C6A8'), 1, (40-16*q)/(72+26*q)+.03); circ(c, 0, -64-8*(1-q), 69+26*q, RICE, 1, (38-16*q)/(72+26*q))
    elif k == 'strip':
        w = p['rhx']; h = 46-20*min(1, max(0, (w-26)/90)); line(c, [(-w-14, -58), (w+14, -58)], h+5, hexc('#C98A78')); line(c, [(-w-14, -58), (w+14, -58)], h, PINK)
    elif k == 'ball':
        circ(c, 0, -50, 112, 'coral', 1, .13); circ(c, 0, -53, 104, 'white', 1, .11)
        for i in range(min(8, p['rep']+1)): ball(c, -84+i*24, -62, 11, PINK if i % 2 else RICE)
    elif k == 'toss':
        pot(c, t); steam(c, 0, -130, t)
        for sd in (-1, 1): circ(c, sd*140, -50, 30, 'white', 1, .3); ball(c, sd*140, -60, 11, PINK); ball(c, sd*156, -56, 10, RICE)
    elif k == 'stir':
        steam(c, 0, -130, t); pot(c, t, ((p['lhx']+p['rhx'])/2, p['rhy']))
    elif k == 'scoop':
        steam(c, 0, -130, t); up_ = p['rhy' if act == 'r' else 'lhy'] < -178; hx, hy = ax-sx*34, ay+52
        if up_: pot(c, t)
        line(c, [(ax, ay), (hx, hy)], 9, 'wood2')
        ball(c, hx-9, hy-6, 11, PINK); ball(c, hx+10, hy-6, 11, RICE); circ(c, hx, hy+4, 26, 'wood2', 1, .5)
        if not up_: pot(c, t)


def prop_front(c, p, t):
    k = p['prop']; act = 'l' if p['rep'] % 2 else 'r'; sx = -1 if act == 'l' else 1; ph = p['ph']
    if k == 'ball': ball(c, (p['lhx']+p['rhx'])/2, (p['lhy']+p['rhy'])/2, 23, PINK if p['rep'] % 2 else RICE)
    elif k == 'toss':
        col = PINK if p['rep'] % 2 else RICE; ax, ay = p[act+'hx'], p[act+'hy']
        if .12 < ph < .62: ball(c, ax-sx*6, ay-12 if ph < .5 else ay+10, 13, col)
        elif .62 <= ph < .74:
            q = (ph-.62)/.12; x0, y0 = ax-sx*6, ay+10; ball(c, x0+(30*sx-x0)*q, y0+(-116-y0)*q*q, 13, col)
    elif k == 'bowl': bowl(c, (p['lhx']+p['rhx'])/2, (p['lhy']+p['rhy'])/2-6, t)


def arm_geo(p, sx, shx, shy):
    """手肘方向依手臂角度平滑變化：手往下時手肘朝外，手往上／平舉時手肘略朝下外"""
    sd = 'l' if sx < 0 else 'r'; hx, hy = p[sd+'hx'], p[sd+'hy']; ax, ay = sx*shx, shy+8
    d = math.hypot(hx-ax, hy-ay); L = 205
    if d > L: hx, hy, d = ax+(hx-ax)*L/d, ay+(hy-ay)*L/d, L
    d = max(d, 1); h = math.sqrt(max(0, 103*103-d*d/4)); an = math.degrees(math.atan2(hy-ay, sx*(hx-ax)))
    an = an+360 if an < -150 else an
    b = -1 if d < 100 and abs(hx) < 62 else 1-2*ease((an-5)/50); nx, ny = -(hy-ay)/d, (hx-ax)/d
    ex, ey = (ax+hx)/2+nx*h*b*sx, (ay+hy)/2+ny*h*b*sx
    return dict(s=(ax, ay), e=(ex, ey), h=(hx, hy), an=math.atan2(hy-ey, hx-ex), up=hy < -270)


def arm(c, A, P, grip, with_hand=True):
    line(c, [A['e'], A['h']], 27, 'skin'); line(c, [A['s'], A['e']], 43, P['top2'])
    if with_hand: hand(c, *A['h'], A['an'], grip)


def person_side(c, x, y, s, who, p, wheel=False, t=0, blink=False):
    P = PEOPLE[who]; c.save(); c.translate(x, y); c.scale(s, s)
    circ(c, 60, 196, 170, (.78, .63, .46), 1, .12)

    def leg(k, sh, an, near):
        col, col2 = (P['pants'], P['pants2']) if near else (P['pants2'], shade(P['pants2'], .85))
        a = -math.radians(k); kx, ky = 122*math.cos(a), -6+122*math.sin(a)
        b = math.pi/2 - math.radians(sh); ax, ay = kx+150*math.cos(b), ky+150*math.sin(b)
        lift = max(0, -an)/30*20
        ay -= lift if sh < 5 and k < 3 else 0
        if not(sh < 5 and k < 3): lift = 0
        line(c, [(0, -6), (kx, ky-lift*.8)], 58 if near else 52, col); line(c, [(kx, ky-lift*.8), (ax, ay)], 42 if near else 38, col2)
        c.save(); c.translate(ax, ay); c.rotate(b-math.pi/2-math.radians(an) if sh >= 5 else -math.radians(an))
        line(c, [(-8, 20), (46, 22)], 30, 'dark'); line(c, [(-6, 12), (14, 12)], 24, hexc('#6A4A3A')); c.restore()
    if not wheel:
        line(c, [(-58, 10), (-66, 190)], 18, 'wood2'); line(c, [(72, 10), (78, 190)], 18, 'wood2')
        line(c, [(-62, 10), (-80, -215)], 24, 'wood2'); box(c, -82, 12, 176, 30, 14, 'wood')
    else:
        line(c, [(-62, 10), (-74, -190), (-108, -200)], 14, hexc('#7C8794')); box(c, -80, 12, 170, 26, 12, 'dark')
        line(c, [(84, 24), (104, 176), (150, 182)], 12, hexc('#7C8794'))
        circ(c, 98, 172, 18, 'dark')
    leg(p['knee2'], p['shin2'], p['ank2'], False)
    br = p['breathe']*5
    c.save(); c.rotate(math.radians(p['lean']))
    shx, shy = 4, -186-br
    # 遠側手
    (ex, ey), (hx, hy) = ik(shx+12, shy+10, p['hx']+14, p['hy']-10, 98, 92, p['hb'])
    line(c, [(ex, ey), (hx, hy)], 24, 'skin2'); line(c, [(shx+12, shy+10), (ex, ey)], 38, shade(P['top2'], .88))
    hand(c, hx, hy, math.atan2(hy-ey, hx-ex), p['grip'], .92)
    line(c, [(4, -200), (8, -236)], 34, 'skin2')
    c.move_to(-40-br*.4, shy+10); c.curve_to(-34, shy-28, 34, shy-30, 44+br, shy+18); c.line_to(44+br*.5, 14); c.line_to(-46, 14); c.close_path()
    c.set_source_rgb(*C[P['top']]); c.fill()
    head(c, 14, -288-p['breathe']*3, P, .95, p['nod'], blink, 1, True)
    c.restore()
    leg(p['knee'], p['shin'], p['ank'], True)
    c.save(); c.rotate(math.radians(p['lean']))
    (ex, ey), (hx, hy) = ik(shx, shy+12, p['hx'], p['hy'], 98, 92, p['hb'])
    line(c, [(ex, ey), (hx, hy)], 27, 'skin'); line(c, [(shx, shy+12), (ex, ey)], 43, P['top2'])
    hand(c, hx, hy, math.atan2(hy-ey, hx-ex), p['grip'])
    c.restore()
    if wheel:
        c.new_sub_path(); c.arc(-14, 92, 98, 0, 2*math.pi); c.set_source_rgb(*C['dark']); c.set_line_width(12); c.stroke()
        c.new_sub_path(); c.arc(-14, 92, 84, 0, 2*math.pi); c.set_source_rgb(*hexc('#9AA5B1')); c.set_line_width(4); c.stroke()
        for i in range(6):
            a = i*math.pi/6; line(c, [(-14-84*math.cos(a), 92-84*math.sin(a)), (-14+84*math.cos(a), 92+84*math.sin(a))], 2.5, hexc('#9AA5B1'))
        circ(c, -14, 92, 12, 'dark'); line(c, [(-58, -62), (48, -62)], 15, 'dark')
    c.restore()


# ---------- 動作庫 ----------
up = dict(lhx=-84, lhy=-384, rhx=84, rhy=-384)
out = dict(lhx=-236, lhy=-190, rhx=236, rhy=-190)
chest = dict(lhx=-26, lhy=-140, rhx=26, rhy=-140, lb=1, rb=-1)
# (view, 一次動作的拍數, [(拍, 姿勢)...], 鏡射交替?)；mirror=True 時第二次左右對調
MOVES = {
    'breathe': ('f', 8, [(0, {}), (4, dict(lhx=-150, lhy=-330, rhx=150, rhy=-330, breathe=1)), (8, {})], 0),
    'raise_both': ('f', 4, [(0, {}), (2, dict(up, breathe=.5)), (4, {})], 0),
    'shrug': ('f', 4, [(0, {}), (1.4, dict(shrug=1)), (2.4, dict(shrug=1)), (4, {})], 0),
    'shoulder_roll': ('f', 4, [(0, dict(lhx=-72, lhy=-190, rhx=72, rhy=-190, grip=.6)), (1, dict(lhx=-60, lhy=-205, rhx=60, rhy=-205, grip=.6, shrug=.8)), (2, dict(lhx=-92, lhy=-214, rhx=92, rhy=-214, grip=.6, shrug=.5)), (3, dict(lhx=-96, lhy=-180, rhx=96, rhy=-180, grip=.6)), (4, dict(lhx=-72, lhy=-190, rhx=72, rhy=-190, grip=.6))], 0),
    'head_turn': ('f', 8, [(0, {}), (2.5, dict(turn=1)), (5, dict(turn=1)), (8, {})], 1),
    'head_tilt': ('f', 8, [(0, {}), (2.5, dict(tilt=16)), (5, dict(tilt=16)), (8, {})], 1),
    'open_chest': ('f', 4, [(0, chest), (2, dict(out, breathe=.8)), (4, chest)], 0),
    'side_reach': ('f', 4, [(0, {}), (2, dict(rhx=84, rhy=-372, lean=-9)), (4, {})], 1),
    'side_open': ('f', 4, [(0, chest), (2, dict(chest, rhx=236, rhy=-200, turn=.8)), (4, chest)], 1),
    'big_clap': ('f', 4, [(0, out), (2, dict(lhx=-13, lhy=-384, rhx=13, rhy=-384)), (4, out)], 0),
    'clap': ('f', 2, [(0, dict(lhx=-14, lhy=-150, rhx=14, rhy=-150)), (1, dict(lhx=-80, lhy=-150, rhx=80, rhy=-150)), (2, dict(lhx=-14, lhy=-150, rhx=14, rhy=-150))], 0),
    'march': ('f', 2, [(0, dict(lhx=-70, lhy=-60, rhx=70, rhy=-60, grip=1)), (1, dict(rky=-34, rfy=112, lhx=-62, lhy=-150, rhx=84, rhy=-30, grip=1)), (2, dict(lhx=-70, lhy=-60, rhx=70, rhy=-60, grip=1))], 1),
    'knee_tap': ('f', 4, [(0, dict(chest)), (2, dict(chest, rky=-40, rfy=106, lhx=34, lhy=-58, rhx=110, rhy=-120)), (4, dict(chest))], 1),
    'legs_open': ('f', 4, [(0, {}), (2, dict(lkx=-104, lfx=-124, rkx=104, rfx=124, lhx=-104, lhy=0, rhx=104, rhy=0)), (4, {})], 0),
    'jack': ('f', 4, [(0, dict(lhx=-70, lhy=-40, rhx=70, rhy=-40)), (2, dict(lhx=-160, lhy=-330, rhx=160, rhy=-330, lkx=-100, lfx=-120, rkx=100, rfx=120)), (4, dict(lhx=-70, lhy=-40, rhx=70, rhy=-40))], 0),
    # 冬至搓湯圓操（2026-12-22）
    'rub_hands': ('f', 2, [(0, dict(lhx=-12, lhy=-168, rhx=12, rhy=-128)), (1, dict(lhx=-12, lhy=-128, rhx=12, rhy=-168)), (2, dict(lhx=-12, lhy=-168, rhx=12, rhy=-128))], 0),
    'sleeves': ('f', 4, [(0, dict(lhx=-100, lhy=-84, rhx=-78, rhy=-88, lb=1)), (2, dict(lhx=-100, lhy=-84, rhx=-78, rhy=-150)), (4, dict(lhx=-100, lhy=-84, rhx=-78, rhy=-88))], 1),
    'knead': ('f', 4, [(0, dict(lhx=-32, lhy=-132, rhx=32, rhy=-132)), (1.6, dict(lhx=-34, lhy=-90, rhx=34, rhy=-90)), (2.4, dict(lhx=-34, lhy=-90, rhx=34, rhy=-90)), (4, dict(lhx=-32, lhy=-132, rhx=32, rhy=-132))], 0),
    'stretch_dough': ('f', 4, [(0, dict(lhx=-26, lhy=-82, rhx=26, rhy=-82)), (2, dict(lhx=-122, lhy=-80, rhx=122, rhy=-80)), (4, dict(lhx=-26, lhy=-82, rhx=26, rhy=-82))], 0),
    'roll_ball': ('f', 4, [(i*.5, dict(lhx=-8+20*math.cos(i*math.pi/2), lhy=-162+9*math.sin(i*math.pi/2), rhx=8-20*math.cos(i*math.pi/2), rhy=-126-9*math.sin(i*math.pi/2))) for i in range(9)], 0),
    'toss': ('f', 4, [(0, dict(lhx=-120, lhy=-54, rhx=138, rhy=-72)), (1.3, dict(lhx=-120, lhy=-54, rhx=140, rhy=-240, grip=.4)), (2.2, dict(lhx=-120, lhy=-54, rhx=44, rhy=-196, grip=.3)), (2.8, dict(lhx=-120, lhy=-54, rhx=44, rhy=-196)), (4, dict(lhx=-120, lhy=-54, rhx=138, rhy=-72))], 1),
    'stir': ('f', 4, [(i*.5, dict(lhx=-13-36*math.cos(i*math.pi/4), lhy=-140+12*math.sin(i*math.pi/4), rhx=13-36*math.cos(i*math.pi/4), rhy=-154+12*math.sin(i*math.pi/4), grip=1)) for i in range(9)], 0),
    'scoop': ('f', 4, [(0, dict(lhx=-120, lhy=-54, rhx=22, rhy=-152, grip=1)), (2, dict(lhx=-120, lhy=-54, rhx=136, rhy=-262, grip=1)), (2.6, dict(lhx=-120, lhy=-54, rhx=136, rhy=-262, grip=1)), (4, dict(lhx=-120, lhy=-54, rhx=22, rhy=-152, grip=1))], 1),
    'march_carry': ('f', 2, [(0, dict(lhx=-46, lhy=-134, rhx=46, rhy=-134)), (1, dict(lhx=-46, lhy=-140, rhx=46, rhy=-140, rky=-34, rfy=112)), (2, dict(lhx=-46, lhy=-134, rhx=46, rhy=-134))], 1),
    'heel_tap': ('s', 4, [(0, {}), (1.4, dict(shin=30, ank=24)), (2.4, dict(shin=30, ank=24)), (4, {})], 1),
    'serve': ('f', 8, [(0, dict(lhx=-46, lhy=-134, rhx=46, rhy=-134)), (3, dict(lhx=52, lhy=-160, rhx=144, rhy=-160, turn=.9, lean=4)), (5, dict(lhx=52, lhy=-160, rhx=144, rhy=-160, turn=.9, lean=4)), (8, dict(lhx=-46, lhy=-134, rhx=46, rhy=-134))], 1),
    'blow': ('f', 8, [(0, dict(lhx=-46, lhy=-120, rhx=46, rhy=-120)), (3.5, dict(lhx=-46, lhy=-168, rhx=46, rhy=-168, breathe=1)), (4.5, dict(lhx=-46, lhy=-168, rhx=46, rhy=-168, breathe=.9, smile=0)), (7.6, dict(lhx=-46, lhy=-120, rhx=46, rhy=-120, smile=0)), (8, dict(lhx=-46, lhy=-120, rhx=46, rhy=-120))], 0),
    'grip': ('f', 2, [(0, dict(lhx=-86, lhy=-170, rhx=86, rhy=-170, lb=1, rb=-1, grip=0)), (1, dict(lhx=-86, lhy=-170, rhx=86, rhy=-170, grip=1)), (2, dict(lhx=-86, lhy=-170, rhx=86, rhy=-170, grip=0))], 0),
    'pat_arms': ('f', 2, [(0, dict(lhx=-64, lhy=-60, rhx=-70, rhy=-120)), (1, dict(lhx=-64, lhy=-60, rhx=-40, rhy=-130)), (2, dict(lhx=-64, lhy=-60, rhx=-70, rhy=-120))], 1),
    'push': ('s', 4, [(0, dict(hx=62, hy=-150)), (2, dict(hx=196, hy=-178)), (4, dict(hx=62, hy=-150))], 0),
    'row': ('s', 4, [(0, dict(hx=190, hy=-130, grip=1)), (2, dict(hx=38, hy=-118, grip=1, breathe=1)), (4, dict(hx=190, hy=-130, grip=1))], 0),
    'toe_up': ('s', 4, [(0, {}), (1, dict(ank=26, ank2=26)), (2, {}), (3, dict(ank=-30, ank2=-30)), (4, {})], 0),
    'heel_up': ('s', 4, [(0, {}), (1.5, dict(ank=-30, ank2=-30)), (2.5, dict(ank=-30, ank2=-30)), (4, {})], 0),
    'leg_ext': ('s', 4, [(0, {}), (1.6, dict(shin=70, ank=16)), (2.6, dict(shin=70, ank=16)), (4, {})], 1),
    'knee_up_side': ('s', 4, [(0, {}), (2, dict(knee=24)), (4, {})], 1),
}
PROPS = dict(knead='dough', stretch_dough='strip', roll_ball='ball', toss='toss', stir='stir', scoop='scoop', march_carry='bowl', serve='bowl', blow='bowl')
# 節奏活動用的單拍姿勢
BEATS = {
    '拍手': ('👏', dict(lhx=-13, lhy=-150, rhx=13, rhy=-150), dict(lhx=-74, lhy=-150, rhx=74, rhy=-150)),
    '拍腿': ('🦵', dict(lhx=-50, lhy=-2, rhx=50, rhy=-2), dict(lhx=-64, lhy=-54, rhx=64, rhy=-54)),
    '摸肩': ('💪', dict(lhx=-66, lhy=-192, rhx=66, rhy=-192), dict(lhx=-92, lhy=-170, rhx=92, rhy=-170)),
    '舉高': ('🙌', dict(lhx=-86, lhy=-366, rhx=86, rhy=-366), dict(lhx=-96, lhy=-320, rhx=96, rhy=-320)),
    '握拳': ('✊', dict(lhx=-70, lhy=-170, rhx=70, rhy=-170, grip=1), dict(lhx=-70, lhy=-170, rhx=70, rhy=-170, grip=0)),
    '踏腳': ('🦶', dict(), dict(rky=0, rfy=146)),
    '揮手': ('👋', dict(rhx=150, rhy=-300), dict(rhx=100, rhy=-316)),
    '休息': ('➖', dict(), dict()),
}


def mirror(p):
    q = dict(p)
    if 'lhx' in p:
        for a, b in (('lhx', 'rhx'), ('lkx', 'rkx'), ('lfx', 'rfx')):
            q[a], q[b] = -p[b], -p[a]
        for a, b in (('lhy', 'rhy'), ('lky', 'rky'), ('lfy', 'rfy')):
            q[a], q[b] = p[b], p[a]
        q['lb'], q['rb'] = -p['rb'], -p['lb']
        for k in ('turn', 'tilt', 'lean'): q[k] = -p[k]
    else:
        for k in ('knee', 'shin', 'ank'): q[k], q[k+'2'] = p[k+'2'], p[k]
    return q


def pose_at(move, beat, easy=0.0):
    view, n, keys, mir = MOVES[move]
    base = FRONT if view == 'f' else SIDE
    rep = int(beat // n); b = beat - rep*n
    for (b0, p0), (b1, p1) in zip(keys, keys[1:]):
        if b <= b1:
            break
    u = (b-b0)/(b1-b0); u = max(0, min(1, u)); u = u*u*(3-2*u)
    p = mix({**base, **p0}, {**base, **p1}, u)
    if easy:
        r = {**base, **keys[0][1]}
        p = mix(r, p, 1-easy)
        pass
    if mir and rep % 2:
        p = mirror(p)
    if move in PROPS: p = dict(p, prop=PROPS[move], ph=b/n, rep=rep)
    return view, p


# ---------- 場景（背景／共用版面） ----------
THEMES = {'morning': ('#FDEFD9', '#E9C9A0', '#BFE3F2'), 'mint': ('#E9F4EC', '#DDBE94', '#CDEBF5'), 'pink': ('#FDE9E4', '#E6C4A2', '#FCE3B5'),
          'night': ('#E8ECF7', '#D8BE9E', '#8FB2DC')}


def room(c, theme):
    w, f, s = (hexc(k) for k in THEMES[theme])
    c.set_source_rgb(*w); c.paint()
    c.set_source_rgb(*shade(w, .965))
    for x in range(0, W, 160):
        c.rectangle(x, 0, 80, 800); c.fill()
    c.set_source_rgb(*f); c.rectangle(0, 800, W, 280); c.fill()
    c.set_source_rgb(*shade(f, .9)); c.rectangle(0, 800, W, 10); c.fill()
    # 窗
    rrect(c, 90, 190, 330, 360, 22); c.set_source_rgb(*C['white']); c.fill()
    rrect(c, 108, 208, 294, 324, 12); c.set_source_rgb(*s); c.fill()
    circ(c, 330, 280, 36, 'yellow')
    for dx, dy in ((170, 330), (205, 318), (240, 332)): circ(c, dx, dy, 24, 'white')
    c.save(); rrect(c, 108, 208, 294, 324, 12); c.clip(); circ(c, 160, 560, 100, 'green'); circ(c, 330, 580, 110, hexc('#85B77C')); c.restore()
    line(c, [(255, 208), (255, 532)], 12, 'white'); line(c, [(108, 370), (402, 370)], 12, 'white')
    # 盆栽
    for a in (-60, -35, -10, 15, 40):
        r = math.radians(a-90); c.save(); c.translate(1790, 700); c.rotate(r); circ(c, 70, 0, 22, 'green', 3, 1); c.restore()
    c.move_to(1740, 700); c.line_to(1840, 700); c.line_to(1822, 812); c.line_to(1758, 812); c.close_path(); c.set_source_rgb(*C['coral']); c.fill()


def chrome(c, spec, prog, tag):
    logo(c, 74, 70, 56)
    text(c, '安合惜福長照活動室', 146, 70, 38, 'brown', BOLD, 'l')
    if tag.strip():
        w = tw(c, tag, 36, BOLD)+60
        box(c, W-40-w, 36, w, 68, 34, 'teal'); text(c, tag, W-40-w/2, 70, 36, 'white', BOLD)
    c.set_source_rgba(1, 1, 1, .75); c.rectangle(0, H-14, W, 14); c.fill()
    c.set_source_rgb(*C['orange']); c.rectangle(0, H-14, W*prog, 14); c.fill()


def caption(c, s, top=False):
    if not s: return
    size = 50
    lines = wrap(c, s, size, 1000 if top else 1560)
    h = 34+66*len(lines); w = max(tw(c, l, size, BOLD) for l in lines)+90
    y = 22 if top else H-40-h
    rrect(c, W/2-w/2, y, w, h, 24); c.set_source_rgba(.2, .12, .08, .86); c.fill()
    for i, l in enumerate(lines): text(c, l, W/2, y+17+33+i*66, size, 'white', BOLD)


def wrap(c, s, size, maxw, fam=BOLD):
    L = tw(c, s, size, fam)
    if L <= maxw or len(s) < 4: return [s]
    n = math.ceil(L/maxw); outl = []
    while n > 1:
        g = len(s)/n; best = None
        for i in range(2, len(s)-1):
            if s[i] in '，。！？、；」': continue
            cost = abs(i-g)-(2.6 if s[i-1] in '，。！？、；' else 0)+(99 if tw(c, s[:i], size, fam) > maxw*1.04 else 0)
            if best is None or cost < best[0]: best = (cost, i)
        outl.append(s[:best[1]]); s = s[best[1]:]; n -= 1
    return outl+[s]


def title_big(c, s, y=160, size=92, x=W/2):
    text(c, s, x+5, y+6, size, 'brown', outline='brown', ow=18, maxw=1100)
    text(c, s, x, y, size, 'orange', outline='cream', ow=18, maxw=1100)


def title_card(c, s, sub):
    """左側動作名稱卡（不會蓋到人物）"""
    tl = wrap(c, s, 80, 500, BLACK); sl = wrap(c, sub, 42, 400) if sub else []
    h = 60+98*len(tl)+(20+58*len(sl) if sl else 0)
    box(c, 40, 170, 460, h, 34, 'white', 'orange', 7, .96)
    for i, l in enumerate(tl): text(c, l.rstrip('，、'), 270, 170+30+49+i*98, 80, 'orange', maxw=410)
    for i, l in enumerate(sl): text(c, l, 270, 170+30+98*len(tl)+20+26+i*58, 42, 'teal', BOLD, maxw=410)


def ring(c, x, y, r, frac, label, col='orange', size=None):
    circ(c, x, y, r+14, 'white')
    c.new_sub_path(); c.arc(x, y, r, 0, 2*math.pi); c.set_source_rgb(*C['peach']); c.set_line_width(20); c.stroke()
    if frac > 0:
        c.new_sub_path(); c.arc(x, y, r, -math.pi/2, -math.pi/2+2*math.pi*frac); c.set_source_rgb(*C[col]); c.set_line_width(20)
        c.set_line_cap(cairo.LINE_CAP_ROUND); c.stroke()
    text(c, label, x, y, size or r*1.05, col)


# ---------- 旁白 ----------
def key(s): return hashlib.sha1(s.encode()).hexdigest()[:10]


def wav_len(k):
    p = os.path.join(VOICE, k+'.wav')
    if not os.path.exists(p): return None
    return (os.path.getsize(p)-44)/2/SR


def vdur(s):
    return wav_len(key(s)) or len(s)*0.2+.3


# ---------- 時間軸 ----------
class TL:
    """把 spec 的場景展開成 [(起,迄,畫圖函式)]，同時收集旁白、音效、字幕、章節"""
    def __init__(self, spec):
        self.spec = spec; self.bpm = spec.BPM; self.beat = 60/spec.BPM
        self.seg = []; self.voice = []; self.sfx = []; self.cap = []; self.chap = []; self.t = 0.0
        nm = sum(1 for s in spec.SCENES if s['kind'] in ('move', 'quiz', 'rhythm'))
        i = 0
        for s in spec.SCENES:
            if s['kind'] in ('move', 'quiz', 'rhythm'): i += 1
            s = dict(s); s['_i'], s['_n'] = i, nm
            if s.get('chapter'): self.chap.append((self.t, s['chapter']))
            getattr(self, 'k_'+s['kind'])(s)
        self.total = self.t

    def say(self, t, s):
        self.voice.append((t, s)); d = vdur(s)
        parts = split_caption(s); n = sum(len(p) for p in parts); u = t
        for p in parts:
            dd = d*len(p)/n; self.cap.append((u, u+dd+(.25 if p is parts[-1] else 0), p.rstrip('，、'))); u += dd
        return d

    def says(self, t, arr, gap=.45):
        for s in arr: t += self.say(t, s)+gap
        return t

    def add(self, dur, fn, tag=''):
        self.seg.append((self.t, self.t+dur, fn, tag)); self.t += dur

    def bars(self, sec, n=4):
        return math.ceil(sec/self.beat/n)*n

    # 開場／說明／結尾：人物＋大字＋重點清單
    def k_title(self, s):
        e = self.says(self.t+.4, s['say']); d = e-self.t+.4; t0 = self.t; sp = self.spec

        def f(c, t):
            u = t-t0
            thumb_art(c, sp, u, full=False)
        self.add(d, f, ' ')

    def k_info(self, s):
        e = self.says(self.t+.4, s['say']); d = e-self.t+.5; t0 = self.t; items = s.get('items', [])

        def f(c, t):
            u = t-t0
            title_big(c, s['title'], 230, 92, 1280)
            _, p = pose_at(s.get('move', 'breathe'), u/self.beat)
            person_front(c, 420, 720, 1.35, s.get('who', 'coach'), p, s.get('wheel', False), t, blinkf(t))
            for i, it in enumerate(items):
                a = ease((u-.5-i*min(1.6, d*.6/max(1, len(items))))/.4)
                if a <= 0: continue
                y = 370+i*(500/max(4, len(items))); ic, tx = it if isinstance(it, tuple) else ('✅', it)
                box(c, 800+(1-a)*60, y-52, 960, 104, 30, 'white', 'orange', 5)
                emoji(c, ic, 868+(1-a)*60, y, 70); text(c, tx, 930+(1-a)*60, y, 50, 'brown', BOLD, 'l', maxw=800)
        self.add(d, f, s.get('tag', ''))

    def k_move(self, s):
        """說明（慢速示範）→ 每組 reps 次"""
        mv = s['move']; view, n, _, mir = MOVES[mv]; B = self.beat
        intro = self.bars(self.says(self.t+.3, s['say'])-self.t+.2, n*(2 if mir else 1)) * B
        t0 = self.t; title, sub = s['title'], s.get('sub', ''); num = f"{s['_i']} / {s['_n']}"
        easy = s.get('easy', .45); easy_tip = s.get('easy_tip', '動作小一點也很好')

        def people(c, t, bt):
            v, p = pose_at(mv, bt); _, q = pose_at(mv, bt, easy)
            fn = person_front if v == 'f' else person_side
            dx, dy = (0, 0) if v == 'f' else (-95, 15)
            fn(c, 825+dx, 655, 1.4, 'coach', p, False, t, blinkf(t))
            fn(c, 1325+dy, 680, 1.22, s.get('who2', 'grandma'), q, True, t, blinkf(t+1.3))
            lab(c, 600+dx, 905, '標準版', 'orange'); lab(c, 1118+dy, 905, '輕鬆版', 'teal')

        def fi(c, t):
            u = t-t0; title_card(c, title, sub); people(c, t, u/B*.5 if n <= 4 else u/B)
            ring(c, 1700, 300, 88, 0, num, 'teal', 50); lab(c, 1700, 440, '先看示範', 'coral')
        self.add(intro, fi, s.get('tag', ''))
        for g in range(s.get('sets', 2)):
            reps = s.get('reps', 8); t1 = self.t; d = reps*n*B
            cheer = s.get('cheer', [])
            if g < len(cheer) and cheer[g]: self.say(t1+.1 if g == 0 else t1+.1, cheer[g])
            if d > 26 and len(cheer) > g+10: pass
            for r in range(reps): self.sfx.append((t1+r*n*B, 'tick'))

            def fs(c, t, t1=t1, g=g, d=d):
                u = t-t1; bt = u/B; r = min(reps-1, int(bt//n)); title_card(c, title, sub); people(c, t, bt)
                k = (bt-r*n)/n; pop = 1+.18*max(0, 1-k*5)
                ring(c, 1700, 300, 88, (r+1)/reps, str(r+1), 'orange', 110*pop)
                lab(c, 1700, 440, f'第 {g+1} 組' if s.get('sets', 2) > 1 else '跟著做', 'coral')
                tip = easy_tip if (u % 16) > 8 else s.get('safe', '不舒服就休息')
                box(c, 1546, 500, 344, 150, 26, 'white', 'teal', 4, .94)
                tl = wrap(c, tip, 36, 310)
                for i, l in enumerate(tl[:3]): text(c, l, 1718, 575+(i-(len(tl)-1)/2)*46, 36, 'teal', BOLD, maxw=316)
            self.add(d, fs, s.get('tag', ''))
            if g < s.get('sets', 2)-1:
                t2 = self.t; rb = 4*B

                def fr(c, t, t2=t2):
                    title_card(c, title, sub); people(c, t, 0); ring(c, 1700, 300, 88, 1, '好', 'teal', 100); lab(c, 1700, 440, '放鬆一下', 'teal')
                self.add(rb, fr, s.get('tag', ''))
        for r in range(1): self.sfx.append((self.t-.02, 'chime'))

    def k_rhythm(self, s):
        """pattern: 8 個 BEATS 名稱；先慢速示範再跟音樂 loops 次"""
        pat = s['pattern']; B = self.beat; t0 = self.t; sets = s.get('loops', 6)
        e = self.says(t0+.3, s['say']); intro = self.bars(e-t0+.2, 8)*B

        def draw(c, t, bt, label, frac, col):
            i = int(bt) % len(pat); k = bt % 1; sym, hit, prep = BEATS[pat[i]]
            _, _, nprep = BEATS[pat[(i+1) % len(pat)]]
            a, b = {**FRONT, **hit}, {**FRONT, **nprep}
            p = a if k < .3 else mix(a, b, ease((k-.3)/.45))
            if k > .75: p = mix(b, {**FRONT, **BEATS[pat[(i+1) % len(pat)]][1]}, ease((k-.75)/.25))
            if pat[i] == '踏腳' and (int(bt)//1) % 2: p = mirror(p)
            person_front(c, 790, 600, 1.2, 'coach', p, False, t, blinkf(t)); person_front(c, 1310, 612, 1.08, s.get('who2', 'grandpa'), mix(FRONT, p, .8), True, t, blinkf(t+1))
            title_card(c, s['title'], s.get('sub', ''))
            ring(c, 1700, 300, 88, frac, label, col, 56 if not label.isdigit() else 100)
            n = len(pat); w = 1600/n
            for j, nm in enumerate(pat):
                on = j == i; x = 160+j*w; y = 846-(14*max(0, 1-k*3) if on else 0)
                box(c, x+6, y, w-12, 150, 24, 'yellow' if on else 'white', 'orange' if on else 'peach', 7)
                emoji(c, BEATS[nm][0], x+w/2, y+56, 78, 1 if on else .75); text(c, nm, x+w/2, y+122, 38, 'brown', BOLD)
        self._nocap = True
        self.add(intro, lambda c, t: draw(c, t, (t-t0)/B*.5, '示範', 0, 'teal'), s.get('tag', ''))
        for l in range(sets):
            t1 = self.t; d = len(pat)*B; ch = s.get('cheer', {})
            if l in ch: self.say(t1+.1, ch[l])
            for j, nm in enumerate(pat):
                if nm in ('拍手', '拍腿', '踏腳', '摸肩'): self.sfx.append((t1+j*B, 'clap' if nm == '拍手' else 'pat'))
            self.add(d, lambda c, t, t1=t1, l=l: draw(c, t, (t-t1)/B, f'{l+1}', (l+1)/sets, 'orange'), s.get('tag', ''))
        self.sfx.append((self.t, 'chime')); self.rh = getattr(self, 'rh', [])+[(t0, self.t)]

    def k_quiz(self, s):
        """type: text(諺語/猜謎 clues+answer) odd(grid) count(grid) pattern(row) memory(items) choice(options)"""
        t0 = self.t; ty = s['type']; e = self.says(t0+.4, s['say']); ask = e-t0+.1; think = s.get('think', 8)
        show = s.get('show', 6) if ty == 'memory' else 0
        num = f"第 {s['_i']} 題"

        def content(c, u, phase, ans):
            if ty == 'text':
                cl = s['clues']; k = 0
                for i, l in enumerate(cl):
                    sz = s.get('size', 104 if len(cl) <= 2 else 78); y = 470+(i-(len(cl)-1)/2)*sz*1.5
                    if '＿' in l:
                        n = l.count('＿'); tot = tw(c, l.replace('＿', '國'), sz); x = 1060-tot/2
                        for ch in l:
                            wch = tw(c, '國' if ch == '＿' else ch, sz)
                            if ch == '＿':
                                box(c, x+4, y-sz*.56, wch-8, sz*1.12, 16, 'yellow' if ans else 'white', 'orange', 6)
                                text(c, s['blank'][k] if ans else '？', x+wch/2, y, sz*.94, 'coral' if ans else 'orange'); k += 1
                            else: text(c, ch, x+wch/2, y, sz, 'brown')
                            x += wch
                    else: text(c, l, 1060, y, sz, 'brown', maxw=1150)
                if ans:
                    if s.get('pic'): emoji(c, s['pic'], 1060, 700, 150*pop(u))
                    if s.get('answer'): text(c, s['answer'], 1060, 825 if s.get('pic') else 730, 70, 'coral', maxw=1100)
                elif s.get('hint') and u > ask+think*.5:
                    text(c, '提示：'+s['hint'], 1060, 735, 54, 'teal', BOLD, maxw=1100)
            elif ty in ('odd', 'count'):
                g = s['grid']; rows = len(g); cols = max(len(r) for r in g); sz = min(540/rows, 1080/cols); tgt = s.get('target')
                for i, r in enumerate(g):
                    for j, ch in enumerate(r):
                        x = 1060+(j-(len(r)-1)/2)*sz; y = 570+(i-(rows-1)/2)*sz; hit = ch == tgt
                        if ans and hit:
                            c.new_sub_path(); c.arc(x, y, sz*.46, 0, 2*math.pi); c.set_source_rgb(*C['yellow']); c.fill_preserve(); c.set_source_rgb(*C['coral']); c.set_line_width(8); c.stroke()
                        emoji(c, ch, x, y, sz*(.8 if not(ans and hit) else .72), 1 if not ans or hit else .3)
            elif ty == 'pattern':
                r = s['row']; sz = min(190, 1160/(len(r)+1))
                for j, ch in enumerate(r+['？']):
                    x = 1060+(j-len(r)/2)*sz
                    if ch == '？':
                        box(c, x-sz*.45, 430-sz*.45, sz*.9, sz*.9, 20, 'yellow' if ans else 'white', 'orange', 7)
                        emoji(c, s['answer_pic'], x, 430, sz*.72*pop(u)) if ans else text(c, '？', x, 430, sz*.6, 'orange')
                    else: emoji(c, ch, x, 430, sz*.82)
                opts(c, s['options'], s['correct'], ans, 690)
            elif ty == 'choice':
                if s.get('pics'):
                    for j, ch in enumerate(s['pics']): emoji(c, ch, 1060+(j-(len(s['pics'])-1)/2)*190, 420, 170)
                if s.get('question'): text(c, s['question'], 1060, 420 if not s.get('pics') else 560, 64, 'brown', maxw=1150)
                opts(c, s['options'], s['correct'], ans, 700)
            elif ty == 'memory':
                it = s['items']; miss = s['missing']; sz = min(230, 1140/len(it))
                for j, ch in enumerate(it):
                    x = 1060+(j-(len(it)-1)/2)*sz
                    box(c, x-sz*.45, 560-sz*.5, sz*.9, sz, 22, 'white', 'orange', 5)
                    if phase == 'show' or ch != miss: emoji(c, ch, x, 560, sz*.72)
                    elif ans: emoji(c, ch, x, 560, sz*.72*pop(u)); text(c, s['answer'], 1060, 800, 80, 'coral')
                    else: text(c, '？', x, 560, sz*.5, 'orange')

        def frame(c, t, phase, p1=0, frac=0, label='', col='orange'):
            u = t-p1; ans = phase == 'ans'
            box(c, 420, 270, 1280, 620, 40, 'white', None, a=.82)
            title_big(c, s['title'], 150, 84)
            pz = dict(FRONT, lhx=-60, lhy=-10, rhx=30, rhy=-214, tilt=8*math.sin(t*1.2), smile=0) if not ans else {**FRONT, **pose_at('big_clap' if s['_i'] % 2 else 'raise_both', u/self.beat)[1]}
            person_front(c, 215, 770, .98, s.get('who', 'coach'), pz, False, t, blinkf(t))
            content(c, u if ans else t-t0, phase, ans)
            ring(c, 1800, 560, 70, frac, label, col, 76)
            lab(c, 1800, 440, num, 'teal')
        if show:
            self.add(ask, lambda c, t: frame(c, t, 'show', 0, 0, '看', 'teal'), s.get('tag', ''))
            t1 = self.t; self.add(show, lambda c, t: frame(c, t, 'show', 0, 1-(t-t1)/show, str(math.ceil(show-(t-t1)+1e-6)), 'teal'), s.get('tag', ''))
            t2 = self.t; q = self.says(t2+.2, s['say2'])-t2; self.add(q, lambda c, t: frame(c, t, 'q', 0, 0, '想', 'orange'), s.get('tag', ''))
        else:
            self.add(ask, lambda c, t: frame(c, t, 'q', 0, 0, '聽', 'teal'), s.get('tag', ''))
        t3 = self.t
        for k in range(int(think)): self.sfx.append((t3+k, 'tock'))
        self.add(think, lambda c, t: frame(c, t, 'q', 0, 1-(t-t3)/think, str(math.ceil(think-(t-t3)+1e-6)), 'orange'), s.get('tag', ''))
        t4 = self.t; self.sfx.append((t4, 'chime')); e = self.says(t4+.7, s['reveal'])
        self.add(e-t4+.9, lambda c, t: frame(c, t, 'ans', t4, 1, s.get('mark', '讚'), 'coral'), s.get('tag', ''))

    def k_outro(self, s):
        e = self.says(self.t+.3, s['say']); d = max(e-self.t+.4, s.get('min', 12)); t0 = self.t; self.chimed = True

        def f(c, t):
            u = t-t0; _, p = pose_at('raise_both', u/self.beat)
            person_front(c, 330, 740, 1.15, 'coach', {**p, **dict(rhx=150+20*math.sin(u*6), rhy=-300)}, False, t, blinkf(t)); person_front(c, 1600, 750, 1.05, 'grandma', p, True, t, blinkf(t+1))
            logo(c, 960, 330, 160*(1+.02*math.sin(u*3)))
            text(c, '安合惜福長照活動室', 960, 570, 84, 'orange', outline='cream', ow=16); text(c, '日照帶活動', 960, 665, 54, 'teal', BOLD)
            k = 1+.05*math.sin(u*5); box(c, 960-190*k, 740-0*k, 380*k, 110*k, 55, 'coral'); text(c, '▶ 訂閱頻道', 960, 740+55*k, 54*k, 'white')
        self.add(d, f, '')


def opts(c, o, correct, ans, y):
    n = len(o); w = 1140/n
    for j, l in enumerate(o):
        x = 1060+(j-(n-1)/2)*w; ok = ans and j == correct
        box(c, x-w*.45, y-75, w*.9, 150, 30, 'yellow' if ok else 'cream', 'coral' if ok else 'orange', 8 if ok else 5, 1 if ok or not ans else .6)
        text(c, l, x, y, 66, 'coral' if ok else 'brown', maxw=w*.8)


def lab(c, x, y, s, col):
    w = tw(c, s, 38, BOLD)+52; box(c, x-w/2, y-32, w, 64, 32, col); text(c, s, x, y, 38, 'white', BOLD)


def ease(u): u = max(0, min(1, u)); return u*u*(3-2*u)
def pop(u): return 1+.25*math.exp(-4*u)*math.cos(9*u) if u > 0 else 1.25
def blinkf(t): return (t % 3.7) < .14


def split_caption(s):
    out, cur = [], ''
    for ch in s:
        cur += ch
        if ch in '。！？' or (ch in '，、' and len(cur) >= 15): out.append(cur); cur = ''
    if cur: out.append(cur)
    m = []
    for p in out:
        if m and len(m[-1])+len(p) <= 18: m[-1] += p
        else: m.append(p)
    return m


def thumb_art(c, spec, u=1.0, full=True):
    """封面＝片頭：一眼看懂「這是什麼、裡面有什麼」
    THUMB = dict(lines=[主標 1–2 行], badge=一句話說內容, chips=[(圖示, 6 字內) x3–4],
                 cards=[('move', 動作名, 標籤) | ('pic', 圖示, 標籤)] 3–4 張  或  sample=dict(lines=[題目, 含＿], note='猜得到嗎？'), who=人物)"""
    T = spec.THUMB; L = T['lines']; beat = u/(60/spec.BPM)
    c.set_source_rgb(*C['yellow']); c.move_to(1010, 0); c.line_to(W, 0); c.line_to(W, H); c.line_to(830, H); c.close_path(); c.fill()
    c.set_source_rgb(*hexc('#FFD882')); c.move_to(1050, 0); c.line_to(W, 0); c.line_to(W, H); c.line_to(870, H); c.close_path(); c.fill()
    # 左：主標
    sz = min(T.get('size', 205 if len(L) > 1 else 250), 850/max(len(l) for l in L)); y = 165+sz*.55 if len(L) > 1 else 370
    for i, l in enumerate(L):
        text(c, l, 68, y+10, sz, 'brown', outline='brown', ow=40, anchor='l'); text(c, l, 58, y, sz, 'orange' if i % 2 == 0 else 'teal', outline='white', ow=36, anchor='l'); y += sz*1.16
    y = 690
    bz = min(80, 760/max(1, len(T['badge']))); w = tw(c, T['badge'], bz)+80
    box(c, 52, y-66, w, 132, 66, 'coral', 'white', 8); text(c, T['badge'], 52+w/2, y, bz, 'white')
    ch = T['chips']; y0 = 790
    for i, (ic, t) in enumerate(ch if full else []):
        x = 52+(i % 2)*400; yy = y0+(i//2)*124
        box(c, x, yy, 384, 110, 30, 'white', 'orange', 6); emoji(c, ic, x+58, yy+55, 72); text(c, t, x+104, yy+55, 54, 'brown', BLACK, 'l', maxw=264)
    # 右：內容
    if T.get('sample'):
        S = T['sample']; box(c, 1010, 70, 850, 560, 46, 'white', 'orange', 12)
        ls = S.get('lines', []); q = min(190, 760/max([len(l) for l in ls] or [1])); pc = S.get('pics', []); base = 350
        if S.get('grid'):   # 找不同類封面：sample=dict(grid=['🍊🍊🍊🍊', '🍊🍋🍊🍊', ...], note='找得到嗎？')
            g = S['grid']; rows = len(g); cols = max(len(r) for r in g); gz = min(440/rows, 780/cols)
            for i, r in enumerate(g):
                for j, chh in enumerate(r): emoji(c, chh, 1435+(j-(len(r)-1)/2)*gz, 300+(i-(rows-1)/2)*gz, gz*.86)
        if pc:   # 圖＋價錢牌（算錢類封面）：sample=dict(pics=[(圖示, '50 元'), ...2 個], lines=['共＿元'])
            q = min(q, 165); base = 518; gap = 400
            for i, (ic, pr) in enumerate(pc):
                x = 1435+(i-(len(pc)-1)/2)*gap
                emoji(c, ic, x, 210, 230); box(c, x-150, 318, 300, 104, 30, 'coral'); text(c, pr, x, 370, 88, 'white', maxw=270)
                if i: text(c, '＋', x-gap/2, 225, 150, 'teal')
        for i, l in enumerate(ls):
            yy = base+(i-(len(ls)-1)/2)*q*1.22; x = 1435-len(l)*q/2
            for chh in l:
                if chh == '＿': box(c, x+5, yy-q*.5, q-10, q, 22, 'yellow', 'coral', 10); text(c, '？', x+q/2, yy, q*.85, 'coral')
                else: text(c, chh, x+q/2, yy, q, 'brown')
                x += q
        person_front(c, 1620, 955, .78, T.get('who', 'grandpa'), dict(FRONT, lhx=-60, lhy=-10, rhx=30, rhy=-214, tilt=8), False, u, False)
        nt = S.get('note', '猜得到嗎？'); box(c, 940, 745, 460, 160, 60, 'teal', 'white', 8); text(c, nt, 1170, 825, 80, 'white', maxw=380)
    else:
        cd = T['cards']; n = len(cd); cw, chh = 450, 480
        for i, (k, v, lb, *z) in enumerate(cd[:4]):   # 第 4 個值可放大人物（例如 .85，上半身動作用）
            z = z[0] if z else .63
            x = 990+(i % 2)*(cw+16)-(i//2)*34; yy = 36+(i//2)*(chh+20)
            box(c, x, yy, cw, chh, 36, 'white', 'orange', 8)
            if k == 'move':
                vw, nb, ks, mr = MOVES[v]; p = pose_at(v, T.get('beat', nb/2) if full else beat+i)[1]
                rrect(c, x+6, yy+6, cw-12, chh-12, 32); c.save(); c.clip()
                (person_front if vw == 'f' else person_side)(c, x+cw/2-(0 if vw == 'f' else 48), yy+(278 if z == .63 else 38+385*z), z, ['coach', 'grandma', 'grandpa', 'coach'][i], p, i in (1, 2), u, False); c.restore()
            else: emoji(c, v, x+cw/2, yy+200, 280)
            rrect(c, x+4, yy+chh-100, cw-8, 96, 32); c.set_source_rgb(*C['teal']); c.fill(); text(c, lb, x+cw/2, yy+chh-52, 66, 'white', maxw=cw-50)


# ---------- 繪製 ----------
_bg = {}


def draw(c, tl, t, cap=True):
    th = getattr(tl.spec, 'THEME', 'morning')
    if th not in _bg:
        s = cairo.ImageSurface(cairo.FORMAT_RGB24, W, H); room(cairo.Context(s), th); _bg[th] = s
    c.set_operator(cairo.OPERATOR_SOURCE); c.set_source_surface(_bg[th], 0, 0); c.paint(); c.set_operator(cairo.OPERATOR_OVER)
    for a, b, f, tag in tl.seg:
        if a <= t < b: break
    f(c, t); chrome(c, tl.spec, t/tl.total, tag or tl.spec.TAG)
    isr = any(x[0] <= t < x[1] for x in getattr(tl, 'rh', []))
    if cap:
        for x, y, s in tl.cap:
            if x <= t < y: caption(c, s, isr); break
    if t-a < .25 and a > 0:
        c.set_source_rgba(1, .97, .92, 1-(t-a)/.25) if tl.seg and f is not None and getattr(f, '__name__', '') not in ('fs', 'fr') else c.set_source_rgba(0, 0, 0, 0); c.paint()


def surf():
    s = cairo.ImageSurface(cairo.FORMAT_RGB24, W, H); return s, cairo.Context(s)


def render_part(spec, i0, i1, out):
    tl = TL(spec); s, c = surf()
    p = subprocess.Popen(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'bgr0', '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '23', '-g', '125', '-threads', '1', '-pix_fmt', 'yuv420p', out], stdin=subprocess.PIPE)
    for i in range(i0, i1):
        draw(c, tl, i/FPS); s.flush(); p.stdin.write(bytes(s.get_data()))
    p.stdin.close(); assert p.wait() == 0


# ---------- 聲音 ----------
def load_wav(k):
    d = open(os.path.join(VOICE, k+'.wav'), 'rb').read(); return np.frombuffer(d[44:], np.int16).astype(np.float32)/32768


def tone(f, d, kind='pluck'):
    t = np.arange(int(d*SR))/SR
    if kind == 'pluck': return (np.sin(2*np.pi*f*t)+.35*np.sin(4*np.pi*f*t)*np.exp(-6*t)+.12*np.sin(8*np.pi*f*t)*np.exp(-12*t))*np.exp(-3.2*t)*np.minimum(1, t*200)
    if kind == 'bass': return np.sin(2*np.pi*f*t)*np.exp(-2.2*t)*np.minimum(1, t*100)
    return (np.sin(2*np.pi*f*t)+.5*np.sin(2*np.pi*f*1.003*t)+.3*np.sin(4*np.pi*f*t))*np.minimum(1, t*2.5)*np.minimum(1, (d-t)*2.5)/1.8


def music(total, bpm, seed, mood):
    rng = np.random.default_rng(seed); B = 60/bpm; n = int(total*SR)+SR; o = np.zeros(n, np.float32)
    m = lambda k: 440*2**((k-69)/12)
    prog = {'bright': [[0, 9, 5, 7], [0, 7, 9, 5], [5, 7, 4, 9]], 'calm': [[0, 4, 5, 5], [9, 5, 0, 7], [5, 4, 2, 7]], 'retro': [[0, 9, 2, 7], [0, 0, 5, 7], [9, 2, 7, 0]]}[mood]
    minor = {2, 4, 9}; root = 60+int(rng.integers(-3, 4)); penta = [0, 2, 4, 7, 9, 12]; cache = {}

    def put(t, f, d, k, v):
        q = (round(f, 2), d, k)
        if q not in cache: cache[q] = tone(f, d, k).astype(np.float32)
        i = int(t*SR); w = cache[q]; e = min(n, i+len(w))
        if i < n: o[i:e] += w[:e-i]*v
    nz = rng.normal(0, 1, int(.05*SR)).astype(np.float32)*np.exp(-np.arange(int(.05*SR))/SR*90); nz = np.diff(nz, prepend=0)
    bar = 0; mel = None
    while bar*4*B < total:
        sec = bar//8; pr = prog[sec % 3]; deg = pr[bar % 4]; th = 3 if deg in minor else 4; t = bar*4*B
        for k in (0, th, 7): put(t, m(root-12+deg+k), round(4*B, 3), 'pad', .035)
        put(t, m(root-24+deg), 1.2, 'bass', .2); put(t+2*B, m(root-24+deg+7), 1.0, 'bass', .13)
        arp = [0, th, 7, 12, 7, th, 7, 12]
        for j in range(8): put(t+j*B/2, m(root+deg+arp[j]), 1.0, 'pluck', .055 if j % 2 else .075)
        if bar % 8 == 0 or mel is None: mel = [[(j, penta[int(rng.integers(0, 6))]) for j in range(0, 8, 1) if rng.random() < .42] for _ in range(4)]
        if sec % 4 != 3:
            for j, k in mel[bar % 4]: put(t+j*B/2, m(root+12+k), 1.0, 'pluck', .07)
        if mood != 'calm':
            for j in range(8):
                i = int((t+j*B/2)*SR); e = min(n, i+len(nz)); o[i:e] += nz[:e-i]*(.028 if j % 2 else .014)
        bar += 1
    o = o[:int(total*SR)]; f = int(2*SR); o[:f] *= np.linspace(0, 1, f); o[-f:] *= np.linspace(1, 0, f)
    return o/np.max(np.abs(o))


def sfx(k):
    t = np.arange(int(.9*SR))/SR; rng = np.random.default_rng(1)
    if k == 'tick': return (np.sin(2*np.pi*880*t)*np.exp(-30*t)*.22).astype(np.float32)
    if k == 'tock': return (np.sin(2*np.pi*520*t)*np.exp(-38*t)*.2).astype(np.float32)
    if k == 'clap': return (np.diff(rng.normal(0, 1, len(t)), prepend=0)*np.exp(-45*t)*.16).astype(np.float32)
    if k == 'pat': return ((np.sin(2*np.pi*150*t)*.5+rng.normal(0, .12, len(t)))*np.exp(-32*t)*.4).astype(np.float32)
    return sum(np.sin(2*np.pi*f*np.maximum(0, t-d))*np.exp(-6*np.maximum(0, t-d))*(t > d) for f, d in ((784, 0), (988, .09), (1175, .18))).astype(np.float32)*.13


def audio(tl, out):
    n = int(tl.total*SR); v = np.zeros(n, np.float32); fx = np.zeros(n, np.float32)
    for t, s in tl.voice:
        w = load_wav(key(s)); i = int(t*SR); e = min(n, i+len(w)); v[i:e] += w[:e-i]
    for t, k in tl.sfx:
        w = sfx(k); i = int(t*SR); e = min(n, i+len(w))
        if i < n: fx[i:e] += w[:e-i]
    hop = SR//20; en = np.array([np.abs(v[i:i+hop]).max() for i in range(0, n, hop)]); act = (en > .02).astype(float)
    k = np.ones(13)/13; g = 1-.62*np.minimum(1, np.convolve(act, k, 'same')*1.6); g = np.interp(np.arange(n), np.arange(len(g))*hop, g)
    mu = music(tl.total, tl.bpm, getattr(tl.spec, 'SEED', 7), getattr(tl.spec, 'MOOD', 'bright'))[:n]
    mu = np.pad(mu, (0, n-len(mu)))
    mixd = v*1.0 + fx + mu*.30*g
    mixd = np.tanh(mixd*1.05)
    import wave
    with wave.open(out, 'wb') as f: f.setnchannels(1); f.setsampwidth(2); f.setframerate(SR); f.writeframes((np.clip(mixd, -1, 1)*32000).astype(np.int16).tobytes())


def ts(t, sep=','): ms = int(round(t*1000)); return f'{ms//3600000:02d}:{ms//60000%60:02d}:{ms//1000%60:02d}{sep}{ms%1000:03d}'


def load(p):
    sp = importlib.util.spec_from_file_location('spec', p); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m


def main():
    cmd = sys.argv[1]; os.makedirs(VOICE, exist_ok=True)
    if cmd == 'add':
        k, src = sys.argv[2:4]
        subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', src, '-af', 'silenceremove=start_periods=1:start_threshold=-45dB,areverse,silenceremove=start_periods=1:start_threshold=-45dB,areverse,loudnorm=I=-17:TP=-2:LRA=7', '-ar', str(SR), '-ac', '1', '-c:a', 'pcm_s16le', '-fflags', '+bitexact', '-map_metadata', '-1', os.path.join(VOICE, k+'.wav')], check=True)
        print(k, round(wav_len(k), 2)); return
    spec = load(sys.argv[2]); tl = TL(spec)
    if cmd == 'lines':
        miss = list(dict.fromkeys(s for _, s in tl.voice if wav_len(key(s)) is None))
        for s in miss: print(key(s)+'\t'+s)
        print(f'# 缺 {len(miss)} 句 {sum(map(len, miss))} 字；預估片長 {tl.total/60:.1f} 分', file=sys.stderr)
    elif cmd == 'batch':   # 把缺的句子合成幾大段（句間停 2 秒），存 batch.json 並印出每段文字
        miss = list(dict.fromkeys(s for _, s in tl.voice if wav_len(key(s)) is None)); ch = [miss[i:i+12] for i in range(0, len(miss), 12)]
        json.dump(ch, open('batch.json', 'w'), ensure_ascii=False)
        for i, g in enumerate(ch): print(f'### {i}'); print(' <break time="2s"/> '.join(g))
    elif cmd == 'split':   # split spec.py 段號 檔案.wav：依停頓切回一句一檔
        g = json.load(open('batch.json'))[int(sys.argv[3])]; tmp = '/tmp/_s.wav'
        subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', sys.argv[4], '-ar', str(SR), '-ac', '1', '-fflags', '+bitexact', '-map_metadata', '-1', tmp], check=True)
        x = np.frombuffer(open(tmp, 'rb').read()[44:], np.int16).astype(np.float32)/32768; h = 240
        e = np.array([np.abs(x[i:i+h]).max() for i in range(0, len(x), h)]) > .012; idx = np.where(e)[0]
        gaps = sorted(((idx[i+1]-idx[i], i) for i in range(len(idx)-1)), reverse=True); cut = sorted(i for _, i in gaps[:len(g)-1])
        small = gaps[len(g)-2][0]/100 if len(g) > 1 else 9; nxt = gaps[len(g)-1][0]/100
        print(f'句間最短停頓 {small:.2f}s，句內最長停頓 {nxt:.2f}s')
        if small < 1.3 or nxt > small-.3: raise SystemExit('切點不可靠：這一段改用 lines＋add 一句一句錄')
        st = [idx[0]]+[idx[i+1] for i in cut]; en = [idx[i] for i in cut]+[idx[-1]]
        import wave
        for s, a, b in zip(g, st, en):
            y = x[max(0, (a-4)*h):(b+8)*h]; r = np.sqrt(np.mean(y[np.abs(y) > .02]**2)); y = np.clip(y*(.15/r), -.97, .97)
            with wave.open(os.path.join(VOICE, key(s)+'.wav'), 'wb') as f: f.setnchannels(1); f.setsampwidth(2); f.setframerate(SR); f.writeframes((y*32767).astype(np.int16).tobytes())
            d = len(y)/SR; print(f'{key(s)} {d:5.1f}s {len(s)/d:4.1f}字/秒 {s[:22]}', '' if 2.2 < len(s)/d < 7.5 else '  <<< 長度異常，請確認')
    elif cmd in ('stills', 'still'):
        if cmd == 'still': s, c = surf(); draw(c, tl, float(sys.argv[3])); s.write_to_png(sys.argv[4]); return
        seg = tl.seg; step = max(1, len(seg)//int(os.environ.get('N', 12))); pick = seg[::step]
        cols = 3; rows = math.ceil(len(pick)/cols); o = cairo.ImageSurface(cairo.FORMAT_RGB24, 640*cols, 360*rows); oc = cairo.Context(o); s, c = surf()
        for i, (a, b, _, _) in enumerate(pick):
            draw(c, tl, a+(b-a)*.55); s.flush(); oc.save(); oc.translate(640*(i % cols), 360*(i//cols)); oc.scale(1/3, 1/3); oc.set_source_surface(s, 0, 0); oc.get_source().set_filter(cairo.FILTER_GOOD); oc.paint(); oc.restore()
        o.write_to_png(sys.argv[3]); print(f'{tl.total/60:.1f} 分，{len(seg)} 段')
    elif cmd == 'thumb':
        s, c = surf(); room(c, getattr(spec, 'THEME', 'morning')); thumb_art(c, spec); logo(c, 92, 92, 72); text(c, '安合惜福長照活動室', 184, 92, 46, 'brown', BOLD, 'l', outline='white', ow=10)
        o = cairo.ImageSurface(cairo.FORMAT_RGB24, 1280, 720); oc = cairo.Context(o); oc.scale(2/3, 2/3); oc.set_source_surface(s, 0, 0); oc.get_source().set_filter(cairo.FILTER_BEST); oc.paint(); o.write_to_png(sys.argv[3])
    elif cmd == 'part': render_part(spec, int(sys.argv[3]), int(sys.argv[4]), sys.argv[5])
    elif cmd == 'render':
        out = sys.argv[3]; miss = [s for _, s in tl.voice if wav_len(key(s)) is None]
        if miss: raise SystemExit(f'還缺 {len(miss)} 句旁白，先跑 lines')
        N = int(tl.total*FPS); nc = os.cpu_count(); st = [N*i//nc for i in range(nc+1)]; base = out[:-4]
        ps = [subprocess.Popen([sys.executable, __file__, 'part', sys.argv[2], str(st[i]), str(st[i+1]), f'{base}.p{i}.mp4']) for i in range(nc)]
        audio(tl, base+'.wav'); assert all(p.wait() == 0 for p in ps)
        open(base+'.txt', 'w').write(''.join(f"file '{os.path.abspath(base)}.p{i}.mp4'\n" for i in range(nc)))
        subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'concat', '-safe', '0', '-i', base+'.txt', '-i', base+'.wav', '-c:v', 'copy', '-af', 'loudnorm=I=-15:TP=-1.5:LRA=11', '-ar', '48000', '-c:a', 'aac', '-b:a', '160k', '-shortest', '-movflags', '+faststart', out], check=True)
        for i in range(nc): os.remove(f'{base}.p{i}.mp4')
        os.remove(base+'.txt'); os.remove(base+'.wav')
        open(base+'.zh-TW.srt', 'w').write('\n'.join(f'{i+1}\n{ts(a)} --> {ts(b)}\n{s}\n' for i, (a, b, s) in enumerate(tl.cap)))
        open(base+'.chapters.txt', 'w').write('\n'.join(f'{int(t)//60:02d}:{int(t)%60:02d} {n}' for t, n in tl.chap)+'\n')
        print(f'{out} {tl.total/60:.1f} 分 {os.path.getsize(out)/1e6:.1f} MB')


if __name__ == '__main__': main()
