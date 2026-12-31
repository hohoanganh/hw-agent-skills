# -*- coding: utf-8 -*-
"""How tidy is the copper of the supply rails: pieces per layer, zones that should be one, vias that do nothing or sit too close.
Read only. DRC reports none of this: every case below passes with 0 violations and 0 unconnected items.

  <KiCad python> power_copper.py board.kicad_pcb [--nets +3V3,+1V8] [--gap 0.10] [--all] [--json out.json]

Per rail (default: every net that has a filled zone, ground excepted):
  pieces      separate pieces of copper on each layer (zones, tracks and pads together). A rail in many pieces on one layer
              leans on vias and other layers to stay in one net. Pads alone are not counted
  touching    zones of the same net on the same layer whose fills touch or overlap: draw them as one outline
  one-layer   vias that meet copper of their net on one layer only: they carry nothing (heat vias and test points excepted)
  no anchor   vias held by zone fill alone, with no track or pad of the net on any layer. When the fill is redone from a script
              KiCad can give such a via the net of another zone; a short track to a pad of its own net prevents it
Whole board:
  close vias  pairs of vias with less than --gap mm of copper-to-copper distance between their rings (same net and different nets)

Fills are read from the file: run it on a copy refilled by `kicad-cli pcb drc --refill-zones --save-board`.
The counts are for comparing two versions of a board and for finding the places to look at. A flagged via is a question, not an error.
"""
import argparse
import collections
import json
import math
import re
import sys

import pcbnew

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument('board')
ap.add_argument('--nets', default='', help='comma list, full or short net names')
ap.add_argument('--gap', type=float, default=0.10, help='ring to ring distance that counts as close, mm (default 0.10)')
ap.add_argument('--all', action='store_true', help='list every piece, not only the counts')
ap.add_argument('--json')
A = ap.parse_args()

b = pcbnew.LoadBoard(A.board)
mm = pcbnew.ToMM
SHORT = lambda n: n.replace('{slash}', '/').split('/')[-1]
GND = re.compile(r'^(GND|AGND|DGND|PGND|VSS|EARTH|CHS)', re.I)
CU = [l for l in b.GetEnabledLayers().CuStack()]
box = b.GetBoardEdgesBoundingBox()
pos = lambda p: (round(mm(p.x - box.GetLeft()), 2), round(mm(p.y - box.GetTop()), 2))      # from the top left of the board

fills = collections.defaultdict(list)          # (net, layer) -> [(zone, poly)]
for z in b.Zones():
    if z.GetIsRuleArea() or not z.GetNetname() or z.IsTeardropArea():   # KiCad stores teardrops as zones: not a current-carrying area
        continue
    for l in z.GetLayerSet().CuStack():
        if z.HasFilledPolysForLayer(l):
            p = z.GetFilledPolysList(l)
            if p.OutlineCount():
                fills[(z.GetNetname(), l)].append((z, p))
vias = [t for t in b.GetTracks() if t.Type() == pcbnew.PCB_VIA_T]
tracks = [t for t in b.GetTracks() if t.Type() != pcbnew.PCB_VIA_T]
pads = [p for f in b.GetFootprints() for p in f.Pads() if p.GetNetname()]

zoned = sorted({n for n, _ in fills})
if A.nets:
    want = [x.strip() for x in A.nets.split(',') if x.strip()]
    known = {t.GetNetname() for t in b.GetTracks()} | {p.GetNetname() for p in pads}
    nets = [n for n in sorted(known) if n in want or SHORT(n) in want]
    miss = [w for w in want if w not in nets and w not in [SHORT(n) for n in nets]]
    if miss:
        sys.exit('no such net: ' + ', '.join(miss))
else:
    nets = [n for n in zoned if not GND.match(SHORT(n))]
if not zoned:
    print('WARNING: no filled zone in this file. Refill the zones of the copy first.')

ERR = pcbnew.FromMM(0.005)


def poly_of(item, layer):
    s = pcbnew.SHAPE_POLY_SET()
    item.TransformShapeToPolygon(s, layer, 0, ERR, pcbnew.ERROR_INSIDE)
    return s


def via_width(v):
    return v.GetWidth(v.TopLayer())


out = {'board': A.board, 'rails': {}, 'close_vias': []}
print('%-14s %-34s %8s %9s %9s %5s' % ('rail', 'pieces per layer', 'touching', 'one-layer', 'no anchor', 'vias'))
detail = []
for n in nets:
    nt = [t for t in tracks if t.GetNetname() == n]
    np_ = [p for p in pads if p.GetNetname() == n]
    nv = [v for v in vias if v.GetNetname() == n]
    pieces, touching = {}, []
    for l in CU:
        zs = fills.get((n, l), [])
        u = pcbnew.SHAPE_POLY_SET()
        for _, p in zs:
            u.BooleanAdd(p)
        lt = [t for t in nt if t.GetLayer() == l]
        for t in lt:
            u.BooleanAdd(poly_of(t, l))
        if u.OutlineCount():                    # pads join pieces, but a pad alone is not a piece
            base = u.OutlineCount()
            for p in np_:
                if p.IsOnLayer(l):
                    u.BooleanAdd(poly_of(p, l))
            u.Simplify()
            alone = 0
            body = []
            for i in range(u.OutlineCount()):
                o = pcbnew.SHAPE_POLY_SET(u.COutline(i))
                c = [q for q in [v.GetPosition() for v in nv] if o.Contains(q, -1, ERR)]
                has = any(o.Contains(t.GetStart(), -1, ERR) for t in lt) or any(
                    o.Collide(p.COutline(k), 0) for _, p in zs for k in range(p.OutlineCount()))
                if not has:
                    alone += 1
                    continue
                refs = sorted({'%s.%s' % (p.GetParentFootprint().GetReference(), p.GetNumber()) for p in np_
                               if p.IsOnLayer(l) and o.Contains(p.GetPosition(), -1, ERR)})
                body.append({'mm2': round(o.Area() / 1e12, 2), 'at': pos(o.BBox().GetCenter()), 'vias': len(c), 'pads': refs})
            pieces[b.GetLayerName(l)] = sorted(body, key=lambda r: -r['mm2'])
        for i, (za, pa) in enumerate(zs):
            for zb, pb in zs[i + 1:]:
                x = pcbnew.SHAPE_POLY_SET(pa)
                x.Inflate(ERR, pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, ERR)
                x.BooleanIntersection(pb)
                if x.OutlineCount():
                    touching.append((b.GetLayerName(l), pos(x.BBox().GetCenter())))
    one, loose = [], []
    for v in nv:
        c, r = v.GetPosition(), via_width(v) / 2
        on, anchor = set(), False
        for l in CU:
            if not v.IsOnLayer(l):
                continue
            if any(p.Contains(c, -1, int(r)) for _, p in fills.get((n, l), [])):
                on.add(l)
            if any(t.GetLayer() == l and t.HitTest(c, int(r)) for t in nt) or any(p.IsOnLayer(l) and p.HitTest(c) for p in np_):
                on.add(l)
                anchor = True
        if len(on) < 2:
            one.append(pos(c))
        if not anchor:
            loose.append(pos(c))
    s = '  '.join('%s %d' % (k, len(v)) for k, v in pieces.items())
    print('%-14s %-34s %8d %9d %9d %5d' % (SHORT(n)[:14], s, len(touching), len(one), len(loose), len(nv)))
    out['rails'][n] = {'pieces': pieces, 'touching': touching, 'one_layer_vias': one, 'no_anchor_vias': loose, 'vias': len(nv)}
    if one:
        detail.append('%s one-layer vias at %s' % (SHORT(n), one))
    if loose:
        detail.append('%s vias held by fill only at %s' % (SHORT(n), loose))
    if touching:
        detail.append('%s touching zones at %s' % (SHORT(n), touching))
    if A.all:
        for k, v in pieces.items():
            for r in v:
                detail.append('%s %s piece %.2f mm2 at %s, %d vias, pads %s' % (SHORT(n), k, r['mm2'], r['at'], r['vias'], ' '.join(r['pads']) or '-'))

power = set(nets)
cnt = collections.Counter()
for i, v in enumerate(vias):
    for w in vias[i + 1:]:
        d = v.GetPosition() - w.GetPosition()
        g = mm(math.hypot(d.x, d.y) - (via_width(v) + via_width(w)) / 2)
        if g < A.gap:
            nv, nw = v.GetNetname(), w.GetNetname()
            kind = 'different nets' if nv != nw else 'same rail' if nv in power else 'ground' if GND.match(SHORT(nv)) else 'same signal'
            cnt[kind] += 1
            out['close_vias'].append({'kind': kind, 'gap': round(g, 3), 'net': SHORT(nv), 'other': SHORT(nw), 'at': pos(v.GetPosition())})
print('\nvia pairs with rings closer than %.2f mm: %s' % (A.gap, ', '.join('%s %d' % k for k in sorted(cnt.items())) or 'none'))
for r in sorted(out['close_vias'], key=lambda r: r['gap']):
    if r['kind'] in ('same rail', 'different nets') or A.all:
        detail.append('%.3f mm %s %s / %s at %s' % (r['gap'], r['kind'], r['net'], r['other'], r['at']))
print('positions are mm from the top left corner of the board outline, y down; add the outline\'s top left '
      '(%.2f, %.2f) for KiCad coordinates. anchor_power_vias.py adds tracks to vias held by fill only'
      % (mm(box.GetLeft()), mm(box.GetTop())))
print('\n'.join(detail))
if A.json:
    with open(A.json, 'w', encoding='utf-8') as f:
        json.dump(out, f, indent=1)
