r"""Build the project's own symbol library from the symbols the schematic uses, and point every symbol at it.

Rule (references/drawing_rules.md section 4): one library per project, holding only the parts that project uses,
so that fixing a symbol for this board never changes another board.

The definitions are taken from the `lib_symbols` cache inside the sheets, which is exactly what is drawn now, so
the sheets look the same afterwards. Every symbol instance gets lib_id `<LIB>:<name>`, every Footprint field
`<anything>:<fp>` becomes `<LIB>:<fp>` (pair it with kicad-pcb-layout/scripts/project_lib_fp.py, which exports the
footprints into `<LIB>.pretty`). Unused cache entries are dropped.

Names: the part name after the library nickname; names made by KiCad's Altium importer
(`root_0_mirrored_PC817_MyLib.SchLib`, `root_1_BC817_MyLib.IntLib`, `+3V3_BAR`) are shortened; `/` and `:` in a
name become `_`. Symbols that end with the same name and identical
graphics and pins are merged into one; same name but different drawing gets `_2`, `_3`. Give a JSON file
{"old short name": "new name"} with --names to name shared symbols by function (`R`, `C`, `LED`): a capacitor
symbol named after a 100 nF part number but used for 10 uF parts misleads every reader.

Usage (run on a copy, dry run first):
  python project_lib_sym.py <project dir> [--lib NAME] [--names names.json] [--write] [--keep-tables]
Default NAME is the stem of the .kicad_pro. With --write: writes <NAME>.kicad_sym, rewrites the *.kicad_sch
(line endings kept), replaces sym-lib-table by one entry (unless --keep-tables), and runs
`kicad-cli sym upgrade` on the new library when kicad-cli is found.
Prove it afterwards: netlist before/after (net_groups.py), PDF of the sheets before/after, ERC lib_symbol_issues = 0.
"""
import argparse, collections, glob, json, os, re, shutil, subprocess, sys

ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
ap.add_argument("project")
ap.add_argument("--lib")
ap.add_argument("--names", help="JSON {old short name: new name}")
ap.add_argument("--write", action="store_true")
ap.add_argument("--keep-tables", action="store_true")
a = ap.parse_args()
pdir = a.project
if not a.lib:
    pro = glob.glob(os.path.join(pdir, "*.kicad_pro"))
    if len(pro) != 1:
        sys.exit("give --lib: found %d .kicad_pro files" % len(pro))
    a.lib = os.path.splitext(os.path.basename(pro[0]))[0]
LIB = a.lib
RENAME = json.load(open(a.names, encoding="utf-8")) if a.names else {}
if glob.glob(os.path.join(pdir, "*.lck")) or glob.glob(os.path.join(pdir, "~*.lck")):
    sys.exit("a .lck file exists: the project is open in KiCad. Close it or work on a copy.")


def block_end(s, i):
    d, n = 0, len(s)
    while i < n:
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
    raise ValueError("unbalanced parentheses")


def children(s, a, b):
    out, i = [], a + 1
    while i < b - 1:
        c = s[i]
        if c == '"':
            i += 1
            while s[i] != '"':
                i += 2 if s[i] == "\\" else 1
            i += 1
        elif c == "(":
            e = block_end(s, i)
            out.append((i, e))
            i = e
        else:
            i += 1
    return out


def head(s, i):
    return re.match(r"\((\S+)", s[i:i + 80]).group(1)


def short_name(libid):
    lib, name = libid.split(":", 1)
    # Symbols read from an .IntLib come as root_0_<part>_<lib>.IntLib, from a .SchLib as ..._<lib>.SchLib
    m = re.match(r"root_\d+_(?:mirrored_)?(.+)_%s\.(?:SchLib|IntLib)$" % re.escape(lib), name, re.I)
    if m:
        name = m.group(1)
    elif lib.endswith("-altium-import"):
        name = re.sub(r"_BAR$", "", name)
    name = RENAME.get(name, name)
    # '/' and ':' are not allowed in a KiCad symbol name (lib_id separator, path separator)
    return re.sub(r"[/:]", "_", name)


def body(defn):
    """Graphics and pins only, own name and uuids removed: two symbols with the same body draw the same."""
    out = []
    for ca, cb in children(defn, 0, len(defn)):
        h = head(defn, ca)
        if h == "property":
            continue
        t = defn[ca:cb]
        if h == "symbol":
            t = re.sub(r'\(symbol "[^"]*?(_\d+_\d+)"', r'(symbol "X\1"', t, count=1)
            t = re.sub(r"\(uuid [^)]*\)", "", t)
        out.append(re.sub(r"\s+", " ", t))
    return "\n".join(out)


files = sorted(glob.glob(os.path.join(pdir, "*.kicad_sch")))
defs, inst = {}, collections.defaultdict(list)
for f in files:
    s = open(f, encoding="utf-8", newline="").read()
    for x, y in children(s, 0, block_end(s, 0)):
        h = head(s, x)
        if h == "lib_symbols":
            for ca, cb in children(s, x, y):
                t = s[ca:cb]
                n = re.match(r'\(symbol "([^"]+)"', t).group(1)
                if n in defs and re.sub(r"\s+", " ", defs[n]) != re.sub(r"\s+", " ", t):
                    print("  ! cache of %s differs between sheets; the one in the first sheet is used" % n)
                defs.setdefault(n, t)
        elif h == "symbol":
            t = s[x:y]
            lid = re.search(r'\(lib_id "([^"]+)"', t).group(1)
            ref = re.search(r'\(property "Reference" "([^"]*)"', t).group(1)
            fp = re.search(r'\(property "Footprint" "([^"]*)"', t)
            inst[lid].append((ref, fp.group(1) if fp else ""))

mapping, chosen = {}, {}
for old in sorted(inst):
    if old not in defs:
        sys.exit("symbol %s has no cache entry in its sheet: open and save the project in KiCad first" % old)
    nn, bod, k = short_name(old), body(defs[old]), 1
    cand = nn
    while cand in chosen and chosen[cand][1] != bod:
        k += 1
        cand = "%s_%d" % (nn, k)
    chosen.setdefault(cand, (old, bod))
    mapping[old] = cand

print("%-60s -> %s:<name>" % ("old lib_id", LIB))
for old in sorted(mapping):
    refs = sorted({r for r, _ in inst[old]})
    print("  %-58s -> %-20s %3d x %s" % (old[:58], mapping[old], len(inst[old]),
                                         " ".join(refs[:6]) + (" ..." if len(refs) > 6 else "")))
print("merged:", [n for n in chosen if list(mapping.values()).count(n) > 1])
print("suffixed (same name, different drawing):", [n for n in chosen if re.search(r"_\d+$", n) and n not in RENAME.values()])
print("symbols in %s.kicad_sym: %d (from %d library ids)" % (LIB, len(chosen), len(mapping)))


def relib_fp(t):
    return re.sub(r'(\(property "Footprint" ")[^":]+:', r"\g<1>%s:" % LIB, t)


def lib_text(top, newname):
    """Cache text of the chosen old id, renamed. `top` is the name of the top-level symbol (with or without LIB:)."""
    old = chosen[newname][0]
    t = defs[old].replace('(symbol "%s"' % old, '(symbol "%s"' % top, 1)
    t = re.sub(r'\(symbol "[^"]*?(_\d+_\d+)"', lambda m: '(symbol "%s%s"' % (newname, m.group(1)), t)
    t = relib_fp(t)
    fps = {fp for o in mapping if mapping[o] == newname for _, fp in inst[o] if fp}
    if len(fps) == 1:
        fp = relib_fp('(property "Footprint" "%s"' % fps.pop())
        t = re.sub(r'\(property "Footprint" "[^"]*"', lambda m: fp, t, count=1)
    return t


if not a.write:
    print("dry run: nothing written (add --write)")
    sys.exit(0)

out = '(kicad_symbol_lib\n\t(version 20251024)\n\t(generator "kicad_symbol_editor")\n\t(generator_version "10.0")\n' \
      + "\n".join("\t" + lib_text(n, n) for n in sorted(chosen, key=str.lower)) + "\n)\n"
open(os.path.join(pdir, LIB + ".kicad_sym"), "w", encoding="utf-8", newline="\n").write(out)

for f in files:
    s = open(f, encoding="utf-8", newline="").read()
    nl = "\r\n" if "\r\n" in s[:4000] else "\n"
    edits = []
    for x, y in children(s, 0, block_end(s, 0)):
        h = head(s, x)
        if h == "lib_symbols":
            used = set()
            for ca, cb in children(s, x, y):
                n = re.match(r'\(symbol "([^"]+)"', s[ca:cb]).group(1)
                if n in mapping:
                    used.add(mapping[n])
                else:
                    print("  dropped unused cache entry %s (%s)" % (n, os.path.basename(f)))
            ind = re.search(r"\n(\s*)\(symbol", s[x:y])
            ind = ind.group(1) if ind else "\t\t"
            new = [ind + lib_text("%s:%s" % (LIB, n), n).replace("\n", nl) for n in sorted(used, key=str.lower)]
            edits.append((x, y, "(lib_symbols" + nl + nl.join(new) + nl + ind[:-1] + ")"))
        elif h == "symbol":
            t = s[x:y]
            lid = re.search(r'\(lib_id "([^"]+)"', t).group(1)
            t2 = relib_fp(t.replace('(lib_id "%s")' % lid, '(lib_id "%s:%s")' % (LIB, mapping[lid]), 1))
            if t2 != t:
                edits.append((x, y, t2))
    for x, y, t in sorted(edits, reverse=True):
        s = s[:x] + t + s[y:]
    open(f, "w", encoding="utf-8", newline="").write(s)
    print("  %s: %d blocks rewritten" % (os.path.basename(f), len(edits)))

if not a.keep_tables:
    open(os.path.join(pdir, "sym-lib-table"), "w", encoding="utf-8", newline="\n").write(
        '(sym_lib_table\n\t(version 7)\n\t(lib (name "%s")(type "KiCad")(uri "${KIPRJMOD}/%s.kicad_sym")(options "")'
        '(descr "Project library: only the symbols this project uses"))\n)\n' % (LIB, LIB))
    print("  sym-lib-table: one entry, %s" % LIB)

cli = shutil.which("kicad-cli") or next((p for p in [
    os.path.join(os.environ.get("KICAD_BIN", ""), "kicad-cli.exe"),
    os.path.join(os.environ.get("LOCALAPPDATA", ""), r"Programs\KiCad\10.0\bin\kicad-cli.exe"),
    r"C:\Program Files\KiCad\10.0\bin\kicad-cli.exe"] if os.path.exists(p)), None)
if cli:
    lib = os.path.join(pdir, LIB + ".kicad_sym")
    r = subprocess.run([cli, "sym", "upgrade", "--force", lib], capture_output=True, text=True)
    print("  kicad-cli sym upgrade:", "ok" if r.returncode == 0 else r.stdout + r.stderr)
else:
    print("  kicad-cli not found: open the library once in KiCad or run `kicad-cli sym upgrade --force`")
