"""DC drop and AC impedance of power rails, on the real copper exported by pdn_export.py.

    python pdn_sim.py config.json [--rail NAME ...] [--out DIR] [--jobs N]

Needs numpy, scipy, Pillow, matplotlib. Config format: references/config_example.json, method and limits:
references/method.md. Writes results.json, pdn_<rail>.png (|Z| and load step) and dc_<rail>.png into --out.
"""
import argparse
import concurrent.futures as cf
import json
import math
import os
import re
import sys

for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_v, "1")
import numpy as np
import scipy.sparse as sp
import scipy.sparse.csgraph as cg
import scipy.sparse.linalg as sl
from PIL import Image, ImageDraw
from scipy import ndimage as ndi

MU = 4e-7 * math.pi
RHO = 1.72e-8 * 1.1          # copper at about 45 C
PLATING = 20e-6              # via wall, m
FREQ = np.unique(np.r_[np.logspace(3, 5, 7), np.logspace(5, 6, 11), np.logspace(6, 7.5, 45), np.logspace(7.5, 8.5, 9)])

# Effective capacitance (uF) against DC bias (V). TYPICAL X5R CURVES, ESTIMATED: replace with the curve of the real
# part through "cap_models" in the config. (points, ESR ohm, ESL nH)
CAPS = {
    "22uF/0402": ([(0, 19), (.8, 17), (1.35, 14), (1.8, 11.5), (3.3, 6)], .005, .30),
    "10uF/0402": ([(0, 9), (.83, 8.6), (1.36, 7.6), (1.8, 6.6), (3.3, 3.6), (5.1, 2.0)], .005, .30),
    "4.7uF/0402": ([(0, 4.5), (.83, 4.3), (1.36, 4), (1.8, 3.6), (3.3, 2.3), (5.1, 1.5)], .005, .30),
    "10uF/0603": ([(0, 9.5), (1.8, 8.5), (3.3, 6.5), (5.1, 4.6)], .004, .40),
    "2.2uF/0201": ([(0, 2), (.83, 1.6), (1.36, 1.3), (1.8, 1.05), (3.3, .5)], .008, .20),
    "1uF/0402": ([(0, .95), (2.8, .8), (5, .6)], .008, .30),
    "1uF/0201": ([(0, .9), (.83, .75), (1.36, .65), (1.8, .55), (3.3, .3)], .01, .20),
    "100nF/0402": ([(0, .1), (5, .085)], .02, .30),
    "100nF/0201": ([(0, .095), (.83, .092), (1.8, .085), (3.3, .065), (5.1, .048)], .03, .20),
}
SIZE = {"0201": (.02, .20), "0402": (.01, .30), "0603": (.006, .40), "0805": (.005, .50), "1206": (.005, .70)}


def cap_key(value, footprint):
    v = re.search(r"([\d.]+)\s*([pnuµμ])", value.lower())
    s = re.search(r"(0201|0402|0603|0805|1206|1210)", footprint)
    if not v:
        return None, None
    uf = float(v[1]) * {"p": 1e-6, "n": 1e-3}.get(v[2], 1)
    txt = "%guF" % uf if uf >= 1 else "%gnF" % (uf * 1e3)
    return txt + "/" + (s[1] if s else "?"), uf


def width(cov, h, up=4):
    """Local copper width in mm: diameter of the largest disc inside the copper that covers the cell."""
    out = np.zeros_like(cov)
    for l in range(len(cov)):
        m = cov[l] > .1
        if not m.any():
            continue
        ys, xs = np.where(m)
        y0, y1, x0, x1 = max(ys.min() - 1, 0), ys.max() + 2, max(xs.min() - 1, 0), xs.max() + 2
        k = np.pad(np.kron(m[y0:y1, x0:x1], np.ones((up, up), bool)), 1)
        d = ndi.distance_transform_edt(k).astype(np.float32)
        w = np.where(k, h, 0.)
        for r in (4, 6, 8, 12, 16, 24, 32, 48, 80, 130):
            c = d >= r - .01
            if not c.any():
                break
            w[(ndi.distance_transform_edt(~c) < r) & k] = 2 * r * h / up
        w = w[1:-1, 1:-1]
        w = w.reshape(w.shape[0] // up, up, -1, up).mean((1, 3))
        sel = m[y0:y1, x0:x1]
        out[l][y0:y1, x0:x1][sel] = w[sel]
    return out


def sheet_l(w, hh):
    """Sheet inductance / mu0 (mm) of a strip of width w over a plane at hh (Hammerstad / Wheeler)."""
    w = np.maximum(w, .05)
    u = w / hh
    return w * np.where(u <= 1, np.log(8 / u + u / 4) / (2 * math.pi), 1 / (u + 1.393 + .667 * np.log(u + 1.444)))


def fill(A, p):
    """Set the cells of A whose centre lies inside polygon p (even-odd), scanline by scanline."""
    q = np.roll(p, -1, 0)
    y0, y1 = np.minimum(p[:, 1], q[:, 1]), np.maximum(p[:, 1], q[:, 1])
    for r in range(max(0, int(y0.min())), min(len(A), int(y1.max()) + 1)):
        y = r + .5
        k = (y0 <= y) & (y < y1)
        if k.any():
            x = np.sort(p[k, 0] + (y - p[k, 1]) * (q[k, 0] - p[k, 0]) / (q[k, 1] - p[k, 1]))
            for a, b in zip(x[::2], x[1::2]):
                A[r, max(0, math.ceil(a - .5)):max(0, math.ceil(b - .5))] = True


def capsule(A, x, y, a, b, r):
    """Set the cells within r of the segment (x, y) - (a, b)."""
    j0, j1 = max(0, int(min(y, b) - r)), min(A.shape[0], int(max(y, b) + r) + 2)
    i0, i1 = max(0, int(min(x, a) - r)), min(A.shape[1], int(max(x, a) + r) + 2)
    if j1 <= j0 or i1 <= i0:
        return
    gy, gx = np.mgrid[j0:j1, i0:i1] + .5
    L = (a - x) ** 2 + (b - y) ** 2
    t = np.clip(((gx - x) * (a - x) + (gy - y) * (b - y)) / L, 0, 1) if L else 0
    A[j0:j1, i0:i1] |= np.hypot(gx - x - t * (a - x), gy - y - t * (b - y)) <= r


class Rail:
    def __init__(self, board, nets, gnd="GND", h=.1):
        self.b, self.nets, self.h = board, nets, h
        self.T = [s[2] * 1e-3 for s in board["stack"]]
        self.Z = [s[1] for s in board["stack"]]
        self.nl = len(self.T)
        self.nx, self.ny = (int(math.ceil((s + .4) / h)) for s in board["size"])
        g_net = board["nets"][gnd]
        g = self.raster(g_net) > .5
        self.gv = np.array([v[:2] for v in g_net["via"]] + [p[3] for p in g_net["pad"] if p[4] and p[1] == 0] or [[1e3, 1e3]])
        self.gpad = {}
        for p in g_net["pad"]:
            self.gpad.setdefault(p[0].split(".")[0], p)
        inv = np.zeros(g.shape)
        for l in range(self.nl):                       # distance to the nearest ground copper above and below, in parallel
            for rng in (range(l - 1, -1, -1), range(l + 1, self.nl)):
                done = np.zeros(g.shape[1:], bool)
                for k in rng:
                    m = g[k] & ~done
                    inv[l][m] += 1 / abs(self.Z[k] - self.Z[l])
                    done |= m
        self.heff = 1 / np.maximum(inv, 1 / 3.)
        self.idx, self.sheet, self.short, self.via = [], [], [], []
        n = 0
        yy, xx = np.mgrid[:self.ny, :self.nx]
        xx, yy = (xx + .5) * h, (yy + .5) * h
        for name in nets:
            o = board["nets"][name]
            cov = self.raster(o)
            m = cov > .1
            I = -np.ones(cov.shape, int)
            I[m] = n + np.arange(m.sum())
            n += int(m.sum())
            self.idx.append(I)
            hl = np.where(m, sheet_l(np.maximum(width(cov, h), h), self.heff), 0)
            for l in range(self.nl):
                for a, b in ((np.s_[:, :-1], np.s_[:, 1:]), (np.s_[:-1], np.s_[1:])):
                    ia, ib = I[l][a], I[l][b]
                    k = (ia >= 0) & (ib >= 0)
                    self.sheet.append((ia[k], ib[k], np.minimum(cov[l][a], cov[l][b])[k], (hl[l][a][k] + hl[l][b][k]) / 2e3, l))
            holes = [(v[0], v[1], v[3]) for v in o["via"]] + [(p[3][0], p[3][1], p[4]) for p in o["pad"] if p[4] and p[1] == 0]
            for x, y, d in holes:
                m = np.hypot(xx - x, yy - y) <= max(d / 2, .9 * h)
                nodes = [(l, I[l][m & (I[l] >= 0)]) for l in range(self.nl)]
                nodes = [z for z in nodes if len(z[1])]
                for _, k in nodes:
                    self.tie(k)
                ret = float(np.clip(np.hypot(*(self.gv - [x, y]).T).min(), .45, 3))
                for (l1, a), (l2, b) in zip(nodes, nodes[1:]):
                    ln = (self.Z[l2] - self.Z[l1]) * 1e-3
                    self.via.append((a[0], b[0], RHO * ln / (math.pi * d * 1e-3 * PLATING),
                                     MU / 2 / math.pi * ln * math.log(ret / (d / 2)), x, y, l1, l2))
        self.n = n

    def raster(self, o):
        """Copper coverage 0..1 per cell and layer, sampled at 4 x 4 cell-centred points (exact point-in-shape test:
        image libraries round shapes outward, which makes a 0.2 mm track 11 % too wide)."""
        s = 4
        u = self.h / s
        out = []
        for l in range(self.nl):
            A = np.zeros((self.ny * s, self.nx * s), bool)
            for L, p in [(p[0], p[1]) for p in o["poly"]] + [(p[1], p[2]) for p in o["pad"]]:
                if L == l and len(p) > 2:
                    fill(A, np.array(p) / u)
            for L, x, y, a, b, w in o["trk"]:
                if L == l:
                    capsule(A, x / u, y / u, a / u, b / u, w / 2 / u)
            for v in o["via"]:
                capsule(A, v[0] / u, v[1] / u, v[0] / u, v[1] / u, v[2] / 2 / u)
            out.append(A.reshape(self.ny, s, self.nx, s).mean((1, 3)))
        return np.array(out)

    def tie(self, k):
        self.short += [(k[0], j) for j in k[1:]]

    def pad(self, ref):
        out = []
        for name, I in zip(self.nets, self.idx):
            for r, l, p, c, t in self.b["nets"][name]["pad"]:
                if r == ref:
                    im = Image.new("1", (self.nx, self.ny))
                    ImageDraw.Draw(im).polygon([(v[0] / self.h, v[1] / self.h) for v in p], fill=1)
                    out.append(I[l][np.array(im) & (I[l] >= 0)])
        if not out or not len(np.concatenate(out)):
            sys.exit("pad %s is not on net(s) %s" % (ref, ", ".join(self.nets)))
        return np.concatenate(out)

    def l_gnd(self, ref):
        """Inductance (H) from the ground pad of a part to the nearest ground plane: pour spreading plus up to 4 vias."""
        _, l, p, c, t = self.gpad[ref]
        inner = [k for k in range(1, self.nl - 1)] or [self.nl - 1 - l]
        plane = min(inner, key=lambda k: abs(self.Z[k] - self.Z[l]))
        ln = abs(self.Z[plane] - self.Z[l]) * 1e-3
        dist = np.sort(np.hypot(*(self.gv - c).T))[:4]
        lv = MU / 2 / math.pi * ln * math.log(1.0 / .1)
        return 1 / sum(1 / (lv + MU * .124e-3 * max(0, x - .3) / .8) for x in dist)

    def connect(self, links):
        e = [x[:2] for x in self.sheet]
        a = np.concatenate([x[0] for x in e] + [[p for p, _ in self.short], [v[0] for v in self.via], [l[0][0] for l in links]]).astype(int)
        b = np.concatenate([x[1] for x in e] + [[p for _, p in self.short], [v[1] for v in self.via], [l[1][0] for l in links]]).astype(int)
        self.lab = cg.connected_components(sp.coo_matrix((np.ones(len(a)), (a, b)), shape=(self.n, self.n)), directed=False)[1]

    def matrix(self, w, links, ret):
        R, C, Y = [], [], []

        def add(a, b, y):
            R.append(np.r_[a, b, a, b])
            C.append(np.r_[b, a, a, b])
            Y.append(np.r_[-y, -y, y, y])
        skin = math.sqrt(2 * RHO / (w * MU)) if w else 1
        for a, b, wd, hl, l in self.sheet:
            add(a, b, wd / (ret * RHO / min(self.T[l], skin) + 1j * w * MU * hl))
        if self.short:
            a, b = np.array(self.short).T
            add(a, b, np.full(len(a), 1e6 + 0j))
        for v in self.via:
            add([v[0]], [v[1]], np.array([1 / (v[2] + 1j * w * v[3])]))
        for a, b, r, L in links:
            add([a[0]], [b[0]], np.array([1 / (r + 1j * w * L)]))
        return sp.csc_matrix((np.concatenate(Y), (np.concatenate(R), np.concatenate(C))), shape=(self.n, self.n))

    def ac(self, f, caps, vrm, links, obs):
        """Self impedance at each observation group (all pads of the group driven together). Ground return resistance
        is taken equal to the rail's (ret=2): on the safe side when the ground plane is solid."""
        w = 2 * math.pi * f
        diag = np.zeros(self.n, complex)
        for k, c, esr, esl, lg in caps:
            diag[k[0]] += 1 / (esr + 1j * w * (esl + lg) + 1 / (1j * w * c))
        node, y = vrm
        diag[node[0]] += y(w)
        keep = np.flatnonzero(self.lab == self.lab[node[0]])
        inv = -np.ones(self.n, int)
        inv[keep] = np.arange(len(keep))
        M = (self.matrix(w, links, 2) + sp.diags(diag)).tocsc()[keep][:, keep]
        B = np.zeros((len(keep), len(obs)), complex)
        for j, o in enumerate(obs):
            for p in o:
                B[inv[p], j] = 1 / len(o) / len(p)
        V = sl.splu(M, permc_spec="MMD_AT_PLUS_A", options=dict(SymmetricMode=True), diag_pivot_thresh=.1).solve(B)
        return [np.mean([V[inv[p], j].mean() for p in o]) for j, o in enumerate(obs)]

    def dc(self, src, links, loads):
        """loads: [(nodes, ampere)]. Rail copper only. Returns node voltages (V, 0 at the source)."""
        keep = np.flatnonzero(self.lab == self.lab[src[0]])
        inv = -np.ones(self.n, int)
        inv[keep] = np.arange(len(keep))
        diag = np.zeros(self.n)
        diag[src] = 1e6
        M = (self.matrix(0, links, 1).real + sp.diags(diag)).tocsc()[keep][:, keep]
        i = np.zeros(self.n)
        for k, amp in loads:
            i[k] -= amp / len(k)
        V = np.full(self.n, np.nan)
        V[keep] = sl.spsolve(M, i[keep])
        return V


def step(F, Z, tr, t):
    """Droop (V) after a 1 A load step with rise time tr, from Re Z(f)."""
    f = np.logspace(2, np.log10(F[-1]), 60000)
    R = np.interp(np.log(f), np.log(F), Z.real)
    R = np.where(f < F[0], Z.real[0] * (f / F[0]) ** 2, R)
    w = 2 * math.pi * f
    g = R * np.sinc(f * tr) / w * np.gradient(w)
    return np.array([2 / math.pi * np.sum(g * np.sin(w * x)) for x in t])


TIME = np.r_[np.linspace(2e-9, 4e-7, 120), np.linspace(4.1e-7, 2e-5, 260)]


def vrm_y(c, ctot):
    """Output admittance of the regulator. buck: 1/rg up to its bandwidth with an integrator below fc/4.
    rg = droop per ampere just after a load step (read it from the load-transient plot, scale by Vref/Vout)."""
    rg = c["rg_mohm"] * 1e-3
    if c.get("type", "buck") == "ldo":
        return (lambda w: 1 / (rg + 1j * w * c.get("l_uH", .24) * 1e-6)), None
    wz = 1 / (rg * ctot) / 4
    wp = 2 * math.pi * c.get("fsw_MHz", 1.5) * 1e6 / 2
    return (lambda w: (1 / rg) * (1 + wz / (1j * w)) / (1 + 1j * w / wp)), 1 / (rg * ctot) / 2 / math.pi


def setup(cfg, name, case):
    board = json.load(open(cfg["_copper"]))
    r = cfg["rails"][name]
    R = Rail(board, r["nets"], cfg.get("gnd", "GND"), cfg.get("grid_mm", .1))
    models = {k: (v["c_uF"], v["esr"], v["esl_nH"]) for k, v in cfg.get("cap_models", {}).items()}
    models = {**CAPS, **models}
    swap, caps, info, warn = case.get("swap", {}), [], [], []
    for net in r["nets"]:
        for p in board["nets"][net]["pad"]:
            ref = p[0].split(".")[0]
            part = board["parts"][ref]
            if not re.match(r"C\d", ref) or ref not in R.gpad or part["dnp"] or ref in case.get("drop", []):
                continue
            key, uf = cap_key(*(swap[ref].split("/") if ref in swap else (part["value"], part["footprint"])))
            if key is None:
                warn.append("%s: value %r not understood, left out" % (ref, part["value"]))
                continue
            if key in models:
                pts, esr, esl = models[key]
                c = float(np.interp(r["vset"], *zip(*pts)))
            else:
                esr, esl = SIZE.get(key.split("/")[1], (.01, .5))
                c = uf * .6
                warn.append("%s: no bias curve for %s, 60 %% of nominal used" % (ref, key))
            k = R.pad(p[0])
            R.tie(k)
            lg = R.l_gnd(ref)
            caps.append((k, c * 1e-6 * case.get("c_scale", 1), esr, esl * 1e-9, lg))
            info.append([ref, key, round(c, 3), round(lg * 1e9, 3)])
    links = []
    for a, b, mohm, nh in r.get("links", []):
        ka, kb = R.pad(a), R.pad(b)
        R.tie(ka)
        R.tie(kb)
        links.append((ka, kb, mohm * 1e-3, nh * 1e-9))
    src = R.pad(r["vrm"]["pad"])
    R.tie(src)
    R.connect(links)
    v = dict(r["vrm"])
    v["rg_mohm"] = v["rg_mohm"] * case.get("rg_scale", 1)
    y, fc = vrm_y(v, sum(c[1] for c in caps))
    obs = [[R.pad(p) for p in l["pins"]] for l in r["loads"].values()]
    for l, o in zip(r["loads"], obs):
        if any((R.lab[p] != R.lab[src[0]]).any() for p in o):
            sys.exit("rail %s: load %r is not connected to %s" % (name, l, r["vrm"]["pad"]))
    return R, caps, (src, y), links, obs, info, warn, fc


def job(args):
    cfg, name, case, part, parts = args
    R, caps, vrm, links, obs, info, warn, fc = setup(cfg, name, case)
    z = [R.ac(f, caps, vrm, links, obs) for f in FREQ[part::parts]]
    return part, np.array(z), info, warn, fc


def dc_job(args):
    cfg, name, png = args
    r = cfg["rails"][name]
    R, _, (src, _), links, obs, *_ = setup(cfg, name, {})
    loads, pins = [], []
    for l, o in zip(r["loads"].values(), obs):
        for ref, k in zip(l["pins"], o):
            loads.append((k, l.get("i_dc", 0) / len(o)))
            pins.append((ref, k))
    V = R.dc(src, links, loads)
    drop = {ref: round(-1e3 * float(np.nanmean(V[k])), 2) for ref, k in pins}
    via = sorted(((abs(V[a] - V[b]) / rr, x, y, l1 + 1, l2 + 1) for a, b, rr, _, x, y, l1, l2 in R.via if V[a] == V[a]), reverse=True)[:5]
    dens, maps = [], []
    for net, I in zip(R.nets, R.idx):
        for l in range(R.nl):
            v = np.where(I[l] >= 0, V[I[l]], np.nan)
            jx = np.nan_to_num(np.abs(np.diff(v, axis=1)))[:-1]
            jy = np.nan_to_num(np.abs(np.diff(v, axis=0)))[:, :-1]
            J = np.hypot(jx, jy) * R.T[l] / RHO / (R.h * 1e-3) * 1e-3       # A per mm of width
            k = max(3, 2 * round(.15 / R.h) + 1)              # mean over about 0.3 mm: single cells at corners depend on the grid
            on = (I[l][:-1, :-1] >= 0).astype(float)
            J = np.where(on > 0, ndi.uniform_filter(J, k) / np.maximum(ndi.uniform_filter(on, k), .1), 0)
            maps.append((net, l, v, J))
            jj = J.copy()
            for _ in range(2):
                y, x = np.unravel_index(jj.argmax(), jj.shape)
                if jj[y, x] > 0:
                    dens.append((round(float(jj[y, x]), 2), "L%d" % (l + 1), round(float(x * R.h), 2), round(float(y * R.h), 2)))
                k = int(1.2 / R.h)
                jj[max(0, y - k):y + k, max(0, x - k):x + k] = 0
    if png:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(2, R.nl, figsize=(3.4 * R.nl, 6.6), squeeze=False, layout="constrained")
        top = max(drop.values()) or 1
        ext = [0, R.nx * R.h, 0, R.ny * R.h]
        jm = max((d[0] for d in dens), default=1)
        for l in range(R.nl):
            vv = np.full((R.ny, R.nx), np.nan)
            jj = np.zeros((R.ny, R.nx))
            for net, k, v, J in maps:
                if k == l:
                    vv = np.where(np.isnan(v), vv, -1e3 * v)
                    jj[:-1, :-1] = np.maximum(jj[:-1, :-1], J)
            jj = np.where(np.isnan(vv), np.nan, jj)
            a = ax[0][l].imshow(vv, origin="lower", extent=ext, cmap="viridis", vmin=0, vmax=top)
            b = ax[1][l].imshow(jj, origin="lower", extent=ext, cmap="magma_r", vmin=0, vmax=max(jm, .1))
            ax[0][l].set_title("L%d  drop, mV" % (l + 1), fontsize=9)
            ax[1][l].set_title("L%d  current density, A/mm" % (l + 1), fontsize=9)
            for q in (ax[0][l], ax[1][l]):
                q.tick_params(labelsize=7)
        fig.colorbar(a, ax=ax[0], shrink=.8)
        fig.colorbar(b, ax=ax[1], shrink=.8)
        fig.suptitle("%s: DC, %.2f A (assumed load)" % (name, sum(i for _, i in loads)), fontsize=11)
        fig.savefig(png, dpi=110)
        plt.close(fig)
    return name, dict(drop_mV=drop, via_A=[[round(float(v[0]), 2), round(v[1], 2), round(v[2], 2), "L%d-L%d" % v[3:]] for v in via],
                      density_A_per_mm=sorted(dens, reverse=True)[:4])


def budget(r, load, drop, per_a, vset):
    """Voltage at the load, mV. i_dc is the full load current, i_step the part of it that switches: before the step the
    resistive drop is that of i_dc - i_step, and per_a (droop per ampere) already holds the resistance of the step.
    Tolerance: arithmetic worst case of reference and divider."""
    v = vset * 1e3
    tol = v * r.get("vref_tol_pct", 1.5) / 100
    if r.get("vref"):
        tol += (vset - r["vref"]) * 1e3 * 2 * r.get("r_tol_pct", 1) / 100
    full = drop + r.get("gnd_drop_mV", 0)
    i, s = load.get("i_dc", 0), load.get("i_step", 0)
    rest = full * (1 - s / i) if i > s else 0
    droop = per_a * s * 1e3
    lo = v - max(full, rest + droop)
    hi = v + max(0, droop - full)

    def room(margin):       # largest step, up to i_dc, that keeps the load above vmin
        if margin <= full:
            return 0.
        slope = per_a * 1e3 - (full / i if i else 0)
        return i if slope <= 0 else min(i, (margin - full) / slope)
    m = v - r["vmin"] * 1e3
    return dict(vset=vset, tol_mV=round(tol, 1), droop_mV=round(droop, 1), typ_min_mV=round(lo, 1), worst_min_mV=round(lo - tol, 1),
                typ_max_mV=round(hi, 1), worst_max_mV=round(hi + tol, 1), max_step_typ_A=round(room(m), 2),
                max_step_worst_A=round(room(m - tol), 2), droop_room_mV=round(m - rest, 1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("config")
    ap.add_argument("--rail", nargs="*")
    ap.add_argument("--out", default="pdn_out")
    ap.add_argument("--jobs", type=int, default=max(1, min(6, (os.cpu_count() or 2) - 2)))
    ap.add_argument("--grid", type=float, help="cell size in mm, overrides grid_mm of the config")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    cfg = json.load(open(a.config, encoding="utf-8"))
    cfg["_copper"] = os.path.join(os.path.dirname(os.path.abspath(a.config)), cfg["copper"])
    if a.grid:
        cfg["grid_mm"] = a.grid
    os.makedirs(a.out, exist_ok=True)
    rails = a.rail or list(cfg["rails"])
    parts = 3
    todo = [(n, c, k) for n in rails for c, k in {"base": {}, "pessimistic": dict(rg_scale=2, c_scale=.8), **cfg["rails"][n].get("whatif", {})}.items()]
    cases = {(n, c): k for n, c, k in todo}
    res = {}
    with cf.ProcessPoolExecutor(a.jobs) as ex:
        dc = [ex.submit(dc_job, (cfg, n, os.path.join(a.out, "dc_%s.png" % n))) for n in rails]
        ac = {(n, c): [ex.submit(job, (cfg, n, k, p, parts)) for p in range(parts)] for n, c, k in todo}
        dc = dict(f.result() for f in dc)
        for (n, c), fs in ac.items():
            Z = None
            for f in fs:
                p, z, info, warn, fc = f.result()
                Z = np.zeros((len(FREQ), z.shape[1]), complex) if Z is None else Z
                Z[p::parts] = z
            res[n, c] = (Z, info, warn, fc)
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    out = {}
    for n in rails:
        r = cfg["rails"][n]
        print("\n== %s  set %.3f V, limits %.3f to %.3f V, C effective %.1f uF, regulator loop %s" % (
            n, r["vset"], r["vmin"], r["vmax"], sum(i[2] for i in res[n, "base"][1]), "about %.0f kHz" % (res[n, "base"][3] / 1e3) if res[n, "base"][3] else "not modelled (LDO)"))
        for w in res[n, "base"][2]:
            print("   WARNING", w)
        print("   DC: via max %s; density max %s" % (dc[n]["via_A"][:1], dc[n]["density_A_per_mm"][:2]))
        out[n] = dict(dc=dc[n], caps=res[n, "base"][1], cases={})
        fig, ax = plt.subplots(1, 2, figsize=(11, 4.2))
        main_load = max(range(len(r["loads"])), key=lambda j: list(r["loads"].values())[j].get("i_step", 0))
        drawn = []
        for (rn, c), (Z, *_rest) in res.items():
            if rn != n:
                continue
            new = not any(np.allclose(Z, q) for q in drawn)      # a case that only moves the set-point has the same curve
            drawn.append(Z)
            out[n]["cases"][c] = {}
            for j, (ln, l) in enumerate(r["loads"].items()):
                m = FREQ <= 2e7
                pk = np.abs(Z[m, j]).argmax()
                st = step(FREQ, Z[:, j], l.get("t_rise_ns", 100) * 1e-9, TIME)
                drop = max(dc[n]["drop_mV"][p] for p in l["pins"])
                di = l.get("i_step", 0)
                b = budget(r, l, drop, st.max(), cases[n, c].get("vset", r["vset"]))
                rec = dict(zpeak_mohm=round(float(np.abs(Z[m, j]).max()) * 1e3), at_MHz=round(float(FREQ[pk]) / 1e6, 2), dc_drop_mV=drop, **b)
                out[n]["cases"][c][ln] = rec
                flag = "LOW MARGIN" if b["typ_min_mV"] < r["vmin"] * 1e3 or b["typ_max_mV"] > r["vmax"] * 1e3 else \
                    "tight" if b["worst_min_mV"] < r["vmin"] * 1e3 or b["worst_max_mV"] > r["vmax"] * 1e3 else "ok"
                rec["verdict"] = flag
                print("   %-12s %-16s Zpk %4d mOhm @%5.2f MHz | DC %5.1f mV | %.2f A step %5.1f mV | min typ %.0f worst %.0f, max typ %.0f worst %.0f mV | step limit typ %.2f worst %.2f of %.2f A | %s" % (
                    c, ln, rec["zpeak_mohm"], rec["at_MHz"], drop, di, rec["droop_mV"], b["typ_min_mV"], b["worst_min_mV"], b["typ_max_mV"], b["worst_max_mV"], rec["max_step_typ_A"], rec["max_step_worst_A"], l.get("i_dc", 0), flag))
                if j == main_load and new:
                    ax[0].loglog(FREQ / 1e6, np.abs(Z[:, j]) * 1e3, label=c)
                    ax[1].plot(TIME * 1e6, -st * di * 1e3, label=c)
        l = list(r["loads"].values())[main_load]
        name = list(r["loads"])[main_load]
        room = out[n]["cases"]["base"][name]["droop_room_mV"]
        if l.get("i_step") and room > 0:
            ax[0].axhline(room / l["i_step"], color="#888", ls="--", lw=1)
            ax[0].text(.0012, room / l["i_step"] * 1.08, "room / step = %.0f mOhm" % (room / l["i_step"]), fontsize=8, color="#555")
            ax[1].axhline(-room, color="#888", ls="--", lw=1)
        ax[0].set(xlabel="MHz", ylabel="|Z|, mOhm", title="%s at %s" % (n, name))
        ax[1].set(xlabel="us", ylabel="mV", title="%.2f A step, %g ns (assumed)" % (l.get("i_step", 0), l.get("t_rise_ns", 100)))
        for q in ax:
            q.grid(True, which="major", alpha=.35)
            q.legend(fontsize=8)
        fig.tight_layout()
        fig.savefig(os.path.join(a.out, "pdn_%s.png" % n), dpi=110)
        plt.close(fig)
    json.dump(out, open(os.path.join(a.out, "results.json"), "w"), indent=1)
    print("\nSimulated, not measured. Files in", a.out)


if __name__ == "__main__":
    main()
