# Legalise placement: push the listed parts apart until courtyard gaps meet the "JLC spacing" rules in the .kicad_dru.
# KiCad's Python: legal.py <board> <ref1,ref2,...|@file> [--dry] [--ymargin=bottom,top]
# Required gap: rules named "JLC spacing ..." (Library_Link conditions), default 0 (courtyards must not touch).
# Courtyards approximated by their bounding box (parts at multiples of 90 degrees). Only listed parts move.
import sys, re, glob, os, fnmatch, math, pcbnew

path = sys.argv[1]
arg = sys.argv[2]
mov = set(open(arg[1:]).read().split()) if arg.startswith('@') else set(arg.split(','))
dry = '--dry' in sys.argv

dru = open(glob.glob(os.path.join(os.path.dirname(os.path.abspath(path)), '*.kicad_dru'))[0], encoding='utf-8').read()
rules = []
for m in re.finditer(r'\(rule "JLC spacing[^"]*"\s*\(condition "([^"]+)"\)\s*\(constraint courtyard_clearance \(min ([\d.]+)mm\)\)', dru):
    cond = m.group(1)
    py = re.sub(r"([AB])\.Library_Link == '([^']+)'", lambda g: "M(%s,'%s')" % (g.group(1).lower(), g.group(2)), cond)
    py = py.replace('&&', ' and ').replace('||', ' or ')
    rules.append((compile(py, 'rule', 'eval'), float(m.group(2))))
M = lambda s, pat: fnmatch.fnmatchcase(s, pat)

b = pcbnew.LoadBoard(path)
bb = b.GetBoardEdgesBoundingBox()
X0 = pcbnew.ToMM(bb.GetX()); Y1 = pcbnew.ToMM(bb.GetBottom())
W = pcbnew.ToMM(bb.GetWidth()); H = pcbnew.ToMM(bb.GetHeight())
_ym = next((a.split('=')[1] for a in sys.argv if a.startswith('--ymargin=')), '0.2,0.2').split(',')
RAIL = (float(_ym[0]), H - float(_ym[1]))   # keep-out strip at bottom / top edge (e.g. card rails: --ymargin=2.55,2.55)

class P: pass
parts = []
for f in b.GetFootprints():
    side = pcbnew.B_CrtYd if f.IsFlipped() else pcbnew.F_CrtYd
    cy = f.GetCourtyard(side)
    if not cy.OutlineCount(): continue
    r = cy.BBox()
    p = P(); p.f = f; p.ref = f.GetReference(); p.lib = f.GetFPID().GetUniStringLibId(); p.side = f.IsFlipped()
    p.x0 = pcbnew.ToMM(r.GetX()) - X0; p.x1 = pcbnew.ToMM(r.GetRight()) - X0
    p.y0 = Y1 - pcbnew.ToMM(r.GetBottom()); p.y1 = Y1 - pcbnew.ToMM(r.GetY())
    p.dx = 0.0; p.dy = 0.0
    parts.append(p)

cache = {}
def req(a, b_):
    k = (a.lib, b_.lib)
    if k not in cache:
        v = 0.0
        for c, mn in rules:
            if eval(c, {'M': M, 'a': a.lib, 'b': b_.lib}): v = max(v, mn)
        cache[k] = v
    return cache[k]

def box(p): return (p.x0 + p.dx, p.x1 + p.dx, p.y0 + p.dy, p.y1 + p.dy)
def sep(a, b_):
    ax0, ax1, ay0, ay1 = box(a); bx0, bx1, by0, by1 = box(b_)
    sx = max(ax0 - bx1, bx0 - ax1); sy = max(ay0 - by1, by0 - ay1)
    if sx > 0 and sy > 0: g = math.hypot(sx, sy)
    elif sx > 0: g = sx
    elif sy > 0: g = sy
    else: g = -1
    return sx, sy, g

movp = [p for p in parts if p.ref in mov]
for it in range(400):
    bad = 0
    for a in movp:
        for o in parts:
            if o is a or o.side != a.side: continue
            r = req(a, o) + 0.02
            sx, sy, g = sep(a, o)
            if g >= r - 0.02: continue
            bad += 1
            ax = (box(a)[0] + box(a)[1]) / 2; ox = (box(o)[0] + box(o)[1]) / 2
            ay = (box(a)[2] + box(a)[3]) / 2; oy = (box(o)[2] + box(o)[3]) / 2
            mx = r - sx; my = r - sy
            share = 0.5 if o.ref in mov else 1.0
            if mx <= my:
                d = mx * share * (1 if ax >= ox else -1); a.dx += d
                if o.ref in mov: o.dx -= d
            else:
                d = my * share * (1 if ay >= oy else -1); a.dy += d
                if o.ref in mov: o.dy -= d
        # keep inside the allowed area (off the rails, inside the outline)
        x0, x1, y0, y1 = box(a)
        if y1 > RAIL[1]: a.dy -= y1 - RAIL[1]
        if y0 < RAIL[0]: a.dy += RAIL[0] - y0
        if x0 < 0.2: a.dx += 0.2 - x0
        if x1 > W - 0.2: a.dx -= x1 - (W - 0.2)
    if bad == 0: break

left = []
for a in movp:
    for o in parts:
        if o is a or o.side != a.side: continue
        if sep(a, o)[2] < req(a, o) - 0.005: left.append((a.ref, o.ref))
moved = [(p.ref, round(p.dx, 2), round(p.dy, 2)) for p in movp if abs(p.dx) > 0.005 or abs(p.dy) > 0.005]
print('vong', it, 'dich', len(moved), 'con vi pham', len(left), left[:12])
for m in moved: print('   %-6s dx %+.2f dy %+.2f' % m)
if not dry:
    for p in movp:
        if p.dx or p.dy:
            f = p.f; pos = f.GetPosition()
            f.SetPosition(pcbnew.VECTOR2I(pos.x + pcbnew.FromMM(round(p.dx / 0.05) * 0.05), pos.y - pcbnew.FromMM(round(p.dy / 0.05) * 0.05)))
    b.Save(path)
