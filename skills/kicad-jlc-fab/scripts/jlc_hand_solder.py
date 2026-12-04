r"""Split hand-soldered parts out of the JLC BOM and CPL, writing them to <name>_Hand_Solder.csv.

Usage:
  python jlc_hand_solder.py --raw <jlc_export.py output folder> --dest <release package folder> [--refs J5,J6,RL1]

- Always rebuilds from the original export (--raw), never edits the package files step by step: when the
  decision changes (a part added to the hand-solder list, or given back to JLC to assemble) rerun with the new
  --refs list. No --refs = JLC assembles everything.
- The remaining BOM and CPL rows keep the content and order of the original.
- Do not upload Hand_Solder.csv to JLC. It is for buying and soldering yourself: LCSC part number and coordinates.
"""
import argparse
import collections
import csv
import glob
import os
import sys


def read(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.reader(f))


def write(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(rows)


def main():
    ap = argparse.ArgumentParser(description="Split hand-soldered parts out of the JLC BOM / CPL.")
    ap.add_argument("--raw", required=True, help="folder with <name>_BOM_JLC.csv and <name>_CPL_JLC.csv written by jlc_export.py")
    ap.add_argument("--dest", required=True, help="release package folder (BOM, CPL and Hand_Solder are written here)")
    ap.add_argument("--refs", default="", help="hand-soldered designators, comma separated")
    a = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    if os.path.abspath(a.raw) == os.path.abspath(a.dest):
        sys.exit("--raw and --dest must be two different folders (the original export must not be overwritten).")
    boms = glob.glob(os.path.join(a.raw, "*_BOM_JLC.csv"))
    if len(boms) != 1:
        sys.exit("Need exactly one *_BOM_JLC.csv in --raw, found %d." % len(boms))
    stem = os.path.basename(boms[0])[:-len("_BOM_JLC.csv")]
    bom = read(boms[0])
    cpl = read(os.path.join(a.raw, stem + "_CPL_JLC.csv"))
    hand = [r.strip() for r in a.refs.split(",") if r.strip()]
    dup = [r for r, n in collections.Counter(hand).items() if n > 1]
    if dup:
        sys.exit("Duplicates in --refs: " + ", ".join(dup))

    cpl_by_ref = {r[0]: r for r in cpl[1:]}
    bom_by_ref = {}
    for r in bom[1:]:
        for ref in r[1].split(","):
            bom_by_ref[ref.strip()] = r
    unknown = [r for r in hand if r not in cpl_by_ref and r not in bom_by_ref]
    if unknown:
        sys.exit("Not in the original BOM or CPL: " + ", ".join(unknown))

    hs = set(hand)
    bom_out, n_des = [bom[0]], 0
    for r in bom[1:]:
        refs = [x.strip() for x in r[1].split(",") if x.strip()]
        keep = [x for x in refs if x not in hs]
        if not keep:
            continue
        n_des += len(keep)
        bom_out.append(r if len(keep) == len(refs) else [r[0], ",".join(keep)] + r[2:])
    cpl_out = [cpl[0]] + [r for r in cpl[1:] if r[0] not in hs]
    hand_out = [["Comment", "Designator", "Footprint", "LCSC Part #", "Mid X", "Mid Y", "Layer", "Rotation"]]
    for ref in sorted(hand, key=lambda x: (x.rstrip("0123456789"), int("0" + x[len(x.rstrip("0123456789")):]))):
        b = bom_by_ref.get(ref, ["?", ref, "?", ""])
        c = cpl_by_ref.get(ref, [ref, "", "", "", ""])
        hand_out.append([b[0], ref, b[2], b[3] or "-"] + c[1:5])

    os.makedirs(a.dest, exist_ok=True)
    write(os.path.join(a.dest, stem + "_BOM_JLC.csv"), bom_out)
    write(os.path.join(a.dest, stem + "_CPL_JLC.csv"), cpl_out)
    hpath = os.path.join(a.dest, stem + "_Hand_Solder.csv")
    if hand:
        write(hpath, hand_out)
    elif os.path.isfile(hpath):
        os.remove(hpath)

    sides = collections.Counter(r[3] for r in cpl_out[1:])
    bom_refs = {x.strip() for r in bom_out[1:] for x in r[1].split(",")}
    cpl_refs = {r[0] for r in cpl_out[1:]}
    print("PACKAGE:", stem)
    print("  BOM  : %d rows, %d designators (original %d rows)" % (len(bom_out) - 1, n_des, len(bom) - 1))
    print("  CPL  : %d parts, top %d, bottom %d (original %d)"
          % (len(cpl_out) - 1, sides.get("Top", 0), sides.get("Bottom", 0), len(cpl) - 1))
    print("  Hand solder: %d parts -> %s" % (len(hand), hpath if hand else "none, no file written"))
    for r in hand_out[1:]:
        print("    %-6s %-28s %-10s %s" % (r[1], r[0][:28], r[3], r[6] or "not in CPL"))
    only_c, only_b = sorted(cpl_refs - bom_refs), sorted(bom_refs - cpl_refs)
    print("  BOM - CPL mismatches: %d" % (len(only_c) + len(only_b)))
    if only_c:
        print("    only in CPL:", ", ".join(only_c[:25]))
    if only_b:
        print("    only in BOM:", ", ".join(only_b[:25]))
    print("  Remember: update the row / part counts in the fabrication notes, and upload BOTH BOM and CPL to JLC again.")


if __name__ == "__main__":
    main()
