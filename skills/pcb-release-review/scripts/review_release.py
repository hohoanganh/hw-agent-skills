"""Run every automatic step of a PCB release review in one call.

Steps: file inventory with timestamps, fabrication notes, schematic (optional
render), Gerber/drill statistics, BOM vs pick-and-place cross-check, board view
listing. Run this first on every review. Read images (schematic, board views)
only after reading this text output and finding something that needs a visual
check.

Usage: python review_release.py <release-folder> [--render-schematic]
"""
import argparse
import glob
import os
import shutil
import subprocess
import sys
from datetime import datetime

# --- House defaults: adjust to your own release layout ----------------------
# Sub-folders expected inside the release folder.
SCH_DIR = "01_Schematic"
MFG_DIR = "02_Manufacturing"
VIEW_DIR = "03_Board_View"
SRC_DIR = "04_Source_Files"
RELEASE_DIRS = [SCH_DIR, MFG_DIR, VIEW_DIR, SRC_DIR]
# File name patterns inside MFG_DIR. First pattern that matches wins.
FAB_NOTES_GLOB = "Fabrication_Notes_*.txt"
BOM_GLOBS = ["Bill of Materials*.xlsx", "*.xlsx"]
PNP_GLOBS = ["Pick Place*.csv", "*.csv"]
# Scratch folder for extracted Gerbers and rendered pages, created next to
# the release folder.
TMP_DIR_NAME = "_review_tmp"
# UnRAR lookup order: environment variable UNRAR, then PATH, then these paths.
UNRAR_DEFAULT_PATHS = [
    r"C:\Program Files\WinRAR\UnRAR.exe",
    r"C:\Program Files (x86)\WinRAR\UnRAR.exe",
]
# -----------------------------------------------------------------------------

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass

SKILL_DIR = os.path.dirname(os.path.abspath(__file__))


def find_unrar():
    env = os.environ.get("UNRAR")
    if env:
        if os.path.exists(env):
            return env
        found = shutil.which(env)
        if found:
            return found
    for name in ("unrar", "UnRAR"):
        found = shutil.which(name)
        if found:
            return found
    return next((p for p in UNRAR_DEFAULT_PATHS if os.path.exists(p)), None)


ap = argparse.ArgumentParser(
    description="Run the automatic part of a PCB release review: inventory, "
                "fabrication notes, Gerber/drill statistics, BOM vs "
                "pick-and-place cross-check, board view listing.")
ap.add_argument("release_folder",
                help="release folder that holds %s" % ", ".join(RELEASE_DIRS))
ap.add_argument("--render-schematic", action="store_true",
                help="also render the schematic PDF to PNG at 150 dpi "
                     "(needs PyMuPDF)")
args = ap.parse_args()

electronics = args.release_folder.rstrip("\\/")
render_schematic = args.render_schematic
tmp = os.path.join(electronics, "..", TMP_DIR_NAME)


def find(pattern):
    return sorted(glob.glob(os.path.join(electronics, pattern)))


print("=" * 70)
print("REVIEW RELEASE:", electronics)
print("=" * 70)

# 1) Inventory + timeline ------------------------------------------------
print("\n--- 1. FILE INVENTORY ---")
for d in RELEASE_DIRS:
    p = os.path.join(electronics, d)
    if not os.path.isdir(p):
        print(f"!! MISSING FOLDER: {d}")
        continue
    files = os.listdir(p)
    if not files:
        print(f"!! EMPTY FOLDER: {d}")
        continue
    for f in files:
        fp = os.path.join(p, f)
        if os.path.isdir(fp):
            continue
        ts = datetime.fromtimestamp(os.path.getmtime(fp)).strftime("%Y-%m-%d %H:%M")
        sz = os.path.getsize(fp) / 1024
        print(f"  {d}/{f:<55} {sz:9.1f} KB  {ts}")

# 2) Fabrication notes -----------------------------------------------------
print("\n--- 2. FABRICATION NOTES ---")
fab = find(MFG_DIR + "/" + FAB_NOTES_GLOB)
if fab:
    print("FOUND:", fab[0])
    print(open(fab[0], encoding="utf-8", errors="replace").read())
else:
    print(f"!! NO {FAB_NOTES_GLOB} in {MFG_DIR}.")
    print("   ASK the user, then create this file. First question: BOARD THICKNESS")
    print("   (a wrong thickness does not fit the enclosure). Also: mask colour,")
    print("   surface finish, list of no-BOM parts.")

# 3) Schematic ---------------------------------------------------------
print("\n--- 3. SCHEMATIC ---")
sch = find(SCH_DIR + "/*.pdf")
if sch:
    print("File:", sch[0])
    if render_schematic:
        os.makedirs(tmp, exist_ok=True)
        sys.stdout.flush()
        subprocess.run([sys.executable, os.path.join(SKILL_DIR, "render_pdf.py"), sch[0], tmp, "150"])
    else:
        print("(not rendered. Read images only when a specific circuit needs a visual")
        print(" check: call render_pdf.py directly or rerun with --render-schematic)")
else:
    print("!! MISSING SCHEMATIC PDF")

# 4) Gerber --------------------------------------------------------------
print("\n--- 4. GERBER + DRILL ---")
rar = find(MFG_DIR + "/*.rar") + find(MFG_DIR + "/*.zip")
if rar:
    gdir = os.path.join(tmp, "gerber")
    os.makedirs(gdir, exist_ok=True)
    unrar = find_unrar()
    if rar[0].lower().endswith(".rar") and unrar:
        subprocess.run([unrar, "x", "-y", rar[0], gdir + os.sep],
                        capture_output=True, text=True)
    elif rar[0].lower().endswith(".zip"):
        import zipfile
        zipfile.ZipFile(rar[0]).extractall(gdir)
    else:
        print("!! UnRAR not found (set UNRAR or add unrar to PATH), cannot extract", rar[0])
        gdir = None
    if gdir:
        subdirs = [os.path.join(gdir, d) for d in os.listdir(gdir)
                   if os.path.isdir(os.path.join(gdir, d))]
        real_dir = subdirs[0] if len(subdirs) == 1 else gdir
        sys.stdout.flush()
        subprocess.run([sys.executable, os.path.join(SKILL_DIR, "gerber_stats.py"), real_dir])
else:
    print("!! MISSING GERBER ARCHIVE (.rar/.zip)")

# 5) BOM + pick and place ----------------------------------------------------
print("\n--- 5. BOM + PICK AND PLACE ---")
bom = next((r for r in (find(MFG_DIR + "/" + g) for g in BOM_GLOBS) if r), [])
pnp = next((r for r in (find(MFG_DIR + "/" + g) for g in PNP_GLOBS) if r), [])
if bom and pnp:
    sys.stdout.flush()
    subprocess.run([sys.executable, os.path.join(SKILL_DIR, "check_bom_pnp.py"), bom[0], pnp[0]])
else:
    print(f"!! MISSING BOM (.xlsx) or pick-and-place (.csv) in {MFG_DIR}")

# 6) Board view ------------------------------------------------------------
print("\n--- 6. BOARD VIEW ---")
bv = find(VIEW_DIR + "/*.png") + find(VIEW_DIR + "/*.jpg")
for f in bv:
    print(" ", f)
if not bv:
    print("!! MISSING board view images")

print("\n" + "=" * 70)
print("AUTOMATIC STEPS DONE. Read the output above first. Read images (schematic")
print("crop at 600 dpi, board view PNG) only for the SPECIFIC items that need a")
print("visual check.")
