r"""Import symbol + footprint + 3D model from LCSC part numbers into a project-local KiCad library, then check it.

Usage:
  python lcsc_import.py --project <project folder> C83783 C2040 ... [--lib LCSC] [--no-table]

- The library goes to <project>\lib\<LIB>.kicad_sym, <LIB>.pretty, <LIB>.3dshapes. 3D models are referenced
  through ${KIPRJMOD}, so the project can move to another machine.
- Registers the library in the project's sym-lib-table and fp-lib-table (skipped with --no-table).
- Needs easyeda2kicad: looked up from the EASYEDA2KICAD environment variable, then PATH.
- Checks with KiCad's Python (check_lib.py) and renders symbol/footprint SVGs into <project>\lib\_check\.
"""
import argparse
import glob
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
EXE = ".exe" if os.name == "nt" else ""


def find_easyeda():
    for c in (os.environ.get("EASYEDA2KICAD"), shutil.which("easyeda2kicad")):
        if c and os.path.isfile(c):
            return c
    sys.exit("easyeda2kicad not found. Install it in a virtual environment: python -m venv <venv> && "
             "<venv>/bin/pip install easyeda2kicad (Windows: <venv>\\Scripts\\pip), then set EASYEDA2KICAD "
             "to the easyeda2kicad executable or put it on PATH")


def find_kicad_bin():
    for c in [os.environ.get("KICAD_BIN")] + sorted(glob.glob(os.path.expandvars(r"%LOCALAPPDATA%\Programs\KiCad\*\bin")), reverse=True) \
            + sorted(glob.glob(r"C:\Program Files\KiCad\*\bin"), reverse=True):
        if c and os.path.isfile(os.path.join(c, "kicad-cli" + EXE)):
            return c
    sys.exit("KiCad not found. Set KICAD_BIN.")


def add_table(path, kind, name, uri):
    """Add one entry to the project's sym-lib-table / fp-lib-table if it is not there yet."""
    head = "(%s_lib_table\n  (version 7)\n" % kind
    text = open(path, encoding="utf-8").read() if os.path.isfile(path) else head + ")\n"
    if '(name "%s")' % name in text:
        return False
    line = '  (lib (name "%s")(type "KiCad")(uri "%s")(options "")(descr "LCSC via easyeda2kicad"))\n' % (name, uri)
    i = text.rstrip().rfind(")")
    open(path, "w", encoding="utf-8", newline="\n").write(text[:i].rstrip("\n") + "\n" + line + ")\n")
    return True


def main():
    ap = argparse.ArgumentParser(description="Import LCSC parts into a project-local KiCad library and check them.")
    ap.add_argument("ids", nargs="+", help="LCSC part numbers, e.g. C83783")
    ap.add_argument("--project", required=True, help="KiCad project folder (contains the .kicad_pro)")
    ap.add_argument("--lib", default="LCSC", help="library name (default LCSC)")
    ap.add_argument("--no-table", action="store_true", help="do not edit sym-lib-table / fp-lib-table")
    ap.add_argument("--overwrite", action="store_true", help="overwrite parts already in the library with the same number")
    a = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    proj = os.path.abspath(a.project)
    ids = [i.strip().upper() for i in a.ids]
    if glob.glob(os.path.join(proj, "*.lck")) or glob.glob(os.path.join(proj, "~*.lck")):
        print("NOTE: the project is open in KiCad. After the import, close and reopen the project so KiCad reads the new library tables.")
    libdir = os.path.join(proj, "lib")
    os.makedirs(libdir, exist_ok=True)

    cmd = [find_easyeda(), "--full", "--project-relative", "--lcsc_id"] + ids + ["--output", os.path.join(libdir, a.lib)]
    if a.overwrite:
        cmd.append("--overwrite")
    p = subprocess.run(cmd, cwd=proj, capture_output=True, text=True, encoding="utf-8", errors="replace")
    log = (p.stdout or "") + (p.stderr or "")
    print("=" * 70)
    print("IMPORT FROM LCSC:", " ".join(ids), "->", libdir)
    for line in log.splitlines():
        if "[ERROR]" in line or "[WARNING]" in line or "already" in line.lower():
            print("  easyeda2kicad:", line.strip())

    if not a.no_table:
        s = add_table(os.path.join(proj, "sym-lib-table"), "sym", a.lib, "${KIPRJMOD}/lib/%s.kicad_sym" % a.lib)
        f = add_table(os.path.join(proj, "fp-lib-table"), "fp", a.lib, "${KIPRJMOD}/lib/%s.pretty" % a.lib)
        print("  project library tables: %s" % ("added " + a.lib if (s or f) else a.lib + " already present"))

    kbin = find_kicad_bin()
    r = subprocess.run([os.path.join(kbin, "python" + EXE), os.path.join(HERE, "check_lib.py"), proj, a.lib] + ids,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        items = json.loads(r.stdout)
    except Exception:
        sys.exit("check_lib.py failed: " + (r.stdout + r.stderr)[-500:])
    found = {i["lcsc"] for i in items}
    print("\n%-10s %-22s %-38s %5s %5s  %s" % ("LCSC", "symbol", "footprint", "pins", "pads", "pitch measured/name"))
    for i in items:
        print("%-10s %-22s %-38s %5s %5s  %s / %s" % (i["lcsc"], i["symbol"][:22], i["footprint"].split(":")[-1][:38],
              i["symbol_pins"], i.get("pads", "-"), i.get("pitch_measured", "-"), i.get("pitch_in_name", "-")))
    print()
    bad = 0
    for i in items:
        for w in i["warnings"]:
            bad += 1
            print("  WARNING %s: %s" % (i["lcsc"], w))
    for miss in sorted(set(ids) - found):
        bad += 1
        print("  ERROR %s: not in the library after import (wrong part number, or EasyEDA has no data)" % miss)
    if not bad:
        print("  No automatic warnings.")

    chk = os.path.join(libdir, "_check")
    os.makedirs(chk, exist_ok=True)
    cli = os.path.join(kbin, "kicad-cli" + EXE)
    subprocess.run([cli, "sym", "export", "svg", "-o", chk, os.path.join(libdir, a.lib + ".kicad_sym")], capture_output=True)
    subprocess.run([cli, "fp", "export", "svg", "-o", chk, os.path.join(libdir, a.lib + ".pretty")], capture_output=True)
    print("\nSymbol + footprint SVGs for a visual check:", chk)
    print("Still to do: compare pad sizes with the land pattern in each part's datasheet (the script does not read datasheets).")
    print("Data source: JLCEDA/EasyEDA official library (https://lceda.cn/, https://easyeda.com).")


if __name__ == "__main__":
    main()
