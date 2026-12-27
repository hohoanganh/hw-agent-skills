r"""Export the footprints a board uses into the project's own footprint library and point the board at it.

Rule (one library per project, holding only the parts that project uses): fixing a footprint for this board must
never change another board, and the project must open without anyone else's library or KiCad's 3D install folder.

The footprints come from the BOARD, not from an old library: after an import the board copies are often edited by
hand (fab layer, silkscreen, mounting holes). On a real 2-layer board 31 of 108 footprints differed from their
library; reloading them from that library would have undone the work. For each footprint name the most common
geometry among its instances is taken (front side preferred), moved to the origin, rotated to 0, put on the front,
nets cleared, reference REF**, value = footprint name, part-only fields (MPN, supplier, pricing...) dropped.

3D models: embedded ones (kicad-embed://) stay inside the footprint; files referenced through ${KIPRJMOD},
${KICADn_3DMODEL_DIR} or an absolute path are copied into <LIB>.3dshapes and referenced as
${KIPRJMOD}/<LIB>.3dshapes/<file>, in the library and on the board.

Usage, with KiCad's Python (it has pcbnew), on a copy of the project, KiCad closed:
  <KiCad>/bin/python project_lib_fp.py <project dir> [--lib NAME] [--old-lib old.pretty] [--write]
Default NAME is the stem of the .kicad_pro. Dry run lists what would be exported. --write writes <NAME>.pretty,
<NAME>.3dshapes, rewrites footprint lib ids and model paths in the .kicad_pcb as text (the board is not saved
through pcbnew), and replaces fp-lib-table by one entry. --old-lib: take the Description field from there.
Afterwards: DRC with --schematic-parity; lib_footprint_mismatch should only list footprints edited one by one.
Pair with kicad-schematic/scripts/project_lib_sym.py, which sets every Footprint field to <NAME>:<fp>.
"""
import argparse, collections, glob, os, re, shutil, sys
import pcbnew

ap = argparse.ArgumentParser()
ap.add_argument("project")
ap.add_argument("--lib")
ap.add_argument("--old-lib")
ap.add_argument("--write", action="store_true")
a = ap.parse_args()
pdir = a.project
pcbs = glob.glob(os.path.join(pdir, "*.kicad_pcb"))
if len(pcbs) != 1:
    sys.exit("expected one .kicad_pcb in %s, found %d" % (pdir, len(pcbs)))
if glob.glob(os.path.join(pdir, "*.lck")) or glob.glob(os.path.join(pdir, "~*.lck")):
    sys.exit("a .lck file exists: the project is open in KiCad. Close it or work on a copy.")
LIB = a.lib or os.path.splitext(os.path.basename(glob.glob(os.path.join(pdir, "*.kicad_pro"))[0]))[0]
pretty = os.path.join(pdir, LIB + ".pretty")
shapes = os.path.join(pdir, LIB + ".3dshapes")
KEEP = {"Reference", "Value", "Footprint", "Datasheet", "Description"}
PLUG = pcbnew.PCB_IO_MGR.FindPlugin(pcbnew.PCB_IO_MGR.KICAD_SEXP)
KI3D = os.path.normpath(os.path.join(os.path.dirname(sys.executable), "..", "share", "kicad", "3dmodels"))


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


def normalized(fp):
    f = pcbnew.FOOTPRINT(fp)
    if f.IsFlipped():
        f.Flip(f.GetPosition(), pcbnew.FLIP_DIRECTION_TOP_BOTTOM)
    f.SetOrientationDegrees(0)
    f.SetPosition(pcbnew.VECTOR2I(0, 0))
    sig = []
    for p in f.Pads():
        q, z = p.GetPosition(), p.GetSize(pcbnew.F_Cu)
        sig.append("pad %s %d %d %d %d %d %d" % (p.GetNumber(), p.GetShape(), q.x, q.y, z.x, z.y, p.GetDrillSize().x))
    for g in f.GraphicalItems():
        bb = g.GetBoundingBox()
        sig.append("%d %s %d %d %d %d" % (g.GetLayer(), g.GetClass(), bb.GetLeft(), bb.GetTop(), bb.GetRight(), bb.GetBottom()))
    sig += ["model " + m.m_Filename for m in f.Models()] + ["attr %d" % f.GetAttributes()]
    return tuple(sorted(sig)), f


def model_source(fn):
    m = re.match(r"\$\{(KICAD\d*_3DMODEL_DIR)\}/(.*)", fn)
    if m:
        return os.path.join(os.environ.get(m.group(1), KI3D), m.group(2))
    if fn.startswith("${KIPRJMOD}/"):
        return os.path.join(pdir, fn[len("${KIPRJMOD}/"):])
    return os.path.expandvars(fn)


brd = pcbnew.LoadBoard(pcbs[0])
groups = collections.defaultdict(lambda: collections.defaultdict(list))
for fp in brd.GetFootprints():
    name = fp.GetFPID().GetLibItemName().wx_str()
    if name:
        sig, f = normalized(fp)
        groups[name][sig].append((fp.GetReference(), fp.IsFlipped(), f))

model_map = {}
print("%-44s %5s  %s" % ("footprint", "parts", "taken from"))
for name in sorted(groups, key=str.lower):
    var = sorted(groups[name].values(), key=lambda v: (-len(v), any(x[1] for x in v)))
    ref, _, f = var[0][0]
    print("%-44s %5d  %s%s" % (name, sum(len(v) for v in var), ref,
                               "" if len(var) == 1 else "  (%d variants: other copies edited one by one)" % len(var)))
    if not a.write:
        continue
    os.makedirs(pretty, exist_ok=True)
    f.SetReference("REF**")
    f.SetValue(name)
    for p in f.Pads():
        p.SetNetCode(0)
    f.SetFPID(pcbnew.LIB_ID(LIB, name))
    f.SetPath(pcbnew.KIID_PATH())
    f.SetSheetname("")
    f.SetSheetfile("")
    f.SetLocked(False)
    for m in f.Models():
        fn = m.m_Filename
        if fn.startswith("kicad-embed://") or fn in model_map:
            m.m_Filename = model_map.get(fn, fn)
            continue
        src = model_source(fn)
        if os.path.exists(src):
            os.makedirs(shapes, exist_ok=True)
            base = os.path.basename(src)
            dst = os.path.join(shapes, base)
            if not (os.path.exists(dst) and os.path.samefile(src, dst)):   # second run: the model is already in place
                shutil.copy2(src, dst)
            model_map[fn] = "${KIPRJMOD}/%s.3dshapes/%s" % (LIB, base)
            m.m_Filename = model_map[fn]
        else:
            print("   ! 3D model not found, path left as is:", fn)
    PLUG.FootprintSave(pretty, f)
    # pcbnew's Python has no RemoveField: drop part-only fields from the saved text, take the old description
    path = os.path.join(pretty, name + ".kicad_mod")
    s = open(path, encoding="utf-8", newline="").read()
    for mm in reversed(list(re.finditer(r'\n([ \t]*)\(property "([^"]+)"', s))):
        if mm.group(2) not in KEEP:
            s = s[:mm.start()] + s[block_end(s, mm.start(1) + len(mm.group(1))):]
    desc = ""
    if a.old_lib and os.path.exists(os.path.join(a.old_lib, name + ".kicad_mod")):
        d = re.search(r'\(property "Description" "((?:[^"\\]|\\.)*)"',
                      open(os.path.join(a.old_lib, name + ".kicad_mod"), encoding="utf-8").read())
        desc = d.group(1) if d else ""
    s = re.sub(r'(\(property "Description" )"(?:[^"\\]|\\.)*"', lambda m: m.group(1) + '"%s"' % desc, s, count=1)
    s = re.sub(r'(\(property "Datasheet" )"(?:[^"\\]|\\.)*"', lambda m: m.group(1) + '""', s, count=1)
    open(path, "w", encoding="utf-8", newline="").write(s)

if not a.write:
    print("dry run: nothing written (add --write)")
    sys.exit(0)

s = open(pcbs[0], encoding="utf-8", newline="").read()
n_id = len(re.findall(r'\(footprint "[^":]+:', s))
s = re.sub(r'\(footprint "[^":]+:', '(footprint "%s:' % LIB, s)
n_m = 0
for old, new in model_map.items():
    n_m += s.count('(model "%s"' % old)
    s = s.replace('(model "%s"' % old, '(model "%s"' % new)
open(pcbs[0], "w", encoding="utf-8", newline="").write(s)
open(os.path.join(pdir, "fp-lib-table"), "w", encoding="utf-8", newline="\n").write(
    '(fp_lib_table\n\t(version 7)\n\t(lib (name "%s")(type "KiCad")(uri "${KIPRJMOD}/%s.pretty")(options "")'
    '(descr "Project library: footprints exported from the board, only the ones this project uses"))\n)\n' % (LIB, LIB))
print("%d footprints in %s.pretty, %d model files in %s.3dshapes; board: %d footprint ids, %d model paths rewritten; "
      "fp-lib-table: one entry" % (len(groups), LIB, len(model_map), LIB, n_id, n_m))
