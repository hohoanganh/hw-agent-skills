# -*- coding: utf-8 -*-
"""Which change cools the chip: quick comparison of heat paths on the real copper of the board.
Input: the JSON of pad_heat_export.py. Needs numpy, scipy, pillow. About 5 s per case.

  python pad_heat.py copper.json --power 1.5 [--h 10] [--case "heatsink: top=58"] [--case "posts: post=30"] ...
  python pad_heat.py --selftest

Always runs: the board as it is, the board without its vias under the chip, with the free via sites used, and a ceiling
(free sites used, the far side solid under the chip). The step from "as it is" to the ceiling is all that copper can still give.
A --case is "name: key=value; key=value":
  top=58                 thermal resistance from the pad through the top of the chip to the air of the box, K/W
  post=30                metal post at every screw hole, K/W each, to the air of the box
  far=x0,y0,x1,y1,h      something on the far side in that window, W/m2K added to the air there (gap pad: k / thickness;
                         negative takes away the radiation of bare metal: about -5)
  new=1                  with the free via sites used

Model: every copper layer is a sheet with its real copper, joined by the dielectric and the via barrels, heat enters over the exposed pad,
air takes it from both faces with one coefficient h (10 W/m2K: still air, convection and radiation). Steady state. It ranks changes; the absolute
temperature depends on h and on the power, and other hot parts are not in it. For a temperature use the 3D route of SKILL.md.
SIMULATED, NOT MEASURED.
"""
import argparse
import json
import math
import sys

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as sl
from PIL import Image, ImageDraw

KCU, KXY, KZ, PLATE, LEAD, SS = 385., .8, .3, 20e-6, .25e-3, 4


def rasters(D, g):
    nx, ny = max(2, round(D['w'] / g)), max(2, round(D['h'] / g))
    q = lambda p: (p[0] / g * SS, p[1] / g * SS)

    def poly(im, p):
        if len(p[0]) > 2:
            m = Image.new('L', im.size, 0)
            d = ImageDraw.Draw(m)
            d.polygon([q(a) for a in p[0]], fill=255)
            for hole in p[1]:
                if len(hole) > 2:
                    d.polygon([q(a) for a in hole], fill=0)
            im.paste(255, (0, 0), m)

    small = lambda im: np.asarray(im.resize((nx, ny), Image.BOX)) / 255.
    ims = [Image.new('L', (nx * SS, ny * SS), 0) for _ in D['layers']]
    for k, p in D['zones'] + D['pads']:
        poly(ims[k], p)
    for k, x0, y0, x1, y1, w in D['lines']:
        ImageDraw.Draw(ims[k]).line((*q((x0, y0)), *q((x1, y1))), fill=255, width=max(1, int(w / g * SS)))
    for x, y, dr, dm, t, bt, _ in D['barrels']:
        for k in range(t, bt + 1):
            r = max(dm, dr) / 2 / g * SS
            c = q((x, y))
            ImageDraw.Draw(ims[k]).ellipse((c[0] - r, c[1] - r, c[0] + r, c[1] + r), fill=255)
    brd = Image.new('L', ims[0].size, 0)
    for p in D['outline']:
        poly(brd, p)
    return [small(i) for i in ims], small(brd) > .5


def solve(D, M, brd, g, P, h, vias=True, new=False, solid=False, top=0., post=0., far=None, src=None):
    L, (ny, nx) = len(M), M[0].shape
    x, y = (np.arange(nx) + .5) * g, (np.arange(ny) + .5) * g
    X, Y = np.meshgrid(x, y)
    e = D['ep']
    EP = (X > e[0]) & (X < e[2]) & (Y > e[1]) & (Y < e[3])
    s, f = D['side'], (L - 1 if D['side'] == 0 else 0)
    M = [m.copy() for m in M]
    if solid:
        M[f][EP] = 1
    di = [t * 1e-3 for t in D['di_mm']]
    n = nx * ny
    idx = np.arange(L * n).reshape(L, ny, nx)
    I, J, V = [], [], []

    def con(a, b, c):
        a, b, c = np.ravel(a), np.ravel(b), np.ravel(c)
        I.extend((a, b)); J.extend((b, a)); V.extend((c, c))

    for k in range(L):
        tf = ((di[k - 1] if k else 0) + (di[k] if k < L - 1 else 0)) / 2
        G = KCU * D['cu_mm'][k] * 1e-3 * M[k] + KXY * tf
        if k == s:
            G = G + EP * KCU * LEAD                               # die paddle of the package spreads too
        G = np.where(brd, G, 1e-12)
        con(idx[k][:, 1:], idx[k][:, :-1], 2 * G[:, 1:] * G[:, :-1] / (G[:, 1:] + G[:, :-1]))
        con(idx[k][1:], idx[k][:-1], 2 * G[1:] * G[:-1] / (G[1:] + G[:-1]))
    a = (g * 1e-3) ** 2
    for k in range(L - 1):
        con(idx[k], idx[k + 1], np.where(brd, KZ * a / di[k], 1e-12))
    for bx, by, dr, _, t, bt, under in D['barrels'] + ([[*v[:2], v[2], 0, 0, L - 1, 1] for v in D['new_vias']] if new else []):
        if under and not vias:
            continue
        i, j = min(ny - 1, max(0, int(by / g))), min(nx - 1, max(0, int(bx / g)))
        for k in range(t, bt):
            con(idx[k][i, j], idx[k + 1][i, j], KCU * math.pi * dr * 1e-3 * PLATE / di[k])
    I, J, V = np.concatenate(I), np.concatenate(J), np.concatenate(V)
    K = sp.coo_matrix((-V, (I, J)), shape=(L * n, L * n)).tocsr()
    c = np.full(L * n, 1e-12)
    c[idx[0][brd]] += h * a
    c[idx[L - 1][brd]] += h * a
    if top:
        c[idx[s][EP]] += 1 / top / EP.sum()
    if post:
        if not D['posts']:
            sys.exit('post=: no plated screw hole found by the export')
        for px, py, pd in D['posts'].values():
            q = np.hypot(X - px, Y - py) < pd / 2
            c[idx[f][q]] += 1 / post / q.sum()
    if far:
        q = (X > far[0]) & (X < far[2]) & (Y > far[1]) & (Y < far[3])
        c[idx[f][q]] += max(far[4], -h) * a
    w = EP if src is None else src
    r = np.zeros(L * n)
    r[idx[s][w]] = P / w.sum()
    S = (K + sp.diags(-np.asarray(K.sum(1)).ravel() + c)).tocsr()
    T, bad = sl.cg(S, r, rtol=1e-8, maxiter=20000, M=sp.diags(1 / S.diagonal()))
    if bad:
        sys.exit('solver did not converge')
    out = float((c * T).sum())
    if abs(out - P) > .01 * P:
        sys.exit(f'energy balance off: {P} W in, {out:.3f} W out')
    return T.reshape(L, ny, nx), EP


def selftest():
    D = dict(ep=[0, 0, 40, 20], side=0, layers=['a', 'b'], cu_mm=[.035, .035], di_mm=[1.5], w=40, h=20, barrels=[], posts={}, new_vias=[])
    g, h, P = .5, 10., 1.
    one = [np.ones((40, 80))] * 2
    brd = np.ones((40, 80), bool)
    ok = True
    T, _ = solve(D, one, brd, g, P, h)                             # heated evenly: air film only, seen from the heated side
    mean = float((T[0].mean() + T[1].mean()) / 2)
    want = P / (2 * h * .04 * .02)
    print(f'even heating     {mean:7.2f} K, formula {want:7.2f} K'); ok &= abs(mean / want - 1) < .01
    D['ep'] = [-9, -9, -8, -8]                                     # no chip: a fin heated along its left edge
    src = np.zeros((40, 80), bool)
    src[:, 0] = True
    T, _ = solve(D, one, brd, g, P, h, src=src)
    kt = 2 * KCU * 35e-6 + KXY * 1.5e-3
    m = math.sqrt(2 * h / kt)
    x0, le = .25e-3, .04
    want = P / (kt * .02 * m * math.tanh(m * le)) * math.cosh(m * (le - x0)) / math.cosh(m * le)
    got = float((T[0][:, 0].mean() + T[1][:, 0].mean()) / 2)
    print(f'fin, heated edge {got:7.2f} K, formula {want:7.2f} K'); ok &= abs(got / want - 1) < .02
    got, want = float(T[0][:, -1].mean()), want / math.cosh(m * (le - x0)) * math.cosh(m * x0)
    print(f'fin, far end     {got:7.2f} K, formula {want:7.2f} K'); ok &= abs(got / want - 1) < .02
    print('PASS' if ok else 'FAIL')
    return 0 if ok else 1


def main():
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('json', nargs='?')
    ap.add_argument('--power', type=float, help='heat of the chip, W. Say where it comes from')
    ap.add_argument('--h', type=float, default=10., help='air on both faces, W/m2K')
    ap.add_argument('--grid', type=float, default=.2, help='cell, mm')
    ap.add_argument('--case', action='append', default=[])
    ap.add_argument('--selftest', action='store_true')
    A = ap.parse_args()
    if A.selftest:
        return selftest()
    if not A.json or not A.power:
        ap.error('give the JSON and --power, or --selftest')
    D = json.load(open(A.json, encoding='utf-8'))
    M, brd = rasters(D, A.grid)
    runs = [('as it is', {}), ('no vias under the chip', dict(vias=False)), (f"+{len(D['new_vias'])} vias at the free sites", dict(new=True)),
            ('ceiling: free sites + solid far side', dict(new=True, solid=True))]
    for c in A.case:
        name, _, rest = c.partition(':')
        kw = {}
        for item in filter(None, (t.strip() for t in rest.split(';'))):
            k, _, v = item.partition('=')
            if k not in ('top', 'post', 'far', 'new'):
                ap.error('unknown key in --case: ' + k)
            kw[k] = [float(t) for t in v.split(',')] if k == 'far' else bool(int(v)) if k == 'new' else float(v)
            if k == 'far' and len(kw[k]) != 5:
                ap.error('far= needs x0,y0,x1,y1,h')
        runs.append((name.strip(), kw))
    print(f"{D['ref']}: {A.power} W, air {A.h} W/m2K on both faces, cell {A.grid} mm. Simulated, not measured.")
    print(f"{'case':40} {'pad above air':>14} {'K/W':>7} {'change':>8}")
    base = None
    for name, kw in runs:
        T, EP = solve(D, M, brd, A.grid, A.power, A.h, **kw)
        t = float(T[D['side']][EP].mean())
        base = t if base is None else base
        print(f'{name:40} {t:12.1f} K {t / A.power:7.1f} {t - base:+7.1f} K')
    return 0


if __name__ == '__main__':
    sys.exit(main())
