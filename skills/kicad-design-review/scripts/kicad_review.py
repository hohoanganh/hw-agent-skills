"""Collect the evidence for a KiCad design review in one run.

Copies the project to a work folder (the original is never written), upgrades the
copy to the installed KiCad format, then runs DRC, ERC, netlist export, board
statistics, 3D renders, an optional BOM cross-check and an optional layout audit.
Prints a text summary and writes every raw result next to it.

Usage:
  python kicad_review.py <project-dir | board.kicad_pcb> [--out DIR] [--bom FILE]
                         [--no-render] [--kicad-bin DIR]

Only the Python standard library is needed. Board statistics need KiCad's own
Python (found automatically next to kicad-cli on Windows and macOS).
"""
import argparse
import collections
import csv
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

# realpath: the skill folder is often a junction / symlink into a repo, and the sibling skills live in the repo
HERE = os.path.dirname(os.path.realpath(__file__))
EXE = ".exe" if os.name == "nt" else ""
# kicad-cli 10.0.1 reported 3 or 5 of the same 6 hole-clearance violations on identical
# input, varying run to run. Several runs are merged to reduce the miss rate.
DRC_RUNS = 3
STEP_TIMEOUT_S = 300


def violation_key(v):
    items = tuple(sorted(i.get("uuid") or i.get("description", "") for i in v.get("items", [])))
    return (v.get("type"), items)


def out(*a):
    print(*a)


def find_kicad_bin(hint):
    cands = []
    if hint:
        cands.append(hint)
    if os.environ.get("KICAD_BIN"):
        cands.append(os.environ["KICAD_BIN"])
    w = shutil.which("kicad-cli")
    if w:
        cands.append(os.path.dirname(w))
    for pat in (
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\KiCad\*\bin"),
        r"C:\Program Files\KiCad\*\bin",
        "/Applications/KiCad/KiCad.app/Contents/MacOS",
        "/usr/bin", "/usr/local/bin",
    ):
        cands += sorted(glob.glob(pat), reverse=True)
    for c in cands:
        if os.path.isfile(os.path.join(c, "kicad-cli" + EXE)):
            return c
    sys.exit("kicad-cli not found. Pass --kicad-bin or set KICAD_BIN.")


def find_kicad_python(bindir):
    for c in (
        os.path.join(bindir, "python" + EXE),
        "/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3",
    ):
        if os.path.isfile(c):
            return c
    for name in ("python3", "python"):
        w = shutil.which(name)
        if w and subprocess.run([w, "-c", "import pcbnew"], capture_output=True).returncode == 0:
            return w
    return None


def run(cmd, **kw):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=STEP_TIMEOUT_S, **kw)
    except subprocess.TimeoutExpired:
        return 124, "timed out after %d s: %s" % (STEP_TIMEOUT_S, os.path.basename(cmd[0]))
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def copy_project(src_dir, dst):
    keep = (".kicad_pcb", ".kicad_sch", ".kicad_pro", ".kicad_prl", ".kicad_dru", ".kicad_sym", ".kicad_wks")
    for name in os.listdir(src_dir):
        p = os.path.join(src_dir, name)
        if os.path.isfile(p) and (name.endswith(keep) or name in ("sym-lib-table", "fp-lib-table")):
            shutil.copy2(p, dst)
        elif os.path.isdir(p) and name.endswith(".pretty"):
            shutil.copytree(p, os.path.join(dst, name), dirs_exist_ok=True)


def copy_sheets(src_dir, dst, root_name):
    """Copy the hierarchical sheets that sit in subfolders. Without them ERC, netlist and parity are wrong.

    Returns the referenced sheets that could not be copied."""
    todo, seen, missing = [root_name], set(), []
    while todo:
        rel = os.path.normpath(todo.pop())
        if rel in seen:
            continue
        seen.add(rel)
        src = os.path.join(src_dir, rel)
        if rel.startswith("..") or os.path.isabs(rel) or not os.path.isfile(src):
            missing.append(rel)
            continue
        os.makedirs(os.path.dirname(os.path.join(dst, rel)) or dst, exist_ok=True)
        shutil.copy2(src, os.path.join(dst, rel))
        text = open(src, encoding="utf-8", errors="replace").read()
        for child in re.findall(r'\(property "Sheet ?file" "([^"]+)"', text):
            todo.append(os.path.join(os.path.dirname(rel), child))
    return missing


def inventory(src_dir):
    """Which manufacturing files exist next to the design. Name-based, so treat as a hint."""
    names = []
    for root, _, files in os.walk(src_dir):
        if ".git" in root:
            continue
        for f in files:
            names.append(os.path.relpath(os.path.join(root, f), src_dir))
    low = [n.lower() for n in names]

    def has(*pats):
        return [n for n, l in zip(names, low) if any(re.search(p, l) for p in pats)]

    return {
        "schematic_pdf": has(r"\.pdf$"),
        "gerber": has(r"\.(gbr|gtl|gbl|gts|gbs|gto|gbo|gko|gm1)$"),
        "drill": has(r"\.(drl|xln)$", r"drill.*\.txt$"),
        "bom": has(r"bom.*\.(csv|xlsx|xls|ods)$"),
        "placement": has(r"(pos|cpl|pick|place|centroid).*\.(csv|pos|txt)$", r"\.pos$"),
        "fab_notes": has(r"(fab|fabrication|readme).*\.(txt|md)$"),
    }


def summarize_drc(path):
    d = json.load(open(path, encoding="utf-8"))
    res = {"errors": 0, "warnings": 0, "unconnected": len(d.get("unconnected_items", [])), "by_type": [], "parity": []}
    groups = collections.defaultdict(list)
    for v in d.get("violations", []):
        groups[(v["severity"], v["type"])].append(v)
        res["errors" if v["severity"] == "error" else "warnings"] += 1
    for (sev, typ), vs in sorted(groups.items(), key=lambda kv: (kv[0][0] != "error", -len(kv[1]))):
        ex = [v["description"] + " | " + "; ".join(i["description"] for i in v["items"][:2]) for v in vs[:3]]
        res["by_type"].append({"severity": sev, "type": typ, "count": len(vs), "examples": ex})
    for v in d.get("schematic_parity", []):
        res["parity"].append(v["type"] + " | " + v["description"] + " | " + "; ".join(i["description"] for i in v["items"][:2]))
    return res


def summarize_erc(path):
    d = json.load(open(path, encoding="utf-8"))
    groups = collections.defaultdict(list)
    for s in d.get("sheets", []):
        for v in s.get("violations", []):
            groups[(v["severity"], v["type"])].append(v)
    res = []
    for (sev, typ), vs in sorted(groups.items(), key=lambda kv: (kv[0][0] != "error", -len(kv[1]))):
        ex = [v["description"] + " | " + "; ".join(i["description"] for i in v["items"][:2]) for v in vs[:2]]
        res.append({"severity": sev, "type": typ, "count": len(vs), "examples": ex})
    return res


def dump_netlist(xml_path, txt_path):
    r = ET.parse(xml_path).getroot()
    comps, lines = {}, ["# COMPONENTS  ref | value | footprint | datasheet"]
    for c in r.find("components"):
        ref = c.get("ref")
        comps[ref] = c.findtext("value") or ""
        lines.append("%s | %s | %s | %s" % (ref, comps[ref], c.findtext("footprint") or "", c.findtext("datasheet") or ""))
    lines += ["", "# NETS  name : ref.pin(pin function)"]
    single = []
    for n in r.find("nets"):
        nodes = list(n)
        lines.append("%s : %s" % (n.get("name"), " ".join(
            "%s.%s(%s)" % (x.get("ref"), x.get("pin"), x.get("pinfunction") or "") for x in nodes)))
        if len(nodes) == 1 and not n.get("name", "").startswith("unconnected-"):
            single.append(n.get("name"))
    open(txt_path, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    return comps, single, len(r.find("nets"))


def bom_refs(path):
    """Designators listed in a CSV BOM. Delimiter and column are detected."""
    raw = open(path, encoding="utf-8-sig", errors="replace").read()
    delim = max(";,\t", key=raw.count)
    rows = list(csv.reader(raw.splitlines(), delimiter=delim))
    if not rows:
        return None, None, set()
    head = [h.strip().lower() for h in rows[0]]
    col = next((i for i, h in enumerate(head) if re.search(r"designator|reference|^refs?$", h)), None)
    if col is None:
        return None, head, set()
    refs, empty_cols = set(), collections.Counter()
    for row in rows[1:]:
        if len(row) <= col:
            continue
        for ref in re.split(r"[,\s]+", row[col]):
            if ref:
                refs.add(ref)
        for i, h in enumerate(head):
            if i < len(row) and not row[i].strip():
                empty_cols[h] += 1
    n = len(rows) - 1
    all_empty = [h for h, c in empty_cols.items() if h and c == n]
    return all_empty, head, refs


def main():
    ap = argparse.ArgumentParser(description="Collect evidence for a KiCad design review.")
    ap.add_argument("target", help="project folder or .kicad_pcb file")
    ap.add_argument("--out", help="output folder (default: a new temp folder)")
    ap.add_argument("--bom", help="BOM CSV to cross-check against the board")
    ap.add_argument("--no-render", action="store_true", help="skip the 3D renders")
    ap.add_argument("--kicad-bin", help="folder that contains kicad-cli")
    a = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    tgt = os.path.abspath(a.target)
    src_dir = tgt if os.path.isdir(tgt) else os.path.dirname(tgt)
    pcbs = [tgt] if tgt.endswith(".kicad_pcb") else sorted(glob.glob(os.path.join(src_dir, "*.kicad_pcb")))
    if not pcbs:
        sys.exit("No .kicad_pcb found in " + src_dir)
    if len(pcbs) > 1:
        out("NOTE: several boards found, using", os.path.basename(pcbs[0]))
    stem = os.path.splitext(os.path.basename(pcbs[0]))[0]
    if os.path.exists(os.path.join(src_dir, "~" + stem + ".kicad_pcb.lck")):
        out("NOTE: the board is open in KiCad. The review runs on a copy of the last saved state.")

    work = os.path.abspath(a.out) if a.out else tempfile.mkdtemp(prefix="kicad_review_")
    os.makedirs(work, exist_ok=True)
    copy_project(src_dir, work)
    pcb = os.path.join(work, stem + ".kicad_pcb")
    sch = os.path.join(work, stem + ".kicad_sch")
    have_sch = os.path.isfile(sch)
    lost = copy_sheets(src_dir, work, stem + ".kicad_sch") if have_sch else []

    kbin = find_kicad_bin(a.kicad_bin)
    cli = os.path.join(kbin, "kicad-cli" + EXE)
    _, ver = run([cli, "version"])
    summary = {"board": os.path.basename(pcbs[0]), "source_dir": src_dir, "work_dir": work, "kicad": ver.strip()}

    out("=" * 72)
    out("KICAD DESIGN REVIEW EVIDENCE:", stem)
    out("source:", src_dir)
    out("work copy:", work, "(the source is not modified)")
    out("kicad-cli:", ver.strip())
    head = open(pcbs[0], encoding="utf-8", errors="replace").read(200)
    m = re.search(r"\(version (\d+)\)", head)
    summary["source_format"] = m.group(1) if m else "unknown"
    out("source file format:", summary["source_format"],
        "- DRC runs on a copy upgraded to the installed KiCad; rule behaviour can differ from the version the design was made in.")

    out("\n--- 1. FILES NEXT TO THE DESIGN (name-based hint) ---")
    inv = inventory(src_dir)
    summary["inventory"] = {k: len(v) for k, v in inv.items()}
    for k, v in inv.items():
        out("  %-14s %s" % (k, ("%d  e.g. %s" % (len(v), v[0])) if v else "MISSING"))

    run([cli, "pcb", "upgrade", pcb])
    if have_sch:
        run([cli, "sch", "upgrade", sch])
    if lost:
        out("WARNING: sheets not copied, ERC, netlist and parity are unreliable:", ", ".join(lost))
        summary["missing_sheets"] = lost

    out("\n--- 2. DRC (all severities, zones refilled%s) ---" % (", schematic parity" if have_sch else ""))
    drc_json = os.path.join(work, "drc.json")
    log, per_run, merged = "", [], None
    for i in range(DRC_RUNS):
        part = os.path.join(work, "drc_run%d.json" % (i + 1))
        cmd = [cli, "pcb", "drc", "--format", "json", "--severity-all", "--refill-zones", "-o", part, pcb]
        if have_sch:
            cmd.insert(6, "--schematic-parity")
        rc, log = run(cmd)
        if not os.path.isfile(part):
            continue
        d = json.load(open(part, encoding="utf-8"))
        os.remove(part)
        per_run.append(len(d.get("violations", [])))
        if merged is None:
            merged, seen = d, {violation_key(v) for v in d.get("violations", [])}
        else:
            for v in d.get("violations", []):
                if violation_key(v) not in seen:
                    seen.add(violation_key(v))
                    merged["violations"].append(v)
    if merged is not None:
        merged["review_note"] = "union of %d DRC runs; violations per run: %s" % (len(per_run), per_run)
        json.dump(merged, open(drc_json, "w", encoding="utf-8"), indent=1)
        drc = summarize_drc(drc_json)
        drc["violations_per_run"] = per_run
        summary["drc"] = drc
        if len(set(per_run)) > 1:
            out("  NOTE: DRC gave different counts on identical input %s. drc.json holds the union." % per_run)
            out("        Repeated footprint patterns may still be under-reported: check every instance by geometry.")
        out("  errors: %d   warnings: %d   unconnected: %d   parity issues: %d" % (
            drc["errors"], drc["warnings"], drc["unconnected"], len(drc["parity"])))
        for g in drc["by_type"]:
            out("  [%s] %s x%d" % (g["severity"], g["type"], g["count"]))
            if g["severity"] == "error":
                for e in g["examples"]:
                    out("        " + e)
        for p in drc["parity"][:20]:
            out("  [parity] " + p)
    else:
        out("  DRC FAILED:", log.strip()[-400:])

    if have_sch:
        out("\n--- 3. ERC ---")
        erc_json = os.path.join(work, "erc.json")
        run([cli, "sch", "erc", "--format", "json", "--severity-all", "-o", erc_json, sch])
        if os.path.isfile(erc_json):
            erc = summarize_erc(erc_json)
            summary["erc"] = erc
            for g in erc:
                out("  [%s] %s x%d" % (g["severity"], g["type"], g["count"]))
                if g["severity"] == "error":
                    for e in g["examples"]:
                        out("        " + e)
            lib_noise = sum(g["count"] for g in erc if g["type"] in ("lib_symbol_issues", "footprint_link_issues", "lib_symbol_mismatch"))
            if lib_noise:
                out("  note: %d of these are library-link warnings, expected when the project libraries are not installed here." % lib_noise)

        out("\n--- 4. NETLIST ---")
        net_xml = os.path.join(work, "netlist.xml")
        run([cli, "sch", "export", "netlist", "--format", "kicadxml", "-o", net_xml, sch])
        comps = {}
        if os.path.isfile(net_xml):
            comps, single, nnets = dump_netlist(net_xml, os.path.join(work, "netlist.txt"))
            summary["netlist"] = {"components": len(comps), "nets": nnets, "single_pin_nets": single}
            out("  components: %d   nets: %d   -> netlist.txt (read this for the electrical review)" % (len(comps), nnets))
            if single:
                out("  single-pin nets (not marked unconnected):", ", ".join(single[:20]))
    else:
        out("\n--- 3/4. No schematic with the same name as the board: ERC and netlist skipped ---")

    out("\n--- 5. BOARD STATISTICS ---")
    stats = None
    kpy = find_kicad_python(kbin)
    if kpy:
        rc, js = run([kpy, os.path.join(HERE, "board_stats.py"), pcb])
        try:
            stats = json.loads(js[js.index("{"):])
        except Exception:
            out("  board_stats failed:", js.strip()[-300:])
    else:
        out("  KiCad Python (pcbnew) not found: statistics skipped.")
    if stats:
        json.dump(stats, open(os.path.join(work, "board_stats.json"), "w", encoding="utf-8"), indent=1)
        fps = stats["footprints"]
        top = sum(1 for f in fps if f["side"] == "top")
        summary["stats"] = {k: stats[k] for k in ("size_mm", "copper_layers", "thickness_mm", "track_widths_mm", "vias_pad_drill_mm")}
        summary["stats"]["footprints"] = {"total": len(fps), "top": top, "bottom": len(fps) - top}
        out("  size: %s x %s mm   copper layers: %d   thickness: %s mm" % (
            stats["size_mm"][0], stats["size_mm"][1], stats["copper_layers"], stats["thickness_mm"]))
        out("  footprints: %d (top %d, bottom %d)  - includes logos, fiducials and mounting holes" % (len(fps), top, len(fps) - top))
        out("  track widths mm (count):", ", ".join("%s (%d)" % kv for kv in stats["track_widths_mm"].items()))
        out("  vias pad/drill mm (count):", ", ".join("%s (%d)" % kv for kv in stats["vias_pad_drill_mm"].items()))
        for key, v in stats["vias_pad_drill_mm"].items():
            pad, drill = map(float, key.split("/"))
            if (pad - drill) / 2 < 0.1:
                out("  CHECK: via %s has an annular ring of %.3f mm" % (key, (pad - drill) / 2))
        out("  per-net length, widths and via count -> board_stats.json")

    bom = a.bom
    if not bom and len(inv["bom"]) == 1 and inv["bom"][0].lower().endswith(".csv"):
        bom = os.path.join(src_dir, inv["bom"][0])
    if bom and stats:
        out("\n--- 6. BOM CROSS-CHECK (%s) ---" % os.path.basename(bom))
        empty, head, refs = bom_refs(bom)
        if empty is None:
            out("  no designator/reference column found. Header:", head)
        else:
            board = {f["ref"] for f in stats["footprints"]}
            only_pcb = sorted(board - refs)
            only_bom = sorted(refs - board)
            summary["bom"] = {"only_on_board": only_pcb, "only_in_bom": only_bom, "empty_columns": empty}
            out("  on board but not in BOM (%d): %s" % (len(only_pcb), ", ".join(only_pcb[:30]) or "-"))
            out("  in BOM but not on board (%d): %s" % (len(only_bom), ", ".join(only_bom[:30]) or "-"))
            if empty:
                out("  columns empty on every row:", ", ".join(empty), " <- no orderable part numbers if this is the supplier/MPN column")
    elif inv["bom"]:
        out("\n--- 6. BOM: pass --bom <csv> to cross-check (found: %s) ---" % ", ".join(inv["bom"][:3]))

    audit = os.path.join(HERE, "..", "..", "kicad-pcb-layout", "scripts", "layout_audit.py")
    if kpy and os.path.isfile(audit):
        out("\n--- 7. LAYOUT GEOMETRY AUDIT (sibling skill kicad-pcb-layout) ---")
        aj = os.path.join(work, "layout_audit.json")
        run([kpy, audit, pcb, "--json", aj])
        if os.path.isfile(aj):
            f = json.load(open(aj, encoding="utf-8"))["summary"]
            summary["layout_audit"] = f["findings"]
            out("  " + ", ".join("%s=%s" % kv for kv in f["findings"].items()))
            out("  teardrops=%s  zones=%s" % (f["counts"].get("teardrops"), f["counts"].get("zones")))

    if not a.no_render:
        out("\n--- 8. RENDERS ---")
        for side in ("top", "bottom"):
            png = os.path.join(work, "board_%s.png" % side)
            run([cli, "pcb", "render", "--side", side, "--quality", "high", "-w", "1600", "-h", "1200", "-o", png, pcb])
            out("  %s: %s" % (side, png if os.path.isfile(png) else "FAILED"))

    json.dump(summary, open(os.path.join(work, "summary.json"), "w", encoding="utf-8"), indent=1)
    out("\nAll raw results are in:", work)
    out("Next: read netlist.txt and do the electrical review by hand. This script does not judge the circuit.")


if __name__ == "__main__":
    main()
