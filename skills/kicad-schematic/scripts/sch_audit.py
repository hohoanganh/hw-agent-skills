"""Read-only style and connectivity audit of a KiCad schematic project, against the drawing rules of this skill.

    python sch_audit.py <project folder> [--json out.json] [--netlist file.net] [--no-netlist]
                        [--allow-generic] [--kicad-cli <path>]

Checks, per sheet (ERROR = can break a net, WARN = breaks a house rule, INFO = worth a look):
  wires    T-joint without junction (ERROR), dangling wire end, label placed mid-wire, label turned across its wire
  labels   global label used in one sheet only, global label outside the port frame, port-frame row without
           its local label, rail carried by a label instead of a power symbol
  blocks   parts joined only by labels (no wire on any pin), parts whose every pin ends in its own short stub
           to a label or power symbol (label-per-pin drawn with stubs), labels sitting directly on pins
  power    power symbols pointing sideways or the wrong way (rails up, grounds down)
  grid     symbol pins, wire ends, labels, junctions off the 50 mil (1.27 mm) grid
  page     paper size other than A3, empty title block fields, objects outside the paper
  text     text that is not English: non-ASCII, or Vietnamese written without diacritics, in labels, notes,
           sheet names and symbol fields (design files are written in English)
  colour   symbol bodies without the standard fill, colours fixed inside a symbol (sheets and project library)
  parts    generic KiCad passives (Device:R / C / L ...) where the house library has its own, JP / CN prefixes
  nets     single-pin nets (needs kicad-cli or --netlist), which is how a floating FB pin hides behind a label

Nothing is written into the project. kicad-cli runs on a temporary copy, never on the project folder.
"""
import argparse
import collections
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from schlib import GRID, key, kids, load_project, off_grid, on_segment  # noqa: E402
import symbol_color  # noqa: E402

# Words that occur only in Vietnamese written without diacritics. Two different ones in one string: not English.
VN_WORDS = set('''khong nguon chan nhan nut keo xuong duoi tren chay dung cua voi nhung neu hoac khi giu linh kien
khe vit goc mach dien cuon sua them moi nang hang rao ngoai trong truoc vao cong noi phan cuc loai buoc xuyen duc
cai rong tai theo cho luot vung khoang cach lech giua cac luat quy uoc ghi uu tien phai duoc bo'''.split())
UNIT_CHARS = set('\u03a9\u2126\u00b1\u2103\u00b0\u00b5\u03bc\u00d7\u2264\u2265')   # ohm, +-, degC, deg, micro, x, <=, >=


def lang_issue(txt, units_ok=False):
    """why txt is not plain English, or None"""
    bad = sorted({c for c in txt if ord(c) > 127 and not (units_ok and c in UNIT_CHARS)})
    if bad:
        return 'non-ASCII "%s"' % ''.join(bad[:6])
    w = set(re.findall(r'[a-z]+', txt.lower())) & VN_WORDS
    if len(w) >= 2:
        return 'Vietnamese words (%s)' % ' '.join(sorted(w)[:4])
    return None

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
            # one port row per net: two global labels of one name on a sheet (often wired to each other on an
            # Altium import) hide which side is the circuit
            for nm, c in collections.Counter(g.name for g in globs).items():
                if c > 1:
                    g = next(g for g in globs if g.name == nm)
                    add(sh.file, 'WARN', 'labels', 'global label "%s" placed %d times on this sheet: one port row per net, '
                        'global label -> wire -> local label' % (nm, c), (g.x, g.y))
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
                if best[0] > W * 0.3 or best[1] > H * 0.4:
                    add(sh.file, 'WARN', 'labels', 'port frame is not at the top left of the sheet; house rule: ports on '
                        'the left, the circuit to the right of them (move the circuit if the corner is taken)', best[:2])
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
        # Label-per-pin drawn with stubs: every pin has its own short wire to a label or a power symbol, so the
        # check above (labels directly on pins) passes, but no wire joins the part to any other part. Seen on a
        # 46-part board imported this way: 0 warnings before this check.
        par = {}
        def root(k):
            par.setdefault(k, k)
            while par[k] != k:
                par[k] = par[par[k]]
                k = par[k]
            return k
        def join(a, b):
            par[root(a)] = root(b)
        for a, b in sh.wires:
            join(key(*a), key(*b))
        for w in sh.wires:                    # a junction or wire end on the middle of another wire joins them
            for p in junc:
                if on_segment(p, *w):
                    join(p, key(*w[0]))
        def group(p):
            k = key(*p)
            if k in par:
                return root(k)
            w = next((w for w in sh.wires if on_segment(p, *w)), None)
            if w is not None:
                join(k, key(*w[0]))
                return root(k)
            if pin_pts[k] > 1:
                return ('pin',) + tuple(k)
            return None
        owners = collections.defaultdict(set)     # wire group -> refs of real parts with a pin on it
        pgroups = {}
        for s in sh.symbols:
            if s.is_power:
                continue
            gs = set()
            for num, _nm, _typ, p in s.pins():
                g = group(p)
                if g is not None:
                    gs.add(g)
            pgroups.setdefault(s.ref, set()).update(gs)   # every unit of a multi-unit part (Q3A, Q3B) adds its pins
        for s in sh.symbols:
            if not s.is_power:
                for g in pgroups[s.ref]:
                    owners[root(g) if g in par else g].add(s.ref)
        power_pts = {key(*p) for s in sh.symbols if s.is_power for _n, _m, _t, p in s.pins()}
        def gkey(g):
            return root(g) if g in par else g
        sig_groups, pwr_groups = set(), set()
        for lb in sh.labels:
            g = group((lb.x, lb.y))
            if g is not None:
                sig_groups.add(gkey(g))
        for k in power_pts:
            g = group(k)
            if g is not None:
                pwr_groups.add(gkey(g))
        stub_only, pullups, conns = [], [], []
        for s in sh.symbols:
            if s.is_power or s in label_only:
                continue
            gs = {gkey(g) for g in pgroups[s.ref]}
            if len(gs) < 2 or any(owners[g] != {s.ref} for g in gs):
                continue
            nsig = sum(g in sig_groups for g in gs)
            if nsig == 0:
                continue          # only power symbols on its pins (a Y capacitor between two grounds): fine
            if len(gs) == 2 and nsig == 1 and len(gs & pwr_groups) == 1:
                pullups.append(s)  # rail - part - label: a pull-up or pull-down drawn on its own
            elif re.match(r'J\d', s.ref):
                conns.append(s)    # a connector is the board's interface: one label per pin is its pin list
            else:
                stub_only.append(s)
        if stub_only:
            add(sh.file, 'WARN', 'blocks', '%d parts drawn label-per-pin (each pin its own short stub to a label or '
                'power symbol, no wire to any other part): %s. Inside a block parts are joined by wires' %
                (len(stub_only), ' '.join(s.ref for s in stub_only[:40])))
        if conns:
            add(sh.file, 'INFO', 'blocks', '%d connectors with a label on every pin: %s. Fine for a connector that is '
                'the board interface; wire it when the parts it feeds sit in the same block' %
                (len(conns), ' '.join(s.ref for s in conns[:40])))
        if pullups:
            add(sh.file, 'INFO', 'blocks', '%d pull-ups / pull-downs drawn as rail - part - label: %s. Accepted; a wire '
                'to the pin it serves reads better when the pin is in the same block' %
                (len(pullups), ' '.join(s.ref for s in pullups[:40])))

        # ---------- power symbol direction ----------
        for s in sh.symbols:
            if not s.is_power or not s.lib or not s.lib.body_vec or s.ref.startswith('#FLG'):
                continue
            bx, by = s.lib.body_vec
            n = math.hypot(bx, by)
            if n < 0.3:
                continue
            dx, dy = s.page_vec(bx / n, by / n)
            gnd = 'GND' in s.value.upper() or s.value.upper() in ('VSS', '0V')
            if abs(dx) > 0.5:
                add(sh.file, 'WARN', 'power', 'power symbol "%s" points sideways; rails point up, grounds down: extend '
                    'the wire to free space and place it there' % s.value, (s.x, s.y))
            elif (dy < 0) == gnd:
                add(sh.file, 'WARN', 'power', 'power symbol "%s" points %s; rails point up, grounds down' %
                    (s.value, 'up' if dy < 0 else 'down'), (s.x, s.y))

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

        # ---------- text language: English, ASCII ----------
        for lb in sh.labels:
            why = lang_issue(lb.name)
            if why:
                add(sh.file, 'WARN', 'text', 'label "%s": %s' % (lb.name, why), (lb.x, lb.y))
        for kind, txt, p in sh.texts:
            why = lang_issue(txt)
            if why:
                add(sh.file, 'WARN', 'text', '%s "%s": %s' % (kind, txt[:60].replace('\n', ' '), why), p)
        for nm, _fn in sh.subsheets:
            why = lang_issue(nm)
            if why:
                add(sh.file, 'WARN', 'text', 'sheet name "%s": %s' % (nm, why))
        # symbol fields (Value, Description, notes, vendor fields) end up in the BOM and on the PCB.
        # Unit signs (ohm, +-, degC) copied from distributor descriptions are accepted there.
        seen = set()
        for s in sh.symbols:
            if s.is_power:
                continue
            for pr in kids(s.node, 'property'):
                if len(pr) < 3:
                    continue
                why = lang_issue(str(pr[2]), units_ok=True)
                if why and (str(pr[1]), str(pr[2])) not in seen:
                    seen.add((str(pr[1]), str(pr[2])))
                    add(sh.file, 'WARN', 'text', '%s field %s "%s": %s' % (s.ref, pr[1], str(pr[2])[:60], why),
                        (s.x, s.y))

        # ---------- colour ----------
        bad = symbol_color.scan(sh.text)
        if bad:
            add(sh.file, 'WARN', 'colour', '%d symbols without the standard body colour: %s. Fix with symbol_color.py' % (
                len(bad), '; '.join('%s (%s)' % (k.split(':')[-1], ', '.join(v)) for k, v in sorted(bad.items()))))

        # ---------- parts ----------
        if not args.allow_generic:
            gen = sorted({s.ref for s in sh.symbols if GENERIC.match(s.lib_id)})
            if gen:
                add(sh.file, 'INFO', 'parts', '%d parts use generic KiCad symbols (Device:R/C/L...): %s. Use the house '
                    'library symbol when it has one' % (len(gen), ' '.join(gen[:30])))
        bad = sorted({s.ref for s in sh.symbols if re.match(r'^(JP|CN)\d', s.ref) and not s.is_power})
        if bad:
            add(sh.file, 'INFO', 'parts', 'connector / jumper designators not using J: %s' % ' '.join(bad))

    for f in sorted(os.listdir(folder)):
        if f.endswith('.kicad_sym'):
            with open(os.path.join(folder, f), encoding='utf-8') as h:
                bad = symbol_color.scan(h.read())
            if bad:
                add(f, 'WARN', 'colour', '%d library symbols without the standard body colour: %s. Fix with symbol_color.py' % (
                    len(bad), ' '.join(sorted(bad))))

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
