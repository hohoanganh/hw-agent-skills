"""Read-only style and connectivity audit of a KiCad schematic project, against the drawing rules of this skill.

    python sch_audit.py <project folder> [--json out.json] [--netlist file.net] [--no-netlist]
                        [--allow-generic] [--kicad-cli <path>]

Checks, per sheet (ERROR = can break a net, WARN = breaks a house rule, INFO = worth a look):
  wires    T-joint without junction (ERROR), dangling wire end, label placed mid-wire, label turned across its wire
  labels   global label used in one sheet only, global label outside the port frame, port-frame row without
           its local label, rail carried by a label instead of a power symbol
  blocks   parts joined only by labels (no wire on any pin), labels sitting directly on pins
  grid     symbol pins, wire ends, labels, junctions off the 50 mil (1.27 mm) grid
  page     paper size other than A3, empty title block fields, objects outside the paper
  text     non-ASCII text in labels, notes, sheet names (design files are written in English)
  parts    generic KiCad passives (Device:R / C / L ...) where the house library has its own, JP / CN prefixes
  nets     single-pin nets (needs kicad-cli or --netlist), which is how a floating FB pin hides behind a label

Nothing is written into the project. kicad-cli runs on a temporary copy, never on the project folder.
"""
import argparse
import collections
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from schlib import GRID, key, load_project, off_grid, on_segment  # noqa: E402

GENERIC = re.compile(r'^Device:(R|C|L|C_Polarized|D|LED|R_Small|C_Small|L_Small|D_Zener|D_Schottky|D_TVS)(_US)?$')


def find_cli(arg):
    cands = [arg, os.environ.get('KICAD_CLI'), shutil.which('kicad-cli')]
    la = os.environ.get('LOCALAPPDATA', '')
    for v in ('10.0', '9.0', '8.0'):
        cands += [os.path.join(la, 'Programs', 'KiCad', v, 'bin', 'kicad-cli.exe'),
                  os.path.join('C:\\Program Files', 'KiCad', v, 'bin', 'kicad-cli.exe')]
    cands += ['/usr/bin/kicad-cli', '/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli']
    return next((c for c in cands if c and os.path.isfile(c)), None)


def export_netlist(folder, cli):
    root = [f for f in os.listdir(folder) if f.endswith('.kicad_pro')]
    if not root:
        return None, 'no .kicad_pro in folder'
    tmp = tempfile.mkdtemp(prefix='sch_audit_')
    for f in os.listdir(folder):
        if f.endswith(('.kicad_sch', '.kicad_pro', '.kicad_sym')) or f in ('sym-lib-table', 'fp-lib-table'):
            shutil.copy2(os.path.join(folder, f), tmp)
    sch = os.path.join(tmp, root[0][:-10] + '.kicad_sch')
    out = os.path.join(tmp, 'audit.net')
    r = subprocess.run([cli, 'sch', 'export', 'netlist', '-o', out, sch], capture_output=True, text=True)
    if r.returncode or not os.path.exists(out):
        return None, (r.stderr or r.stdout).strip()[:300]
    return out, None


def single_pin_nets(netfile):
    t = open(netfile, encoding='utf-8').read()
    i = t.find('(nets')
    out = []
    for blk in re.split(r'\n\s*\(net\s', t[i:])[1:]:
        name = re.search(r'\(name "((?:\\.|[^"])*)"', blk).group(1)
        nodes = re.findall(r'\(node\s+\(ref "([^"]+)"\)\s*\(pin "([^"]+)"\)(?:\s*\(pinfunction "[^"]*"\))?(?:\s*\(pintype "([^"]+)"\))?', blk)
        if len(nodes) == 1 and 'no_connect' not in (nodes[0][2] or '') and not nodes[0][0].startswith('#'):
            out.append((name, '%s.%s' % nodes[0][:2], nodes[0][2]))
    return out


def audit(folder, args):
    sheets = load_project(folder)
    F = collections.defaultdict(list)       # sheet -> findings

    def add(sheet, sev, check, msg, xy=None):
        F[sheet].append({'sev': sev, 'check': check, 'msg': msg, 'at': [round(xy[0], 2), round(xy[1], 2)] if xy else None})

    power_names = {s.value for sh in sheets for s in sh.symbols if s.is_power}
    glob_where = collections.defaultdict(set)
    for sh in sheets:
        for lb in sh.labels:
            if lb.kind == 'global_label':
                glob_where[lb.name].add(sh.file)

    for sh in sheets:
        W, H = sh.page_size()
        # ---------- page ----------
        if sh.paper != 'A3':
            add(sh.file, 'WARN', 'page', 'paper is %s, house rule is A3 for every sheet' % sh.paper)
        for k in ('title', 'rev', 'date'):
            if not sh.title_block.get(k):
                add(sh.file, 'WARN', 'page', 'title block field "%s" is empty' % k)

        # ---------- connectivity points ----------
        ends = collections.Counter()
        for a, b in sh.wires:
            ends[key(*a)] += 1
            ends[key(*b)] += 1
        pin_pts, pin_owner = collections.Counter(), {}
        for s in sh.symbols:
            for num, _nm, _typ, p in s.pins():
                pin_pts[key(*p)] += 1
                pin_owner.setdefault(key(*p), []).append((s, num))
        label_pts = {key(lb.x, lb.y): lb for lb in sh.labels}
        junc = {key(*j) for j in sh.junctions}
        nc = {key(*j) for j in sh.no_connects}
        spins = {key(*j) for j in sh.sheet_pins}

        # T-joints, dangling ends, labels mid-wire, label direction
        for a, b in sh.wires:
            for p in (a, b):
                k = key(*p)
                touching_mid = [w for w in sh.wires if (w != (a, b)) and on_segment(p, *w)]
                if touching_mid and k not in junc:
                    add(sh.file, 'ERROR', 'wires', 'wire ends on the middle of another wire without a junction: '
                        'KiCad does not join them, cut the other wire at this point', p)
                if ends[k] == 1 and not touching_mid and k not in pin_pts and k not in label_pts \
                        and k not in junc and k not in nc and k not in spins:
                    add(sh.file, 'WARN', 'wires', 'dangling wire end (often the stub left past a label imported from Altium)', p)
        for lb in sh.labels:
            k = key(lb.x, lb.y)
            on = [w for w in sh.wires if on_segment((lb.x, lb.y), *w)]
            if on and ends[k] == 0 and lb.kind != 'label':
                # a local label on a wire only names the net (house style); a global one is a connection point
                add(sh.file, 'WARN', 'labels', '%s "%s" sits in the middle of a wire; put it at the wire end' % (lb.kind, lb.name), (lb.x, lb.y))
            wires_here = on or [w for w in sh.wires if key(*w[0]) == k or key(*w[1]) == k]
            if wires_here:
                (x0, y0), (x1, y1) = wires_here[0]
                horiz = abs(y0 - y1) < 0.01
                if (horiz and lb.angle % 180 == 90):
                    add(sh.file, 'INFO', 'labels', '"%s" is turned across a horizontal wire; labels lie along their wire' % lb.name, (lb.x, lb.y))

        # ---------- labels ----------
        globs = [lb for lb in sh.labels if lb.kind == 'global_label']
        locals_ = {lb.name for lb in sh.labels if lb.kind == 'label'}
        for lb in globs:
            if len(glob_where[lb.name]) == 1 and lb.name not in power_names:
                add(sh.file, 'WARN', 'labels', 'global label "%s" is used in this sheet only: use a local label' % lb.name, (lb.x, lb.y))
            if lb.name.startswith('+') or lb.name in power_names:
                add(sh.file, 'WARN', 'labels', 'rail "%s" carried by a global label: use a power symbol (never a local '
                    'label, which would cut it off the rail)' % lb.name, (lb.x, lb.y))
        for lb in sh.labels:
            if lb.kind == 'label' and lb.name in power_names:
                add(sh.file, 'ERROR', 'labels', 'local label "%s" has the name of a power symbol: it is NOT joined to the '
                    'rail. Use the power symbol' % lb.name, (lb.x, lb.y))
        if globs:
            # port frame = the rectangle that holds most global labels
            best, cnt = None, 0
            for r in sh.rects:
                n = sum(r[0] <= g.x <= r[2] and r[1] <= g.y <= r[3] for g in globs)
                if n > cnt:
                    best, cnt = r, n
            if best is None:
                add(sh.file, 'WARN', 'labels', '%d global labels but no port frame (rectangle) holding them; house rule: '
                    'one frame, top left of the sheet' % len(globs))
            else:
                if best[0] > W * 0.5 or best[1] > H * 0.5:
                    add(sh.file, 'INFO', 'labels', 'port frame is not in the top-left part of the sheet', best[:2])
                for g in globs:
                    if not (best[0] <= g.x <= best[2] and best[1] <= g.y <= best[3]):
                        add(sh.file, 'WARN', 'labels', 'global label "%s" outside the port frame, inside the circuit' % g.name, (g.x, g.y))
                    elif g.name not in locals_ and g.name not in power_names:
                        add(sh.file, 'WARN', 'labels', 'port row "%s" has no local label of the same name: the circuit '
                            'side is not joined' % g.name, (g.x, g.y))

        # ---------- blocks drawn with labels ----------
        on_pin_labels = 0
        label_only = []
        for s in sh.symbols:
            if s.is_power:
                continue
            st = collections.Counter()
            for num, _nm, _typ, p in s.pins():
                k = key(*p)
                if k in label_pts:
                    st['label'] += 1
                    on_pin_labels += 1
                elif ends[k] or any(on_segment(p, *w) for w in sh.wires):
                    st['wire'] += 1
                elif pin_pts[k] > 1:
                    st['pin'] += 1
                else:
                    st['none'] += 1
            if st['label'] and not st['wire'] and not st['pin']:
                label_only.append(s)
        if label_only:
            add(sh.file, 'WARN', 'blocks', '%d parts joined only by labels (no wire on any pin): %s. Inside a block parts '
                'are joined by wires' % (len(label_only), ' '.join(s.ref for s in label_only[:40])))
        if on_pin_labels:
            add(sh.file, 'INFO', 'blocks', '%d labels sit directly on a pin; a label goes at the end of a short wire' % on_pin_labels)

        # ---------- grid ----------
        og = collections.Counter()
        first = {}
        for s in sh.symbols:
            for num, _nm, _typ, p in s.pins():
                if off_grid(p[0]) or off_grid(p[1]):
                    og['pin'] += 1
                    first.setdefault('pin', (p, '%s.%s' % (s.ref, num)))
        for a, b in sh.wires:
            for p in (a, b):
                if off_grid(p[0]) or off_grid(p[1]):
                    og['wire end'] += 1
                    first.setdefault('wire end', (p, ''))
        for lb in sh.labels:
            if off_grid(lb.x) or off_grid(lb.y):
                og['label'] += 1
                first.setdefault('label', ((lb.x, lb.y), lb.name))
        for j in sh.junctions:
            if off_grid(j[0]) or off_grid(j[1]):
                og['junction'] += 1
        if og:
            add(sh.file, 'WARN', 'grid', 'off the %.2f mm grid: %s. First: %s' % (GRID, dict(og), {k: v[1] or v[0] for k, v in first.items()}))

        # ---------- outside the paper ----------
        out = [s.ref for s in sh.symbols if not (0 <= s.x <= W and 0 <= s.y <= H)]
        out += [lb.name for lb in sh.labels if not (0 <= lb.x <= W and 0 <= lb.y <= H)]
        if out:
            add(sh.file, 'WARN', 'page', 'outside the paper: %s' % ' '.join(out[:20]))

        # ---------- text language ----------
        for lb in sh.labels:
            if any(ord(c) > 127 for c in lb.name):
                add(sh.file, 'WARN', 'text', 'non-ASCII label "%s"' % lb.name, (lb.x, lb.y))
        for kind, txt, p in sh.texts:
            if any(ord(c) > 127 for c in txt):
                add(sh.file, 'WARN', 'text', 'non-ASCII %s "%s"' % (kind, txt[:60].replace('\n', ' ')), p)
        for nm, _fn in sh.subsheets:
            if any(ord(c) > 127 for c in nm):
                add(sh.file, 'WARN', 'text', 'non-ASCII sheet name "%s"' % nm)

        # ---------- parts ----------
        if not args.allow_generic:
            gen = sorted({s.ref for s in sh.symbols if GENERIC.match(s.lib_id)})
            if gen:
                add(sh.file, 'INFO', 'parts', '%d parts use generic KiCad symbols (Device:R/C/L...): %s. Use the house '
                    'library symbol when it has one' % (len(gen), ' '.join(gen[:30])))
        bad = sorted({s.ref for s in sh.symbols if re.match(r'^(JP|CN)\d', s.ref) and not s.is_power})
        if bad:
            add(sh.file, 'INFO', 'parts', 'connector / jumper designators not using J: %s' % ' '.join(bad))

    # ---------- netlist ----------
    net_note = None
    if not args.no_netlist:
        netfile = args.netlist
        if not netfile:
            cli = find_cli(args.kicad_cli)
            if cli:
                netfile, err = export_netlist(folder, cli)
                if err:
                    net_note = 'netlist export failed: ' + err
            else:
                net_note = 'kicad-cli not found: single-pin net check skipped'
        if netfile:
            sp = single_pin_nets(netfile)
            net_note = 'netlist %s: %d single-pin nets' % (os.path.basename(netfile), len(sp))
            for name, node, typ in sp:
                F['(project)'].append({'sev': 'WARN', 'check': 'nets', 'at': None,
                                       'msg': 'single-pin net %s on %s (%s): floating pin or a label that joins nothing' % (name, node, typ or '?')})
    return sheets, F, net_note


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('folder')
    ap.add_argument('--json')
    ap.add_argument('--netlist', help='use this KiCad netlist (.net) instead of exporting one')
    ap.add_argument('--no-netlist', action='store_true')
    ap.add_argument('--allow-generic', action='store_true', help='do not report Device:R / C / L symbols')
    ap.add_argument('--kicad-cli')
    ap.add_argument('--max', type=int, default=12, help='findings printed per sheet and check (all go to --json)')
    args = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except AttributeError:
        pass
    sheets, F, net_note = audit(args.folder, args)
    tot = collections.Counter()
    print('Project: %s  (%d sheet files)' % (args.folder, len(sheets)))
    for sh in sheets:
        print('  %-44s %-4s %3d parts %4d wires %3d labels (%d global)' % (
            sh.file, sh.paper, sum(not s.is_power for s in sh.symbols), len(sh.wires), len(sh.labels),
            sum(lb.kind == 'global_label' for lb in sh.labels)))
    for sheet in sorted(F):
        print('\n== %s' % sheet)
        by = collections.defaultdict(list)
        for f in F[sheet]:
            by[(f['sev'], f['check'])].append(f)
            tot[f['sev']] += 1
        for (sev, chk) in sorted(by, key=lambda k: ('ERROR', 'WARN', 'INFO').index(k[0])):
            items = by[(sev, chk)]
            for f in items[:args.max]:
                print('  %-5s %-7s %s%s' % (sev, chk, f['msg'], '  @%s' % f['at'] if f['at'] else ''))
            if len(items) > args.max:
                print('  %-5s %-7s ... %d more' % (sev, chk, len(items) - args.max))
    if net_note:
        print('\nNOTE: ' + net_note)
    print('\nTotal: ERROR %d  WARN %d  INFO %d' % (tot['ERROR'], tot['WARN'], tot['INFO']))
    if args.json:
        with open(args.json, 'w', encoding='utf-8') as fh:
            json.dump({'findings': F, 'totals': tot, 'note': net_note}, fh, ensure_ascii=False, indent=1)
    sys.exit(1 if tot['ERROR'] else 0)


if __name__ == '__main__':
    main()
