# Draw one area of the board: 1 mm grid (numbered every 5 mm), pads labelled with their net, tracks by layer, vias, zones.
# python view.py dump.json out.png x0 x1 y0 y1 [layers: FB12] [scale px/mm] [--drc=drc.json]
#   --drc: also draw the ratsnest (unconnected pairs) in green, to read coordinates while writing a route script.
import sys, json
from PIL import Image, ImageDraw, ImageFont
D = json.load(open(sys.argv[1]))
out = sys.argv[2]
x0, x1, y0, y1 = map(float, sys.argv[3:7])
OPT = [a for a in sys.argv if a.startswith('--')]
ARGS = [a for a in sys.argv if not a.startswith('--')]
LAYS = ARGS[7] if len(ARGS) > 7 else 'FB'
S = float(ARGS[8]) if len(ARGS) > 8 else 40.0
W, H = int((x1 - x0) * S), int((y1 - y0) * S)
im = Image.new('RGB', (W, H), (250, 250, 250))
dr = ImageDraw.Draw(im, 'RGBA')
X = lambda x: (x - x0) * S
Y = lambda y: (y1 - y) * S
try:
    f1 = ImageFont.truetype('arial.ttf', max(9, int(S * 0.22)))
    f2 = ImageFont.truetype('arialbd.ttf', max(11, int(S * 0.32)))
except OSError:
    f1 = f2 = ImageFont.load_default()
# grid
for i in range(int(x0), int(x1) + 1):
    dr.line([X(i), 0, X(i), H], fill=(200, 200, 200) if i % 5 else (150, 150, 150), width=1)
    if i % 5 == 0: dr.text((X(i) + 2, 2), str(i), fill=(90, 90, 90), font=f1)
for j in range(int(y0), int(y1) + 1):
    dr.line([0, Y(j), W, Y(j)], fill=(200, 200, 200) if j % 5 else (150, 150, 150), width=1)
    if j % 5 == 0: dr.text((2, Y(j) + 2), str(j), fill=(90, 90, 90), font=f1)
COL = {'F': (210, 40, 40), 'B': (40, 90, 220), '1': (40, 170, 60), '2': (200, 140, 20)}
for z in D['zones']:
    if z['lay'] not in LAYS: continue
    c = COL[z['lay']]
    dr.polygon([(X(x), Y(y)) for x, y in z['pts']], fill=c + (40,))
for p in D['pads']:
    if not (p['x1'] >= x0 and p['x0'] <= x1 and p['y1'] >= y0 and p['y0'] <= y1): continue
    if not any(l in LAYS for l in p['lay']): continue
    c = (150, 30, 30, 170) if 'F' in p['lay'] and not p['th'] else ((40, 70, 180, 170) if not p['th'] else (120, 120, 40, 170))
    box = [X(p['x0']), Y(p['y1']), X(p['x1']), Y(p['y0'])]
    (dr.ellipse if p['round'] else dr.rectangle)(box, fill=c)
for t in D['tracks']:
    if t[5] not in LAYS: continue
    c = COL.get(t[5], (0, 0, 0))
    w = max(1, int(t[4] * S))
    dr.line([X(t[0]), Y(t[1]), X(t[2]), Y(t[3])], fill=c + (200,), width=w)
    r = w / 2
    for (a, b) in ((t[0], t[1]), (t[2], t[3])):
        dr.ellipse([X(a) - r, Y(b) - r, X(a) + r, Y(b) + r], fill=c + (200,))
for v in D['vias']:
    r = v[2] / 2 * S
    dr.ellipse([X(v[0]) - r, Y(v[1]) - r, X(v[0]) + r, Y(v[1]) + r], fill=(60, 60, 60, 220))
    dr.ellipse([X(v[0]) - r / 2, Y(v[1]) - r / 2, X(v[0]) + r / 2, Y(v[1]) + r / 2], fill=(255, 255, 255))
# net label on each pad
for p in D['pads']:
    if not (p['x1'] >= x0 and p['x0'] <= x1 and p['y1'] >= y0 and p['y0'] <= y1): continue
    if not any(l in LAYS for l in p['lay']): continue
    n = p['net'].split('/')[-1].replace('Net-(', '').replace(')', '')
    if n.startswith('unconnected'): n = 'nc'
    n = n[:9]
    cx, cy = X((p['x0'] + p['x1']) / 2), Y((p['y0'] + p['y1']) / 2)
    tw = dr.textlength(n, font=f1)
    dr.text((cx - tw / 2, cy - S * 0.12), n, fill=(255, 255, 255) if p['net'] != 'GND' else (255, 255, 150), font=f1)
for ref, x, y, fl in D['fp']:
    if not (x0 <= x <= x1 and y0 <= y <= y1): continue
    tw = dr.textlength(ref, font=f2)
    dr.text((X(x) - tw / 2, Y(y) - S * 0.55), ref, fill=(0, 0, 160) if not fl else (0, 130, 130), font=f2)
for o in OPT:
    if o.startswith('--drc='):
        X0o, Y1o = D['origin']
        for u in json.load(open(o[6:], encoding='utf-8'))['unconnected_items']:
            (a, c) = [(i['pos']['x'] - X0o, Y1o - i['pos']['y']) for i in u['items']]
            dr.line([X(a[0]), Y(a[1]), X(c[0]), Y(c[1])], fill=(0, 170, 0, 230), width=2)
im.save(out)
print(out, im.size)
