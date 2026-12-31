#!/usr/bin/env python3
"""Compare two release packages of the same board, after an edit, file by file.

    python release_diff.py <old release folder> <new release folder>

What it reports:
- files only in one package;
- BOM / CPL / other CSV: identical or not, and for the CPL the designators whose row changed;
- Gerber zip: per layer, identical or changed, ignoring comments, the creation date and other
  header lines that change on every export;
- drill files: holes added and removed (tool + coordinate), so a moved via shows as one line;
- other files (PDF, STEP, PNG, zip): size only, these change on every export.

Use it to write the "what changed since the last package" section of the release notes, and to
prove that an edit that should touch copper only did not move a part, a hole or a silkscreen line.
"""
import csv
import io
import os
import re
import sys
import zipfile

if len(sys.argv) != 3:
    sys.exit(__doc__)
OLD, NEW = sys.argv[1], sys.argv[2]


def files(root):
    out = {}
    for d, _, fs in os.walk(root):
        for f in fs:
            p = os.path.join(d, f)
            out[os.path.relpath(p, root).replace('\\', '/')] = p
    return out


def gerber_body(text):
    keep = []
    for ln in text.splitlines():
        s = ln.strip()
        if not s or s.startswith(('G04', ';', '%TF.CreationDate', '%TF.GenerationSoftware', '%TF.ProjectId')):
            continue
        if '"CreationDate"' in s or '"GenerationSoftware"' in s:
            continue
        keep.append(s)
    return keep


def holes(text):
    tool, tools, out = None, {}, set()
    for ln in text.splitlines():
        s = ln.strip()
        m = re.match(r'^T(\d+)C([\d.]+)', s)
        if m:
            tools[m.group(1)] = m.group(2)
            continue
        m = re.match(r'^T(\d+)$', s)
        if m:
            tool = tools.get(m.group(1), m.group(1))
            continue
        if s.startswith('X') or s.startswith('Y'):
            out.add((tool, s))
    return out


def layers(zpath):
    z = zipfile.ZipFile(zpath)
    return {os.path.basename(n): z.read(n).decode('utf-8', 'replace') for n in z.namelist() if not n.endswith('/')}


fo, fn = files(OLD), files(NEW)
for k in sorted(set(fo) - set(fn)):
    print('only in old:', k)
for k in sorted(set(fn) - set(fo)):
    print('only in new:', k)

for k in sorted(set(fo) & set(fn)):
    a, b = fo[k], fn[k]
    low = k.lower()
    if low.endswith('.csv'):
        ra = open(a, 'rb').read()
        rb = open(b, 'rb').read()
        if ra == rb:
            print('same      ', k)
            continue
        print('CHANGED   ', k)
        if 'cpl' in low or 'pos' in low:
            da = {r[0]: r for r in csv.reader(io.StringIO(ra.decode('utf-8-sig')))}
            db = {r[0]: r for r in csv.reader(io.StringIO(rb.decode('utf-8-sig')))}
            for d in sorted(set(da) | set(db)):
                if da.get(d) != db.get(d):
                    print('            %s: %s -> %s' % (d, da.get(d), db.get(d)))
    elif low.endswith('.zip') and 'gerber' in low:
        la, lb = layers(a), layers(b)
        for n in sorted(set(la) | set(lb)):
            if n not in la or n not in lb:
                print('  layer %-40s only in %s' % (n, 'new' if n in lb else 'old'))
                continue
            if n.lower().endswith(('.drl', '.xln')):
                ha, hb = holes(la[n]), holes(lb[n])
                if ha == hb:
                    print('  same      %s (%d holes)' % (n, len(ha)))
                else:
                    print('  CHANGED   %s: %d holes -> %d' % (n, len(ha), len(hb)))
                    for t, s in sorted(ha - hb):
                        print('            - tool %s %s' % (t, s))
                    for t, s in sorted(hb - ha):
                        print('            + tool %s %s' % (t, s))
            else:
                print('  %-9s %s' % ('same' if gerber_body(la[n]) == gerber_body(lb[n]) else 'CHANGED', n))
    elif open(a, 'rb').read() == open(b, 'rb').read():
        print('same      ', k)
    else:
        print('differs   %s  (%d -> %d bytes; changes on every export, look at it)' % (k, os.path.getsize(a), os.path.getsize(b)))
