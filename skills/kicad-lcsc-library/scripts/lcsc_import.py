r"""Import symbol + footprint + 3D model from LCSC part numbers into the project's own KiCad library, then check it.

Rule: one library per project, holding only the parts that project uses (kicad-schematic, drawing_rules.md
section 4). So the parts go into <project>/<LIB>.kicad_sym, <LIB>.pretty, <LIB>.3dshapes, the same library the
rest of the project uses, not into a separate "LCSC" library.

Usage:
  python lcsc_import.py --project <project folder> C83783 C2040 ... [--lib NAME] [--overwrite] [--no-table]

- NAME defaults to the stem of the .kicad_pro (the project library). A part already in the library with the same
  symbol / footprint name is kept unless --overwrite.
- easyeda2kicad writes into a staging library <project>/lib/_import first; check_lib.py checks it there, then the
  parts are merged into the project library (Footprint fields and 3D paths rewritten to NAME) and the staging
  files are deleted. Symbol / footprint SVGs for the visual check stay in <project>/lib/_check/.
- 3D models are referenced through ${KIPRJMOD}, so the project can move to another machine.
- Adds NAME to sym-lib-table / fp-lib-table if missing (skipped with --no-table).
- Needs easyeda2kicad: looked up from the EASYEDA2KICAD environment variable, then PATH.
"""
import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
EXE = ".exe" if os.name == "nt" else ""
STAGE = "_import"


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
    line = '  (lib (name "%s")(type "KiCad")(uri "%s")(options "")(descr "Project library"))\n' % (name, uri)
    i = text.rstrip().rfind(")")
    open(path, "w", encoding="utf-8", newline="\n").write(text[:i].rstrip("\n") + "\n" + line + ")\n")
    return True


def block_end(s, i):
    d = 0
    while True:
        c = s[i]
        if c == '"':
            i += 1
            while s[i] != '"':
                i += 2 if s[i] == "\\" else 1
        elif c == "(":
            d += 1
        elif c == ")":
            d -= 1
            if d == 0:
                return i + 1
        i += 1


def top_symbols(text):
    """name -> (start, end) of every top-level (symbol ...) in a .kicad_sym text."""
    out, i = {}, text.index("(", 1)
    while True:
        m = re.compile(r'\(symbol "([^"]+)"').search(text, i)
        if not m:
            return out
        e = block_end(text, m.start())
        out[m.group(1)] = (m.start(), e)
        i = e


def merge(proj, lib, overwrite, cli):
    """Move the staging library into the project library. Returns (symbols added, footprints added, skipped)."""
    stage = os.path.join(proj, "lib", STAGE)
    added_s, added_f, skipped = [], [], []
    # 3D models
    shapes = os.path.join(proj, lib + ".3dshapes")
    if os.path.isdir(stage + ".3dshapes"):
        os.makedirs(shapes, exist_ok=True)
        for f in os.listdir(stage + ".3dshapes"):
            dst = os.path.join(shapes, f)
            if overwrite or not os.path.exists(dst):
                shutil.copy2(os.path.join(stage + ".3dshapes", f), dst)

    def relib(t):
        t = t.replace('"%s:' % STAGE, '"%s:' % lib)
        return re.sub(r'\$\{KIPRJMOD\}/(?:\./)?lib/%s\.3dshapes/' % STAGE, "${KIPRJMOD}/%s.3dshapes/" % lib, t)

    # footprints
    pretty = os.path.join(proj, lib + ".pretty")
    os.makedirs(pretty, exist_ok=True)
    for f in sorted(glob.glob(os.path.join(stage + ".pretty", "*.kicad_mod"))):
        dst = os.path.join(pretty, os.path.basename(f))
        if os.path.exists(dst) and not overwrite:
            skipped.append("footprint " + os.path.basename(f)[:-10])
            continue
        open(dst, "w", encoding="utf-8", newline="\n").write(relib(open(f, encoding="utf-8").read()))
        added_f.append(os.path.basename(f)[:-10])
    # symbols
    src = open(stage + ".kicad_sym", encoding="utf-8").read()
    path = os.path.join(proj, lib + ".kicad_sym")
    dst = open(path, encoding="utf-8", newline="").read() if os.path.exists(path) else \
        '(kicad_symbol_lib\n\t(version 20251024)\n\t(generator "kicad_symbol_editor")\n\t(generator_version "10.0")\n)\n'
    have = top_symbols(dst)
    for name, (a, b) in top_symbols(src).items():
        blk = relib(src[a:b])
        if name in have:
            if not overwrite:
                skipped.append("symbol " + name)
                continue
            x, y = top_symbols(dst)[name]
            dst = dst[:x] + blk + dst[y:]
        else:
            i = dst.rstrip().rfind(")")
            dst = dst[:i].rstrip() + "\n\t" + blk + "\n)\n"
        added_s.append(name)
    open(path, "w", encoding="utf-8", newline="\n").write(dst)
    subprocess.run([cli, "sym", "upgrade", "--force", path], capture_output=True)
    for p in glob.glob(stage + ".*"):
        shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)
    return added_s, added_f, skipped


def main():
    ap = argparse.ArgumentParser(description="Import LCSC parts into the project library and check them.")
    ap.add_argument("ids", nargs="+", help="LCSC part numbers, e.g. C83783")
    ap.add_argument("--project", required=True, help="KiCad project folder (contains the .kicad_pro)")
    ap.add_argument("--lib", help="project library name (default: stem of the .kicad_pro)")
    ap.add_argument("--no-table", action="store_true", help="do not edit sym-lib-table / fp-lib-table")
    ap.add_argument("--overwrite", action="store_true", help="replace parts already in the library with the same name")
    a = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    proj = os.path.abspath(a.project)
    if not a.lib:
        pro = glob.glob(os.path.join(proj, "*.kicad_pro"))
        if len(pro) != 1:
            sys.exit("give --lib: found %d .kicad_pro files in %s" % (len(pro), proj))
        a.lib = os.path.splitext(os.path.basename(pro[0]))[0]
    ids = [i.strip().upper() for i in a.ids]
    if glob.glob(os.path.join(proj, "*.lck")) or glob.glob(os.path.join(proj, "~*.lck")):
        sys.exit("The project is open in KiCad (a .lck file exists). Close it first: the import writes the project library.")
    libdir = os.path.join(proj, "lib")
    os.makedirs(libdir, exist_ok=True)
    for p in glob.glob(os.path.join(libdir, STAGE + ".*")):
        shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)

    cmd = [find_easyeda(), "--full", "--project-relative", "--lcsc_id"] + ids + ["--output", os.path.join(libdir, STAGE)]
    p = subprocess.run(cmd, cwd=proj, capture_output=True, text=True, encoding="utf-8", errors="replace")
    log = (p.stdout or "") + (p.stderr or "")
    print("=" * 70)
    print("IMPORT FROM LCSC:", " ".join(ids), "-> project library", a.lib)
    for line in log.splitlines():
        if "[ERROR]" in line or "[WARNING]" in line:
            print("  easyeda2kicad:", line.strip())
    if not os.path.exists(os.path.join(libdir, STAGE + ".kicad_sym")):
        sys.exit("nothing imported")

    kbin = find_kicad_bin()
    cli = os.path.join(kbin, "kicad-cli" + EXE)
    r = subprocess.run([os.path.join(kbin, "python" + EXE), os.path.join(HERE, "check_lib.py"), proj, STAGE] + ids,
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
    subprocess.run([cli, "sym", "export", "svg", "-o", chk, os.path.join(libdir, STAGE + ".kicad_sym")], capture_output=True)
    subprocess.run([cli, "fp", "export", "svg", "-o", chk, os.path.join(libdir, STAGE + ".pretty")], capture_output=True)

    s, f, skipped = merge(proj, a.lib, a.overwrite, cli)
    print("\nMerged into %s: symbols %s; footprints %s" % (a.lib, ", ".join(s) or "none", ", ".join(f) or "none"))
    for k in skipped:
        print("  kept the existing %s (use --overwrite to replace it)" % k)
    if not a.no_table:
        t1 = add_table(os.path.join(proj, "sym-lib-table"), "sym", a.lib, "${KIPRJMOD}/%s.kicad_sym" % a.lib)
        t2 = add_table(os.path.join(proj, "fp-lib-table"), "fp", a.lib, "${KIPRJMOD}/%s.pretty" % a.lib)
        print("  library tables: %s" % ("added " + a.lib if (t1 or t2) else a.lib + " already present"))
    print("\nSymbol + footprint SVGs for a visual check:", chk)
    print("Still to do: compare pad sizes with the land pattern in each part's datasheet (the script does not read datasheets).")
    print("Data source: JLCEDA/EasyEDA official library (https://lceda.cn/, https://easyeda.com).")


if __name__ == "__main__":
    main()
