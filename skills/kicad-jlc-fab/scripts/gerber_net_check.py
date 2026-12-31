r"""Electrical check on the Gerber package that goes to the fab: does the real copper connect what the schematic says.

    python gerber_net_check.py <gerber.zip | gerber folder> --sch <root.kicad_sch> [--kicad-cli EXE] [--json f]
    python gerber_net_check.py <gerber.zip | gerber folder> --net <kicadxml netlist>
    python gerber_net_check.py <gerber.zip | gerber folder>          # board without a schematic (cable, cover)

Rebuilds the circuit from the copper shapes of every layer and the plated holes (shapes that touch are joined), then
compares every part pin (the TO.P attribute KiCad writes in Gerber X2) with the schematic netlist. It does not use the
nets stored in the .kicad_pcb, so it catches tracks or vias that carry the wrong net, zones that were not refilled, and
a package exported from another version of the board.

SHORT  : one piece of copper joins pins of two or more nets, or carries two net names (TO.N)
OPEN   : the pins of one net sit on separate pieces of copper
MISSING: a schematic pin has no pad in the Gerbers (reported, does not block)

Exit code: 0 pass, 1 SHORT / OPEN, 2 could not check (counts as not passed). Needs: pip install shapely
"""
import argparse
import collections
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile

try:
    from shapely import STRtree
    from shapely.affinity import rotate, translate
    from shapely.geometry import LineString, Point, Polygon, box
    from shapely.ops import unary_union
except ImportError:
    print("COULD NOT CHECK: shapely is missing (pip install shapely)")
    sys.exit(2)

TOL = 0.0005        # mm: Gerber rounding; the smallest real clearance is hundreds of times larger
SEG = 12            # segments per quarter circle


class Unsupported(Exception):
    pass


def unesc(s):
    return re.sub(r"\\u([0-9A-Fa-f]{4})", lambda m: chr(int(m.group(1), 16)), s)


def regular(d, n, rot):
    return Polygon([(d / 2 * math.cos(math.radians(rot + 360 * i / n)), d / 2 * math.sin(math.radians(rot + 360 * i / n)))
                    for i in range(int(n))])


def std_aperture(kind, p):
    if kind == "C":
        return Point(0, 0).buffer(p[0] / 2, SEG)
    if kind == "R":
        return box(-p[0] / 2, -p[1] / 2, p[0] / 2, p[1] / 2)
    if kind == "O":
        w, h = p[0], p[1]
        r = min(w, h) / 2
        if abs(w - h) < 1e-9:
            return Point(0, 0).buffer(r, SEG)
        a, b = (w / 2 - r, 0) if w > h else (0, h / 2 - r)
        return LineString([(-a, -b), (a, b)]).buffer(r, SEG)
    if kind == "P":
        return regular(p[0], p[1], p[2] if len(p) > 2 else 0)
    raise Unsupported("aperture " + kind)


def macro_shape(body, args):
    env = {i + 1: v for i, v in enumerate(args)}

    def val(e):
        e = re.sub(r"\$(\d+)", lambda m: "(%r)" % env.get(int(m.group(1)), 0.0), e.strip()).replace("x", "*").replace("X", "*")
        if not re.fullmatch(r"[-+*/().\deE ]+", e):
            raise Unsupported("macro expression " + e)
        return float(eval(e, {"__builtins__": {}}))     # digits and operators only, filtered above

    shape = None
    for st in body:
        st = st.strip()
        if not st or st.startswith("0 "):
            continue
        m = re.match(r"\$(\d+)=(.*)", st)
        if m:
            env[int(m.group(1))] = val(m.group(2))
            continue
        q = [val(x) for x in st.split(",")]
        c = int(q[0])
        if c == 1:
            g = translate(Point(0, 0).buffer(q[2] / 2, SEG), q[3], q[4])
            rot = q[5] if len(q) > 5 else 0
        elif c == 20:
            g, rot = LineString([(q[3], q[4]), (q[5], q[6])]).buffer(q[2] / 2, cap_style="flat"), q[7]
        elif c == 21:
            g, rot = translate(box(-q[2] / 2, -q[3] / 2, q[2] / 2, q[3] / 2), q[4], q[5]), q[6]
        elif c == 4:
            n = int(q[2])
            g, rot = Polygon([(q[3 + 2 * i], q[4 + 2 * i]) for i in range(n + 1)]).buffer(0), q[5 + 2 * n]
        elif c == 5:
            g, rot = translate(regular(q[5], q[2], 0), q[3], q[4]), q[6]
        else:
            raise Unsupported("macro primitive %d" % c)
        if rot:
            g = rotate(g, rot, origin=(0, 0))
        if q[1] == 0:
            shape = shape.difference(g) if shape is not None else None
        else:
            shape = g if shape is None else shape.union(g)
    if shape is None:
        raise Unsupported("empty macro")
    return shape


def arc_pts(p0, p1, ij, cw):
    cx, cy = p0[0] + ij[0], p0[1] + ij[1]
    r = math.hypot(*ij)
    a0, a1 = math.atan2(p0[1] - cy, p0[0] - cx), math.atan2(p1[1] - cy, p1[0] - cx)
    if cw and a1 >= a0 - 1e-12:
        a1 -= 2 * math.pi
    if not cw and a1 <= a0 + 1e-12:
        a1 += 2 * math.pi
    n = max(2, int(abs(a1 - a0) / (math.pi / 2) * SEG))
    return [(cx + r * math.cos(a0 + (a1 - a0) * i / n), cy + r * math.sin(a0 + (a1 - a0) * i / n)) for i in range(1, n)] + [p1]


def read_gerber(text):
    """[(shape, net or None, (ref, pin) or None)] of one copper layer"""
    objs, aps, macros, at = [], {}, {}, {}
    fmt, unit = 1e-6, 1.0
    cur, pos, mode, region, contour, polys = None, (0.0, 0.0), 1, False, [], []

    def add(g):
        if g is not None and not g.is_empty:
            objs.append((g, at.get("N"), at.get("P")))

    for tok in re.findall(r"%[^%]*%|[^%*]+\*", text):
        if tok[0] == "%":
            parts = [x for x in tok[1:-1].replace("\n", "").replace("\r", "").split("*") if x]
            if not parts:
                continue
            h = parts[0]
            if h.startswith("AM"):
                macros[h[2:]] = parts[1:]
                continue
            for h in parts:
                if h.startswith("FS"):
                    m = re.match(r"FSLAX(\d)(\d)Y", h)
                    if not m:
                        raise Unsupported(h)
                    fmt = 10.0 ** -int(m.group(2))
                elif h.startswith("MO"):
                    unit = 25.4 if h[2:4] == "IN" else 1.0
                elif h.startswith("AD"):
                    m = re.match(r"ADD(\d+)([^,]+),?(.*)", h)
                    p = [float(x) for x in m.group(3).split("X") if x]
                    aps[m.group(1)] = (macro_shape(macros[m.group(2)], p) if m.group(2) in macros
                                       else std_aperture(m.group(2), p), m.group(2), p)
                elif h.startswith("TO."):
                    f = h[3:].split(",")
                    at[f[0]] = unesc(f[1]) if f[0] == "N" else tuple(unesc(x) for x in f[1:3]) if f[0] == "P" else f[1:]
                elif h.startswith("TD"):
                    k = h[2:].lstrip(".")
                    at.pop(k, None) if k else at.clear()
                elif h.startswith(("LPC", "SR", "LM", "LR", "LS")):
                    if h not in ("LMN", "LR0", "LR0.0", "LS1", "LS1.0"):
                        raise Unsupported(h)
            continue
        s = tok[:-1].strip()
        if s.startswith("G04") or not s:
            continue
        if s == "G36":
            region, contour, polys = True, [], []
            continue
        if s == "G37":
            if len(contour) > 2:
                polys.append(contour)
            for c in polys:
                add(Polygon(c).buffer(0))
            region = False
            continue
        m = re.match(r"G0*([123])(?!\d)", s)
        if m:
            mode = int(m.group(1))
            s = s[m.end():]
        if s.startswith(("G74", "G75", "G9", "M0")):
            continue
        m = re.fullmatch(r"(?:G54)?D(\d{2,})", s)
        if m:
            cur = m.group(1)
            continue
        if not s:
            continue
        c = dict(re.findall(r"([XYIJD])([-+]?\d+)", s))
        new = (int(c["X"]) * fmt * unit if "X" in c else pos[0], int(c["Y"]) * fmt * unit if "Y" in c else pos[1])
        d = int(c.get("D", 1))
        if d == 2:
            if region and len(contour) > 2:
                polys.append(contour)
            contour = [new]
        elif d == 3:
            add(translate(aps[cur][0], *new))
        else:
            ij = (int(c.get("I", 0)) * fmt * unit, int(c.get("J", 0)) * fmt * unit)
            pts = [new] if mode == 1 else arc_pts(pos, new, ij, mode == 2)
            if region:
                contour += pts
            else:
                shape, kind, p = aps[cur]
                if kind == "C":
                    add(LineString([pos] + pts).buffer(p[0] / 2, SEG) if pos != new or mode != 1 else translate(shape, *new))
                else:
                    add(unary_union([translate(shape, *q) for q in [pos] + pts]).convex_hull)
        pos = new
    return objs


def read_drill(text):
    tools, tool, out, unit, pos, down = {}, None, [], 1.0, None, None
    for s in (x.strip() for x in text.splitlines()):
        if s.startswith("INCH"):
            unit = 25.4
        m = re.match(r"T(\d+)C([\d.]+)", s)
        if m:
            tools[m.group(1)] = float(m.group(2)) * unit
            continue
        m = re.fullmatch(r"T(\d+)", s)
        if m:
            tool = tools.get(m.group(1))
            continue
        q = [(float(a) * unit, float(b) * unit) for a, b in re.findall(r"X([-+\d.]+)Y([-+\d.]+)", s)]
        if s.startswith("M15"):
            down = pos
        elif s.startswith("M16"):
            down = None
        elif q and s.startswith("G00"):
            pos = q[0]
        elif q:
            if "G85" in s:
                out.append(LineString(q).buffer(tool / 2, SEG))
            elif s.startswith("G01") and down:
                out.append(LineString([down, q[0]]).buffer(tool / 2, SEG))
                down = q[0]
            else:
                out.append(Point(q[0]).buffer(tool / 2, SEG))
    return out


def load(path):
    if os.path.isdir(path):
        return {f: open(os.path.join(path, f), encoding="utf-8", errors="replace").read()
                for f in os.listdir(path) if os.path.isfile(os.path.join(path, f))}
    z = zipfile.ZipFile(path)
    return {os.path.basename(n): z.read(n).decode("utf-8", "replace") for n in z.namelist() if not n.endswith("/")}


def netlist(path):
    return {(n.get("ref"), n.get("pin")): net.get("name") for net in ET.parse(path).getroot().iter("net") for n in net.iter("node")}


def check(files, pins=None):
    """pins = {(ref, pin): net} from the schematic; None: no schematic, use the net names written on the pads"""
    layers, holes = {}, []
    for n, t in sorted(files.items()):
        if "%TF.FileFunction,Copper," in t:
            layers[n] = read_gerber(t)
        elif n.lower().endswith(".drl") and "FileFunction,NonPlated" not in t:
            holes += read_drill(t)
    if not layers:
        raise Unsupported("no copper layer with the X2 attribute FileFunction,Copper")
    objs = [(o, n) for n, L in layers.items() for o in L]
    if pins is None:
        pins = {pad: net for (_, net, pad), _ in objs if pad and net and net != "N/C"}
    par = list(range(len(objs) + len(holes)))

    def find(i):
        while par[i] != i:
            par[i] = par[par[i]]
            i = par[i]
        return i

    base, bare = 0, set(range(len(holes)))
    for n, L in layers.items():
        geo = [o[0] for o in L]
        if geo:
            tree = STRtree(geo)
            for a, b in tree.query(geo, predicate="dwithin", distance=TOL).T:
                if a < b:
                    par[find(base + a)] = find(base + b)
            if holes:
                for h, b in tree.query(holes, predicate="dwithin", distance=TOL).T:
                    par[find(len(objs) + h)] = find(base + b)
                    bare.discard(h)
        base += len(L)
    comp = collections.defaultdict(lambda: {"pins": {}, "names": collections.defaultdict(list)})
    where, extra = collections.defaultdict(set), set()
    for i, ((g, net, pad), lay) in enumerate(objs):
        c = comp[find(i)]
        at = "(%.2f, %.2f) %s" % (*g.representative_point().coords[0], lay)
        if net and net != "N/C":
            c["names"][net].append(at)
        if pad:
            where[pad].add(find(i))
            if pad in pins:
                c["pins"][pad] = at
            else:
                extra.add(pad)
    short, opened = [], []
    for c in comp.values():
        nets = collections.defaultdict(list)
        for p in c["pins"]:
            nets[pins[p]].append("%s.%s" % p)
        if len(nets) > 1 or len(c["names"]) > 1:
            short.append({"nets": {k: sorted(v)[:6] for k, v in nets.items()}, "names": {k: (len(v), v[:3]) for k, v in c["names"].items()}})
    groups = collections.defaultdict(lambda: collections.defaultdict(set))
    for p, cs in where.items():
        if p in pins:
            for k in cs:
                groups[pins[p]][k].add("%s.%s" % p)
    for net, g in groups.items():
        if len(g) > 1:
            opened.append({"net": net, "parts": sorted((sorted(v)[:8] for v in g.values()), key=len)})
    missing = sorted("%s.%s" % p for p in pins if p not in where)
    return {"layers": {n: len(L) for n, L in layers.items()}, "holes": len(holes), "holes_without_copper": len(bare),
            "pins_checked": sum(1 for p in where if p in pins), "nets": len(groups), "short": short, "open": opened,
            "missing": missing, "pads_not_in_schematic": len(extra)}


def report(r, open_ok=()):
    for o in [o for o in r["open"] if o["net"] in open_ok]:
        print("  %s is in %d pieces: allowed by design (--open-ok)" % (o["net"], len(o["parts"])))
    r = dict(r, open=[o for o in r["open"] if o["net"] not in open_ok])
    print("  %d copper layers, %d plated holes; %d part pins and %d nets compared" % (len(r["layers"]), r["holes"], r["pins_checked"], r["nets"]))
    for s in r["short"]:
        print("  SHORT: " + " + ".join("%s (%s)" % (k, ", ".join(v)) for k, v in s["nets"].items()))
        if len(s["names"]) > 1:
            print("        net names on the same copper: " + "; ".join("%s x%d at %s" % (k, n, v[0]) for k, (n, v) in sorted(s["names"].items(), key=lambda x: x[1][0])))
    for o in r["open"]:
        print("  OPEN: %s is in %d pieces: %s" % (o["net"], len(o["parts"]), " | ".join(", ".join(p) for p in o["parts"][:6])))
    if r["missing"]:
        print("  MISSING pads in the Gerbers (%d): %s" % (len(r["missing"]), ", ".join(r["missing"][:20])))
    if r["holes_without_copper"]:
        print("  CHECK: %d plated holes touch no copper" % r["holes_without_copper"])
    bad = bool(r["short"] or r["open"] or not r["pins_checked"])
    print("  => %s: %d shorts, %d open nets" % ("FAILED" if bad else "PASSED", len(r["short"]), len(r["open"])))
    return 1 if bad else 0


def run(gerber, net=None, sch=None, cli="kicad-cli", js=None, open_ok=()):
    try:
        if not net and sch:
            net = os.path.join(tempfile.mkdtemp(), "sch.xml")
            p = subprocess.run([cli, "sch", "export", "netlist", "--format", "kicadxml", "-o", net, sch], capture_output=True, text=True,
                               encoding="utf-8", errors="replace")
            if not os.path.isfile(net):
                raise Unsupported("no netlist from the schematic: " + (p.stderr or p.stdout)[-200:])
        r = check(load(gerber), netlist(net) if net else None)
    except Exception as e:      # what could not be checked has not passed
        print("  COULD NOT CHECK: %s: %s" % (type(e).__name__, e))
        return 2
    if js:
        json.dump(r, open(js, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return report(r, open_ok)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("gerber")
    ap.add_argument("--sch")
    ap.add_argument("--net")
    ap.add_argument("--kicad-cli", default="kicad-cli")
    ap.add_argument("--json")
    ap.add_argument("--open-ok", default="", help="nets allowed to be in separate pieces, comma separated")
    a = ap.parse_args()
    if not (a.sch or a.net):
        print("  No schematic: compared with the net names in the Gerbers only, which does not prove the board matches the circuit.")
    sys.exit(run(a.gerber, a.net, a.sch, a.kicad_cli, a.json, {x.strip() for x in a.open_ok.split(",") if x.strip()}))
