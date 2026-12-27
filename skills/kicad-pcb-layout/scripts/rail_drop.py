# -*- coding: utf-8 -*-
"""Voltage drop of supply rails on the real copper: filled zones, tracks, vias, pads. Read only.

  <KiCad python> rail_drop.py board.kicad_pcb --rail "VDD_CORE=L3.2:U1@3.0" --rail "+3V3=L2.2:U5.9@0.3,U7@0.1" [--volts VDD_CORE=0.9]
  <KiCad python> rail_drop.py board.kicad_pcb --spec rails.json [--json out.json] [--limit 3]

--rail NET=SRC:LOAD@AMPS[,LOAD@AMPS...]  SRC is a pad (REF.PAD). A load is a pad, or a whole part (REF): the current is then
                                         split evenly over its pads on that net.
--spec FILE   {"VDD_CORE": {"src": "L3.2", "volts": 0.9, "loads": {"U1": 3.0}}, ...}
--limit PCT   exit 1 when a load sees a drop above PCT percent of its rail voltage (needs volts)

Refill the zones first (kicad-cli pcb drc --refill-zones --save-board on a copy): the script reads the stored fill.

Method: every copper layer is cut into a square grid (default 0.15 mm); each filled cell is one node, neighbours are joined by the
sheet resistance. Tracks below 1 mm are chains with their own length / width. Vias and plated holes join the layers through
their barrel. One solve per rail with the source pad at 0 V.
Limits: DC only. The grid rounds a strip to whole cells: expect up to grid / width of error on copper narrower than a few mm. The load currents are what you type in, not measurements. The ground return, the inductor, connector contacts and self-heating
are not included; the copper temperature is a parameter. Compare revisions with it; confirm the final number on a board.
"""
import argparse
import json
import math
import sys
import time

import pcbnew
import wx
wx.LogNull()
import numpy as np

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

WIDE = 1.0      # mm: tracks from this width up are filled as area, narrower ones are chains
STRONG = 1e5    # S: ideal joint


def parse_args():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('board')
    ap.add_argument('--rail', action='append', default=[])
    ap.add_argument('--volts', action='append', default=[], metavar='NET=V')
    ap.add_argument('--spec')
    ap.add_argument('--grid', type=float, default=0.15)
    ap.add_argument('--oz-outer', type=float, default=1.0)
    ap.add_argument('--oz-inner', type=float, default=0.5)
    ap.add_argument('--temp', type=float, default=60.0, help='copper temperature, degC (default 60)')
    ap.add_argument('--plating', type=float, default=0.018, help='barrel plating, mm (default 0.018)')
    ap.add_argument('--limit', type=float)
    ap.add_argument('--json')
    a = ap.parse_args()
    spec = {}
    if a.spec:
        with open(a.spec, encoding='utf-8') as f:
            spec = json.load(f)
    for r in a.rail:
        net, rest = r.split('=', 1)
        src, loads = rest.split(':', 1)
        spec[net] = {'src': src, 'loads': {}}
        for x in loads.split(','):
            k, i = x.rsplit('@', 1)
            spec[net]['loads'][k] = float(i)
    for v in a.volts:
        net, x = v.rsplit('=', 1)
        spec[net]['volts'] = float(x)
    if not spec:
        sys.exit('no rail given: use --rail or --spec')
    return a, spec


def poly_pts(chain):
    return np.array([(chain.CPoint(i).x / 1e6, chain.CPoint(i).y / 1e6) for i in range(chain.PointCount())])


class Rail:
    def __init__(self, b, net, args, cu, grid):
        self.g, self.cu, self.args = grid, cu, args
        rho = 1.72e-5 * (1 + 0.00393 * (args.temp - 20))      # ohm mm
        self.rho = rho
        self.sheet = [0.035 * (args.oz_outer if l in (pcbnew.F_Cu, pcbnew.B_Cu) else args.oz_inner) / rho for l in cu]
        self.pads = [p for p in b.GetPads() if p.GetNetname() == net]
        items = [t for t in b.GetTracks() if t.GetNetname() == net]
        self.vias = [t for t in items if t.Type() == pcbnew.PCB_VIA_T]
        self.tracks = [t for t in items if t.Type() != pcbnew.PCB_VIA_T]
        self.fills = []                                       # (layer index, [closed outlines and holes])
        for z in b.Zones():
            if z.GetNetname() != net or z.GetIsRuleArea():
                continue
            for k, l in enumerate(cu):
                if z.IsOnLayer(l) and z.HasFilledPolysForLayer(l):
                    self.fills.append((k, self.rings(z.GetFilledPolysList(l))))
        pts = [r for _, rr in self.fills for r in rr] + \
              [np.array([(q.x / 1e6, q.y / 1e6) for q in (t.GetStart(), t.GetEnd())]) for t in items] + \
              [np.array([(p.GetPosition().x / 1e6, p.GetPosition().y / 1e6)]) for p in self.pads]
        P = np.vstack(pts)
        self.x0, self.y0 = P.min(0) - 4
        self.W, self.H = (int(v / self.g) + 2 for v in P.max(0) + 4 - (self.x0, self.y0))
        self.fill = np.zeros((len(cu), self.H, self.W), bool)
        self.node = np.zeros_like(self.fill)
        self.links = []                                       # (cell a, cell b, conductance)

    @staticmethod
    def rings(poly):
        out = []
        for i in range(poly.OutlineCount()):
            out.append(poly_pts(poly.Outline(i)))
            out += [poly_pts(poly.Hole(i, h)) for h in range(poly.HoleCount(i))]
        return [r for r in out if len(r) > 2]

    def paint(self, k, rings):
        """Even-odd scan fill of cell centres; holes and KiCad's fractured outlines come out right by themselves."""
        T = np.zeros((self.H, self.W + 1), np.int32)
        for r in rings:
            a, b = r, np.roll(r, -1, 0)
            ya, yb = (a[:, 1] - self.y0) / self.g, (b[:, 1] - self.y0) / self.g
            lo, hi = np.ceil(np.minimum(ya, yb)).astype(int), np.ceil(np.maximum(ya, yb)).astype(int)
            n = np.maximum(hi - lo, 0)
            if not n.sum():
                continue
            e = np.repeat(np.arange(len(a)), n)
            row = np.concatenate([np.arange(l, h) for l, h in zip(lo[n > 0], hi[n > 0])])
            x = a[e, 0] + (row - ya[e]) / (yb[e] - ya[e]) * (b[e, 0] - a[e, 0])
            col = np.clip(np.ceil((x - self.x0) / self.g).astype(int), 0, self.W)
            np.add.at(T, (row, col), 1)
        self.fill[k] |= (np.cumsum(T, 1)[:, :self.W] % 2) == 1

    def cell(self, k, x, y):
        return (k, int(round((y - self.y0) / self.g)), int(round((x - self.x0) / self.g)))

    def disc(self, k, x, y, r):
        n = int(r / self.g) + 1
        _, j, i = self.cell(k, x, y)
        J, I = np.mgrid[j - n:j + n + 1, i - n:i + n + 1]
        m = np.hypot(I * self.g + self.x0 - x, J * self.g + self.y0 - y) <= r
        return J[m], I[m]

    def build(self):
        for k, rr in self.fills:
            self.paint(k, rr)
        self.pad_cells = {}
        for p in self.pads:
            c = p.GetPosition()
            for k, l in enumerate(self.cu):
                if not p.IsOnLayer(l):
                    continue
                before = self.fill[k].copy()
                s = pcbnew.SHAPE_POLY_SET()
                p.TransformShapeToPolygon(s, l, 0, 5000, pcbnew.ERROR_INSIDE)
                self.fill[k][:] = False
                self.paint(k, self.rings(s))
                m = self.fill[k].copy()
                q = self.cell(k, c.x / 1e6, c.y / 1e6)
                m[q[1:]] = True
                self.fill[k][:] = before | m
                self.pad_cells.setdefault((p.GetParentFootprint().GetReference(), p.GetNumber()), []).append((k, *np.where(m)))
        segs = []
        for t in self.tracks:
            k, w = self.cu.index(t.GetLayer()), t.GetWidth() / 1e6
            a, b = t.GetStart(), t.GetEnd()
            if t.Type() == pcbnew.PCB_ARC_T:
                m = t.GetMid()
                line = [(a.x / 1e6, a.y / 1e6), (m.x / 1e6, m.y / 1e6), (b.x / 1e6, b.y / 1e6)]
            else:
                line = [(a.x / 1e6, a.y / 1e6), (b.x / 1e6, b.y / 1e6)]
            if w >= WIDE:
                s = pcbnew.SHAPE_POLY_SET()
                t.TransformShapeToPolygon(s, t.GetLayer(), 0, 5000, pcbnew.ERROR_INSIDE)
                self.paint(k, self.rings(s))
            for p, q in zip(line, line[1:]):
                segs.append((k, w, np.array(p), np.array(q)))
        self.chains = []
        for k, w, p, q in segs:
            L = float(np.hypot(*(q - p)))
            n = max(1, int(L / self.g))
            cells, last, at = [], None, 0
            for i in range(n + 1):
                c = self.cell(k, *(p + (q - p) * i / n))
                self.node[c] = True
                if last is not None and c != last and not (self.fill[c] and self.fill[last]) and w < WIDE:
                    self.links.append((last, c, self.sheet[k] * w * n / (L * (i - at))))
                cells.append(c)
                if c != last:                                 # two steps can round to one cell: keep their length
                    last, at = c, i
            self.chains.append((k, w, p, q, cells))
        # an end that lands on another track, a pad or a via joins the nearest point of it, whatever the grid rounding did
        A = np.array([c[2] for c in self.chains]).reshape(-1, 2)
        D = np.array([c[3] for c in self.chains]).reshape(-1, 2) - A
        LL = np.maximum((D ** 2).sum(1), 1e-12)
        K, WW = np.array([c[0] for c in self.chains]), np.array([c[1] for c in self.chains])

        def join(k, x, y, r, own=-1):
            if not len(K):
                return
            t = np.clip(((np.array([x, y]) - A) * D).sum(1) / LL, 0, 1)
            d = np.hypot(*(A + D * t[:, None] - (x, y)).T)
            for i in np.where((K == k) & (d <= np.maximum(WW / 2, r)))[0]:
                if i != own:
                    cs = self.chains[i][4]
                    self.links.append((self.cell(k, x, y), cs[int(round(t[i] * (len(cs) - 1)))], STRONG))
        for i, (k, w, p, q, cells) in enumerate(self.chains):
            for e in (p, q):
                join(k, e[0], e[1], 0, i)
        holes = [(v.GetPosition(), v.GetDrillValue() / 1e6, v, None) for v in self.vias] + \
                [(p.GetPosition(), min(p.GetDrillSize().x, p.GetDrillSize().y) / 1e6, None, p) for p in self.pads
                 if p.GetAttribute() == pcbnew.PAD_ATTRIB_PTH]
        z = self.depths
        self.barrels = []
        for c, drill, v, pad in holes:
            x, y, prev = c.x / 1e6, c.y / 1e6, None
            for k, l in enumerate(self.cu):
                if v is not None and not v.IsOnLayer(l):
                    continue
                r = (v.GetWidth(l) / 1e6 / 2) if v is not None else drill / 2 + 0.1
                J, I = self.disc(k, x, y, r)
                if self.fill[k][J, I].any():
                    self.fill[k][J, I] = True
                q = self.cell(k, x, y)
                self.node[q] = True
                join(k, x, y, r)
                if prev is not None:
                    s = math.pi * drill * self.args.plating / (self.rho * abs(z[k] - z[prev[0]]))
                    self.barrels.append((len(self.links), drill, x, y))
                    self.links.append((prev, q, s))
                prev = q
        for p in self.pads:                                   # track ends anywhere on a pad reach the pad, not only its centre cell
            c = p.GetPosition()
            for k, w, a, b, cells in self.chains:
                for e, ce in ((a, cells[0]), (b, cells[-1])):
                    if p.IsOnLayer(self.cu[k]) and not self.fill[ce] and \
                            p.HitTest(pcbnew.VECTOR2I(int(e[0] * 1e6), int(e[1] * 1e6))):
                        self.links.append((ce, self.cell(k, c.x / 1e6, c.y / 1e6), STRONG))

    def solve(self, src, loads):
        N = self.fill | self.node
        ID = -np.ones(N.shape, np.int64)
        ID[N] = np.arange(N.sum())
        n = int(N.sum())
        A, B, C = [], [], []
        for k in range(len(self.cu)):
            f, i = self.fill[k], ID[k]
            for u, v, m in ((i[:, :-1], i[:, 1:], f[:, :-1] & f[:, 1:]), (i[:-1], i[1:], f[:-1] & f[1:])):
                A.append(u[m]); B.append(v[m]); C.append(np.full(int(m.sum()), self.sheet[k]))
        if self.links:
            A.append(np.array([ID[l[0]] for l in self.links])); B.append(np.array([ID[l[1]] for l in self.links]))
            C.append(np.array([l[2] for l in self.links]))
        A, B, C = np.concatenate(A), np.concatenate(B), np.concatenate(C).astype(float)

        def cells(key):
            return np.unique(np.concatenate([ID[k][j, i] for k, j, i in self.pad_cells[key]]))
        S = cells(src)
        lab = np.arange(n)                                    # connected components by label hooking
        while True:
            m = np.minimum(lab[A], lab[B])
            new = lab.copy()
            np.minimum.at(new, lab[A], m); np.minimum.at(new, lab[B], m)
            new = new[new]
            if (new == lab).all():
                break
            lab = new
        live = np.isin(lab, lab[S])
        I = np.zeros(n)
        for key, amps in loads.items():
            c = cells(key)
            I[c] += amps / len(c)
        free = live.copy()
        free[S] = False
        U = np.zeros(n)
        idx = -np.ones(n, np.int64)
        idx[free] = np.arange(free.sum())
        m = live[A] & live[B] & (A != B)
        a, b_, c = A[m], B[m], C[m]
        diag = np.bincount(a, c, n) + np.bincount(b_, c, n)
        k = free[a] & free[b_]
        r_, c_, v_ = np.r_[idx[a[k]], idx[b_[k]]], np.r_[idx[b_[k]], idx[a[k]]], np.r_[c[k], c[k]]
        U[free] = spd(r_, c_, v_, diag[free], I[free])
        drop = {key: float(U[cells(key)].mean()) if live[cells(key)].any() else None for key in loads}
        worst = max(((abs(U[ID[self.links[q][0]]] - U[ID[self.links[q][1]]]) * self.links[q][2], d, x, y)
                     for q, d, x, y in self.barrels), default=None)
        return drop, worst, n


def spd(r, c, v, d, rhs):
    """Solve (diag(d) - offdiag) u = rhs. scipy when it is there, otherwise conjugate gradients in numpy."""
    n = len(d)
    if not n or not np.any(rhs):
        return np.zeros(n)
    try:
        from scipy.sparse import coo_matrix
        from scipy.sparse.linalg import spsolve
        return spsolve(coo_matrix((np.r_[d, -v], (np.r_[np.arange(n), r], np.r_[np.arange(n), c])), shape=(n, n)).tocsc(), rhs)
    except ImportError:
        pass
    o = np.argsort(r, kind='stable')
    r, c, v = r[o], c[o], v[o]
    rows, start = np.unique(r, return_index=True)
    u, res = np.zeros(n), rhs.copy()
    z = res / d
    p, rz, goal = z.copy(), res @ z, 1e-7 * np.linalg.norm(rhs)
    for it in range(40000):
        q = d * p
        q[rows] -= np.add.reduceat(v * p[c], start)
        al = rz / (p @ q)
        u += al * p
        res -= al * q
        if np.linalg.norm(res) < goal:
            return u
        z = res / d
        rz, old = res @ z, rz
        p = z + rz / old * p
    sys.exit('the solver did not converge')


def copper_depths(b, path, cu):
    """Depth of each copper layer from the stackup in the file, else spread evenly over the board thickness."""
    import re
    s = open(path, encoding='utf-8').read(400000)
    i, z, pos = s.find('(stackup'), {}, 0.0
    if i >= 0:
        blk = s[i:s.find('(copper_finish', i) if '(copper_finish' in s[i:] else i + 20000]
        for m in re.finditer(r'\(layer "([^"]+)"(.*?)(?=\(layer "|\Z)', blk, re.S):
            t = sum(float(x) for x in re.findall(r'\(thickness ([\d.]+)', m[2]))
            if re.search(r'\.Cu$', m[1]):
                z[m[1]] = pos + t / 2
            if not re.search('Mask|SilkS|Paste', m[1]):
                pos += t
    names = [pcbnew.BOARD.GetStandardLayerName(l) for l in cu]
    if all(x in z for x in names):
        return [z[x] for x in names]
    th = b.GetDesignSettings().GetBoardThickness() / 1e6
    return [th * k / max(1, len(cu) - 1) for k in range(len(cu))]


def main():
    a, spec = parse_args()
    b = pcbnew.LoadBoard(a.board)
    cu = list(b.GetEnabledLayers().CuStack())
    names = [str(n) for n in b.GetNetsByName()]
    Rail.depths = copper_depths(b, a.board, cu)
    out, bad = {}, 0
    print('%-22s %6s  %-10s %9s  %-10s %7s  %s' % ('rail', 'A', 'source', 'drop mV', 'worst load', '%', 'hottest via'))
    for net, s in spec.items():
        t0 = time.time()
        hit = [n for n in names if n == net] or [n for n in names if n.split('/')[-1] == net]
        if len(hit) != 1:
            print('%-22s net name: %d matches' % (net, len(hit)))
            bad += 1
            continue
        # copper necks narrower than the grid disappear: when a load looks open, look again with a finer grid
        for grid in (a.grid, a.grid / 2, a.grid / 4):
            r = Rail(b, hit[0], a, cu, grid)
            r.build()
            loads = {}
            for k, amps in s['loads'].items():
                keys = [tuple(k.split('.', 1))] if '.' in k else [q for q in r.pad_cells if q[0] == k]
                miss = [q for q in keys + [tuple(s['src'].split('.', 1))] if q not in r.pad_cells]
                if miss or not keys:
                    sys.exit('%s: no such pad on this net: %s' % (net, miss or k))
                for q in keys:
                    loads[q] = loads.get(q, 0) + amps / len(keys)
            drop, via, n = r.solve(tuple(s['src'].split('.', 1)), loads)
            if None not in drop.values():
                break
        opens = ['.'.join(k) for k, v in drop.items() if v is None]
        w = max(((v, k) for k, v in drop.items() if v is not None), default=(0, ('-', '-')))
        pct = 100 * w[0] / s['volts'] if s.get('volts') else None
        flag = ''
        if opens:
            flag, bad = '  NOT CONNECTED (DRC decides): ' + ', '.join(opens[:8]), bad + 1
        if a.limit and pct is not None and pct > a.limit:
            flag, bad = flag + '  ABOVE LIMIT', bad + 1
        print('%-22s %6.2f  %-10s %9.2f  %-10s %7s  %s%s' % (net, sum(loads.values()), s['src'], w[0] * 1e3, '.'.join(w[1]),
              '-' if pct is None else '%.2f' % pct, '-' if not via else '%.2f A in a %.2f mm hole at (%.1f, %.1f)' % via, flag))
        sys.stdout.flush()
        out[net] = {'amps': sum(loads.values()), 'src': s['src'], 'drop_mV': {'.'.join(k): v and round(v * 1e3, 3) for k, v in drop.items()},
                    'percent': pct, 'grid_mm': grid, 'nodes': n, 'seconds': round(time.time() - t0, 1)}
    if a.json:
        with open(a.json, 'w', encoding='utf-8') as f:
            json.dump(out, f, indent=1)
    print('design-file calculation, %g degC copper, %g mm grid; load currents as given' % (a.temp, a.grid))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
