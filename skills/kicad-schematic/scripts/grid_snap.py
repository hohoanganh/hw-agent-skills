"""Snap every connectable object of a KiCad schematic to the 50 mil (1.27 mm) grid, keeping every connection.

    python grid_snap.py <project folder (a COPY)>            # dry run: count what would move
    python grid_snap.py <project folder (a COPY)> --write

Why it keeps connections: each coordinate goes to its nearest grid node, so points that coincided before still
coincide after. Symbol pins sit a whole number of grid steps from the symbol origin (check the library first with
sch_audit.py: "pin" off-grid counts must come only from symbol placement), so snapping the origin carries the pins.
Altium's 10 mil step (0.254 mm) never lands exactly on half a grid step (0.635 mm), so no point is rounded two ways.
Fields of a symbol or label move with their owner. lib_symbols, notes and graphics are not touched.
Line endings are kept. Always compare netlists before / after with net_groups.py.
"""
import collections
import os
import re
import sys

if len(sys.argv) < 2:
    sys.exit(__doc__)
D = sys.argv[1]
WRITE = '--write' in sys.argv[2:]
G = 1.27


def snap(v):
    return round(round(v / G) * G, 4)


def fmt(v):
    s = ('%.4f' % v).rstrip('0').rstrip('.')
    return '0' if s in ('-0', '') else s


def match(t, i):
    depth, j, n, s = 0, i, len(t), False
    while j < n:
        c = t[j]
        if s:
            if c == '\\':
                j += 2
                continue
            if c == '"':
                s = False
        elif c == '"':
            s = True
        elif c == '(':
            depth += 1
        elif c == ')':
            depth -= 1
            if depth == 0:
                return j
        j += 1
    raise ValueError(i)


def children(t, s, e):
    out, j, st = [], s + 1, False
    while j < e:
        c = t[j]
        if st:
            if c == '\\':
                j += 2
                continue
            if c == '"':
                st = False
        elif c == '"':
            st = True
        elif c == '(':
            k = match(t, j)
            out.append((j, k))
            j = k
        j += 1
    return out


def head(t, s):
    return re.match(r'\(([^\s()]+)', t[s:s + 64]).group(1)


AT = re.compile(r'\(at ([-\d.]+) ([-\d.]+)')
XY = re.compile(r'\(xy ([-\d.]+) ([-\d.]+)\)')
LABELS = {'label', 'global_label', 'hierarchical_label', 'netclass_flag', 'directive_label'}

rep = collections.Counter()
for f in sorted(x for x in os.listdir(D) if x.endswith('.kicad_sch')):
    p = os.path.join(D, f)
    t = open(p, encoding='utf-8', newline='').read()
    root = t.index('(kicad_sch')
    edits = []

    def at_edit(pos, dx=None, dy=None):
        """Edit the (at x y ...) starting at pos. dx/dy None = snap; given = shift by that much."""
        m = AT.match(t, pos)
        x, y = float(m.group(1)), float(m.group(2))
        nx, ny = (snap(x), snap(y)) if dx is None else (x + dx, y + dy)
        if abs(nx - x) > 1e-6 or abs(ny - y) > 1e-6:
            edits.append((m.start(1), m.end(2), fmt(nx) + ' ' + fmt(ny)))
        return nx - x, ny - y

    def shift_fields(s, e, dx, dy):
        if abs(dx) < 1e-6 and abs(dy) < 1e-6:
            return
        for cs, ce in children(t, s, e):
            if head(t, cs) == 'property':
                for ks, ke in children(t, cs, ce):
                    if head(t, ks) == 'at':
                        at_edit(ks, dx, dy)

    for cs, ce in children(t, root, match(t, root)):
        h = head(t, cs)
        kids = children(t, cs, ce)
        own_at = next((ks for ks, ke in kids if head(t, ks) == 'at'), None)
        if h == 'symbol' and own_at is not None:
            dx, dy = at_edit(own_at)
            shift_fields(cs, ce, dx, dy)
            rep['symbol' if abs(dx) + abs(dy) > 1e-6 else 'symbol_ok'] += 1
        elif h in LABELS and own_at is not None:
            dx, dy = at_edit(own_at)
            shift_fields(cs, ce, dx, dy)
            rep[h] += abs(dx) + abs(dy) > 1e-6
        elif h in ('junction', 'no_connect', 'bus_entry') and own_at is not None:
            dx, dy = at_edit(own_at)
            rep[h] += abs(dx) + abs(dy) > 1e-6
        elif h in ('wire', 'bus'):
            for m in XY.finditer(t, cs, ce):
                x, y = float(m.group(1)), float(m.group(2))
                if abs(snap(x) - x) > 1e-6 or abs(snap(y) - y) > 1e-6:
                    edits.append((m.start(1), m.end(2), fmt(snap(x)) + ' ' + fmt(snap(y))))
                    rep[h + '_point'] += 1
        elif h == 'sheet':
            for ks, ke in kids:
                if head(t, ks) == 'pin':
                    for ps, pe in children(t, ks, ke):
                        if head(t, ps) == 'at':
                            rep['sheet_pin'] += at_edit(ps) != (0, 0)
    for s, e, new in sorted(edits, reverse=True):
        t = t[:s] + new + t[e:]
    if edits and WRITE:
        open(p, 'w', encoding='utf-8', newline='').write(t)
    print('%-48s %4d coordinates %s' % (f, len(edits), 'moved' if WRITE else 'would move'))
print(dict(rep))
if not WRITE:
    print('dry run, nothing written (add --write)')
