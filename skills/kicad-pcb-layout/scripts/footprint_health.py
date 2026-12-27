# -*- coding: utf-8 -*-
"""Footprint defects that DRC does not report, on the board as it is. Read only.

  <KiCad python> footprint_health.py board.kicad_pcb [--json out.json] [--min-paste 0.4] [--big-pad 4] [--all]

no_courtyard      a part with pads and no courtyard on its side: DRC cannot see bodies on top of each other, and rules that use
                  intersectsCourtyard() never fire for it
no_paste          SMD pad with less than --min-paste of its area open in the stencil (pads above --big-pad mm2: 0.25). Typical
                  for Altium imports with a paste margin of -100 mm. Paste drawn as separate pads or shapes is counted
same_net_part     two-pin R / C / L / FB / D with both pads on one net: shorted, left over, or a Kelvin / feedback part whose sense
                  track and power track share a net name, so DRC cannot tell when they are joined at the wrong place
via_in_pad        open via inside a SMD pad below --big-pad mm2: solder wicks into the hole unless the fab fills and caps it
no_model          visible part without a 3D model, or the model file is missing: every clearance check on the STEP skips it

Test points, fiducials, holes, net ties and logos are left out; DNP and not-in-BOM parts are checked for a courtyard only. --all prints every item.
Exits 1 on no_courtyard, no_paste.
"""
import argparse
import collections
import json
import os
import re
import sys

import pcbnew
import wx
wx.LogNull()
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument('board')
ap.add_argument('--json')
ap.add_argument('--min-paste', type=float, default=0.4)
ap.add_argument('--big-pad', type=float, default=4.0, help='mm2: thermal pads, checked against 0.25 and not listed in via_in_pad')
ap.add_argument('--all', action='store_true')
a = ap.parse_args()

b = pcbnew.LoadBoard(a.board)
here = os.path.dirname(os.path.abspath(a.board))
SKIP = re.compile(r'^(TP|FID|H|MH|NT|LOGO|REF|G)\d*[*]*$')
ERR = 5000
F = collections.defaultdict(list)


def poly(item, layer):
    s = pcbnew.SHAPE_POLY_SET()
    item.TransformShapeToPolygon(s, layer, 0, ERR, pcbnew.ERROR_INSIDE)
    s.Simplify()
    return s


def model_path(fn):
    fn = fn.replace('${KIPRJMOD}', here)
    return re.sub(r'\$\{(\w+)\}', lambda m: os.environ.get(m[1], m[0]), fn)


vias = collections.defaultdict(list)
for t in b.GetTracks():
    if t.Type() == pcbnew.PCB_VIA_T:
        p = t.GetPosition()
        vias[(p.x // 1000000, p.y // 1000000)].append(t)

nparts = 0
for f in b.GetFootprints():
    ref, pads = f.GetReference(), list(f.Pads())
    if not pads or SKIP.match(ref):
        continue
    nparts += 1
    name = str(f.GetFPID().GetLibItemName())
    side = pcbnew.B_CrtYd if f.IsFlipped() else pcbnew.F_CrtYd
    if not any(g.GetLayer() == side for g in f.GraphicalItems()):
        F['no_courtyard'].append({'ref': ref, 'footprint': name})
    if f.IsDNP() or f.IsExcludedFromBOM():
        continue
    models = [m for m in f.Models() if m.m_Show]
    lost = [m.m_Filename for m in models if not m.m_Filename.startswith('kicad-embed://') and not os.path.exists(model_path(m.m_Filename))]
    if not models or lost:
        F['no_model'].append({'ref': ref, 'footprint': name, 'missing': lost})
    nets = {p.GetNumber(): p.GetNetname() for p in pads if p.GetNumber()}
    if re.match(r'(R|C|L|FB|D)\d', ref) and len(nets) == 2 and len(set(nets.values())) == 1 and list(nets.values())[0]:
        F['same_net_part'].append({'ref': ref, 'value': f.GetValue(), 'net': list(nets.values())[0]})
    paste = {}
    for l in (pcbnew.F_Paste, pcbnew.B_Paste):
        u = []
        for p in pads:
            if p.IsOnLayer(l):
                s = pcbnew.SHAPE_POLY_SET()
                m = p.GetSolderPasteMargin(l)
                sx, sy = p.GetSize().x + 2 * m.x, p.GetSize().y + 2 * m.y
                if sx <= 0 or sy <= 0:
                    continue
                k = min(1.0, sx / p.GetSize().x) * min(1.0, sy / p.GetSize().y)
                u.append((poly(p, l), k))
        for g in f.GraphicalItems():
            if g.IsOnLayer(l) and isinstance(g, pcbnew.PCB_SHAPE):
                u.append((poly(g, l), 1.0))
        paste[l] = [(s, k, s.BBox()) for s, k in u if s.OutlineCount()]
    low = []
    for p in pads:
        if p.GetAttribute() != pcbnew.PAD_ATTRIB_SMD:
            continue
        cu, pl = (pcbnew.F_Cu, pcbnew.F_Paste) if p.IsOnLayer(pcbnew.F_Cu) else (pcbnew.B_Cu, pcbnew.B_Paste)
        if not p.IsOnLayer(cu):
            continue
        s = poly(p, cu)
        area, box, got = s.Area(), s.BBox(), 0.0
        for q, k, bb in paste[pl]:
            if box.Intersects(bb):
                c = pcbnew.SHAPE_POLY_SET(q)
                c.BooleanIntersection(s)
                got += c.Area() * k
        ratio, mm2 = got / area if area else 1, area / 1e12
        if ratio < (0.25 if mm2 > a.big_pad else a.min_paste):
            low.append((p.GetNumber(), round(ratio, 2)))
        if mm2 <= a.big_pad:
            for x in range(box.GetLeft() // 1000000, box.GetRight() // 1000000 + 1):
                for y in range(box.GetTop() // 1000000, box.GetBottom() // 1000000 + 1):
                    for v in vias.get((x, y), ()):
                        if v.IsOnLayer(cu) and p.HitTest(v.GetPosition()):
                            F['via_in_pad'].append({'ref': ref, 'pad': p.GetNumber(), 'drill': v.GetDrillValue() / 1e6})
    if low:
        F['no_paste'].append({'ref': ref, 'footprint': name, 'pads': len(low), 'of': len(pads), 'first': low[:4]})

print('%s: %d parts checked' % (os.path.basename(a.board), nparts))
for k in ('no_courtyard', 'no_paste', 'same_net_part', 'via_in_pad', 'no_model'):
    v = F[k]
    print('%-14s %d' % (k, len(v)))
    if k == 'via_in_pad' and not a.all:
        c = collections.Counter(x['ref'] for x in v)
        print('   ' + ', '.join('%s %d' % x for x in c.most_common(12)) if c else '', end='\n' if c else '')
        continue
    for x in v if a.all else v[:15]:
        print('   ' + ', '.join('%s=%s' % (i, j) for i, j in x.items()))
    if len(v) > 15 and not a.all:
        print('   ... %d more (--all)' % (len(v) - 15))
if a.json:
    with open(a.json, 'w', encoding='utf-8') as fh:
        json.dump(F, fh, indent=1)
sys.exit(1 if F['no_courtyard'] or F['no_paste'] else 0)
