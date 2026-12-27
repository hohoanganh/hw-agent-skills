"""JLCPCB manufacturing rules for a KiCad project: set them and check them.

  py jlc_rules.py check <board.kicad_pcb> [--drc]        check only, writes nothing
  py jlc_rules.py apply <board.kicad_pcb> [--courtyard] [--spacing-severity error|warning] [--surcharge-vias]
                                                         write board constraints (.kicad_pro) + JLC rule block (.kicad_dru)

Numbers read from https://jlcpcb.com/capabilities/pcb-capabilities on 03/12/2026 (1 oz copper, FR-4).
SMD part spacing: https://jlcpcb.com/help/article/minimum-spacing-for-smd-components (version of 09/09/2026).

Three KiCad 10 traps tested on a real board (03/12/2026) - the reason this script exists:
  1. A looser custom rule OVERRIDES the board constraints: with the board set to track >= 0.3 mm, adding the rule
     "track_width min 0.01mm" makes DRC report 0 errors. Board constraints are only a floor when no rule matches
     -> every rule has to be checked (the check command).
  2. A .kicad_dru file with one mistake (misspelled constraint name, missing parenthesis, UTF-8 BOM at the start
     of the file) makes KiCad ignore THE WHOLE FILE; kicad-cli reports nothing and exits 0. -> check --drc inserts
     a "canary" rule to prove the file is read.
  3. The track_width violation description says "board setup constraints" even when the error comes from a custom
     rule (hole_clearance does name the rule correctly) -> do not rely on the rule name in drc.json to tell which
     rule fired.
A later rule in the file wins over an earlier one (same constraint type, same matched objects). The JLC block is
therefore placed at the START of the file (lowest priority); project rules (HV, isolation, diff pairs...) are
written after it and win over it.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

# ---------------------------------------------------------------- JLC numbers (mm)
JLC = {
    # track / gap: 1-2 layers 0.10, multilayer 0.09 (3 mil accepted in BGA fanout); pad - track 0.10 (BGA 0.09).
    # The page rounds: 0.09 is 3.5 mil = 0.0889, and a board drawn at 3.5 mil must not fail against 0.0900
    'track_2L': 0.10, 'track_ML': 0.0889, 'track_bga': 0.0762,
    'clear_2L': 0.10, 'clear_ML': 0.0889,
    # via: hole 0.15 / diameter 0.25 is the minimum (surcharge); hole 0.2 + diameter >= 0.45 has no surcharge
    'via_hole_abs': 0.15, 'via_dia_abs': 0.25, 'via_hole_std': 0.20, 'via_dia_std': 0.45,
    'via_ring_abs': 0.05,                      # diameter >= hole + 0.10
    'pth_ring_2L': 0.18, 'pth_ring_ML': 0.15,  # recommended 0.25 (2L) / 0.20 (multilayer)
    'via_hole_to_track': 0.20, 'npth_to_track': 0.20, 'pth_to_track': 0.28,  # PTH recommended 0.35
    'inner_pth_to_copper': 0.30, 'inner_via_to_copper': 0.20,
    'via_hole_to_hole': 0.20, 'pad_hole_to_hole': 0.45,
    'smd_pad_to_pad': 0.15, 'npth_min': 0.50,
    'edge_routed': 0.20, 'edge_vcut': 0.40,
    'silk_line': 0.15, 'silk_text_h': 1.00, 'pad_to_silk': 0.15,
}
# house defaults stricter than JLC (see references/layout_rules.md)
HOUSE = {'edge': 0.30, 'silk_text_h': 0.80}

KNOWN = {'annular_width', 'assertion', 'bridged_mask', 'clearance', 'connection_width', 'courtyard_clearance',
         'creepage', 'diff_pair_gap', 'diff_pair_uncoupled', 'disallow', 'edge_clearance', 'hole_clearance',
         'hole_size', 'hole_to_hole', 'length', 'min_resolved_spokes', 'physical_clearance',
         'physical_hole_clearance', 'silk_clearance', 'skew', 'solder_mask_expansion', 'solder_paste_abs_margin',
         'solder_paste_rel_margin', 'text_height', 'text_thickness', 'thermal_relief_gap', 'thermal_spoke_width',
         'track_angle', 'track_segment_length', 'track_width', 'via_count', 'via_dangling', 'via_diameter',
         'zone_connection'}

# JLC SMD part spacing table (mm, between two courtyards). Group -> footprint name pattern (after the ':').
# Merged from the jlc_space.py of two earlier projects; a footprint in no group gets no rule.
SPACE_CLS = {
    'S':   ['?_0201', '?_0402', 'DFN1006*', '*_0402_*', '*_0201_*'],
    'M':   ['?_0603', '?_0805', 'ACM2012*', 'LED-0603*', 'LED-0805*', '*_0603_*', '*_0805_*'],
    'L':   ['?_1206', '*_1206_*', 'L_1008', 'Fuse_1812*', 'SOD-123*', 'SOD-323*', 'DO-214*', 'DIO-SM*',
            'CRYSTAL_SMD2520*', 'IND-SMD*', 'CAP-SMD*'],
    'SOT': ['SOT-*', 'SOT23-*', 'TSOT-*'],
    'SOP': ['MSOP-*', 'SOIC-*', 'SOPOWERPAD-*', 'TSSOP-*', 'SMD-4_*', 'TQFP-*', 'CONN-SMD*', 'XFMR-SMD*',
            'SW-SMD*', 'TF-SMD*', 'MODULE*'],
    'QFN': ['QFN-*', 'WSON-*', 'DFN-*'],
    'BGA': ['CSP-*', 'BGA-*'],
}
SPACE_NAME = {'S': '0201/0402', 'M': '0603/0805', 'L': '1206', 'SOT': 'SOT', 'SOP': 'SOP', 'QFN': 'QFN', 'BGA': 'BGA'}
SPACE = {('S', 'S'): 0.15, ('S', 'M'): 0.18, ('M', 'M'): 0.18, ('S', 'L'): 0.25, ('M', 'L'): 0.25, ('L', 'L'): 0.35,
         ('S', 'SOT'): 0.2, ('M', 'SOT'): 0.2, ('L', 'SOT'): 0.2, ('SOT', 'SOT'): 0.4,
         ('S', 'SOP'): 0.4, ('M', 'SOP'): 0.4, ('L', 'SOP'): 0.4, ('SOT', 'SOP'): 0.4, ('SOP', 'SOP'): 0.5,
         ('S', 'QFN'): 1.0, ('M', 'QFN'): 1.0, ('L', 'QFN'): 1.0, ('SOT', 'QFN'): 1.0, ('SOP', 'QFN'): 1.0,
         ('QFN', 'QFN'): 1.0, ('S', 'BGA'): 1.0, ('M', 'BGA'): 1.0, ('L', 'BGA'): 1.0, ('SOT', 'BGA'): 1.0,
         ('SOP', 'BGA'): 1.0, ('QFN', 'BGA'): 1.5, ('BGA', 'BGA'): 2.0}

FAB_B0 = '# ---- JLC_FAB begin (generated by jlc_rules.py, do not edit by hand) ----'
FAB_B1 = '# ---- JLC_FAB end ----'
SP_B0 = '# ---- JLC_SPACING begin (generated by jlc_rules.py, do not edit by hand) ----'
SP_B1 = '# ---- JLC_SPACING end ----'
# Legacy block written by an older jlc_space.py. Its markers were Vietnamese ("bat dau" = begin, "ket thuc" = end);
# keep them byte-for-byte so `apply --courtyard` still finds and replaces such a block instead of duplicating it.
OLD_SP = ('# ---- JLC_KHE bat dau', '# ---- JLC_KHE ket thuc ----')

CLI = os.environ.get('KICAD_CLI') or os.path.expandvars(r'%LOCALAPPDATA%\Programs\KiCad\10.0\bin\kicad-cli.exe')


# ---------------------------------------------------------------- read files
def paths(board):
    base = os.path.splitext(board)[0]
    return base + '.kicad_pro', base + '.kicad_dru'


def copper_layers(board):
    with open(board, encoding='utf-8') as f:
        head = f.read(200000)
    i = head.find('(layers')
    return len(set(re.findall(r'\(\d+\s+"([^"]+\.Cu)"\s+(?:signal|power|mixed|jumper)', head[i:i + 20000])))


def to_mm(tok):
    m = re.fullmatch(r'(-?[\d.]+)\s*(mm|mil|mils|in|um)?', tok.strip())
    if not m:
        return None
    v = float(m.group(1))
    return v * {'mm': 1, None: 1, 'mil': 0.0254, 'mils': 0.0254, 'in': 25.4, 'um': 0.001}[m.group(2)]


def tokenize(text):
    toks, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if c in ' \t\r\n':
            i += 1
        elif c == '#':
            while i < n and text[i] != '\n':
                i += 1
        elif c in '()':
            toks.append(c); i += 1
        elif c == '"':
            j = i + 1
            while j < n and text[j] != '"':
                j += 2 if text[j] == '\\' else 1
            toks.append(('S', text[i + 1:j])); i = j + 1
        else:
            j = i
            while j < n and text[j] not in ' \t\r\n()"':
                j += 1
            toks.append(text[i:j]); i = j
    return toks


def parse(toks):
    stack, cur = [], []
    for t in toks:
        if t == '(':
            stack.append(cur); cur = []
        elif t == ')':
            if not stack:
                raise ValueError('extra ")"')
            done, cur = cur, stack.pop(); cur.append(done)
        else:
            cur.append(t[1] if isinstance(t, tuple) else t)
    if stack:
        raise ValueError('missing %d ")"' % len(stack))
    return cur


def read_rules(dru):
    raw = open(dru, 'rb').read()
    bom = raw.startswith(b'\xef\xbb\xbf')
    tree = parse(tokenize(raw.decode('utf-8-sig')))
    rules = []
    for node in tree:
        if not isinstance(node, list) or not node or node[0] != 'rule':
            continue
        r = {'name': node[1] if len(node) > 1 else '?', 'cond': '', 'layer': None, 'severity': None, 'cons': []}
        for it in node[2:]:
            if not isinstance(it, list) or not it:
                continue
            if it[0] == 'condition':
                r['cond'] = it[1] if len(it) > 1 else ''
            elif it[0] == 'layer':
                r['layer'] = it[1] if len(it) > 1 else ''
            elif it[0] == 'severity':
                r['severity'] = it[1] if len(it) > 1 else ''
            elif it[0] == 'constraint':
                lim = {}
                for sub in it[2:]:
                    if isinstance(sub, list) and len(sub) == 2 and sub[0] in ('min', 'max', 'opt'):
                        lim[sub[0]] = sub[1]
                r['cons'].append((it[1] if len(it) > 1 else '?', lim))
        rules.append(r)
    return rules, bom


# ---------------------------------------------------------------- JLC floor per constraint type
def floor_for(ctype, cond, layer, ml):
    """(error floor, warning floor, note) for the min of a rule. None = not checked."""
    c = cond.replace(' ', '')
    pad_pad = "A.Type=='Pad'" in c and "B.Type=='Pad'" in c and 'Via' not in c
    npth = 'NPTH' in cond
    pth = 'Through-hole' in cond or 'isPlated' in cond
    via = "Type=='Via'" in c
    bga = 'BGA' in cond.upper()
    if ctype == 'track_width':
        if bga:
            return JLC['track_bga'], None, 'BGA fanout 3 mil'
        return (JLC['track_ML'] if ml else JLC['track_2L']), None, 'minimum track'
    if ctype == 'clearance':
        lo = JLC['clear_ML'] if ml else JLC['clear_2L']
        if pad_pad and 'SMD' in cond:
            return lo, JLC['smd_pad_to_pad'] - 0.0006, 'SMD pad - SMD pad of another net 0.15'
        return lo, None, 'minimum gap'
    if ctype == 'via_diameter':
        return JLC['via_dia_abs'], JLC['via_dia_std'], 'below 0.45 costs a surcharge'
    if ctype == 'hole_size':
        if npth:
            return JLC['npth_min'], None, 'non-plated hole'
        return JLC['via_hole_abs'], JLC['via_hole_std'], 'hole 0.15 costs a surcharge, prefer >= 0.2'
    if ctype == 'annular_width':
        if pth or ("A.Type=='Pad'" in c and not via):
            return (JLC['pth_ring_ML'] if ml else JLC['pth_ring_2L']), None, 'PTH annular ring'
        return JLC['via_ring_abs'], None, 'via annular ring'
    if ctype == 'hole_clearance':
        if pth:
            lo = JLC['inner_pth_to_copper'] if (layer or '').lower() == 'inner' else JLC['pth_to_track']
            return lo, None, 'PTH hole to copper'
        return JLC['via_hole_to_track'], None, 'hole to copper'
    if ctype == 'hole_to_hole':
        if pad_pad:
            return JLC['pad_hole_to_hole'], None, 'pad hole - pad hole'
        return JLC['via_hole_to_hole'], None, 'hole - hole'
    if ctype == 'edge_clearance':
        return JLC['edge_routed'], HOUSE['edge'], 'copper to edge (house 0.3, V-cut 0.4)'
    if ctype == 'text_height':
        return HOUSE['silk_text_h'], JLC['silk_text_h'], 'silkscreen text (JLC says < 1.0 may be illegible)'
    if ctype == 'text_thickness':
        return JLC['silk_line'], None, 'silkscreen stroke'
    return None


PRO_FLOOR = {  # key in .kicad_pro -> (constraint type passed to floor_for, simulated condition)
    'min_track_width': ('track_width', ''), 'min_clearance': ('clearance', ''),
    'min_via_diameter': ('via_diameter', ''), 'min_through_hole_diameter': ('hole_size', ''),
    'min_via_annular_width': ('annular_width', ''), 'min_hole_clearance': ('hole_clearance', ''),
    'min_hole_to_hole': ('hole_to_hole', ''), 'min_copper_edge_clearance': ('edge_clearance', ''),
    'min_text_height': ('text_height', ''), 'min_text_thickness': ('text_thickness', ''),
}


# ---------------------------------------------------------------- check
def check(board, run_drc):
    pro, dru = paths(board)
    ml = copper_layers(board) > 2
    nlay = copper_layers(board)
    E, W = [], []
    print('Board %s: %d copper layers -> using JLC numbers for %s' % (os.path.basename(board), nlay, 'multilayer' if ml else '1-2 layers'))

    d = json.load(open(pro, encoding='utf-8'))
    rules = d['board']['design_settings']['rules']
    for k, (ct, cond) in PRO_FLOOR.items():
        if k not in rules:
            continue
        v = rules[k]
        f = floor_for(ct, cond, None, ml)
        if f and v < f[0] - 1e-6:
            E.append('Board Setup %s = %.4f < JLC floor %.3f (%s)' % (k, v, f[0], f[2]))
        elif f and f[1] and v < f[1] - 1e-6:
            W.append('Board Setup %s = %.4f < %.3f (%s)' % (k, v, f[1], f[2]))
    for c in d.get('net_settings', {}).get('classes', []):
        cl = c.get('clearance')
        lo = JLC['clear_ML'] if ml else JLC['clear_2L']
        if cl is not None and cl < lo - 1e-6:
            E.append('Net class %s: clearance %.4f < %.3f' % (c.get('name'), cl, lo))
        tw = c.get('track_width')
        if tw is not None and tw < (JLC['track_ML'] if ml else JLC['track_2L']) - 1e-6:
            E.append('Net class %s: track_width %.4f below the JLC floor' % (c.get('name'), tw))
        vd, vh = c.get('via_diameter'), c.get('via_drill')
        if vd and vh and (vd < JLC['via_dia_std'] - 1e-6 or vh < JLC['via_hole_std'] - 1e-6):
            W.append('Net class %s: via %.2f / %.2f is in the JLC surcharge range (no surcharge: >= 0.45 / 0.20)'
                     % (c.get('name'), vd, vh))

    if not os.path.exists(dru):
        print('No %s (board constraints only).' % os.path.basename(dru))
        rule_list = []
    else:
        try:
            rule_list, bom = read_rules(dru)
        except ValueError as ex:
            E.append('.kicad_dru syntax error (%s) -> KiCad IGNORES THE WHOLE FILE' % ex)
            rule_list, bom = [], False
        if bom:
            E.append('.kicad_dru starts with a UTF-8 BOM -> KiCad IGNORES THE WHOLE FILE (save it as UTF-8 without BOM)')
        seen_cond = {}
        for idx, r in enumerate(rule_list):
            if r['severity'] == 'ignore':
                continue
            for ct, lim in r['cons']:
                if ct not in KNOWN:
                    W.append('Rule "%s": constraint "%s" is an unknown name (a typo makes KiCad ignore the whole file; run --drc to be sure)'
                             % (r['name'], ct))
                    continue
                if not r['cond'] and not r['layer'] and seen_cond.get(ct):
                    W.append('Rule "%s" (%s, no condition) comes AFTER %d conditional rules of the same type -> overrides them: %s'
                             % (r['name'], ct, len(seen_cond[ct]), ', '.join(seen_cond[ct][:3])))
                if r['cond'] or r['layer']:
                    seen_cond.setdefault(ct, []).append('"%s"' % r['name'])
                if 'min' not in lim:
                    continue
                v = to_mm(lim['min'])
                f = floor_for(ct, r['cond'], r['layer'], ml)
                if v is None or not f:
                    continue
                if v < f[0] - 1e-6:
                    E.append('Rule "%s": %s min %s = %.4f mm < JLC floor %.3f (%s) -> this rule overrides the board floor'
                             % (r['name'], ct, lim['min'], v, f[0], f[2]))
                elif f[1] and v < f[1] - 1e-6:
                    W.append('Rule "%s": %s min %s = %.4f mm < %.3f (%s)' % (r['name'], ct, lim['min'], v, f[1], f[2]))
        print('Read %d rules from %s' % (len(rule_list), os.path.basename(dru)))

    if run_drc:
        ok, msg = canary(board)
        if ok:
            print('Canary: ' + msg)
        else:
            E.append(msg)

    for m in E:
        print('ERROR ' + m)
    for m in W:
        print('WARN  ' + m)
    print('Result: %d errors, %d warnings' % (len(E), len(W)))
    return 1 if E else 0


def canary(board):
    """Append a rule that is sure to fire to the END of a copy of .kicad_dru. No error from it in DRC -> the file is not read."""
    pro, dru = paths(board)
    with open(board, encoding='utf-8') as f:
        ntrack = sum(1 for line in f if line.lstrip().startswith(('(segment', '(arc')))
    if not ntrack:
        return True, 'board has no tracks yet, canary skipped'
    tmp = tempfile.mkdtemp(prefix='jlc_canary_')
    try:
        b = os.path.join(tmp, os.path.basename(board))
        shutil.copy(board, b)
        shutil.copy(pro, os.path.splitext(b)[0] + '.kicad_pro')
        body = open(dru, 'rb').read() if os.path.exists(dru) else b'(version 1)\n'
        body += b'\n(rule "zz_canary" (constraint track_width (min 1000mm)))\n'
        open(os.path.splitext(b)[0] + '.kicad_dru', 'wb').write(body)
        out = os.path.join(tmp, 'drc.json')
        subprocess.run([CLI, 'pcb', 'drc', '--format', 'json', '--severity-all', '-o', out, b],
                       capture_output=True, text=True)
        j = json.load(open(out, encoding='utf-8'))
        n = sum(1 for v in j['violations'] if v['type'] == 'track_width')
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if n == 0:
        return False, 'Canary: DRC did not catch the canary rule (board has %d track segments) -> KiCad does NOT read this .kicad_dru' % ntrack
    return True, 'KiCad reads the .kicad_dru (canary rule caught %d track segments)' % n


# ---------------------------------------------------------------- apply
def fab_block(ml, surcharge):
    ring = JLC['pth_ring_ML'] if ml else JLC['pth_ring_2L']
    L = [FAB_B0,
         '# JLCPCB capabilities, 1 oz copper, %s board, read 03/12/2026 (jlcpcb.com/capabilities/pcb-capabilities).'
         % ('multilayer' if ml else '1-2 layer'),
         '# Lowest priority on purpose: project rules written below this block override it.',
         '(rule "JLC PTH hole to copper 0.28 mm"',
         '  (constraint hole_clearance (min 0.28mm))',
         "  (condition \"A.Type == 'Pad' && A.Pad_Type == 'Through-hole'\"))"]
    if ml:
        L += ['(rule "JLC inner layer PTH hole to copper 0.30 mm"',
              '  (layer inner)',
              '  (constraint hole_clearance (min 0.3mm))',
              "  (condition \"A.Type == 'Pad' && A.Pad_Type == 'Through-hole'\"))"]
    L += ['(rule "JLC pad hole to pad hole 0.45 mm"',
          '  (constraint hole_to_hole (min 0.45mm))',
          "  (condition \"A.Type == 'Pad' && B.Type == 'Pad'\"))",
          '# 5.9 mil, not 6 mil: 6 mil flags the 0.150 mm pad gap of TSOT-23-8 (13/11/2026)',
          '(rule "JLC SMD pad to SMD pad 0.15 mm"',
          '  (constraint clearance (min 5.9mil))',
          "  (condition \"A.Type == 'Pad' && B.Type == 'Pad' && A.Pad_Type == 'SMD' && B.Pad_Type == 'SMD'\"))",
          '(rule "JLC NPTH hole 0.50 mm min"',
          '  (constraint hole_size (min 0.5mm))',
          "  (condition \"A.Pad_Type == 'NPTH, mechanical'\"))",
          '(rule "JLC PTH annular ring %.2f mm"' % ring,
          '  (constraint annular_width (min %smm))' % ring,
          "  (condition \"A.Type == 'Pad' && A.Pad_Type == 'Through-hole'\"))"]
    if not surcharge:
        L += ['(rule "JLC via without surcharge 0.45 / 0.20 mm"',
              "  (condition \"A.Type == 'Via'\")",
              '  (constraint via_diameter (min 0.45mm))',
              '  (constraint hole_size (min 0.2mm)))']
    L.append(FAB_B1)
    return '\n'.join(L)


def spacing_block(severity='error'):
    def cond(v, c):
        return '(' + ' || '.join("%s.Library_Link == '*:%s'" % (v, p) for p in SPACE_CLS[c]) + ')'
    L = [SP_B0, '# Min spacing between SMD parts for JLC assembly, courtyard to courtyard (mm), table of 09/09/2026.',
         '# Parts are grouped by footprint name; footprints matching no group get no rule.']
    for (a, b), v in SPACE.items():
        c = ('%s && %s' % (cond('A', a), cond('B', b)) if a == b else
             '(%s && %s) || (%s && %s)' % (cond('A', a), cond('B', b), cond('A', b), cond('B', a)))
        L.append('(rule "JLC spacing %s - %s %.2f mm"\n%s  (condition "%s")\n  (constraint courtyard_clearance (min %smm)))'
                 % (SPACE_NAME[a], SPACE_NAME[b], v, '  (severity warning)\n' if severity == 'warning' else '', c, v))
    L.append(SP_B1)
    return '\n'.join(L)


def cut(text, b0, b1):
    i = text.find(b0)
    if i < 0:
        return text
    j = text.find(b1, i)
    if j < 0:
        raise SystemExit('Found "%s" but no end marker - fix the file by hand first' % b0)
    return text[:i] + text[j + len(b1):].lstrip('\r\n')


def apply(board, courtyard, surcharge, spacing_severity=None):
    pro, dru = paths(board)
    ml = copper_layers(board) > 2
    raw = open(pro, 'rb').read()
    nl = '\r\n' if b'\r\n' in raw else '\n'
    d = json.loads(raw.decode('utf-8-sig'))
    r = d['board']['design_settings']['rules']
    new = {
        'min_track_width': JLC['track_ML'] if ml else JLC['track_2L'],
        'min_clearance': JLC['clear_2L'],          # pad - track 0.10 even on multilayer boards
        'min_via_diameter': JLC['via_dia_abs'] if surcharge else JLC['via_dia_std'],
        'min_through_hole_diameter': JLC['via_hole_abs'] if surcharge else JLC['via_hole_std'],
        'min_via_annular_width': JLC['via_ring_abs'] if surcharge else 0.10,
        'min_hole_clearance': JLC['via_hole_to_track'],
        'min_hole_to_hole': JLC['via_hole_to_hole'],
        'min_copper_edge_clearance': HOUSE['edge'],
        'min_text_height': HOUSE['silk_text_h'],
        'min_text_thickness': JLC['silk_line'],
    }
    for k, v in new.items():
        print('  %-28s %s -> %s' % (k, r.get(k), v))
    r.update(new)
    txt = json.dumps(d, indent=2, ensure_ascii=False).replace('\n', nl) + nl
    open(pro, 'wb').write(txt.encode('utf-8'))

    old = open(dru, 'rb').read().decode('utf-8-sig') if os.path.exists(dru) else '(version 1)\n'
    old = old.replace('\r\n', '\n')
    old = cut(old, FAB_B0, FAB_B1)
    if spacing_severity is None:      # keep the choice already in the file: an old block with "(severity warning)" is regenerated at the same severity
        i = old.find(SP_B0)
        j = old.find(SP_B1, i) if i >= 0 else -1
        spacing_severity = 'warning' if j > i >= 0 and '(severity warning)' in old[i:j] else 'error'
    old = cut(old, SP_B0, SP_B1)
    if courtyard:
        old = cut(old, *OLD_SP)
    m = re.match(r'\s*\(version\s+\d+\)\s*\n?', old)
    head, rest = (old[:m.end()].strip(), old[m.end():]) if m else ('(version 1)', old)
    parts = [head, fab_block(ml, surcharge)]
    if courtyard:
        parts.append(spacing_block(spacing_severity))
    body = '\n'.join(parts) + '\n' + ('\n' + rest.lstrip('\n') if rest.strip() else '')
    open(dru, 'wb').write(body.replace('\n', nl).encode('utf-8'))   # UTF-8 without BOM
    print('Wrote %s and %s. Run again: jlc_rules.py check <board> --drc' % (os.path.basename(pro), os.path.basename(dru)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=['check', 'apply'])
    ap.add_argument('board')
    ap.add_argument('--drc', action='store_true', help='check: run kicad-cli with a canary rule to prove the rule file is read')
    ap.add_argument('--courtyard', action='store_true', help='apply: add the JLC SMD part spacing block')
    ap.add_argument('--surcharge-vias', action='store_true', help='apply: allow 0.15/0.25 vias (JLC charges a surcharge)')
    ap.add_argument('--spacing-severity', choices=['error', 'warning'], default=None,
                    help='apply --courtyard: severity of the part spacing block; omitted = keep the severity already in the file (default error)')
    a = ap.parse_args()
    for p in [a.board] + list(paths(a.board)[:1]):
        if not os.path.exists(p):
            raise SystemExit('Not found: ' + p)
    folder = os.path.dirname(os.path.abspath(a.board))
    if a.cmd == 'apply' and any(f.endswith('.lck') for f in os.listdir(folder)):
        raise SystemExit('Found a .lck file: the board is open in KiCad, not writing.')
    if a.cmd == 'check':
        sys.exit(check(a.board, a.drc))
    apply(a.board, a.courtyard, a.surcharge_vias, a.spacing_severity)


if __name__ == '__main__':
    main()
