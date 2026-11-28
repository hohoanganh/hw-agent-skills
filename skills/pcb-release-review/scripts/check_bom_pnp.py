"""Read an Altium BOM (.xlsx) and a pick-and-place CSV, then cross-check designators.

The xlsx is read as raw XML. Recent openpyxl versions often FAIL on xlsx files
exported by Altium (CellStyle 'xxid'), so this script does not use openpyxl.

Usage: python check_bom_pnp.py <BOM.xlsx> <PickPlace.csv>
"""
import argparse
import csv
import io
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

# BOM columns printed per line, by Altium column title. Adjust to your BOM template.
BOM_COLUMNS = ["Comment", "Designator", "Footprint", "LCSC Part Number",
               "Manufacturer Part Number", "Quantity", "Package"]
# Designator prefixes whose rotation is listed for the assembly preview check.
ROTATION_PREFIXES = ("U", "Q", "D")

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"

def read_xlsx_rows(path):
    z = zipfile.ZipFile(path)
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        t = ET.fromstring(z.read("xl/sharedStrings.xml"))
        for si in t.findall(NS + "si"):
            shared.append("".join(e.text or "" for e in si.iter(NS + "t")))
    rows = []
    for n in sorted(x for x in z.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", x)):
        t = ET.fromstring(z.read(n))
        for row in t.iter(NS + "row"):
            vals = {}
            for c in row.findall(NS + "c"):
                col = re.match(r"[A-Z]+", c.get("r")).group()
                v = c.find(NS + "v"); isel = c.find(NS + "is")
                if c.get("t") == "s" and v is not None: val = shared[int(v.text)]
                elif isel is not None: val = "".join(e.text or "" for e in isel.iter(NS + "t"))
                elif v is not None: val = v.text or ""
                else: val = ""
                if val.strip(): vals[col] = val.strip()
            if vals: rows.append(vals)
    return rows

ap = argparse.ArgumentParser(
    description="Read an Altium BOM (.xlsx, raw XML, no openpyxl) and a "
                "pick-and-place CSV, then cross-check designators.")
ap.add_argument("bom", help="BOM exported by Altium (.xlsx) with a 'Designator' column")
ap.add_argument("pnp", help="pick-and-place CSV exported by Altium")
args = ap.parse_args()
bom_path, pnp_path = args.bom, args.pnp

# ---- BOM ----
rows = read_xlsx_rows(bom_path)
header_i = next(i for i, r in enumerate(rows) if "Designator" in r.values())
hdr = rows[header_i]
cols = {v: k for k, v in hdr.items()}  # column title -> column letter
print("=== BOM (%d part lines) ===" % (len(rows) - header_i - 1))
bom_des = []
for r in rows[header_i + 1:]:
    des = r.get(cols.get("Designator", ""), "")
    parts = [d.strip() for d in des.split(",") if d.strip()]
    bom_des += parts
    qty = r.get(cols.get("Quantity", ""), "")
    line = " | ".join(r.get(cols.get(c, ""), "") for c in BOM_COLUMNS)
    print(" " + line)
    if qty and int(float(qty)) != len(parts):
        print("   !! Quantity=%s but %d designators listed" % (qty, len(parts)))

# ---- Pick and place ----
txt = open(pnp_path, encoding="utf-8-sig", errors="replace").read()
lines = txt.splitlines()
hdr_i = next((i for i, l in enumerate(lines) if l.lstrip().startswith('"Designator"') or l.lstrip().startswith("Designator")), None)
if hdr_i is None:
    sys.exit("No Designator header line found in the pick-and-place file")
if hdr_i > 0:
    print('\n!! Pick-and-place file has %d Altium preamble lines. REMOVE them before uploading to JLCPCB (line 1 must be "Designator",...)' % hdr_i)
pnp = list(csv.DictReader(io.StringIO("\n".join(lines[hdr_i:]))))
layers = {}
for r in pnp:
    layers.setdefault(r.get("Layer", "?"), []).append(r["Designator"])
print("\n=== Pick and place: %d parts ===" % len(pnp))
for lay, ds in layers.items():
    print(" %s: %d: %s" % (lay, len(ds), ", ".join(sorted(ds))))
print("\n Rotation of %s parts (check again on the JLCPCB placement preview):" % "/".join(ROTATION_PREFIXES))
for r in pnp:
    if r["Designator"].startswith(ROTATION_PREFIXES):
        print("  %-5s rot=%s" % (r["Designator"], r.get("Rotation", "?")))

# ---- Cross-check ----
pnp_des = [r["Designator"] for r in pnp]
only_bom = sorted(set(bom_des) - set(pnp_des))
only_pnp = sorted(set(pnp_des) - set(bom_des))
print("\n=== CROSS-CHECK ===")
print(" In BOM, not in pick-and-place (THT/DNP?):", only_bom or "none")
print(" In pick-and-place, not in BOM (may be NO-BOM parts, e.g. hand-soldered")
print("  connectors. Do NOT assume an error, ask the user to confirm):", only_pnp or "none")
if not only_bom and not only_pnp:
    print(" -> designators match 100%")
