"""Audit power copper pours: for each pour (filled island) of a net other than GND, which pins it connects to, and whether each pin carries current or only senses a level.
Current-carrying pins: IC power pins, inductors, diodes, MOSFETs, fuses, connectors, capacitors. Level-sensing pins: resistors >= 1k, IC pins named FB / SENSE / EN / ADC..., test points.
A via inside a pour is followed along same-net tracks on the outer layers to the pads it reaches (up to 60 mm of track). Read only.
Usage: <kicad python> pour_audit.py <board> [--all]   (by default prints only pours with a problem: no current-carrying pin, or a branch that only reaches sensing pins)"""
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
rows = []
for z in b.Zones():
    if z.GetIsRuleArea(): continue
    net = z.GetNetname(); nm = NN(z)
    if nm in ('GND', 'GND_ISO', '') : continue
    for L in z.GetLayerSet().Seq():
        fill = z.GetFilledPolysList(L)
        for i in range(fill.OutlineCount()):
            isl = pcbnew.SHAPE_POLY_SET(); isl.AddOutline(fill.Outline(i))
            for j in range(fill.HoleCount(i)): isl.AddHole(fill.Hole(i, j))
            area = isl.Area() / 1e12; ends = {}
            for fp, p in pads[net]:
                if p.IsOnLayer(L) and isl.Collide(p.GetPosition(), MM(0.05)): ends[(fp.GetReference(), p.GetNumber())] = 'pad'
            nv = 0
            for t in trk[net]:
                if t.Type() == pcbnew.PCB_VIA_T and isl.Collide(t.GetPosition(), MM(0.05)):
                    nv += 1
                    for e in reach(net, (t.GetPosition().x, t.GetPosition().y), OUTER): ends.setdefault(e, 'via')
            cl = {}
            for (ref, num), how in ends.items():
                fp = b.FindFootprintByReference(ref); p = next(x for x in fp.Pads() if x.GetNumber() == num)
                cl[(ref, num)] = klass(fp, p)
            P = sorted('%s.%s(%s)' % (r, n, d) for (r, n), (k, d) in cl.items() if k == 'P')
            S = sorted('%s.%s(%s)' % (r, n, d) for (r, n), (k, d) in cl.items() if k == 'S')
            bb = isl.BBox()
            rows.append((nm, b.GetLayerName(L), z.GetZoneName(), round(area, 1), nv, P, S,
                         (round(mm(bb.GetLeft()), 1), round(mm(bb.GetTop()), 1), round(mm(bb.GetRight()), 1), round(mm(bb.GetBottom()), 1)), z.GetAssignedPriority()))
rows.sort(key=lambda r: (r[0], r[1], -r[3]))
print('%d power pours (GND / GND_ISO not counted)' % len(rows))
for nm, lay, zn, area, nv, P, S, bb, pr in rows:
    flag = 'NO CURRENT-CARRYING PIN' if not P else ('only 1 current-carrying pin' if len(P) == 1 else '')
    if not ALL and not flag: continue
    print('\n%-14s %-12s "%s" priority %d | %.1f mm2, %d vias, bbox %s  %s' % (nm, lay, zn, pr, area, nv, bb, flag))
    print('    current:', ', '.join(P) or '-')
    print('    sense  :', ', '.join(S) or '-')
