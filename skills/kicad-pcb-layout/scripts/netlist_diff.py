"""Compare two KiCad netlists pin by pin, optionally through a designator map.

Use it after any scripted edit of a schematic (symbol swap, renumbering, redrawing a block): the netlist
before and after must put every pin on the same net. Net names are compared too, so a net that silently
changed name (which makes the PCB report "pad net doesn't match") shows up.

Export the netlists with:
    kicad-cli sch export netlist --format kicadxml -o before.xml project.kicad_sch

Usage:
    python netlist_diff.py before.xml after.xml [--map refmap.csv] [--rename OLD=NEW ...] [--show 40]

--map     CSV with columns Old,New (as written by renumber_refs.py). Old designators in before.xml are
          translated, including inside auto-generated net names such as Net-(U12A-OUTA) or unconnected-(J8-Pad1).
--rename  plain substring replacements applied to net names of before.xml (for example a renamed sheet:
          /03_MCU_OLD=/03_MCU_NEW).
Exit code 1 when any component or pin differs.
"""
import argparse
import csv
import re
import sys
import xml.etree.ElementTree as ET

AUTO_NET = re.compile(r'((?:Net|unconnected)-\()([A-Za-z]+\d+)([A-Z]?-)')


def load(path, refmap, renames):
    root = ET.parse(path).getroot()
    comps = {}
    for c in root.iter('comp'):
        ref = refmap.get(c.get('ref'), c.get('ref'))
        comps[ref] = (c.findtext('value'), c.findtext('footprint'))
    pins = {}
    for n in root.iter('net'):
        name = n.get('name')
        for a, b in renames:
            name = name.replace(a, b)
        name = AUTO_NET.sub(lambda m: m.group(1) + refmap.get(m.group(2), m.group(2)) + m.group(3), name)
        for node in n.iter('node'):
            pins[(refmap.get(node.get('ref'), node.get('ref')), node.get('pin'))] = name
    return comps, pins


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('before')
    ap.add_argument('after')
    ap.add_argument('--map', help='CSV Old,New designator map applied to the first netlist')
    ap.add_argument('--rename', nargs='*', default=[], help='OLD=NEW substring replacements for net names of the first netlist')
    ap.add_argument('--show', type=int, default=40, help='how many differing pins to print')
    a = ap.parse_args()
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    refmap = {}
    if a.map:
        with open(a.map, encoding='utf-8-sig') as f:
            refmap = {r['Old']: r['New'] for r in csv.DictReader(f)}
    renames = [tuple(s.split('=', 1)) for s in a.rename]
    ca, pa = load(a.before, refmap, renames)
    cb, pb = load(a.after, {}, [])

    bad = False
    print('components: %d -> %d' % (len(ca), len(cb)))
    for r in sorted(set(ca) - set(cb)):
        print('  removed', r, ca[r]); bad = True
    for r in sorted(set(cb) - set(ca)):
        print('  added  ', r, cb[r]); bad = True
    for r in sorted(set(ca) & set(cb)):
        if ca[r] != cb[r]:
            print('  changed', r, ca[r], '->', cb[r])
    diff = sorted((k for k in set(pa) | set(pb) if pa.get(k) != pb.get(k)), key=str)
    same = sum(1 for k in pa if pb.get(k) == pa[k])
    print('pins on the same net: %d / %d' % (same, len(pa)))
    for k in diff[:a.show]:
        print('  %-14s %s -> %s' % ('.'.join(k), pa.get(k), pb.get(k)))
    if len(diff) > a.show:
        print('  ... %d more' % (len(diff) - a.show))
    sys.exit(1 if bad or diff else 0)


if __name__ == '__main__':
    main()
