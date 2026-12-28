# Hand routing by script (pcbnew, KiCad 10). Coordinates in mm, origin at the bottom-left of the board, y up.
# A point is (x, y) or 'REF.PAD' (pad centre). Layers: 'F', 'B', '1' (In1), '2' (In2).
# Use in a block script (run with KiCad's Python, argument = board file, which it overwrites):
#   import sys; sys.path.insert(0, r'<handroute folder>'); from rt import Brd, hd, dh, vd, dv
#   B = Brd(sys.argv[1]); B.clear([...nets of the block...])   # makes the script re-runnable
#   B.track('NET', 'B', 0.2, 'U1.3', (x, y), 'R5.1'); B.via('GND', (x, y)); B.save()
import math, pcbnew

LAY = {'F': pcbnew.F_Cu, 'B': pcbnew.B_Cu, '1': pcbnew.In1_Cu, '2': pcbnew.In2_Cu}


class Brd:
    def __init__(self, path):
        self.path = path
        self.b = pcbnew.LoadBoard(path)
        bb = self.b.GetBoardEdgesBoundingBox()
        self.X0 = pcbnew.ToMM(bb.GetX()); self.Y1 = pcbnew.ToMM(bb.GetBottom())
        self.n_tr = 0; self.n_via = 0

    # ---- coordinates
    def v(self, x, y):
        return pcbnew.VECTOR2I(pcbnew.FromMM(self.X0 + x), pcbnew.FromMM(self.Y1 - y))

    def padobj(self, s):
        ref, num = s.rsplit('.', 1)
        fp = self.b.FindFootprintByReference(ref)
        if fp is None: raise KeyError(ref)
        ps = [p for p in fp.Pads() if p.GetNumber() == num]
        if not ps: raise KeyError(s)
        return ps[0]

    def pt(self, p):
        if isinstance(p, str):
            q = self.padobj(p).GetPosition()
            return (round(pcbnew.ToMM(q.x) - self.X0, 4), round(self.Y1 - pcbnew.ToMM(q.y), 4))
        return (float(p[0]), float(p[1]))

    def netname(self, s):
        return self.padobj(s).GetNetname()

    # ---- add objects
    def track(self, net, layer, w, *pts):
        n = self.b.FindNet(net)
        if n is None: raise KeyError('net ' + net)
        P = [self.pt(p) for p in pts]
        for a, c in zip(P, P[1:]):
            if abs(a[0] - c[0]) < 1e-4 and abs(a[1] - c[1]) < 1e-4: continue
            t = pcbnew.PCB_TRACK(self.b)
            t.SetStart(self.v(*a)); t.SetEnd(self.v(*c)); t.SetWidth(pcbnew.FromMM(w))
            t.SetLayer(LAY[layer]); t.SetNet(n)
            self.b.Add(t); self.n_tr += 1
        return P[-1]

    def via(self, net, p, d=0.5, drill=0.3):
        n = self.b.FindNet(net)
        x, y = self.pt(p)
        v = pcbnew.PCB_VIA(self.b)
        v.SetPosition(self.v(x, y)); v.SetWidth(pcbnew.FromMM(d)); v.SetDrill(pcbnew.FromMM(drill))
        v.SetViaType(pcbnew.VIATYPE_THROUGH); v.SetNet(n)
        self.b.Add(v); self.n_via += 1
        return (x, y)

    def put(self, ref, x, y, rot=None, bottom=None):
        """Place a part: centre (x, y) in board coordinates, angle rot (degrees). bottom=True/False flips it if it is on the other side."""
        fp = self.b.FindFootprintByReference(ref)
        if fp is None: raise KeyError(ref)
        if bottom is not None and bool(fp.IsFlipped()) != bool(bottom):
            fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_TOP_BOTTOM)
        fp.SetPosition(self.v(x, y))
        if rot is not None: fp.SetOrientationDegrees(rot)

    def clear(self, nets):
        """Delete tracks + vias of these nets (to re-run one block script)."""
        nets = set(nets); k = 0
        for t in list(self.b.GetTracks()):
            if t.GetNetname() in nets:
                self.b.Remove(t); k += 1
        return k

    def save(self):
        self.b.Save(self.path)
        print('day %d, via %d' % (self.n_tr, self.n_via))


# ---- 45 degree corner helpers
def sgn(a): return (a > 0) - (a < 0)

def hd(a, c):
    """Horizontal first, then diagonal: returns the corner point."""
    dx, dy = c[0] - a[0], c[1] - a[1]
    if abs(dx) <= abs(dy): return dv(a, c)
    return (c[0] - sgn(dx) * abs(dy), a[1])

def dh(a, c):
    """Diagonal first, then horizontal."""
    dx, dy = c[0] - a[0], c[1] - a[1]
    m = min(abs(dx), abs(dy))
    return (a[0] + sgn(dx) * m, a[1] + sgn(dy) * m)

def vd(a, c):
    """Vertical first, then diagonal."""
    dx, dy = c[0] - a[0], c[1] - a[1]
    if abs(dy) <= abs(dx): return dh(a, c)
    return (a[0], c[1] - sgn(dy) * abs(dx))

def dv(a, c):
    """Diagonal first, then vertical."""
    dx, dy = c[0] - a[0], c[1] - a[1]
    m = min(abs(dx), abs(dy))
    return (a[0] + sgn(dx) * m, a[1] + sgn(dy) * m)
