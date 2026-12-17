"""List parts that may be redundant, from a KiCad netlist. Read-only, standard library only.

Usage:
  kicad-cli sch export netlist -o net.net <root>.kicad_sch
  python redundant_parts.py net.net [--json out.json]

The script only finds candidates. Each one needs a reason to stay or a decision to remove:
a 0 ohm link may be a net tie between two grounds, a pull-up may be needed because the
internal one is too weak, two capacitors on one rail may sit at two different ICs.

Checks
  zero_ohm        0 ohm resistors and jumpers: the two nets they join, and whether one side is
                  only the part itself plus one pin (a placeholder in series with a single pin)
  dnp             parts marked DNP or excluded from the BOM
  shorted         two-pin parts with both pins on the same net (do nothing)
  floating_pin    parts with 2-4 pins and a pin alone on its net (does nothing on that side);
                  IC pins are left out, unused IC pins are normal
  no_net          parts with no connected pin at all (mechanical parts: holes, standoffs, logos)
  parallel        two or more two-pin parts of the same kind and value between the same two nets
  multi_pull      a signal net with two or more resistors to the same supply rail or to ground
  series_chain    two-pin parts in series where the middle net has only those two pins and
                  one of them is a 0 ohm link (the link can usually go)
Exit code 0 always: the output is a list to judge, not a verdict.
"""
import collections
import json
import re
import sys


def parse(text):
    tok = re.findall(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()"]+', text)
    stack = [[]]
    for t in tok:
        if t == '(':
            stack.append([])
        elif t == ')':
            x = stack.pop()
            stack[-1].append(x)
        else:
            stack[-1].append(t[1:-1] if t.startswith('"') else t)
    return stack[0][0]


def find(node, key):
    return [x for x in node[1:] if isinstance(x, list) and x and x[0] == key]


def val(node, key, default=''):
    f = find(node, key)
    return f[0][1] if f and len(f[0]) > 1 else default


ZERO = re.compile(r'^(0|0r|0r0|0e|0ohm|0 ohm|0Ω|0 Ω|000)$', re.I)
RAIL = re.compile(r'^(\+|-)|^(VCC|VDD|VBAT|VBUS|VIN|V\d)', re.I)
GND = re.compile(r'GND|VSS|^0$', re.I)


def kind(ref):
    m = re.match(r'[A-Za-z]+', ref)
    return m.group(0).upper() if m else ''


def load(path):
    """comps {ref: value, footprint, props}, nets {name: [(ref, pin)]} from a KiCad netlist,
    s-expression (default kicad-cli output) or kicadxml (--format kicadxml, what kicad_review.py writes)"""
    text = open(path, encoding='utf-8').read()
    comps, nets = {}, {}
    if text.lstrip().startswith('<'):
        import xml.etree.ElementTree as ET
        root = ET.fromstring(text)
        for c in root.iter('comp'):
            props = {p.get('name'): p.get('value', '') for p in c.findall('property')}
            comps[c.get('ref')] = dict(value=(c.findtext('value') or ''), footprint=(c.findtext('footprint') or ''),
                                       props=props, pins={})
        for n in root.iter('net'):
            nets[n.get('name')] = [(x.get('ref'), x.get('pin')) for x in n.findall('node')]
        return comps, nets
    root = parse(text)
    for c in find(find(root, 'components')[0], 'comp'):
        props = {val(p, 'name'): val(p, 'value') for p in find(c, 'property')}
        comps[val(c, 'ref')] = dict(value=val(c, 'value'), footprint=val(c, 'footprint'), props=props, pins={})
    for n in find(find(root, 'nets')[0], 'net'):
        nets[val(n, 'name')] = [(val(p, 'ref'), val(p, 'pin')) for p in find(n, 'node')]
    return comps, nets


def main(path, out=None):
    comps, nets = load(path)
    for name, pins in nets.items():
        for r, p in pins:
            if r in comps:
                comps[r]['pins'][p] = name

    def size(net):
        return len(nets.get(net, []))

    res = collections.defaultdict(list)
    for ref, c in sorted(comps.items()):
        k, v, pins = kind(ref), c['value'].strip(), c['pins']
        if 'dnp' in c['props'] or 'exclude_from_bom' in c['props']:
            res['dnp'].append(dict(ref=ref, value=v))
        if not pins:
            res['no_net'].append(dict(ref=ref, value=v, footprint=c['footprint']))
            continue
        alone = [p for p, n in pins.items() if size(n) == 1]
        if alone and 1 < len(pins) <= 4 and k != 'TP':      # IC NC pins are normal, checked by hand
            res['floating_pin'].append(dict(ref=ref, value=v, pins=alone))
        if len(pins) == 2:
            a, b = list(pins.values())
            if a == b:
                res['shorted'].append(dict(ref=ref, value=v, net=a))
            if ZERO.match(v.replace(' ', '')) or (k in ('JP', 'J') and 'jumper' in c['footprint'].lower()):
                side = [n for n in (a, b) if size(n) == 2]
                res['zero_ohm'].append(dict(ref=ref, value=v, nets=[a, b],
                                            series_to_single_pin=[
                                                '%s.%s' % [x for x in nets[n] if x[0] != ref][0] for n in side]))

    # parallel parts: same kind + value between the same pair of nets
    groups = collections.defaultdict(list)
    for ref, c in comps.items():
        if len(c['pins']) == 2:
            pair = tuple(sorted(c['pins'].values()))
            if pair[0] != pair[1]:
                groups[(kind(ref), c['value'].strip().lower(), pair)].append(ref)
    for (k, v, pair), refs in sorted(groups.items()):
        if len(refs) > 1:
            res['parallel'].append(dict(kind=k, value=v, nets=list(pair), refs=sorted(refs)))

    # several resistors from one signal net to the same rail / ground
    for name, pins in nets.items():
        if RAIL.search(name) or GND.search(name):
            continue
        to = collections.defaultdict(list)
        for r, p in pins:
            c = comps.get(r)
            if c and kind(r) == 'R' and len(c['pins']) == 2:
                other = [n for q, n in c['pins'].items() if q != p]
                if other and (RAIL.search(other[0]) or GND.search(other[0])):
                    to[other[0]].append('%s (%s)' % (r, c['value']))
        for rail, rs in to.items():
            if len(rs) > 1:
                res['multi_pull'].append(dict(net=name, rail=rail, parts=rs))

    # series chain through a 0 ohm link
    for z in res['zero_ohm']:
        for n in z['nets']:
            if size(n) == 2:
                other = [x for x in nets[n] if x[0] != z['ref']][0]
                c = comps.get(other[0])
                if c and len(c['pins']) == 2 and kind(other[0]) in ('R', 'L', 'FB', 'C'):
                    res['series_chain'].append(dict(link=z['ref'], with_part=other[0], value=c['value'], net=n))

    order = ['zero_ohm', 'series_chain', 'shorted', 'floating_pin', 'multi_pull', 'parallel', 'dnp', 'no_net']
    print('parts: %d, nets: %d' % (len(comps), len(nets)))
    for k in order:
        print('\n== %s: %d' % (k, len(res[k])))
        for item in res[k]:
            print('  ' + ', '.join('%s=%s' % (a, b) for a, b in item.items()))
    if out:
        json.dump({k: res[k] for k in order}, open(out, 'w', encoding='utf-8'), indent=1, ensure_ascii=False)


if __name__ == '__main__':
    # values carry the ohm sign; a Windows console (cp1252) cannot print it
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    a = sys.argv[1:]
    o = None
    if '--json' in a:
        i = a.index('--json')
        o = a[i + 1]
        del a[i:i + 2]
    if len(a) != 1:
        sys.exit(__doc__)
    main(a[0], o)
