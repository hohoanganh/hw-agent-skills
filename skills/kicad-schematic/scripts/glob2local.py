"""Turn global labels that are used in one sheet only into local labels. Globals that reach another sheet stay.

    python glob2local.py <project folder (a COPY)>            # dry run: list what would change
    python glob2local.py <project folder (a COPY)> --write    # rewrite the files

Skipped on purpose: names equal to a power symbol value (a local label with that name would leave the rail),
names that a hierarchical sheet pin or hierarchical label also uses.
After --write: net names inside a sheet become /<sheet>/NAME, so the PCB reports renamed nets until
"Update PCB from Schematic". Compare netlists by pin groups (net_groups.py) before and after.
Line endings and every other byte of the file are kept.
"""
import argparse
import collections
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from schlib import load_project, match_paren, norm  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('folder')
    ap.add_argument('--write', action='store_true')
    a = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except AttributeError:
        pass
    sheets = load_project(a.folder)
    where = collections.defaultdict(set)
    power = {s.value for sh in sheets for s in sh.symbols if s.is_power}
    hier = {lb.name for sh in sheets for lb in sh.labels if lb.kind == 'hierarchical_label'}
    for sh in sheets:
        for lb in sh.labels:
            if lb.kind == 'global_label':
                where[lb.name].add(sh.file)
    single = {n for n, fs in where.items() if len(fs) == 1}
    keep_power = sorted(single & power)
    local = single - power - hier
    if keep_power:
        print('kept global (same name as a power symbol, replace by the power symbol by hand):', ' '.join(keep_power))
    total = 0
    for sh in sheets:
        t = sh.text
        out, pos, n = [], 0, 0
        for m in re.finditer(r'\(global_label "((?:\\.|[^"\\])*)"', t):
            if norm(m.group(1)) not in local:
                continue
            s, e = m.start(), match_paren(t, m.start()) + 1
            blk = t[s:e]
            nl = '\r\n' if '\r\n' in blk else '\n'
            ind = re.search(r'\n(\t*)\(at ', blk)
            ind = ind.group(1) if ind else '\t\t'
            x, y, ang = re.search(r'\(at ([-\d.]+) ([-\d.]+) ([-\d.]+)\)', blk).groups()
            uid = re.search(r'\(uuid "([^"]+)"\)', blk)
            just = 'left bottom' if float(ang) in (0, 90) else 'right bottom'
            i0 = ind[:-1]
            new = ('(label "%s"' % m.group(1) + nl + ind + '(at %s %s %s)' % (x, y, ang) + nl + ind + '(effects' + nl +
                   ind + '\t(font' + nl + ind + '\t\t(size 1.27 1.27)' + nl + ind + '\t)' + nl + ind + '\t(justify %s)' % just +
                   nl + ind + ')' + nl + (ind + '(uuid "%s")' % uid.group(1) + nl if uid else '') + i0 + ')')
            out.append(t[pos:s] + new)
            pos = e
            n += 1
        if n:
            total += n
            print('%-48s %3d global -> local' % (sh.file, n))
            if a.write:
                with open(sh.path, 'w', encoding='utf-8', newline='') as fh:
                    fh.write(''.join(out) + t[pos:])
    print('%s: %d labels' % ('written' if a.write else 'dry run, nothing written', total))


if __name__ == '__main__':
    main()
