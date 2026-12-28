"""Small reader for KiCad 7-10 schematic files (.kicad_sch), shared by the scripts in this folder.

Only the standard library. Reads the whole project (root sheet and every sub-sheet file in the folder),
computes where every symbol pin lands on the page, and exposes wires, labels, junctions and power symbols.

Coordinates are millimetres, y grows downwards (the page frame KiCad uses in the file).
Pin transform, checked against hand-drawn sheets: KiCad rotates the symbol first, then mirrors on screen:
(mirror x) flips y, (mirror y) flips x.
"""
import math
import os
import re

GRID = 1.27          # 50 mil
TOKEN = re.compile(r'\(|\)|"(?:\\.|[^"\\])*"|[^\s()"]+')


class Q(str):
    """A quoted string atom (to tell "GND" from the bare word GND)."""


def parse(text):
    stack, cur = [], []
    for m in TOKEN.finditer(text):
        tok = m.group(0)
        if tok == '(':
            stack.append(cur)
            cur = []
        elif tok == ')':
            done, cur = cur, stack.pop()
            cur.append(done)
        elif tok[0] == '"':
            cur.append(Q(tok[1:-1].replace('\\"', '"').replace('\\\\', '\\')))
        else:
            cur.append(tok)
    return cur[0] if cur else []


def head(n):
    return n[0] if isinstance(n, list) and n else None


def kids(n, name):
    return [c for c in n[1:] if isinstance(c, list) and c and c[0] == name]


def kid(n, name):
    for c in n[1:]:
        if isinstance(c, list) and c and c[0] == name:
            return c
    return None


def prop(n, name):
    for p in kids(n, 'property'):
        if len(p) > 2 and p[1] == name:
            return str(p[2])
    return None


def at(n):
    a = kid(n, 'at')
    if not a:
        return None
    x, y = float(a[1]), float(a[2])
    r = float(a[3]) if len(a) > 3 else 0.0
    return x, y, r


def norm(name):
    """KiCad writes '/' in a label as {slash}; a script may write it plain. Both join the same net (checked on KiCad 10)."""
    return name.replace('{slash}', '/')


def key(x, y):
    return (round(x, 2), round(y, 2))


def off_grid(v, g=GRID):
    r = math.fmod(abs(v), g)
    return min(r, g - r) > 0.002


PAPER_MM = {'A4': (297, 210), 'A3': (420, 297), 'A2': (594, 420), 'A1': (841, 594), 'A0': (1189, 841),
            'A': (279.4, 215.9), 'B': (431.8, 279.4), 'C': (558.8, 431.8), 'D': (863.6, 558.8), 'E': (1117.6, 863.6)}


class LibSymbol:
    def __init__(self, node):
        self.name = str(node[1])
        self.is_power = kid(node, 'power') is not None
        self.pins = []           # (unit, body_style, number, name, x, y_up, electrical type)
        self.pin_angle = None    # angle of the first pin: the direction from its end towards the body
        for sub in kids(node, 'symbol'):
            m = re.search(r'_(\d+)_(\d+)$', str(sub[1]))
            unit, style = (int(m.group(1)), int(m.group(2))) if m else (0, 0)
            for p in kids(sub, 'pin'):
                a = kid(p, 'at')
                num = kid(p, 'number')
                nm = kid(p, 'name')
                self.pins.append((unit, style, str(num[1]) if num else '', str(nm[1]) if nm else '',
                                  float(a[1]), float(a[2]), str(p[1])))
                if self.pin_angle is None:
                    self.pin_angle = float(a[3]) if len(a) > 3 else 0.0
        # where the drawing sits relative to the pin, as the mean of its points (library y up); the pin angle
        # of a zero-length power pin says nothing about the drawing
        pts = []
        def walk(n):
            if isinstance(n, list) and n:
                if str(n[0]) in ('xy', 'start', 'end', 'center', 'mid') and len(n) >= 3:
                    try:
                        pts.append((float(n[1]), float(n[2])))
                    except (TypeError, ValueError):
                        pass
                elif str(n[0]) not in ('pin', 'property'):
                    for c in n[1:]:
                        walk(c)
        walk(node)
        self.body_vec = (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)) if pts else None


class Symbol:
    def __init__(self, node, libs):
        self.lib_id = str(kid(node, 'lib_id')[1])
        self.x, self.y, self.rot = at(node)
        m = kid(node, 'mirror')
        self.mirror = str(m[1]) if m else None
        u = kid(node, 'unit')
        self.unit = int(u[1]) if u else 1
        b = kid(node, 'body_style') or kid(node, 'convert')
        self.style = int(b[1]) if b else 1
        self.ref = prop(node, 'Reference') or '?'
        self.value = prop(node, 'Value') or ''
        self.lib = libs.get(self.lib_id)
        self.is_power = bool(self.lib and self.lib.is_power) or self.ref.startswith('#')
        self.dnp = (kid(node, 'dnp') or [None, 'no'])[1] == 'yes'
        self.node = node

    def page_vec(self, dx, dy_up):
        """a direction given in library coordinates (y up), as drawn on the page (y down)"""
        a = math.radians(self.rot)
        y = -dy_up
        rx = dx * math.cos(a) + y * math.sin(a)
        ry = -dx * math.sin(a) + y * math.cos(a)
        if self.mirror == 'x':
            ry = -ry
        if self.mirror == 'y':
            rx = -rx
        return rx, ry

    def pins(self):
        """[(number, name, type, (x, y))] on the page."""
        out = []
        if not self.lib:
            return out
        a = math.radians(self.rot)
        for unit, style, num, name, px, py_up, typ in self.lib.pins:
            if unit not in (0, self.unit) or style not in (0, self.style):
                continue
            y = -py_up
            rx = px * math.cos(a) + y * math.sin(a)
            ry = -px * math.sin(a) + y * math.cos(a)
            if self.mirror == 'x':
                ry = -ry
            if self.mirror == 'y':
                rx = -rx
            out.append((num, name, typ, (round(self.x + rx, 3), round(self.y + ry, 3))))
        return out


class Label:
    def __init__(self, node):
        self.kind = node[0]                      # label | global_label | hierarchical_label
        self.name = norm(str(node[1]))
        self.x, self.y, self.angle = at(node)


class Sheet:
    def __init__(self, path):
        self.path = path
        self.file = os.path.basename(path)
        with open(path, encoding='utf-8', newline='') as fh:
            self.text = fh.read()
        self.tree = parse(self.text)
        p = kid(self.tree, 'paper')
        self.paper = str(p[1]) if p else '?'
        ls = kid(self.tree, 'lib_symbols')
        self.libs = {str(s[1]): LibSymbol(s) for s in kids(ls, 'symbol')} if ls else {}
        self.symbols = [Symbol(s, self.libs) for s in kids(self.tree, 'symbol') if kid(s, 'lib_id')]
        self.wires = []
        for w in kids(self.tree, 'wire'):
            pts = kid(w, 'pts')
            xy = [(float(c[1]), float(c[2])) for c in pts[1:] if head(c) == 'xy']
            if len(xy) == 2:
                self.wires.append((xy[0], xy[1]))
        self.labels = [Label(n) for k in ('label', 'global_label', 'hierarchical_label') for n in kids(self.tree, k)]
        self.junctions = [at(n)[:2] for n in kids(self.tree, 'junction')]
        self.no_connects = [at(n)[:2] for n in kids(self.tree, 'no_connect')]
        self.sheet_pins = []         # pins on hierarchical sheet symbols placed in this file
        self.subsheets = []          # (sheet name, file name)
        for s in kids(self.tree, 'sheet'):
            nm = prop(s, 'Sheetname') or prop(s, 'Sheet name') or ''
            fn = prop(s, 'Sheetfile') or prop(s, 'Sheet file') or ''
            self.subsheets.append((nm, fn))
            for p in kids(s, 'pin'):
                self.sheet_pins.append(at(p)[:2])
        self.texts = []              # (kind, text, (x, y))
        for k in ('text', 'text_box'):
            for n in kids(self.tree, k):
                a = at(n)
                self.texts.append((k, str(n[1]), a[:2] if a else (0, 0)))
        self.rects = []
        for n in kids(self.tree, 'rectangle'):
            s, e = kid(n, 'start'), kid(n, 'end')
            if s and e:
                x0, y0, x1, y1 = float(s[1]), float(s[2]), float(e[1]), float(e[2])
                self.rects.append((min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)))
        # frames drawn as separate polyline strokes (common after Altium import): join strokes that share ends
        segs = []
        for n in kids(self.tree, 'polyline'):
            pts = kid(n, 'pts')
            xy = [(float(c[1]), float(c[2])) for c in pts[1:] if head(c) == 'xy']
            segs += list(zip(xy, xy[1:]))
        parent = list(range(len(segs)))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i
        at_pt = {}
        for i, (a, b) in enumerate(segs):
            for p in (key(*a), key(*b)):
                if p in at_pt:
                    parent[find(i)] = find(at_pt[p])
                else:
                    at_pt[p] = i
        groups = {}
        for i, s in enumerate(segs):
            groups.setdefault(find(i), []).extend(s)
        for g in groups.values():
            if len(g) >= 6:                                  # at least three strokes
                xs, ys = [p[0] for p in g], [p[1] for p in g]
                if max(xs) - min(xs) > 5 and max(ys) - min(ys) > 5:
                    self.rects.append((min(xs), min(ys), max(xs), max(ys)))
        tb = kid(self.tree, 'title_block')
        self.title_block = {}
        if tb:
            for k in ('title', 'date', 'rev', 'company'):
                c = kid(tb, k)
                self.title_block[k] = str(c[1]) if c else ''

    def page_size(self):
        return PAPER_MM.get(self.paper, (420, 297))


def load_project(folder):
    """All .kicad_sch files in the folder (KiCad keeps every sub-sheet next to the root)."""
    files = sorted(f for f in os.listdir(folder) if f.endswith('.kicad_sch'))
    return [Sheet(os.path.join(folder, f)) for f in files]


def on_segment(p, a, b, tol=0.01):
    """True if p lies on segment a-b strictly between its ends (orthogonal or diagonal)."""
    (x, y), (x0, y0), (x1, y1) = p, a, b
    if (abs(x - x0) < tol and abs(y - y0) < tol) or (abs(x - x1) < tol and abs(y - y1) < tol):
        return False
    cross = (x1 - x0) * (y - y0) - (y1 - y0) * (x - x0)
    if abs(cross) > tol * max(1.0, math.hypot(x1 - x0, y1 - y0)):
        return False
    return min(x0, x1) - tol <= x <= max(x0, x1) + tol and min(y0, y1) - tol <= y <= max(y0, y1) + tol


def match_paren(t, i):
    """Index of the ')' closing the '(' at t[i]; strings are skipped."""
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
    raise ValueError('unbalanced at %d' % i)
