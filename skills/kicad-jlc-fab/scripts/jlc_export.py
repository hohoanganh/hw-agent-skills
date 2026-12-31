r"""Export a JLCPCB order package from a KiCad project: Gerber + drill (zip), BOM, CPL.

Usage:
  python jlc_export.py <project folder | board.kicad_pcb> --out <output folder>
                       [--rot jlc_rotation.json] [--kicad-bin DIR] [--no-bom]

- Never writes to the source project: copies the project to <out>\_work before running kicad-cli.
- Needs only standard Python and kicad-cli (KiCad 10).
- Electrical check before anything is written (part 0): DRC + schematic parity, then the circuit rebuilt from the Gerbers.
  A short, an open or a wrong net means no zip, BOM or CPL and exit code 1. The result is in <out>\electrical_check.json,
  which release_pack.py reads.
- Rotation offset for JLC: field "JLC_ROT" on the footprint (degrees, added), or a JSON file
  {"<footprint name regex>": <degrees>}. The script does NOT guess offsets.
"""
import argparse
import collections
import csv
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gerber_net_check  # noqa: E402

EXE = ".exe" if os.name == "nt" else ""
# Layers sent to the fab. Inner copper layers (In1.Cu...) are added automatically from the board's layer count.
LAYERS = ["F.Cu", "B.Cu", "F.Paste", "B.Paste", "F.Silkscreen", "B.Silkscreen", "F.Mask", "B.Mask", "Edge.Cuts"]
NOT_ASSEMBLED = re.compile(r"fiducial|mounting|hole|test ?point|logo", re.I)
LCSC_FIELD = re.compile(r"^(lcsc|lcsc ?part|lcsc ?part ?#|lcsc ?part ?number|lcsc ?#|jlc|jlcpcb ?part ?#?|jlc ?part|supplier ?part)$", re.I)


def out(*a):
    print(*a)


def find_cli(hint):
    cands = [hint] if hint else []
    if os.environ.get("KICAD_BIN"):
        cands.append(os.environ["KICAD_BIN"])
    w = shutil.which("kicad-cli")
    if w:
        cands.append(os.path.dirname(w))
    for pat in (os.path.expandvars(r"%LOCALAPPDATA%\Programs\KiCad\*\bin"), r"C:\Program Files\KiCad\*\bin"):
        cands += sorted(glob.glob(pat), reverse=True)
    for c in cands:
        p = os.path.join(c, "kicad-cli" + EXE)
        if os.path.isfile(p):
            return p
    sys.exit("kicad-cli not found. Pass --kicad-bin or set KICAD_BIN.")


def run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, (p.stdout or "") + (p.stderr or "")


# Faults that ruin the whole batch: always block. Other DRC errors (pair gap, board edge...) are only counted.
FATAL = {"unconnected_items", "shorting_items", "clearance", "hole_clearance", "tracks_crossing", "zones_intersect", "net_conflict"}


def md5_design(src, stem):
    """hash of the board and every sheet: the package must match what was checked"""
    fs = [stem + ".kicad_pcb"] + sorted(f for f in os.listdir(src) if f.endswith(".kicad_sch") and not f.startswith(("~", "_autosave")))
    return {f: hashlib.md5(open(os.path.join(src, f), "rb").read()).hexdigest() for f in fs}


def electrical_rules(text):
    """drop part spacing rules (courtyard_clearance): not electrical, and 28 of them took one DRC from 3 s to over 3 minutes"""
    keep, i, n = [], 0, 0
    for m in re.finditer(r"\(rule\b", text):
        if m.start() < i:
            continue
        depth, quoted = 0, False
        for j in range(m.start(), len(text)):
            c = text[j]
            if c == '"':
                quoted = not quoted
            elif not quoted:
                depth += (c == "(") - (c == ")")
                if depth == 0:
                    break
        if "courtyard_clearance" in text[m.start():j + 1]:
            keep.append(text[i:m.start()])
            i, n = j + 1, n + 1
    return "".join(keep) + text[i:], n


def drc_gate(cli, pcb, has_sch, open_ok):
    """(blocking errors, report lines). Uses the copper stored in the file, no refill."""
    dru, skipped = os.path.splitext(pcb)[0] + ".kicad_dru", 0
    if os.path.isfile(dru):
        text, skipped = electrical_rules(open(dru, encoding="utf-8").read())
        open(dru, "w", encoding="utf-8", newline="").write(text)
    js = os.path.splitext(pcb)[0] + "_drc.json"
    if os.path.exists(js):
        os.remove(js)
    _, log = run([cli, "pcb", "drc", "--severity-all", "--format", "json"] + (["--schematic-parity"] if has_sch else []) + ["-o", js, pcb])
    if not os.path.isfile(js):
        return 1, ["  DRC COULD NOT RUN: " + log.strip()[-300:]]
    d = json.load(open(js, encoding="utf-8"))
    lines, bad, other = [], 0, collections.Counter()
    for v in d.get("violations", []) + d.get("unconnected_items", []) + d.get("schematic_parity", []):
        if v.get("excluded"):
            continue
        if v["type"] == "unconnected_items" and all(any("[%s]" % n in i["description"] for n in open_ok) for i in v["items"]):
            continue
        if v["type"] in FATAL:
            bad += 1
            if bad <= 12:
                lines.append("    - %s: %s" % (v["type"], " / ".join("%s (%.2f, %.2f)" % (i["description"], i["pos"]["x"], i["pos"]["y"]) for i in v["items"])))
        elif v["severity"] == "error":
            other[v["type"]] += 1
    head = ["  DRC%s: %d shorts / opens / wrong nets" % (" + schematic parity" if has_sch else "", bad)]
    if bad > 12:
        lines.append("    ... and %d more" % (bad - 12))
    if skipped:
        head.append("  (%d part spacing rules left out: they belong to the layout check)" % skipped)
    if other:
        head.append("  other DRC errors, each needs an accepted reason: %s" % ", ".join("%s %d" % x for x in other.most_common()))
    return bad, head + lines


def fp_fields(pcb_text):
    """{ref: {"footprint": lib:name, "JLC_ROT": "..."}} read raw from the .kicad_pcb."""
    res = {}
    for m in re.finditer(r'\(footprint "([^"]+)"(.*?)(?=\n\t\(footprint "|\n\t\(gr_|\n\t\(segment|\n\t\(via|\n\t\(zone|\Z)', pcb_text, re.S):
        body = m.group(2)
        ref = re.search(r'\(property "Reference" "([^"]*)"', body)
        if not ref:
            continue
        d = {"footprint": m.group(1), "pads": body.count("(pad ")}
        rot = re.search(r'\(property "JLC_ROT" "([^"]*)"', body)
        if rot:
            d["JLC_ROT"] = rot.group(1)
        res[ref.group(1)] = d
    return res


def copper_layers(pcb_text):
    # every copper layer type: signal / power / mixed / jumper (a GND layer of type "power" was once dropped, 03/12/2026)
    return re.findall(r'\(\d+ "(In\d+\.Cu)" (?:signal|power|mixed|jumper)', pcb_text)


def main():
    ap = argparse.ArgumentParser(description="Export a JLCPCB order package from a KiCad project.")
    ap.add_argument("target")
    ap.add_argument("--out", required=True)
    ap.add_argument("--rot", help="JSON file with rotation offsets keyed by footprint name regex")
    ap.add_argument("--kicad-bin")
    ap.add_argument("--no-bom", action="store_true", help="export Gerber + drill only (bare PCB order)")
    ap.add_argument("--drill-origin", action="store_true",
                    help="use the board's Drill/Place File Origin for Gerber, drill and CPL (one shared origin)")
    ap.add_argument("--open-ok", default="", metavar="NET[,NET]",
                    help="nets that are in separate pieces by design (e.g. the GND wires of an FPC cable). No flag skips a short")
    a = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    tgt = os.path.abspath(a.target)
    src = tgt if os.path.isdir(tgt) else os.path.dirname(tgt)
    pcbs = [tgt] if tgt.endswith(".kicad_pcb") else sorted(glob.glob(os.path.join(src, "*.kicad_pcb")))
    if not pcbs:
        sys.exit("No .kicad_pcb in " + src)
    stem = os.path.splitext(os.path.basename(pcbs[0]))[0]
    outdir = os.path.abspath(a.out)
    work = os.path.join(outdir, "_work")
    os.makedirs(work, exist_ok=True)
    if glob.glob(os.path.join(src, "~*.lck")):
        out("WARNING: the project is open in KiCad. The package is made from the file on disk, without unsaved changes.")
    state = {"ok": False, "design": md5_design(src, stem)}
    state_path = os.path.join(outdir, "electrical_check.json")
    if os.path.exists(state_path):
        os.remove(state_path)
    for f in os.listdir(src):
        if f.startswith(stem) and f.endswith((".kicad_pcb", ".kicad_sch", ".kicad_pro", ".kicad_prl", ".kicad_dru")) \
                or (f.endswith(".kicad_sch")):
            shutil.copy2(os.path.join(src, f), work)
    pcb = os.path.join(work, stem + ".kicad_pcb")
    sch = os.path.join(work, stem + ".kicad_sch")
    cli = find_cli(a.kicad_bin)
    _, ver = run([cli, "version"])
    run([cli, "pcb", "upgrade", pcb])
    if os.path.isfile(sch):
        run([cli, "sch", "upgrade", sch])
    pcb_text = open(pcb, encoding="utf-8", errors="replace").read()
    out("=" * 70)
    out("JLCPCB PACKAGE:", stem, "| kicad-cli", ver.strip())
    out("source:", src, "(not modified)")

    # 1. Gerber + drill
    gdir = os.path.join(work, "gerber")
    shutil.rmtree(gdir, ignore_errors=True)
    os.makedirs(gdir)
    inner = copper_layers(pcb_text)
    layers = LAYERS[:2] + inner + LAYERS[2:]
    has_sch = os.path.isfile(sch)
    open_ok = {x.strip() for x in a.open_ok.split(",") if x.strip()}
    drc_job = ThreadPoolExecutor(1).submit(drc_gate, cli, pcb, has_sch, open_ok)
    rc, log = run([cli, "pcb", "export", "gerbers", "--layers", ",".join(layers), "--subtract-soldermask",
                   "--check-zones"] + (["--use-drill-file-origin"] if a.drill_origin else []) + ["-o", gdir, pcb])
    rc2, log2 = run([cli, "pcb", "export", "drill", "--format", "excellon", "--excellon-units", "mm",
                     "--excellon-separate-th", "--generate-map", "--map-format", "gerberx2"]
                    + (["--drill-origin", "plot"] if a.drill_origin else []) + ["-o", gdir, pcb])
    files = sorted(os.listdir(gdir))
    zpath = os.path.join(outdir, stem + "_gerber.zip")
    out("\n--- 0. ELECTRICAL CHECK ---")
    bad, lines = drc_job.result()
    for x in lines:
        out(x)
    out("  Gerbers compared with %s:" % ("schematic" if has_sch else "the board's net names (no schematic)"))
    sys.stdout.flush()
    state["drc_fatal"] = bad
    state["gerber"] = gerber_net_check.run(gdir, sch=sch if has_sch else None, cli=cli,
                                           js=os.path.join(outdir, "gerber_check.json"), open_ok=open_ok)
    state["ok"] = not bad and state["gerber"] == 0
    state["open_ok"] = sorted(open_ok)
    if not state["ok"]:
        json.dump(state, open(state_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        out("\nNO PACKAGE WRITTEN: fix the board and export again." + (" The zip already in this folder is from an earlier run, do not use it." if os.path.exists(zpath) else ""))
        sys.exit(1)
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            z.write(os.path.join(gdir, f), f)
    state["zip"] = hashlib.md5(open(zpath, "rb").read()).hexdigest()
    json.dump(state, open(state_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    out("\n--- 1. GERBER + DRILL ---")
    out("  copper layers: %d   files: %d -> %s" % (2 + len(inner), len(files), zpath))
    exts = {os.path.splitext(f)[1].lower() for f in files}
    for need, label in ((".gtl", "top copper"), (".gbl", "bottom copper"), (".gko", "board outline (Edge.Cuts)"), (".drl", "drill")):
        if need not in exts and not (need == ".gko" and ".gm1" in exts):
            out("  MISSING %s (%s)" % (label, need))
    if rc or rc2:
        out("  kicad-cli reported an error:", (log + log2).strip()[-300:])

    if a.no_bom:
        out("\nBOM and CPL skipped (--no-bom).")
        return

    # 2. CPL
    pos_csv = os.path.join(work, "pos.csv")
    run([cli, "pcb", "export", "pos", "--format", "csv", "--units", "mm", "--side", "both", "--exclude-dnp"]
        + (["--use-drill-file-origin"] if a.drill_origin else []) + ["-o", pos_csv, pcb])
    rows = list(csv.DictReader(open(pos_csv, encoding="utf-8", errors="replace")))
    fields = fp_fields(pcb_text)
    rotmap = {}
    if a.rot:
        rotmap = {re.compile(k): float(v) for k, v in json.load(open(a.rot, encoding="utf-8")).items()}
    cpl, corrected, nopad = [], [], []
    for r in rows:
        ref = r["Ref"]
        if fields.get(ref, {}).get("pads", 1) == 0:
            nopad.append(ref)
            continue
        rot = float(r["Rot"])
        delta = 0.0
        fpname = fields.get(ref, {}).get("footprint", r.get("Package", ""))
        if "JLC_ROT" in fields.get(ref, {}):
            delta = float(fields[ref]["JLC_ROT"])
        else:
            for rx, d in rotmap.items():
                if rx.search(fpname):
                    delta = d
                    break
        if delta:
            corrected.append("%s(%+g)" % (ref, delta))
        cpl.append([ref, "%.4f" % float(r["PosX"]), "%.4f" % float(r["PosY"]),
                    "Top" if r["Side"].lower().startswith("top") else "Bottom", "%g" % ((rot + delta) % 360)])
    cpl_path = os.path.join(outdir, stem + "_CPL_JLC.csv")
    with open(cpl_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
        w.writerows(cpl)
    sides = collections.Counter(c[3] for c in cpl)
    out("\n--- 2. CPL (component positions) ---")
    out("  %d parts: %s -> %s" % (len(cpl), dict(sides), cpl_path))
    if nopad:
        out("  dropped from CPL because they have no pads (logos, marks): %s" % ", ".join(nopad))
    out("  rotation offset applied: %s" % (", ".join(corrected) if corrected else "none (no JLC_ROT or --rot given)"))
    if sides.get("Bottom"):
        out("  NOTE: there are bottom-side parts. Double-sided assembly costs more; check bottom-side rotation in JLC's preview.")

    # 3. BOM
    out("\n--- 3. BOM ---")
    if not os.path.isfile(sch):
        out("  no schematic with the board's name: BOM skipped.")
        return
    sch_all = " ".join(open(p, encoding="utf-8", errors="replace").read() for p in glob.glob(os.path.join(work, "*.kicad_sch")))
    names = sorted(set(re.findall(r'\(property "([^"]+)"', sch_all)))
    lcsc = next((n for n in names if LCSC_FIELD.match(n.strip())), None)
    flds = ["Reference", "Value", "Footprint"] + ([lcsc] if lcsc else []) + ["${QUANTITY}", "${DNP}"]
    raw = os.path.join(work, "bom_raw.csv")
    run([cli, "sch", "export", "bom", "--fields", ",".join(flds),
         "--labels", ",".join(["Refs", "Value", "Footprint"] + (["LCSC"] if lcsc else []) + ["Qty", "DNP"]),
         "--group-by", ",".join(["Value", "Footprint"] + ([lcsc] if lcsc else [])),
         "--ref-range-delimiter", "", "--exclude-dnp", "-o", raw, sch])
    bom_rows = list(csv.DictReader(open(raw, encoding="utf-8", errors="replace")))
    cpl_refs = {c[0] for c in cpl}
    bom_out, bom_refs, missing, skipped = [], set(), [], []
    by_part, merged = {}, []
    for r in bom_rows:
        refs = [x.strip() for x in r["Refs"].split(",") if x.strip()]
        refs = [x for x in refs if not x.startswith("#")]
        if not refs:
            continue
        part = (r.get("LCSC") or "").strip()
        fp = r["Footprint"].split(":")[-1]
        bom_refs.update(refs)
        if re.match(r"^C\d+$", part) and part in by_part:
            # JLC reports a duplicate when two rows carry the same part number (same part, different footprint name or value spelling)
            first = by_part[part]
            allrefs = first[1].split(",") + refs
            first[1] = ",".join(sorted(allrefs, key=lambda x: (re.sub(r"\d+$", "", x), int(re.search(r"\d*$", x).group(0) or 0))))
            merged.append("%s: %s (%s) merged into row %s" % (part, ",".join(refs), fp, first[0]))
            continue
        row = [r["Value"], ",".join(refs), fp, part]
        bom_out.append(row)
        if part:
            by_part[part] = row
        if not part and NOT_ASSEMBLED.search(r["Value"] + " " + fp):
            skipped.append("%s (%s)" % (r["Value"], ",".join(refs[:4])))
        elif not part:
            missing.append("%s (%s)" % (r["Value"], ",".join(refs[:4]) + ("..." if len(refs) > 4 else "")))
    bom_path = os.path.join(outdir, stem + "_BOM_JLC.csv")
    with open(bom_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Comment", "Designator", "Footprint", "JLCPCB Part #"])
        w.writerows(bom_out)
    out("  %d rows, %d designators -> %s" % (len(bom_out), len(bom_refs), bom_path))
    out("  LCSC part number field in the schematic: %s" % (lcsc or "NONE"))
    if merged:
        out("  merged %d rows with duplicate LCSC part number (check: same part number with a different value / footprint may be a wrong part number):" % len(merged))
        for m in merged:
            out("    - " + m)
    if skipped:
        out("  not assembled (fiducials, screw holes, test points): %s" % "; ".join(skipped))
    if missing:
        out("  %d rows without an LCSC part number (JLC will not assemble these rows):" % len(missing))
        for m in missing[:15]:
            out("    - " + m)
        if len(missing) > 15:
            out("    ... and %d more rows" % (len(missing) - 15))

    # 4. Cross-check
    only_cpl = sorted(cpl_refs - bom_refs)
    only_bom = sorted(bom_refs - cpl_refs)
    out("\n--- 4. BOM <-> CPL CROSS-CHECK ---")
    out("  in CPL, not in BOM (%d): %s" % (len(only_cpl), ", ".join(only_cpl[:25]) or "-"))
    out("  in BOM, not in CPL (%d): %s" % (len(only_bom), ", ".join(only_bom[:25]) or "-"))
    out("  (plug-in parts, logos, fiducials or hand-soldered parts usually end up here: ask the designer, do not assume an error)")

    out("\n--- STILL TO DO BY HAND ---")
    out("  1. Ask for the order parameters: thickness, mask colour, surface finish, copper oz. Do not choose them yourself.")
    out("  2. Upload the Gerber zip to JLC, compare the size and layer count JLC reads with the board.")
    out("  3. Agree which parts are hand-soldered, split them with jlc_hand_solder.py (rebuilds from this folder, do not edit the CSV files by hand).")
    out("  4. Check silkscreen polarity marks against the circuit (pin1_dir.py), only then check rotation in JLC's assembly preview.")
    out("  5. Rotation: offset with JLC_ROT / --rot, or let JLC rotate (Confirm Parts Placement). The person ordering decides, see references/order_page.md section 3.")


if __name__ == "__main__":
    main()
