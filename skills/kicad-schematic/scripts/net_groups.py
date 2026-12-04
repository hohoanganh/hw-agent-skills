"""Compare two KiCad netlists by the set of pins in each net, ignoring net names.

    kicad-cli sch export netlist -o before.net <copy of project>/<root>.kicad_sch
    ... edit ...
    kicad-cli sch export netlist -o after.net  <copy of project>/<root>.kicad_sch
    python net_groups.py before.net after.net

Prints nets only in one file (= real connectivity change) and nets that only changed name
(expected after global -> local label, which renames NAME to /<sheet>/NAME). Exit code 1 if any pin group differs.
"""
import re
import sys


def load(p):
    t = open(p, encoding='utf-8').read()
    out = {}
    for blk in re.split(r'\n\s*\(net\s', t[t.index('(nets'):])[1:]:
        name = re.search(r'\(name "((?:\\.|[^"])*)"\)', blk).group(1)
        pins = frozenset(re.findall(r'\(ref "([^"]+)"\)\s*\(pin "([^"]+)"', blk))
        if pins:
            out[pins] = name
    return out


def show(pins):
    return ' '.join('%s.%s' % p for p in sorted(pins))[:200]


def main():
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except AttributeError:
        pass
    a, b = load(sys.argv[1]), load(sys.argv[2])
    only_a = set(a) - set(b)
    only_b = set(b) - set(a)
    renamed = [(a[k], b[k]) for k in set(a) & set(b) if a[k] != b[k]]
    print('nets: %d before, %d after, %d same pin group, %d renamed only' % (len(a), len(b), len(set(a) & set(b)), len(renamed)))
    for k in sorted(only_a, key=show):
        print('  only before: %-30s %s' % (a[k], show(k)))
    for k in sorted(only_b, key=show):
        print('  only after:  %-30s %s' % (b[k], show(k)))
    for x, y in sorted(renamed)[:40]:
        print('  renamed: %s -> %s' % (x, y))
    if len(renamed) > 40:
        print('  ... %d more renamed' % (len(renamed) - 40))
    sys.exit(1 if only_a or only_b else 0)


if __name__ == '__main__':
    main()
