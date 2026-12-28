"""Audit power copper pours: for each pour (filled island) of a net other than GND, which pins it connects to, and whether each pin carries current or only senses a level.
Current-carrying pins: IC power pins, inductors, diodes, MOSFETs, fuses, connectors, capacitors. Level-sensing pins: resistors >= 1k, IC pins named FB / SENSE / EN / ADC..., test points.
A via inside a pour is followed along same-net tracks on the outer layers, and a track leaving the pour along tracks on its own layer, to the pads they reach (up to 60 mm of track).
Fills of one net on one layer that overlap or abut (a feed zone cut out of the main rail zone) are judged as one pour. Read only.
A pour whose vias drop into a pour of the same net on another layer that has current-carrying pins is not flagged.
Flags: ISOLATED (no pad, via or track touches it: dead copper, the same islands DRC reports as isolated_copper),
NO CURRENT-CARRYING PIN (only sensing pins), only 1 current-carrying pin (often a pour split in two: check unconnected items).
Fills are read from the file: run it on a copy refilled by `kicad-cli pcb drc --refill-zones --save-board`, not on a board with stale fills.
Usage: <kicad python> pour_audit.py <board> [--all]   (by default prints only flagged pours, then a summary line)"""
import sys, re, math, collections, pcbnew
sys.stdout.reconfigure(encoding='utf-8')
b = pcbnew.LoadBoard(sys.argv[1]); mm = pcbnew.ToMM; MM = pcbnew.FromMM; V = pcbnew.VECTOR2I
NN = lambda o: o.GetNetname().replace('{slash}', '/').split('/')[-1]
ALL = '--all' in sys.argv
SENSE_PIN = re.compile(r'(^|[^A-Z])(FB|VSENSE|SENSE|SNS|EN|ENA|CE|ADC|TS|ILIM|ISET|BP|VM|CS|TD|TMR|PG|STAT|RST|RESET|MR)($|[^A-Z])', re.I)


def rval(v):
    m = re.match(r'^\s*([\d.]+)\s*([RkKMm]?)', v)
    if not m: return None
    try: x = float(m.group(1))
    except ValueError: return None
    return x * {'': 1, 'R': 1, 'k': 1e3, 'K': 1e3, 'M': 1e6, 'm': 1e-3}[m.group(2)]


def klass(fp, pad):
    ref = fp.GetReference(); fn = pad.GetPinFunction() or ''
    if re.match(r'^T\d+$', ref) or ref.startswith('TP'): return 'S', 'test point'
    if ref[0] == 'R' and not ref.startswith('RL'):
        r = rval(fp.GetValue())
        return ('S', 'R %s' % fp.GetValue()) if (r is None or r >= 1000) else ('P', 'R %s' % fp.GetValue())
    if ref[0] == 'U' and SENSE_PIN.search(fn): return 'S', 'pin %s' % fn
    if ref[0] == 'U' and re.match(r'^(P[A-G]\d|ADC|GPIO|IO)', fn): return 'S', 'pin %s' % fn
    return 'P', (fn or fp.GetValue())[:18]


pads = collections.defaultdict(list)      # net -> [(fp, pad)]
for fp in b.GetFootprints():
    for p in fp.Pads():
        if p.GetNetname(): pads[p.GetNetname()].append((fp, p))
trk = collections.defaultdict(list)
for t in b.GetTracks(): trk[t.GetNetname()].append(t)


def reach(net, start, layers):
    """follow same-net tracks from point start on the outer layers, return the pads reached (at most 60 mm of track)"""
    seen = set(); out = set(); todo = [start]; tot = 0.0
    segs = [t for t in trk[net] if t.Type() != pcbnew.PCB_VIA_T and t.GetLayer() in layers]
    while todo and tot < 60:
        pt = todo.pop()
        for fp, p in pads[net]:
            if any(p.IsOnLayer(l) for l in layers) and p.HitTest(V(int(pt[0]), int(pt[1]))): out.add((fp.GetReference(), p.GetNumber()))
        for i, t in enumerate(segs):
            if i in seen: continue
            s, e = t.GetStart(), t.GetEnd(); w = t.GetWidth() / 2 + MM(0.05)
            for a, c in ((s, e), (e, s)):
                if math.hypot(a.x - pt[0], a.y - pt[1]) <= w:
                    seen.add(i); tot += mm(t.GetLength()); todo.append((c.x, c.y)); break
    return out


OUTER = (pcbnew.F_Cu, pcbnew.B_Cu)


def touch(a, c):
    """two filled islands of one net on one layer that overlap or share an edge are one piece of copper.
    KiCad cuts a higher-priority zone out of a lower-priority one even when both carry the same net, so the
    fills of a feed zone and the main rail zone usually abut along an edge with zero overlap area: test
    every vertex of each against the other within 5 um, not the area of the intersection."""
    if not a.BBox().Inflate(MM(0.01)).Intersects(c.BBox()): return False
    eps = MM(0.005)
    for x, y in ((a, c), (c, a)):
        for k in range(x.OutlineCount()):
            o = x.Outline(k)
            for n in range(o.PointCount()):
                if y.Collide(o.CPoint(n), eps): return True
    return False


# Collect every filled island per (net, layer). Islands of different zones of the same net that overlap or abut
# on the same layer are one piece of copper, so they are merged before judging. Judging each
# zone on its own flagged a small feed zone that only overlaps the main rail zone as "no current-carrying pin".
isls = collections.defaultdict(list)      # (net, layer) -> [(zone, island)]
for z in b.Zones():
    if z.GetIsRuleArea(): continue
    if NN(z) in ('GND', 'GND_ISO', ''): continue
    for L in z.GetLayerSet().Seq():
        fill = z.GetFilledPolysList(L)
        for i in range(fill.OutlineCount()):
            isl = pcbnew.SHAPE_POLY_SET(); isl.AddOutline(fill.Outline(i))
            for j in range(fill.HoleCount(i)): isl.AddHole(fill.Hole(i, j))
            isls[(z.GetNetname(), L)].append((z, isl))

rows = []
for (net, L), lst in isls.items():
    par = list(range(len(lst)))
    def root(k):
        while par[k] != k: par[k] = par[par[k]]; k = par[k]
        return k
    for i in range(len(lst)):
        for j in range(i + 1, len(lst)):
            if lst[i][0] is lst[j][0]: continue        # islands of one zone never overlap
            if root(i) != root(j) and touch(lst[i][1], lst[j][1]): par[root(i)] = root(j)
    comp = collections.defaultdict(list)
    for k in range(len(lst)): comp[root(k)].append(lst[k])
    for parts in comp.values():
        u = parts[0][1].CloneDropTriangulation()
        for _, isl in parts[1:]: u.BooleanAdd(isl)
        zs = []
        for z, _ in parts:
            if z not in zs: zs.append(z)
        nm = NN(zs[0]); area = u.Area() / 1e12; ends = {}
        # A pad joined by thermal spokes sits in a hole of the fill, so its centre is not inside the island:
        # accept a pad whose centre is within half its size plus the thermal gap of the fill.
        gap = max(z.GetThermalReliefGap() for z in zs) + MM(0.05)
        for fp, p in pads[net]:
            if not p.IsOnLayer(L): continue
            sz = p.GetSize(L) if hasattr(p, 'GetSize') else p.GetBoundingBox().GetSize()
            if u.Collide(p.GetPosition(), max(sz.x, sz.y) // 2 + gap): ends[(fp.GetReference(), p.GetNumber())] = 'pad'
        # A track on the same layer that starts inside the island carries it on to the pads it reaches.
        ntr = 0
        for t in trk[net]:
            if t.Type() == pcbnew.PCB_VIA_T or t.GetLayer() != L: continue
            for pt in (t.GetStart(), t.GetEnd()):
                if u.Collide(pt, t.GetWidth() // 2):
                    ntr += 1
                    for e in reach(net, (pt.x, pt.y), (L,)): ends.setdefault(e, 'track')
                    break
        nv = 0; vids = set()
        for t in trk[net]:
            if t.Type() == pcbnew.PCB_VIA_T and u.Collide(t.GetPosition(), MM(0.05)):
                nv += 1; vids.add(t.m_Uuid.AsString())
                for e in reach(net, (t.GetPosition().x, t.GetPosition().y), OUTER): ends.setdefault(e, 'via')
        cl = {}
        for (ref, num), how in ends.items():
            fp = b.FindFootprintByReference(ref); p = next(x for x in fp.Pads() if x.GetNumber() == num)
            cl[(ref, num)] = klass(fp, p)
        P = sorted('%s.%s(%s)' % (r, n, d) for (r, n), (k, d) in cl.items() if k == 'P')
        S = sorted('%s.%s(%s)' % (r, n, d) for (r, n), (k, d) in cl.items() if k == 'S')
        bb = u.BBox()
        zn = ' + '.join('"%s"' % z.GetZoneName() for z in zs)
        if len(parts) > 1: zn += ' (%d overlapping islands merged)' % len(parts)
        rows.append((nm, b.GetLayerName(L), zn, round(area, 1), nv, P, S,
                     (round(mm(bb.GetLeft()), 1), round(mm(bb.GetTop()), 1), round(mm(bb.GetRight()), 1), round(mm(bb.GetBottom()), 1)),
                     max(z.GetAssignedPriority() for z in zs), net, vids, ntr, bool(ends)))

# A via that joins this pour to a pour of the same net on another layer carries current there: a feed zone on
# the top layer whose vias drop into the rail plane is not "without a current-carrying pin".
byvia = collections.defaultdict(list)
for k, r in enumerate(rows):
    for v in r[10]: byvia[(r[9], v)].append(k)
links = collections.defaultdict(set)
for ks in byvia.values():
    for a in ks:
        for c in ks:
            if a != c: links[a].add(c)
order = sorted(range(len(rows)), key=lambda k: (rows[k][0], rows[k][1], -rows[k][3]))
print('%d power pours (GND / GND_ISO not counted; overlapping or abutting same-net fills on one layer counted as one)' % len(rows))
nflag = collections.Counter()
for k in order:
    nm, lay, zn, area, nv, P, S, bb, pr, net, vids, ntr, anyend = rows[k]
    via_to = sorted('%s %s' % (rows[c][1], rows[c][2]) for c in links[k] if rows[c][5])
    if not anyend and not nv and not ntr:
        flag = 'ISOLATED: no pad, via or track (DRC isolated_copper) - dead copper, delete or connect'
    elif not P and via_to:
        flag = ''
    elif not P:
        flag = 'NO CURRENT-CARRYING PIN'
    elif len(P) == 1 and not via_to:
        flag = 'only 1 current-carrying pin'
    else:
        flag = ''
    if flag: nflag[flag.split(':')[0]] += 1
    if not ALL and not flag: continue
    print('\n%-14s %-12s %s priority %d | %.1f mm2, %d vias, %d tracks, bbox %s  %s' % (nm, lay, zn, pr, area, nv, ntr, bb, flag))
    print('    current:', ', '.join(P) or '-')
    print('    sense  :', ', '.join(S) or '-')
    if via_to: print('    via to :', '; '.join(via_to))
print('\nsummary:', ', '.join('%s %d' % kv for kv in sorted(nflag.items())) or 'no flags')
