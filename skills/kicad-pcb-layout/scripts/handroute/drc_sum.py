# DRC summary: count per type, list violations (except unconnected and silk) with board coordinates (bottom-left origin).
# python drc_sum.py <drc.json> <dump.json> [--all]
#   dump.json from dump.py (for the origin). --all: also list every unconnected pair.
import collections
import json
import sys

d = json.load(open(sys.argv[1], encoding='utf-8'))
X0, Y1 = json.load(open(sys.argv[2]))['origin']
ALL = '--all' in sys.argv
skip = ('silk',) if ALL else ('silk', 'unconnected')
c = collections.Counter(v['type'] for v in d['violations'])
print('parity', len(d.get('schematic_parity', [])), 'unconnected', len(d['unconnected_items']), dict(c))
at = lambda i: i['description'][:70] + ' @(%.2f,%.2f)' % (i['pos']['x'] - X0, Y1 - i['pos']['y'])
for v in d['violations']:
    if any(s in v['type'] for s in skip):
        continue
    print(' ', v['type'], '|', ' || '.join(at(i) for i in v['items']))
if ALL:
    for u in d['unconnected_items']:
        print('  unconnected |', ' || '.join(at(i) for i in u['items']))
