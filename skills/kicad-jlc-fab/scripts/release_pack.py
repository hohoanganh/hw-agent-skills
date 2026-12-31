r"""Build the release package of a KiCad board, following references/release_package.md.

Usage (after jlc_export.py, and jlc_hand_solder.py if some parts are hand-soldered):
  python release_pack.py <KiCad project folder> --model ABC-1 --rev 0.1 --raw <jlc_export output>
         --dest <release root>/<MODEL>/<board> [--mfg <jlc_hand_solder output>] [--force]

Written to --dest:
  01_Schematic/<MODEL>_<REV>_Schematic.pdf
  02_Manufacturing/<MODEL>_<REV>_Gerber.zip, _BOM_JLC.csv, _CPL_JLC.csv, (_Hand_Solder.csv)
  03_Board_View/<MODEL>_<REV>_3D_top.png, _3D_bottom.png, _3D.step, _Silk_top.pdf, _Silk_bottom.pdf
  04_Source_Files/<MODEL>_<REV>_KiCad_source.zip
  <MODEL>_<REV>_Release.md (skeleton, only created when missing; the agent writes the content)

- The source project is only read: every kicad-cli command runs on a copy in a temporary folder.
- Files already in --dest are never overwritten (an ordered package is a record) unless --force is given.
- The Gerber zip comes from --raw (exported with the Drill/Place File Origin if the project uses it); BOM and CPL
  come from --mfg (default: --raw).
"""
import argparse
import datetime
import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import jlc_export  # noqa: E402

SRC_EXT = (".kicad_pro", ".kicad_sch", ".kicad_pcb", ".kicad_dru", ".kicad_sym", ".kicad_wks")
SRC_FILES = ("sym-lib-table", "fp-lib-table")
SRC_DIRS = (".pretty", ".3dshapes")


def find_cli(hint):
    cands = [hint] if hint else []
    if os.environ.get("KICAD_BIN"):
        cands.append(os.environ["KICAD_BIN"])
    for pat in (os.path.expandvars(r"%LOCALAPPDATA%\Programs\KiCad\*\bin"), r"C:\Program Files\KiCad\*\bin"):
        cands += sorted(glob.glob(pat), reverse=True)
    for c in cands:
        exe = os.path.join(c, "kicad-cli.exe" if os.name == "nt" else "kicad-cli")
        if os.path.isfile(exe):
            return exe
    sys.exit("kicad-cli not found. Pass --kicad-bin or set KICAD_BIN.")


def run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode:
        print("  kicad-cli ERROR (%d): %s" % (p.returncode, " ".join(cmd[1:4])))
        print("   ", (p.stdout + p.stderr).strip()[-400:])
    return p.returncode


def source_items(src):
    """Project source files: no backups, autosave, lock files, .kicad_prl or helper folders."""
    out = []
    for f in sorted(os.listdir(src)):
        p = os.path.join(src, f)
        if f.startswith(("~", "_autosave", "#")) or f.endswith("-backups"):
            continue
        if os.path.isfile(p) and (f.endswith(SRC_EXT) or f in SRC_FILES):
            out.append(f)
        elif os.path.isdir(p) and f.endswith(SRC_DIRS):
            out.append(f)
    return out


def main():
    ap = argparse.ArgumentParser(description="Build a KiCad release package (schematic PDF, JLC files, 3D images, STEP, sources).")
    ap.add_argument("project", help="KiCad project folder (holds the .kicad_pro)")
    ap.add_argument("--model", required=True, help="model code, e.g. ABC-1")
    ap.add_argument("--rev", required=True, help="revision as X.Y, e.g. 0.1")
    ap.add_argument("--raw", required=True, help="output folder of jlc_export.py (holds *_gerber.zip)")
    ap.add_argument("--mfg", help="output folder of jlc_hand_solder.py (BOM, CPL, Hand_Solder); default: --raw")
    ap.add_argument("--dest", required=True, help="release folder of the board: <release root>/<MODEL>/<board>")
    ap.add_argument("--kicad-bin")
    ap.add_argument("--force", action="store_true", help="allow overwriting files already in --dest")
    a = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    src = os.path.abspath(a.project)
    pros = glob.glob(os.path.join(src, "*.kicad_pro"))
    if len(pros) != 1:
        sys.exit("Need exactly one .kicad_pro in %s, found %d." % (src, len(pros)))
    stem = os.path.splitext(os.path.basename(pros[0]))[0]
    if glob.glob(os.path.join(src, "~*.lck")):
        print("WARNING: the project is open in KiCad (~*.lck present). The package uses the files on disk; unsaved edits are not in it.")
    pre = "%s_%s" % (a.model, a.rev)
    dest = os.path.abspath(a.dest)
    mfg = os.path.abspath(a.mfg or a.raw)
    raw = os.path.abspath(a.raw)
    d_sch, d_mfg, d_view, d_src = (os.path.join(dest, n) for n in
                                   ("01_Schematic", "02_Manufacturing", "03_Board_View", "04_Source_Files"))

    plan = {}  # destination -> source file
    gz = glob.glob(os.path.join(raw, "*_gerber.zip"))
    if len(gz) != 1:
        sys.exit("Need exactly one *_gerber.zip in --raw, found %d." % len(gz))
    # only pack what passed the electrical check, with board and schematic unchanged since
    try:
        st = json.load(open(os.path.join(raw, "electrical_check.json"), encoding="utf-8"))
    except (OSError, ValueError):
        sys.exit("No electrical_check.json in --raw: this package was not checked. Run jlc_export.py again.")
    if not st.get("ok"):
        sys.exit("The electrical check FAILED (electrical_check.json). Fix the board and run jlc_export.py again.")
    if st.get("zip") != hashlib.md5(open(gz[0], "rb").read()).hexdigest():
        sys.exit("The Gerber zip in --raw is not the one that was checked. Run jlc_export.py again.")
    now = jlc_export.md5_design(src, stem)
    diff = sorted(f for f in set(now) | set(st["design"]) if now.get(f) != st["design"].get(f))
    if diff:
        sys.exit("The design changed after the Gerbers were exported (%s). Run jlc_export.py again." % ", ".join(diff))
    print("Electrical check: PASSED" + (", nets allowed in pieces: " + ", ".join(st["open_ok"]) if st.get("open_ok") else ""))
    plan[os.path.join(d_mfg, pre + "_Gerber.zip")] = gz[0]
    for suf in ("_BOM_JLC.csv", "_CPL_JLC.csv", "_Hand_Solder.csv"):
        m = glob.glob(os.path.join(mfg, "*" + suf))
        if len(m) == 1:
            plan[os.path.join(d_mfg, pre + suf)] = m[0]
        elif suf != "_Hand_Solder.csv":
            print("WARNING: no *%s in %s (bare PCB order?)" % (suf, mfg))
    gen = [os.path.join(d_sch, pre + "_Schematic.pdf")] + [os.path.join(d_view, pre + s) for s in
           ("_3D_top.png", "_3D_bottom.png", "_3D.step", "_Silk_top.pdf", "_Silk_bottom.pdf")] + \
          [os.path.join(d_src, pre + "_KiCad_source.zip")]
    exist = [p for p in list(plan) + gen if os.path.exists(p)]
    if exist and not a.force:
        sys.exit("Already in --dest (an earlier package is a record and is not overwritten; add --force if sure):\n  " + "\n  ".join(exist))
    for d in (d_sch, d_mfg, d_view, d_src):
        os.makedirs(d, exist_ok=True)

    for dst, s in plan.items():
        shutil.copy2(s, dst)

    cli = find_cli(a.kicad_bin)
    items = source_items(src)
    with tempfile.TemporaryDirectory(prefix="release_pack_") as tmp:
        for f in items:
            p = os.path.join(src, f)
            (shutil.copytree if os.path.isdir(p) else shutil.copy2)(p, os.path.join(tmp, f))
        sch = os.path.join(tmp, stem + ".kicad_sch")
        pcb = os.path.join(tmp, stem + ".kicad_pcb")
        run([cli, "sch", "export", "pdf", "-o", gen[0], sch])
        for side, out in (("top", gen[1]), ("bottom", gen[2])):
            run([cli, "pcb", "render", "--side", side, "--quality", "high", "--floor", "--background", "opaque",
                 "-w", "2000", "-h", "1500", "-o", out, pcb])   # PNG is transparent by default: black in many viewers
        run([cli, "pcb", "export", "step", "--subst-models", "--no-dnp", "--force", "-o", gen[3], pcb])
        run([cli, "pcb", "export", "pdf", "--mode-single", "--layers", "F.Silkscreen,Edge.Cuts,F.Fab",
             "--ibt", "-o", gen[4], pcb])
        run([cli, "pcb", "export", "pdf", "--mode-single", "--mirror", "--layers", "B.Silkscreen,Edge.Cuts,B.Fab",
             "--ibt", "-o", gen[5], pcb])
    with zipfile.ZipFile(gen[6], "w", zipfile.ZIP_DEFLATED) as z:
        for f in items:
            p = os.path.join(src, f)
            if os.path.isdir(p):
                for root, _, fs in os.walk(p):
                    for x in fs:
                        fp = os.path.join(root, x)
                        z.write(fp, os.path.relpath(fp, src))
            else:
                z.write(p, f)

    notes = os.path.join(dest, pre + "_Release.md")
    if not os.path.exists(notes):
        rows = []
        for p in sorted(list(plan) + gen):
            if os.path.exists(p):
                rows.append("| `%s` | `%s` | |" % (os.path.basename(os.path.dirname(p)), os.path.basename(p)))
        with open(notes, "w", encoding="utf-8", newline="\n") as f:
            f.write("# %s REV %s: JLC order package (%s)\n\n" % (a.model, a.rev, datetime.date.today().isoformat()))
            f.write("Skeleton written by release_pack.py. Fill it in following references/release_package.md of kicad-jlc-fab.\n\n")
            f.write("## 1. Verdict\n\n## 2. Files in the package\n\n| Folder | File | Used for |\n|---|---|---|\n")
            f.write("\n".join(rows) + "\n\n**PCB order options:** (ask the person ordering, note the date they were settled)\n\n**Coordinate origin:**\n\n")
            f.write("## 3. To do on the JLC order page\n\n## 4. Parts bought separately, hand-soldered\n\n## 5. Changed since last time\n\n"
                    "## 6. Schematic\n")

    print("RELEASE PACKAGE:", pre, "->", dest)
    for p in sorted(list(plan) + gen + [notes]):
        rel = os.path.relpath(p, dest)
        print("  %-60s %s" % (rel, ("%d B" % os.path.getsize(p)) if os.path.exists(p) else "MISSING"))
    print("  sources in zip:", ", ".join(items))


if __name__ == "__main__":
    main()
