# -*- coding: utf-8 -*-
"""Can a 3-axis mill reach every corner of this part? Reads a STEP file, changes nothing.

  <python with cadquery> cnc_check.py part.step [--max-depth-ratio 4] [--json out.json]

Reports: the file as the shop will read it (solids, valid, size, volume), sharp concave edges no straight tool can produce, and
every internal radius with its depth and depth / diameter ratio.

A sharp concave edge can be milled when the tool comes along one of its two faces' normals (the edge is then the floor corner of
a flat end mill) and the way out of the part is free in that direction. An edge where two walls meet has no such direction: it needs a
radius, a relief, or EDM. Only directions along X, Y, Z are tried: a part cut at another angle gives false alarms.
Not checked: tool length, holder clearance, clamping, threads, thin walls (fit_check.py wall), tolerances. The shop's own check decides.
Exit code 1 when an edge cannot be reached, the solid is invalid or the file holds more than one solid.
"""
import argparse
import collections
import json
import sys

import cadquery as cq
import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.ElSLib import ElSLib
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_IN
from OCP.TopExp import TopExp
from OCP.TopTools import TopTools_IndexedDataMapOfShapeListOfShape
from OCP.gp import gp_Pnt

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument('step')
ap.add_argument('--max-depth-ratio', type=float, default=4, help='mark internal radii deeper than this many tool diameters')
ap.add_argument('--json')
a = ap.parse_args()

solids = cq.importers.importStep(a.step).solids().vals()
if not solids:
    sys.exit('no solid in ' + a.step)
s = max(solids, key=lambda x: x.Volume())
b = s.BoundingBox()
print('%s: %d solid(s), valid %s, %.2f x %.2f x %.2f mm, %.1f cm3' % (a.step, len(solids), s.isValid(), b.xlen, b.ylen, b.zlen, s.Volume() / 1000))
lo, hi = np.array([b.xmin, b.ymin, b.zmin]) - .01, np.array([b.xmax, b.ymax, b.zmax]) + .01
cl = BRepClass3d_SolidClassifier(s.wrapped)


def inside(p):
    if (p < lo).any() or (p > hi).any():
        return False
    cl.Perform(gp_Pnt(*map(float, p)), 1e-4)
    return cl.State() == TopAbs_IN


def free(p, d):
    t = .1
    while True:
        q = p + d * t
        if (q < lo).any() or (q > hi).any():
            return True
        if inside(q):
            return False
        t += .5


m = TopTools_IndexedDataMapOfShapeListOfShape()
TopExp.MapShapesAndAncestors_s(s.wrapped, TopAbs_EDGE, TopAbs_FACE, m)
bad, sharp, ways, skipped = [], 0, collections.Counter(), 0
for i in range(1, m.Extent() + 1):
    L = list(m.FindFromIndex(i))
    if len(L) < 2 or L[0].IsSame(L[1]):
        continue
    e = cq.Edge(m.FindKey(i))
    try:
        p = e.positionAt(.5)
        n1, n2 = [np.array(cq.Face(x).normalAt(p).toTuple()) for x in L[:2]]
    except Exception:
        skipped += 1
        continue
    p = np.array(p.toTuple())
    if n1 @ n2 > .97 or not (inside(p + .03 * (n1 - .4 * n2)) and inside(p + .03 * (n2 - .4 * n1))):
        continue                                   # tangent, or convex
    sharp += 1
    q = p + .05 * (n1 + n2)
    way = next((d for d in sorted((n1, n2), key=lambda v: -abs(v[2])) if np.abs(d).max() > .999 and free(q, d)), None)
    if way is None:
        bad.append({'at': np.round(p, 1).tolist(), 'length': round(e.Length(), 1),
                    'normals': [np.round(n1, 1).tolist(), np.round(n2, 1).tolist()]})
    else:
        k = int(np.abs(way).argmax())
        ways[('+' if way[k] > 0 else '-') + 'xyz'[k]] += 1
print('sharp concave edges: %d; reached with the tool pointing out at %s; NOT reachable: %d%s' % (
    sharp, dict(ways), len(bad), '; %d edges skipped (no normal)' % skipped if skipped else ''))
for x in bad[:20]:
    print('   at %(at)s, %(length)s mm long, face normals %(normals)s' % x)

R = collections.defaultdict(list)
for f in s.Faces():
    if f.geomType() != 'CYLINDER':
        continue
    ad = BRepAdaptor_Surface(f.wrapped)
    c = ad.Cylinder()
    ax = np.array([getattr(c.Axis().Direction(), k)() for k in 'XYZ'])
    g = ElSLib.Value_s((ad.FirstUParameter() + ad.LastUParameter()) / 2, (ad.FirstVParameter() + ad.LastVParameter()) / 2, c)
    o = np.array([g.X(), g.Y(), g.Z()])
    v = o - np.array([getattr(c.Axis().Location(), k)() for k in 'XYZ'])
    v -= ax * (v @ ax)
    if not inside(o + .02 * v / np.linalg.norm(v)):
        continue                                   # outside corner
    full = ad.LastUParameter() - ad.FirstUParameter() > 6.2
    axis = 'xyz'[int(np.abs(ax).argmax())] if np.abs(ax).max() > .999 else 'tilted'
    R[('hole' if full else 'corner', axis, round(c.Radius(), 2))].append(abs(ad.LastVParameter() - ad.FirstVParameter()))
print('internal radii:')
rows = []
for (kind, axis, r), L in sorted(R.items()):
    ratio = max(L) / (2 * r)
    rows.append({'kind': kind, 'axis': axis, 'radius': r, 'count': len(L), 'depth': round(max(L), 2), 'ratio': round(ratio, 1)})
    print('   %-6s axis %-6s R %-6g x%-4d deepest %6.2f mm, %4.1f x diameter%s' % (
        kind, axis, r, len(L), max(L), ratio, '   <- deep for its size, ask the shop' if ratio > a.max_depth_ratio else ''))
if a.json:
    with open(a.json, 'w', encoding='utf-8') as fh:
        json.dump({'solids': len(solids), 'valid': s.isValid(), 'unreachable': bad, 'radii': rows}, fh, indent=1)
sys.exit(1 if bad or not s.isValid() or len(solids) > 1 else 0)
