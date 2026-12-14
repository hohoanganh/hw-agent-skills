r"""Check a KiCad library just imported from LCSC. Run with KiCad's Python (has pcbnew). Read-only.

Usage: <KiCad>\bin\python.exe check_lib.py <project folder> <library name> [C1234 ...]
Prints one JSON: one entry per part, with a list of warnings.
"""
import collections
import json
import os
import re
import sys

import pcbnew

mm = pcbnew.ToMM


def symbols(path):
    s = open(path, encoding="utf-8").read()
    res = {}
    # One indent level = a top-level symbol; deeper = its unit sub-symbols.
    # easyeda2kicad writes two spaces, KiCad 10 rewrites the file with tabs as
    # soon as it saves the library, so both have to match or the check silently
    # finds nothing.
    top = r'\n(?:  |\t)\(symbol\s+"'
    for m in re.finditer(top + r'([^"]+)"(.*?)(?=' + top + r'|\n\)\s*$)', s, re.S):
        body = m.group(2)
        props = dict(re.findall(r'\(property\s+"([^"]+)"\s+"([^"]*)"', body))
        pins = re.findall(r'\(pin\s+\w+\s+\w+.*?\(number\s+"([^"]+)"', body, re.S)
        res[m.group(1)] = {"props": props, "pins": pins}
    return res


def pitches(values):
    d = [round(b - a, 3) for a, b in zip(values, values[1:]) if b - a > 0.05]
    return collections.Counter(d).most_common(1)[0][0] if d else None


def check_fp(pretty, name, proj):
    fp = pcbnew.FootprintLoad(pretty, name)
    if fp is None:
        return {"error": "KiCad cannot read the footprint"}, ["KiCad cannot read footprint " + name]
    warn = []
    pads = list(fp.Pads())
    info = {"pads": len(pads)}
    # An unknown layer token in the .kicad_mod (e.g. "F.Courtyard") is mapped to layer "Rescue".
    # The library still loads, but a board holding that footprint does not (kicad-cli exit 3).
    try:
        rescue = pcbnew.Rescue
    except AttributeError:
        rescue = None
    bad = [g for g in fp.GraphicalItems() if (rescue is not None and g.GetLayer() == rescue)
           or g.GetLayerName() == "Rescue"]
    bad += [q for q in pads if q.GetLayerSet().Contains(rescue)] if rescue is not None else []
    if bad:
        warn.append("%d item(s) on layer Rescue (unknown layer token in the file) - a board "
                    "containing this footprint will fail to load; fix the token, e.g. F.CrtYd" % len(bad))
    # Dimensions encoded in EasyEDA footprint names: SOIC-8_L4.9-W3.9-P1.27-LS6.0
    prefix = name.split("_")[0]
    # SOT-23, TO-220, SOD-123...: the number is the package name, not the pin count.
    n = None if re.match(r"^(SOT|TO|SOD|DO)-\d+[A-Z]*$", prefix, re.I) else re.search(r"-(\d+)$", prefix)
    p = re.search(r"-P(\d+(?:\.\d+)?)", name)
    ls = re.search(r"-LS(\d+(?:\.\d+)?)", name)
    if n:
        want = int(n.group(1))
        info["pins_in_name"] = want
        if len(pads) not in (want, want + 1):
            warn.append("pad count %d differs from the pin count in the name (%d)" % (len(pads), want))
    xs = sorted({round(mm(q.GetPosition().x), 3) for q in pads})
    ys = sorted({round(mm(q.GetPosition().y), 3) for q in pads})
    # Pitch is measured within each pad row (same X or same Y), never between two rows.
    rows = collections.defaultdict(list)
    for q in pads:
        x, y = round(mm(q.GetPosition().x), 2), round(mm(q.GetPosition().y), 2)
        rows[("x", x)].append(y)
        rows[("y", y)].append(x)
    diffs = collections.Counter()
    for v in rows.values():
        v = sorted(v)
        for a, b in zip(v, v[1:]):
            if b - a > 0.05:
                diffs[round(b - a, 2)] += 1
    meas = sorted(diffs)
    info["pitch_measured"] = meas
    if p:
        want = float(p.group(1))
        info["pitch_in_name"] = want
        if meas and min(abs(m - want) for m in meas) > 0.02:
            warn.append("measured pitch %s differs from the name (%.2f)" % (meas, want))
    if ls and pads:
        span = float(ls.group(1))
        horiz = (max(xs) - min(xs)) >= (max(ys) - min(ys))
        if horiz:
            outer = max(mm(q.GetPosition().x) + mm(q.GetSize(pcbnew.F_Cu).x) / 2 for q in pads) - \
                min(mm(q.GetPosition().x) - mm(q.GetSize(pcbnew.F_Cu).x) / 2 for q in pads)
        else:
            outer = max(mm(q.GetPosition().y) + mm(q.GetSize(pcbnew.F_Cu).y) / 2 for q in pads) - \
                min(mm(q.GetPosition().y) - mm(q.GetSize(pcbnew.F_Cu).y) / 2 for q in pads)
        info["lead_span_in_name"] = span
        info["pad_outer_extent"] = round(outer, 3)
        if outer < span:
            warn.append("pads shorter than the lead tips: outer pad extent %.2f < LS %.2f" % (outer, span))
    sizes = collections.Counter((round(mm(q.GetSize(pcbnew.F_Cu).x), 3), round(mm(q.GetSize(pcbnew.F_Cu).y), 3)) for q in pads)
    info["pad_sizes"] = [list(k) + [v] for k, v in sizes.most_common(3)]
    crt = [g for g in fp.GraphicalItems() if g.GetLayer() in (pcbnew.F_CrtYd, pcbnew.B_CrtYd)]
    if not crt:
        warn.append("no courtyard")
    elif pads and not any(q.GetAttribute() == pcbnew.PAD_ATTRIB_PTH for q in pads):
        # EasyEDA draws the courtyard on the pad edge. Target outside pads and body: 0.15 mm for 0201/0402, 0.25 mm for other parts (IPC-7351 nominal).
        cb = [g.GetBoundingBox() for g in crt]
        pb = [q.GetBoundingBox() for q in pads]
        margin = mm(min(min(b.GetLeft() for b in pb) - min(b.GetLeft() for b in cb),
                        max(b.GetRight() for b in cb) - max(b.GetRight() for b in pb),
                        min(b.GetTop() for b in pb) - min(b.GetTop() for b in cb),
                        max(b.GetBottom() for b in cb) - max(b.GetBottom() for b in pb)))
        info["courtyard_margin"] = round(margin, 3)
        if margin < 0.1:
            warn.append("courtyard only %.2f mm outside the pads; redraw it 0.15 mm (0201/0402) or 0.25 mm (other parts) outside pads and body" % margin)
    models = [m.m_Filename for m in fp.Models()]
    info["models"] = models
    for m in models:
        if m.startswith("kicad-embed://"):
            # The STEP/WRL file is embedded in the .kicad_mod itself, in its
            # (embedded_files ...) block. There is no path to resolve, and the
            # model travels with the footprint. Footprints read out of an
            # Altium .PcbLib arrive this way.
            info.setdefault("embedded_models", []).append(m)
        elif not m.startswith("${KIPRJMOD}"):
            warn.append("3D model uses an absolute path: " + m)
        elif not os.path.isfile(m.replace("${KIPRJMOD}", proj)):
            warn.append("3D model file not found: " + m)
    if not models:
        warn.append("no 3D model")
    return info, warn


def main():
    proj, lib = os.path.abspath(sys.argv[1]), sys.argv[2]
    ids = set(sys.argv[3:])
    syms = symbols(os.path.join(proj, "lib", lib + ".kicad_sym"))
    pretty = os.path.join(proj, "lib", lib + ".pretty")
    out = []
    for name, s in syms.items():
        lcsc = s["props"].get("LCSC Part", "")
        if ids and lcsc not in ids:
            continue
        fpfield = s["props"].get("Footprint", "")
        warn = []
        item = {"lcsc": lcsc, "symbol": name, "mpn": s["props"].get("MPN", ""), "footprint": fpfield,
                "symbol_pins": len(s["pins"])}
        dup = [k for k, v in collections.Counter(s["pins"]).items() if v > 1]
        if dup:
            warn.append("duplicate pin numbers in symbol: %s" % dup[:5])
        if not fpfield.startswith(lib + ":"):
            warn.append("Footprint field does not point into library %s" % lib)
        fpname = fpfield.split(":", 1)[-1]
        if os.path.isfile(os.path.join(pretty, fpname + ".kicad_mod")):
            info, w = check_fp(pretty, fpname, proj)
            item.update(info)
            warn += w
            pad_nums = {q.GetNumber() for q in pcbnew.FootprintLoad(pretty, fpname).Pads() if q.GetNumber()}
            missing = sorted(set(s["pins"]) - pad_nums)
            extra = sorted(pad_nums - set(s["pins"]))
            if missing:
                warn.append("symbol pins without a pad: %s" % missing[:8])
            if extra:
                warn.append("pads without a symbol pin: %s" % extra[:8])
        else:
            warn.append("footprint file not found: " + fpname)
        item["warnings"] = warn
        out.append(item)
    json.dump(out, sys.stdout, ensure_ascii=False)


if __name__ == "__main__":
    main()
