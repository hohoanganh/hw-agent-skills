#!/usr/bin/env python3
"""Give every power via that is held by zone fill alone a short track of its own net.

A via that only touches fill can come back with another net after a refill or a reload
(references/kicad_traps.md). This script finds those vias and joins each one to the nearest
pad, track end or already anchored via of its net, with tracks that a reviewer would accept:

- every segment is horizontal, vertical or at 45 degrees;
- the path is one straight segment, or one bend (a 45 degree run, then a straight one);
- the segment that ends on a pad runs along the pad's own axes, so it enters the pad straight
  and on its centre (no `pad_entry_oblique` / `pad_entry_off_center` in layout_audit.py);
- no segment comes closer than --clearance to copper of another net on that layer.

A via with no such path is left alone and listed: an oblique stub into a QFN pin is worse than
no anchor. Leave it, or route it by hand.

Run with KiCad's Python on a copy of the whole project folder (zones refill with the project's
clearances only when the .kicad_pro sits next to the board):

    python anchor_power_vias.py board.kicad_pcb                 # dry run, prints the plan
    python anchor_power_vias.py board.kicad_pcb --write         # adds tracks, refills, saves in place
    python anchor_power_vias.py board.kicad_pcb --nets +3V3,+5V --width 0.3 --max 3.5

Default nets: every net whose name starts with '+', or whose net class is named like "power";
ground nets only when named in --nets (stitching vias held by a ground plane are normal).
Afterwards: DRC with --refill-zones, layout_audit.py, power_copper.py (no-anchor count),
and save + reload once to check the via nets.
"""
import argparse
import math
import sys

import pcbnew

ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
ap.add_argument('board')
ap.add_argument('--nets', help='comma separated net names (default: "+..." nets and power net classes)')
ap.add_argument('--width', type=float, default=0.3, help='track width, mm (default 0.3)')
ap.add_argument('--clearance', type=float, default=0.2, help='clearance to other nets, mm (default 0.2)')
ap.add_argument('--min', type=float, default=0.6, help='shortest anchor, mm (default 0.6)')
ap.add_argument('--max', type=float, default=3.5, help='longest anchor, mm (default 3.5)')
ap.add_argument('--layers', default='B.Cu,F.Cu', help='layers to try, in order (default B.Cu,F.Cu)')
ap.add_argument('--write', action='store_true', help='add the tracks, refill zones and save the board in place')
A = ap.parse_args()

FM, TM = pcbnew.FromMM, pcbnew.ToMM
b = pcbnew.LoadBoard(A.board)
TOL = FM(0.02)
W, CL = FM(A.width), FM(A.clearance)


def net_ok(n):
    name = n.GetNetname()
    if A.nets:
        return name in WANT
    if 'GND' in name.upper():
        return False                     # ground stitching vias in a plane are normal; name them with --nets
    cls = (n.GetNetClassName() or '').lower()
    return name.startswith('+') or 'power' in cls or 'pwr' in cls


WANT = set(x.strip() for x in A.nets.split(',')) if A.nets else set()
LAYERS = [b.GetLayerID(x) for x in A.layers.split(',')]
ALL = list(b.GetTracks())          # take the list once (kicad_traps.md: wrappers after Remove)
PADS = [p for f in b.GetFootprints() for p in f.Pads()]


def xy(p):
    return (round(TM(p.x), 3), round(TM(p.y), 3))


# Vias held by fill alone: no track touches the via on any layer and no pad covers it.
def anchored(v):
    c = v.GetPosition()
    try:
        r = v.GetWidth(pcbnew.F_Cu) // 2
    except TypeError:
        r = v.GetWidth() // 2
    for t in ALL:
        if t.GetClass() == 'PCB_VIA' or t.GetNetCode() != v.GetNetCode():
            continue
        if v.IsOnLayer(t.GetLayer()) and t.HitTest(c, int(r)):
            return True
    return any(p.GetNetCode() == v.GetNetCode() and p.HitTest(c) for p in PADS)


vias = [t for t in ALL if t.GetClass() == 'PCB_VIA' and t.GetNet() and net_ok(t.GetNet())]
todo = [v for v in vias if not anchored(v)]
if not todo:
    print('no power via held by fill alone (%d power vias checked)' % len(vias))
    sys.exit(0)

# Obstacles per layer: pads and tracks; vias are on every layer they span.
obst = {L: [] for L in LAYERS}
for p in PADS:
    for L in LAYERS:
        if p.IsOnLayer(L):
            obst[L].append(p)
for t in ALL:
    for L in LAYERS:
        if t.IsOnLayer(L):
            obst[L].append(t)


def clear(L, a, c, code):
    s = pcbnew.SHAPE_SEGMENT(a, c, W)
    return not any(o.GetNetCode() != code and o.GetEffectiveShape(L).Collide(s, CL) for o in obst[L])


def enters_pads_straight(L, a, c, code):
    """A segment that touches a pad of its own net must run along the pad axes through its centre
    (layout_audit.py: pad_entry_oblique, pad_entry_off_center)."""
    s = pcbnew.SHAPE_SEGMENT(a, c, W)
    dx, dy = c.x - a.x, c.y - a.y
    ln = math.hypot(dx, dy)
    for p in PADS:
        if p.GetNetCode() != code or not p.IsOnLayer(L) or not p.GetEffectiveShape(L).Collide(s, 0):
            continue
        if not axis_ok(dx, dy, p.GetOrientationDegrees()):
            return False
        q = p.GetPosition()
        if abs((q.x - a.x) * dy - (q.y - a.y) * dx) / ln > TOL:   # centre off the segment's line
            return False
    return True


def axis_ok(dx, dy, rot=0.0):
    """Segment direction is 0/45/90 on the board (rot=0), or 0/90 relative to a pad at rot."""
    if rot is None:
        ax, ay = abs(dx), abs(dy)
        return ax < TOL or ay < TOL or abs(ax - ay) < TOL
    a = (math.degrees(math.atan2(dy, dx)) - rot) % 90
    return min(a, 90 - a) < 0.5


def paths(p0, q):
    dx, dy = q.x - p0.x, q.y - p0.y
    ax, ay = abs(dx), abs(dy)
    if ax < TOL or ay < TOL or abs(ax - ay) < TOL:
        return [[p0, q]]
    sx, sy = (1 if dx > 0 else -1), (1 if dy > 0 else -1)
    if ax > ay:   # 45 degrees first, then horizontal; or horizontal first, then 45
        return [[p0, pcbnew.VECTOR2I(p0.x + sx * ay, q.y), q], [p0, pcbnew.VECTOR2I(q.x - sx * ay, p0.y), q]]
    return [[p0, pcbnew.VECTOR2I(q.x, p0.y + sy * ax), q], [p0, pcbnew.VECTOR2I(p0.x, q.y - sy * ax), q]]


done_pos = set()
added, plan = [], []
left = list(todo)
todo_pos = {(v.GetPosition().x, v.GetPosition().y) for v in todo}
for rnd in range(5):                 # an anchored via becomes a target for its neighbours
    nxt = []
    for v in left:
        code, p0, hit = v.GetNetCode(), v.GetPosition(), None
        for L in LAYERS:
            if not v.IsOnLayer(L):
                continue
            cand = []
            for o in obst[L]:
                if o.GetNetCode() != code or o is v:
                    continue
                if o.GetClass() == 'PCB_VIA':
                    k = (o.GetPosition().x, o.GetPosition().y)
                    if k in todo_pos and k not in done_pos:
                        continue                 # not anchored itself (yet)
                    cand.append((o.GetPosition(), None))
                elif o.GetClass() == 'PAD':
                    cand.append((o.GetPosition(), o.GetOrientationDegrees()))
                else:
                    cand += [(o.GetStart(), None), (o.GetEnd(), None)]
            cand = [(math.hypot(q.x - p0.x, q.y - p0.y), q, rot) for q, rot in cand]
            cand = sorted([c for c in cand if FM(A.min) < c[0] < FM(A.max)], key=lambda c: c[0])
            for d, q, rot in cand[:20]:
                for path in paths(p0, q):
                    last = path[-2]
                    if rot is not None and not axis_ok(q.x - last.x, q.y - last.y, rot):
                        continue
                    segs = list(zip(path, path[1:]))
                    if any(math.hypot(c.x - a.x, c.y - a.y) < FM(0.15) for a, c in segs):
                        continue                 # a bend that close leaves a micro segment
                    if all(clear(L, a, c, code) and enters_pads_straight(L, a, c, code) for a, c in segs):
                        hit = (L, segs, d)
                        break
                if hit:
                    break
            if hit:
                break
        if not hit:
            nxt.append(v)
            continue
        L, segs, d = hit
        for a, c in segs:
            t = pcbnew.PCB_TRACK(b)
            t.SetStart(a)
            t.SetEnd(c)
            t.SetWidth(W)
            t.SetLayer(L)
            t.SetNet(v.GetNet())
            obst[L].append(t)
            added.append(t)
        done_pos.add((p0.x, p0.y))
        plan.append((v.GetNetname(), xy(p0), b.GetLayerName(L), len(segs), round(TM(int(d)), 2)))
    left = nxt
    if not left:
        break

print('power vias held by fill alone: %d of %d' % (len(todo), len(vias)))
for n, p, L, k, d in plan:
    print('  anchor %-12s via (%.3f, %.3f)  %s  %d segment(s), %.2f mm' % (n, p[0], p[1], L, k, d))
for v in left:
    p = xy(v.GetPosition())
    print('  LEFT   %-12s via (%.3f, %.3f)  no straight or one-bend path; route by hand or leave' % (v.GetNetname(), p[0], p[1]))
print('coordinates are KiCad board coordinates in mm (y down)')
if A.write:
    for t in added:
        b.Add(t)
    pcbnew.ZONE_FILLER(b).Fill(b.Zones())
    b.Save(A.board)
    print('saved %d track segments to %s' % (len(added), A.board))
else:
    print('dry run: nothing written (add --write)')
