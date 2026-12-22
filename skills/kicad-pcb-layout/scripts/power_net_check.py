# -*- coding: utf-8 -*-
"""Numbers for a power tree routed with tracks: DC resistance source -> load, capacitor distance, GND vias. Read only.

  <KiCad python> power_net_check.py board.kicad_pcb --net VDDH=J2.2:U5.9,U5.30 --net +5V=F1.2:U1.1 [--ics U1,U2,U9]
                 [--oz-outer 1.0] [--oz-inner 0.5] [--via-radius 1.5]

--net NAME=SRC:LOAD[,LOAD...]  pads as REF.PAD. NAME is the full net name or its last part after "/".
--ics REF[,REF...]             for every supply pin: the nearest capacitors on the same net (pad edge to pad edge, mm),
                               and the GND vias near each GND pad.

Method: tracks and vias become a resistor network (split wherever another track, via or pad of the net touches), solved
for 1 A from source to each load. Copper resistivity 1.72e-8 ohm m, 35 um per oz, via 0.8 mohm per layer change.
Limits: zones are NOT counted, so a net carried by a pour reads too high or "not connected by tracks"; trace heating, contact
resistance of jumpers and sockets, and the GND return are not included. It is a number from the design file, not a measurement.
"""
import argparse
import collections
import math
import sys

import pcbnew
import wx
wx.LogNull()
try:
    import numpy as np
except ImportError:
    sys.exit('numpy is needed: it ships with the KiCad Python on Windows')
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument('board')
ap.add_argument('--net', action='append', default=[], metavar='NAME=SRC:LOAD,...')
ap.add_argument('--ics', default='')
ap.add_argument('--oz-outer', type=float, default=1.0)
ap.add_argument('--oz-inner', type=float, default=0.5)
ap.add_argument('--via-radius', type=float, default=1.5)
A = ap.parse_args()

b = pcbnew.LoadBoard(A.board)
mm = pcbnew.ToMM
FPS = {f.GetReference(): f for f in b.GetFootprints()}
TRACKS = [t for t in b.GetTracks() if t.Type() != pcbnew.PCB_VIA_T]
VIAS = [t for t in b.GetTracks() if t.Type() == pcbnew.PCB_VIA_T]
CU = [l for l in b.GetEnabledLayers().CuStack()]
SHEET = {l: 1.72e-8 / (35e-6 * (A.oz_outer if l in (pcbnew.F_Cu, pcbnew.B_Cu) else A.oz_inner)) for l in CU}
VIA_R = 0.8e-3


def full(name):
    hit = [str(n) for n in b.GetNetsByName() if str(n) == name] or \
          [str(n) for n in b.GetNetsByName() if str(n).split('/')[-1] == name]
    if len(hit) != 1:
        sys.exit('net %r: %d matches %s' % (name, len(hit), hit[:5]))
    return hit[0]


def resistances(net, src, loads):
    tr = [t for t in TRACKS if t.GetNetname() == net]
    vs = [v for v in VIAS if v.GetNetname() == net]
    pads = [p for f in FPS.values() for p in f.Pads() if p.GetNetname() == net]
    key = lambda p: ('pad', p.GetParentFootprint().GetReference(), p.GetNumber())
    pts = collections.defaultdict(set)
    for t in tr:
        for q in (t.GetStart(), t.GetEnd()):
            pts[t.GetLayer()].add((q.x, q.y))
    for v in vs:
        for l in CU:
            if v.IsOnLayer(l):
                pts[l].add((v.GetPosition().x, v.GetPosition().y))
    idx, edges = {}, []
    node = lambda k: idx.setdefault(k, len(idx))
    for t in tr:
        l, a, c = t.GetLayer(), t.GetStart(), t.GetEnd()
        ln = math.hypot(c.x - a.x, c.y - a.y)
        if ln < 1:
            continue
        real = t.GetLength()                       # arcs: true length over the chord points
        on = []
        for q in pts[l]:
            u = ((q[0] - a.x) * (c.x - a.x) + (q[1] - a.y) * (c.y - a.y)) / ln / ln
            if -1e-6 <= u <= 1 + 1e-6 and math.hypot(q[0] - a.x - u * (c.x - a.x), q[1] - a.y - u * (c.y - a.y)) < t.GetWidth() / 2:
                on.append((u, q))
        on.sort()
        for (u, q), (w, r) in zip(on, on[1:]):
            edges.append((node((l,) + q), node((l,) + r), max((w - u) * real / t.GetWidth() * SHEET[l], 1e-7)))
    for v in vs:
        q = (v.GetPosition().x, v.GetPosition().y)
        ls = [l for l in CU if v.IsOnLayer(l)]
        for l, m in zip(ls, ls[1:]):
            edges.append((node((l,) + q), node((m,) + q), VIA_R))
    for p in pads:                                 # same-number pads of a part share one node: true only if they are joined
        for l in pts:
            if p.IsOnLayer(l):
                poly = p.GetEffectivePolygon(l, pcbnew.ERROR_INSIDE)
                for q in pts[l]:
                    if poly.Contains(pcbnew.VECTOR2I(*q), -1, 50000):
                        edges.append((node(key(p)), node((l,) + q), 1e-6))
    n = len(idx)
    ks = ('pad',) + tuple(src.rsplit('.', 1))
    if ks not in idx:
        return None
    g = np.eye(n) * 1e-9
    for i, j, r in edges:
        if i != j:
            g[i, i] += 1 / r; g[j, j] += 1 / r; g[i, j] -= 1 / r; g[j, i] -= 1 / r
    out = []
    for ld in loads:
        k = ('pad',) + tuple(ld.rsplit('.', 1))
        if k not in idx:
            out.append((ld, None)); continue
        i = np.zeros(n); i[idx[k]] += 1; i[idx[ks]] -= 1
        x = np.linalg.solve(g, i); r = x[idx[k]] - x[idx[ks]]
        out.append((ld, r if r < 1e3 else None))
    w = collections.Counter()
    for t in tr:
        w[(b.GetLayerName(t.GetLayer()), round(mm(t.GetWidth()), 2))] += mm(t.GetLength())
    return out, w, len(vs)


def gap(p, q):
    bp, bq = p.GetBoundingBox(), q.GetBoundingBox()
    dx = max(0, abs(bp.GetCenter().x - bq.GetCenter().x) - (bp.GetWidth() + bq.GetWidth()) / 2)
    dy = max(0, abs(bp.GetCenter().y - bq.GetCenter().y) - (bp.GetHeight() + bq.GetHeight()) / 2)
    return math.hypot(dx, dy) / 1e6


for spec in A.net:
    name, rest = spec.split('=', 1)
    src, loads = rest.split(':', 1)
    net = full(name)
    r = resistances(net, src, loads.split(','))
    print('== %s from %s' % (net, src))
    if r is None:
        print('   source pad is not touched by any track or via of this net'); continue
    for ld, v in r[0]:
        print('   %-10s %s' % (ld, 'not connected by tracks (zone only?)' if v is None else '%.1f mohm' % (v * 1e3)))
    print('   widths (layer, mm): %s; vias %d' % (', '.join('%s %.2f: %.0f mm' % (k[0], k[1], v) for k, v in sorted(r[1].items())), r[2]))

for ref in filter(None, A.ics.split(',')):
    f = FPS.get(ref)
    if f is None:
        print('== %s: not on the board' % ref); continue
    print('== %s %s' % (ref, f.GetValue()))
    for p in f.Pads():
        n = p.GetNetname()
        if n.split('/')[-1].upper().startswith('GND'):
            reach = pcbnew.FromMM(A.via_radius) + max(p.GetSizeX(), p.GetSizeY()) / 2
            k = sum(1 for v in VIAS if v.GetNetname() == n and (v.GetPosition() - p.GetPosition()).EuclideanNorm() <= reach)
            print('   pin %-4s %-14s GND vias within %.1f mm: %d' % (p.GetNumber(), n, A.via_radius, k))
            continue
        c = sorted((round(gap(p, q), 2), r, o.GetValue()) for r, o in FPS.items() if r[:1] == 'C' and r[1:].isdigit()
                   for q in o.Pads() if n and q.GetNetname() == n)[:3]
        if c:
            print('   pin %-4s %-14s %s' % (p.GetNumber(), n.split('/')[-1], ', '.join('%s %s %.2f mm' % (r, v, d) for d, r, v in c)))
