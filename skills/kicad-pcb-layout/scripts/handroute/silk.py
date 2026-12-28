"""Re-place designators that DRC reports as overlapping or touching.
Usage (KiCad's Python): silk.py <board> <file with one ref per line>
Step 1: try positions around the part's own courtyard (above, below, left, right; 0.2 -> 2.5 mm away), 0 degrees first,
  then 90. A position is valid if it touches no other courtyard nor its own, no pad (+0.15 mm), no other text, no silk
  line, and keeps 0.4 mm from the board edge.
Step 2 (layout rules section 5): if nothing fits, put the text 3 -> 9 mm away in 16 directions and draw a 0.15 mm silk
  leader from the text to 0.2 mm off the courtyard; the leader is drawn inside the footprint (moves with the part) and
  crosses no pad or other text.
Text stays on the part's side, 1.0 mm high, 0.15 mm stroke."""
import sys, math
import pcbnew

MM = 1e6
path, lst = sys.argv[1:3]
refs = [r.strip() for r in open(lst, encoding='utf-8').read().split() if r.strip()]
b = pcbnew.LoadBoard(path)
outline = pcbnew.SHAPE_POLY_SET()
b.GetBoardPolygonOutlines(outline, False)
fps = list(b.GetFootprints())


def rect(x0, y0, x1, y1):
    ps = pcbnew.SHAPE_POLY_SET(); ch = pcbnew.SHAPE_LINE_CHAIN()
    for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
        ch.Append(pcbnew.VECTOR2I(int(x), int(y)))
    ch.SetClosed(True); ps.AddOutline(ch)
    return ps


def seg_poly(ax, ay, bx, by, hw):
    dx, dy = bx - ax, by - ay; L = math.hypot(dx, dy) or 1
    nx, ny = -dy / L * hw, dx / L * hw
    ps = pcbnew.SHAPE_POLY_SET(); ch = pcbnew.SHAPE_LINE_CHAIN()
    for x, y in ((ax + nx, ay + ny), (bx + nx, by + ny), (bx - nx, by - ny), (ax - nx, ay - ny)):
        ch.Append(pcbnew.VECTOR2I(int(x), int(y)))
    ch.SetClosed(True); ps.AddOutline(ch)
    return ps


def crty(f):
    ps = f.GetCourtyard(pcbnew.B_CrtYd if f.IsFlipped() else pcbnew.F_CrtYd)
    if ps.OutlineCount() == 0:
        bb = f.GetBoundingBox(False, False)
        ps = rect(bb.GetLeft(), bb.GetTop(), bb.GetRight(), bb.GetBottom())
    return ps


def grow(bb, m):
    return rect(bb.GetLeft() - m * MM, bb.GetTop() - m * MM, bb.GetRight() + m * MM, bb.GetBottom() + m * MM)


OBST = []   # (kind, owner ref, poly)
for f in fps:
    if f.IsFlipped(): continue
    OBST.append(('crt', f.GetReference(), crty(f)))
    for p in f.Pads():
        if p.IsOnLayer(pcbnew.F_Cu) or p.GetAttribute() in (pcbnew.PAD_ATTRIB_PTH, pcbnew.PAD_ATTRIB_NPTH):
            OBST.append(('pad', f.GetReference(), grow(p.GetBoundingBox(), 0.15)))
    for g in f.GraphicalItems():
        if g.GetLayer() == pcbnew.F_SilkS and g.GetClass() == 'PCB_SHAPE':
            OBST.append(('fpsilk', f.GetReference(), grow(g.GetBoundingBox(), 0.05)))
        if g.GetLayer() == pcbnew.F_SilkS and g.GetClass() in ('PCB_TEXT', 'PCB_FIELD') and g.IsVisible():
            OBST.append(('txt', f.GetReference(), grow(g.GetBoundingBox(), 0.1)))
for d in b.GetDrawings():
    if d.GetLayer() == pcbnew.F_SilkS:
        OBST.append(('drw', '', grow(d.GetBoundingBox(), 0.1)))
REFTXT = {}
for f in fps:
    t = f.Reference()
    if t.IsVisible() and t.GetLayer() == pcbnew.F_SilkS:
        REFTXT[f.GetReference()] = grow(t.GetBoundingBox(), 0.1)


def inter(a, o):
    if not o.BBox().Intersects(a.BBox()): return False
    x = pcbnew.SHAPE_POLY_SET(a); x.BooleanIntersection(o)
    return x.OutlineCount() > 0


def hit(ps, edge=0.4, kinds=None, skip=None):
    bb = ps.BBox(); m = int(edge * MM)
    x = pcbnew.SHAPE_POLY_SET(rect(bb.GetLeft() - m, bb.GetTop() - m, bb.GetRight() + m, bb.GetBottom() + m))
    x.BooleanSubtract(outline)
    if x.OutlineCount(): return 'edge'
    for k, owner, o in OBST:
        if kinds and k not in kinds: continue
        if skip and owner == skip and k in ('fpsilk', 'txt'): continue
        if inter(ps, o): return k + ':' + owner
    for r, o in REFTXT.items():
        if inter(ps, o): return 'ref:' + r
    return None


def size_at(t, ang):
    t.SetTextAngleDegrees(ang); t.SetPosition(pcbnew.VECTOR2I(0, 0))
    tb = t.GetBoundingBox(); w, h = tb.GetWidth(), tb.GetHeight()
    return w, h, -tb.GetLeft() - w / 2, -tb.GetTop() - h / 2


def near(f, t, own):
    cx, cy = own.Centre().x, own.Centre().y
    for ang in (0.0, 90.0):
        w, h, ox, oy = size_at(t, ang)
        for gap in (0.2, 0.4, 0.7, 1.0, 1.5, 2.0, 2.5):
            g = gap * MM
            T, B_, L_, R_ = own.GetTop() - g - h / 2, own.GetBottom() + g + h / 2, own.GetLeft() - g - w / 2, own.GetRight() + g + w / 2
            for px, py in [(cx, T), (cx, B_), (L_, cy), (R_, cy),
                           (own.GetLeft() + w / 2, T), (own.GetRight() - w / 2, T), (own.GetLeft() + w / 2, B_), (own.GetRight() - w / 2, B_),
                           (L_, own.GetTop() + h / 2), (L_, own.GetBottom() - h / 2), (R_, own.GetTop() + h / 2), (R_, own.GetBottom() - h / 2)]:
                if hit(rect(px - w / 2, py - h / 2, px + w / 2, py + h / 2)) is None:
                    return ang, px, py, w, h, ox, oy
    return None


def far(f, t, own):
    cx, cy = own.Centre().x, own.Centre().y
    hw, hh = own.GetWidth() / 2 + 0.2 * MM, own.GetHeight() / 2 + 0.2 * MM
    for dist in (3, 4, 5, 6, 7, 8, 9):
        for k in range(16):
            a = 2 * math.pi * k / 16
            for ang in (0.0, 90.0):
                w, h, ox, oy = size_at(t, ang)
                px = cx + math.cos(a) * (hw + dist * MM); py = cy - math.sin(a) * (hh + dist * MM)
                box = rect(px - w / 2, py - h / 2, px + w / 2, py + h / 2)
                if hit(box) is not None: continue
                # leader: from the text box edge nearest the part to the nearest point on courtyard + 0.2
                qx = min(max(px, cx - hw), cx + hw); qy = min(max(py, cy - hh), cy + hh)
                sx = min(max(qx, px - w / 2 - 0.15 * MM), px + w / 2 + 0.15 * MM)
                sy = min(max(qy, py - h / 2 - 0.15 * MM), py + h / 2 + 0.15 * MM)
                if math.hypot(sx - qx, sy - qy) > 10 * MM: continue
                ld = seg_poly(sx, sy, qx, qy, 0.075 * MM + 0.1 * MM)
                if hit(ld, edge=0.2, kinds=('pad', 'txt', 'drw'), skip=f.GetReference()) is not None: continue
                return ang, px, py, w, h, ox, oy, (sx, sy, qx, qy)
    return None


nfar, fail = 0, []
for ref in refs:
    f = b.FindFootprintByReference(ref)
    if f is None or f.IsFlipped(): continue
    t = f.Reference(); t.SetVisible(True)
    REFTXT.pop(ref, None)
    own = crty(f).BBox()
    old, oldang = t.GetPosition(), t.GetTextAngleDegrees()
    r = None; lead = None
    for hs in (1.0, 0.8):          # 0.8 mm text (the rules' minimum) only when 1.0 mm finds no place
        t.SetTextSize(pcbnew.VECTOR2I(int(hs * MM), int(hs * MM))); t.SetTextThickness(int(0.15 * MM))
        r = near(f, t, own)
        if r is None:
            r = far(f, t, own)
            if r: lead = r[7]; nfar += 1
        if r: break
    if r is None:
        t.SetTextAngleDegrees(oldang); t.SetPosition(old)
        REFTXT[ref] = grow(t.GetBoundingBox(), 0.1); fail.append(ref)
        print('%-6s KHONG co cho' % ref); continue
    ang, px, py, w, h, ox, oy = r[:7]
    t.SetTextAngleDegrees(ang); t.SetPosition(pcbnew.VECTOR2I(int(px + ox), int(py + oy)))
    REFTXT[ref] = rect(px - w / 2 - 0.1 * MM, py - h / 2 - 0.1 * MM, px + w / 2 + 0.1 * MM, py + h / 2 + 0.1 * MM)
    if lead:
        s = pcbnew.PCB_SHAPE(f); s.SetShape(pcbnew.SHAPE_T_SEGMENT); s.SetLayer(pcbnew.F_SilkS); s.SetWidth(int(0.15 * MM))
        s.SetStart(pcbnew.VECTOR2I(int(lead[0]), int(lead[1]))); s.SetEnd(pcbnew.VECTOR2I(int(lead[2]), int(lead[3])))
        f.Add(s)
        OBST.append(('drw', ref, seg_poly(lead[0], lead[1], lead[2], lead[3], 0.175 * MM)))
    print('%-6s %s goc %.0f cao %.1f' % (ref, 'XA + duong dan' if lead else 'canh', ang, pcbnew.ToMM(t.GetTextHeight())))
print('silk: %d chu, %d dung duong dan, %d khong co cho: %s' % (len(refs), nfar, len(fail), ' '.join(fail)))
b.Save(path)
