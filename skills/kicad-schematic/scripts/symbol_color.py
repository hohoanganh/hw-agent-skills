"""Give every symbol the standard KiCad body colour: no white (unfilled) bodies, no colours of its own.

    python symbol_color.py <project folder (a COPY)>            # dry run: list what would change
    python symbol_color.py <project folder (a COPY)> --write    # rewrite the .kicad_sch and .kicad_sym files

House rule: a part body is filled with the theme's body background (fill type "background", light yellow in the
default theme) and drawn in the theme's outline colour. Handled in the symbol library and in the lib_symbols cache
of every sheet, so the two stay the same:
  - closed shapes (rectangle, circle, closed polyline) with no fill or a fixed colour get fill "background"
  - closed polylines under 1.5 mm2 are arrow heads: fill "outline" (solid)
  - a body drawn with separate open lines gets one extra filled polygon without a stroke; arcs closed by a line
    are filled
  - stroke, fill and text colours fixed inside a symbol are removed
Left alone: power symbols (colours only), rings whose line is as thick as the hole (mounting holes), and drawings
with nothing to fill (resistor zigzag, capacitor plates, coil arcs).
Only graphics change. Pins, fields and positions are untouched: the netlist must be identical before and after.
"""
import argparse
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from schlib import kid, kids, match_paren, parse  # noqa: E402

ARROW_MM2 = 1.5
SHAPE = re.compile(r'\((rectangle|polyline|circle|arc)\b')
COLOR = re.compile(r'\s*\(color(?:\s+[-\d.]+){3,4}\s*\)')
FILL = re.compile(r'\(fill\s*\(type\s+\w+\)\s*(?:\(color[^()]*\)\s*)?\)')


def area(p):
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(p, p[1:] + p[:1]))) / 2


def xy(n):
    return round(float(n[1]), 3), round(float(n[2]), 3)


def blocks(t, pat, i=0, end=None):
    """(start, stop) of every s-expression whose opening matches pat, not looking inside a match"""
    end = len(t) if end is None else end
    while True:
        m = pat.search(t, i, end)
        if not m:
            return
        j = match_paren(t, m.start()) + 1
        yield m.start(), j
        i = j


def lib_symbols(t):
    """(start, stop) of each library symbol, in a .kicad_sym file or in the lib_symbols cache of a sheet"""
    a, b = 0, len(t)
    if not t.lstrip().startswith('(kicad_symbol_lib'):
        i = t.find('(lib_symbols')
        if i < 0:
            return
        a, b = i + 1, match_paren(t, i)
    else:
        a = t.find('(') + 1
    yield from blocks(t, re.compile(r'\(symbol\s+"'), a, b)


def outer_loop(edges):
    """outline of the bodies made of separate lines: prune loose ends, then walk the outer face of each part left"""
    adj = {}
    for a, b in edges:
        if a != b:
            adj.setdefault(a, set()).add(b)
            adj.setdefault(b, set()).add(a)
    while True:
        loose = [p for p in adj if len(adj[p]) < 2]
        if not loose:
            break
        for p in loose:
            for q in adj.pop(p):
                if q in adj:
                    adj[q].discard(p)
    loops, seen = [], set()
    for p in sorted(adj):
        if p in seen:
            continue
        comp, todo = set(), [p]
        while todo:
            q = todo.pop()
            if q not in comp:
                comp.add(q)
                todo += adj[q]
        seen |= comp
        cur, came, path = p, math.pi, [p]        # p is the leftmost lowest point: start looking from outside
        for _ in range(4 * len(comp)):
            nxt = min(adj[cur], key=lambda q: ((math.atan2(q[1] - cur[1], q[0] - cur[0]) - came) % (2 * math.pi)) or 7)
            came = math.atan2(cur[1] - nxt[1], cur[0] - nxt[0])
            cur = nxt
            if cur == p:
                break
            path.append(cur)
        loops.append(path)
    return loops


def fix_symbol(s):
    """new text of one library symbol and the list of what changed"""
    node = parse(s)
    power = kid(node, 'power') is not None
    notes = []
    n = len(COLOR.findall(s))
    white = 0
    out, pos, lines, arcs, filled = [], 0, [], [], []
    for a, b in blocks(s, SHAPE):
        g = s[a:b]
        q = parse(g)
        kind = q[0]
        ft = kid(kid(q, 'fill') or ['fill'], 'type')
        ft = str(ft[1]) if ft else 'none'
        want = None
        if kind == 'polyline':
            p = [xy(c) for c in kids(kid(q, 'pts'), 'xy')]
            u = [c for i, c in enumerate(p) if i == 0 or c != p[i - 1]]
            if len(u) > 3 and u[0] == u[-1]:
                want = 'outline' if area(u[:-1]) < ARROW_MM2 else 'background'
                filled.append(u[:-1])
            else:
                lines += list(zip(u, u[1:]))
                if ft != 'none':
                    filled.append(u)
        elif kind == 'circle':
            sw = kid(kid(q, 'stroke') or ['stroke'], 'width')
            if not sw or float(sw[1]) < 0.5 * float(kid(q, 'radius')[1]):
                want = 'background'
        elif kind == 'rectangle':
            want = 'background'
            (x0, y0), (x1, y1) = xy(kid(q, 'start')), xy(kid(q, 'end'))
            filled.append([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
        else:
            arcs.append((a, b, xy(kid(q, 'start')), xy(kid(q, 'end')), ft))
        if want and not power and ft in ('none', 'color'):
            white += 1
            out += [s[pos:a], FILL.sub('(fill (type %s))' % want, g)]
            pos = b
    if not power:
        ends = {frozenset(e) for e in lines}
        for a, b, p, q, ft in arcs:
            if ft == 'none' and frozenset((p, q)) in ends:
                white += 1
                out.append((a, b))
        for loop in outer_loop(lines):
            if len(loop) < 3 or area(loop) < ARROW_MM2:
                continue
            cx, cy = sum(c[0] for c in loop) / len(loop), sum(c[1] for c in loop) / len(loop)
            if any(min(c[0] for c in f) <= cx <= max(c[0] for c in f) and min(c[1] for c in f) <= cy <= max(c[1] for c in f)
                   for f in filled):
                continue
            white += 1
            out.append(loop)
    # arcs and loops were queued out of order: rebuild in one pass
    text = [x for x in out if isinstance(x, str)]
    t = ''.join(text) + s[pos:]
    for x in out:
        if isinstance(x, tuple):
            g = s[x[0]:x[1]]
            t = t.replace(g, FILL.sub('(fill (type background))', g), 1)
        elif isinstance(x, list):
            m = SHAPE.search(t)
            poly = '(polyline (pts %s) (stroke (width -0.0001) (type default)) (fill (type background)))\n' % ' '.join(
                '(xy %g %g)' % c for c in x + x[:1])
            t = t[:m.start()] + poly + t[m.start():]
    if n:
        t = COLOR.sub('', t)
        notes.append('%d fixed colours' % n)
    if white:
        notes.append('%d unfilled bodies' % white)
    return t, notes


def scan(t):
    """{library symbol name: notes} for the text of a .kicad_sym or .kicad_sch file"""
    r = {}
    for a, b in lib_symbols(t):
        n = fix_symbol(t[a:b])[1]
        if n:
            r[re.match(r'\(symbol\s+"((?:\\.|[^"\\])*)"', t[a:b]).group(1)] = n
    return r


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('folder')
    ap.add_argument('--write', action='store_true')
    a = ap.parse_args()
    total = 0
    for f in sorted(os.listdir(a.folder)):
        if not f.endswith(('.kicad_sch', '.kicad_sym')):
            continue
        path = os.path.join(a.folder, f)
        with open(path, encoding='utf-8', newline='') as h:
            t = h.read()
        out, pos, names = [], 0, scan(t)
        for i, j in lib_symbols(t):
            new, notes = fix_symbol(t[i:j])
            if notes:
                out += [t[pos:i], new]
                pos = j
        total += len(names)
        print('%s: %d symbols' % (f, len(names)))
        for k, v in names.items():
            print('   %s: %s' % (k, ', '.join(v)))
        if a.write and names:
            with open(path, 'w', encoding='utf-8', newline='') as h:
                h.write(''.join(out) + t[pos:])
    print('%s %d symbols' % ('changed' if a.write else 'would change', total))


if __name__ == '__main__':
    main()
