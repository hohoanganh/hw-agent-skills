"""Statistics for an Altium Gerber set (RS-274X) and its drill files.

Prints per layer: unit, aperture count, flash count, region count and the
smallest drawn trace width. Prints the board bounding box from the GKO layer,
the drill report (DRR) and the drill tool table (TXT).

Usage: python gerber_stats.py <gerber-folder>
"""
import argparse
import glob
import os
import re
import sys

# --- House defaults: adjust to your own --------------------------------------
# Layers that must be present for a 2-layer board.
REQUIRED = ["GTL", "GBL", "GTS", "GBS", "GTO", "GKO", "TXT"]
# Plated drills below this size (mm) get a note. The value is the 0.3 mm via
# drill house default with a small tolerance for inch rounding.
PTH_NOTE_BELOW_MM = 0.299
PTH_NOTE = ("  << below 0.3 mm (house default; JLCPCB 2-layer minimum as the author "
            "reads it). Author's experience: 0.2 mm was still accepted. Note only")
# -----------------------------------------------------------------------------

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass

ap_cli = argparse.ArgumentParser(
    description="Statistics for an Altium Gerber set (RS-274X) and drill files: "
                "units, apertures, flashes, smallest trace, board size from GKO, "
                "drill tools.")
ap_cli.add_argument("gerber_folder", help="folder with the extracted Gerber and drill files")
d = ap_cli.parse_args().gerber_folder

files = {os.path.splitext(f)[1].upper().lstrip("."): f for f in glob.glob(os.path.join(d, "*.*"))}

LAYER_NAMES = {"GTL": "Top copper", "GBL": "Bottom copper", "GTS": "Top mask", "GBS": "Bottom mask",
               "GTO": "Top silk", "GBO": "Bottom silk", "GTP": "Top paste", "GBP": "Bottom paste",
               "GKO": "Keepout/outline", "GM1": "Mech 1"}
need = REQUIRED
missing = [n for n in need if n not in files]
if missing: print("!! MISSING FILES:", missing)

def parse(f):
    t = open(f, encoding="latin-1").read()
    unit = "IN" if "%MOIN*%" in t else ("MM" if "%MOMM*%" in t else "?")
    scale = 25.4 if unit == "IN" else 1.0
    fs = re.search(r"%FSLAX(\d)(\d)Y", t)
    dec = int(fs.group(2)) if fs else 5
    div = 10 ** dec
    ap = dict(re.findall(r"%ADD(\d+)([A-Za-z]+,[^*]*)\*%", t))
    return t, unit, scale, div, ap

for ext in ["GTL", "GBL", "GTS", "GBS", "GTO", "GBO", "GTP", "GBP", "GKO"]:
    if ext not in files: continue
    t, unit, scale, div, ap = parse(files[ext])
    # aperture selected before a draw command (D01) -> trace width
    cur = None; draw_ap = set(); flash = 0
    for ln in t.splitlines():
        m = re.match(r"^D(\d+)\*$", ln)
        if m and int(m.group(1)) >= 10:  # D01/D02/D03 are draw commands, not aperture selects
            cur = m.group(1); continue
        if re.search(r"D0?1\*", ln) and cur: draw_ap.add(cur)
        flash += len(re.findall(r"D0?3\*", ln))
    trace_w = []
    for a in draw_ap:
        pa = ap.get(a, "")
        m = re.match(r"C,([\d.]+)", pa)
        if m: trace_w.append(float(m.group(1)) * scale)
    tw = ("min trace %.3f mm" % min(trace_w)) if trace_w else ""
    print("%-4s %-15s unit=%s apertures=%-3d flashes=%-4d regions=%-3d %s"
          % (ext, LAYER_NAMES.get(ext, ""), unit, len(ap), flash, t.count("G36*"), tw))

# board size from GKO
if "GKO" in files:
    t, unit, scale, div, ap = parse(files["GKO"])
    xs, ys = [], []
    for m in re.finditer(r"X(-?\d+)|Y(-?\d+)", t):
        if m.group(1): xs.append(int(m.group(1)))
        if m.group(2): ys.append(int(m.group(2)))
    if xs and ys:
        print("\nGKO bbox (whole panel): %.1f x %.1f mm"
              % ((max(xs) - min(xs)) / div * scale, (max(ys) - min(ys)) / div * scale))

# drill
if "DRR" in files:
    print("\n=== DRR (drill report) ==="); print(open(files["DRR"], encoding="latin-1").read())
if "TXT" in files:
    t = open(files["TXT"], encoding="latin-1").read()
    if "M48" in t:
        metric = "METRIC" in t  # Altium usually exports INCH
        plated = None; sizes = {}
        for ln in t.splitlines():
            if "TYPE=NON_PLATED" in ln: plated = False
            elif "TYPE=PLATED" in ln: plated = True
            m = re.match(r"^T0*(\d+)(?:F\d+)?(?:S\d+)?C([\d.]+)", ln)
            if m: sizes[m.group(1)] = (float(m.group(2)) * (1 if metric else 25.4), plated)
        print("=== Drill tools (from TXT) ===")
        for k, (mm, pl) in sorted(sizes.items(), key=lambda kv: int(kv[0])):
            flag = "PTH" if pl else "NPTH"
            warn = PTH_NOTE if pl and mm < PTH_NOTE_BELOW_MM else ""
            print(" T%-3s %.3f mm  %s%s" % (k, mm, flag, warn))
