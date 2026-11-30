"""Renumber every designator of a KiCad project: each prefix runs 1..n, ordered by sheet, then by position.

Why: projects that grew by adding parts in a separate number range (C201..., D223 on a board with 28 diodes)
read badly and make BOMs hard to check. This renames references in the schematic and the PCB together, so the
board stays linked, and also rewrites the auto-generated net names that contain a reference
(Net-(D223-K), multi-unit Net-(U12A-OUTA), unconnected-(J8-Pad1)), so the PCB does not report net mismatches.

Run it on a COPY of the project with KiCad closed, then compare netlists with netlist_diff.py --map.

Usage:
    python renumber_refs.py <project folder> <out map.csv> [--merge JP=J] [--order xy|yx] [--notes] [--fields Design_Note]

--merge   fold one prefix into another (JP1 becomes the next free J number). Repeatable.
--order   sort key inside a sheet: xy = by X then Y (KiCad's default annotation order), yx = by Y then X.
--notes   also rewrite references that appear inside schematic text notes and text boxes.
--fields  also rewrite references inside these symbol / footprint field values.
--dry-run write the map only.

Sheet order: the root sheet first, then sub-sheets depth-first in the order they appear in their parent file.
A sheet file used by more than one sheet instance is refused (references differ per instance there).
Files are read and written as bytes, so CRLF line endings are kept.
"""
import argparse
import csv
import glob
import os
import re
import sys


def block_end(t, i):
    """End index (exclusive) of the S-expression that starts with '(' at i."""
    d = 0
    ins = False
    while True:
        c = t[i]
        if ins:
            if c == 92:
                i += 1
            elif c == 34:
                ins = False
        elif c == 34:
            ins = True
        elif c == 40:
            d += 1
        elif c == 41:
            d -= 1
            if d == 0:
                return i + 1
        i += 1


def sheet_files(folder, root):
    """Depth-first list of schematic files reachable from the root."""
    order, seen, count = [], set(), {}

    def walk(name):
        order.append(name)
        seen.add(name)
        t = open(os.path.join(folder, name), 'rb').read()
        for m in re.finditer(rb'\(property "Sheetfile" "([^"]+)"', t):
            child = m.group(1).decode()
            count[child] = count.get(child, 0) + 1
            if child not in seen:
                walk(child)
    walk(root)
    multi = [k for k, v in count.items() if v > 1]
    if multi:
        sys.exit('sheet file used by several instances, not supported: %s' % multi)
    return order


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('folder')
    ap.add_argument('out')
    ap.add_argument('--merge', action='append', default=[], help='OLD=NEW prefix merge, e.g. JP=J')
    ap.add_argument('--order', choices=('xy', 'yx'), default='xy')
    ap.add_argument('--notes', action='store_true')
    ap.add_argument('--fields', nargs='*', default=[])
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args()

    pros = glob.glob(os.path.join(a.folder, '*.kicad_pro'))
    if len(pros) != 1:
        sys.exit('need exactly one .kicad_pro in the folder')
    base = os.path.splitext(os.path.basename(pros[0]))[0]
    files = sheet_files(a.folder, base + '.kicad_sch')
    pcb = os.path.join(a.folder, base + '.kicad_pcb')
    merge = dict(m.split('=', 1) for m in a.merge)

    # 1. collect symbols: first (sheet index, position) of each reference
    items = {}
    sym_rx = re.compile(rb'\n\t\(symbol\r?\n\t\t\(lib_id "[^"]+"\)\r?\n\t\t\(at ([\d.\-]+) ([\d.\-]+)')
    for si, name in enumerate(files):
        t = open(os.path.join(a.folder, name), 'rb').read()
        for m in sym_rx.finditer(t):
            blk = t[m.start() + 1:block_end(t, m.start() + 2)]
            ref = re.search(rb'\(property "Reference" "([^"]+)"', blk).group(1).decode()
            if ref.startswith('#') or not re.match(r'[A-Za-z]+\d+$', ref):
                continue
            x, y = float(m.group(1)), float(m.group(2))
            key = (si, x, y) if a.order == 'xy' else (si, y, x)
            if ref not in items or key < items[ref]:
                items[ref] = key

    # 2. build the map
    groups = {}
    for ref, key in items.items():
        p, n = re.match(r'([A-Za-z]+)(\d+)$', ref).groups()
        groups.setdefault(merge.get(p, p), []).append((key, ref))
    refmap = {}
    for p, lst in groups.items():
        for i, (_, ref) in enumerate(sorted(lst), 1):
            refmap[ref] = '%s%d' % (p, i)
    with open(a.out, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        w.writerow(['Old', 'New', 'Sheet'])
        for ref in sorted(refmap, key=lambda r: (re.match(r'[A-Za-z]+', refmap[r]).group(), int(re.search(r'\d+', refmap[r]).group()))):
            w.writerow([ref, refmap[ref], files[items[ref][0]]])
    changed = sum(1 for k, v in refmap.items() if k != v)
    print('references: %d, renamed: %d, map: %s' % (len(refmap), changed, a.out))
    if a.dry_run:
        return

    bmap = {k.encode(): v.encode() for k, v in refmap.items()}
    tok = re.compile(rb'(?<![A-Za-z0-9_])[A-Za-z]{1,4}\d+(?![A-Za-z0-9_])')
    remap = lambda s: tok.sub(lambda m: bmap.get(m.group(0), m.group(0)), s)
    ref_rx = re.compile(rb'(\(property "Reference" "|\(reference ")([A-Za-z]+\d+)(")')
    net_rx = re.compile(rb'((?:Net|unconnected)-\()([A-Za-z]+\d+)([A-Z]?-)')
    sub_ref = lambda m: m.group(1) + bmap.get(m.group(2), m.group(2)) + m.group(3)
    field_rx = [re.compile(rb'(\(property "' + re.escape(fn.encode()) + rb'" ")([^"]*)(")') for fn in a.fields]

    def fields(t):
        for rx in field_rx:
            t = rx.sub(lambda m: m.group(1) + remap(m.group(2)) + m.group(3), t)
        return t

    for name in files:
        p = os.path.join(a.folder, name)
        t0 = open(p, 'rb').read()
        t = ref_rx.sub(sub_ref, t0)
        if a.notes:
            t = re.sub(rb'(\((?:text|text_box) ")([^"]*)(")', lambda m: m.group(1) + remap(m.group(2)) + m.group(3), t)
        t = fields(t)
        if t != t0:
            open(p, 'wb').write(t)
    if os.path.exists(pcb):
        t = open(pcb, 'rb').read()
        t = ref_rx.sub(sub_ref, t)
        t = fields(t)
        n = len(net_rx.findall(t))
        t = net_rx.sub(sub_ref, t)
        open(pcb, 'wb').write(t)
        print('PCB: auto net names rewritten: %d' % n)
    t = open(pros[0], 'rb').read()
    open(pros[0], 'wb').write(net_rx.sub(sub_ref, t))


if __name__ == '__main__':
    main()
