#!/usr/bin/env python3
"""Before / after picture of one area of a schematic, for a reviewer to approve an edit.

Exports both projects to PDF with kicad-cli (once per project, cached next to the output) and
puts the same window of the same page side by side, labelled BEFORE and AFTER.

    python sch_compare.py before/board.kicad_sch after/board.kicad_sch --page 3 \
        --box 170 160 270 262 -o out/u4.png [--dpi 170] [--kicad-cli path]

--page is the 0-based page index in the exported PDF (root sheet = 0, then sub-sheets in order).
--box is x0 y0 x1 y1 in mm on the sheet, the same numbers KiCad shows in its status bar.
Several areas: call the script once per area; the PDFs are cached in the output folder and
exported again when any .kicad_sch of that project is newer.

Needs PyMuPDF (fitz) and Pillow in the Python that runs it; KiCad's own Python has neither,
so run it with a system Python.
"""
import argparse
import hashlib
import os
import shutil
import subprocess
import sys

import fitz
from PIL import Image, ImageDraw, ImageFont

ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
ap.add_argument('before')
ap.add_argument('after')
ap.add_argument('--page', type=int, required=True, help='0-based page index in the PDF')
ap.add_argument('--box', type=float, nargs=4, required=True, metavar=('X0', 'Y0', 'X1', 'Y1'), help='mm on the sheet')
ap.add_argument('-o', '--out', required=True, help='output PNG')
ap.add_argument('--dpi', type=int, default=170)
ap.add_argument('--kicad-cli', default=None, help='path to kicad-cli (default: on PATH, or the usual Windows install)')
A = ap.parse_args()


def find_cli():
    if A.kicad_cli:
        return A.kicad_cli
    c = shutil.which('kicad-cli')
    if c:
        return c
    for v in ('10.0', '9.0'):
        p = os.path.join(os.environ.get('LOCALAPPDATA', ''), 'Programs', 'KiCad', v, 'bin', 'kicad-cli.exe')
        if os.path.exists(p):
            return p
        p = os.path.join(os.environ.get('ProgramFiles', 'C:/Program Files'), 'KiCad', v, 'bin', 'kicad-cli.exe')
        if os.path.exists(p):
            return p
    sys.exit('kicad-cli not found, pass --kicad-cli')


def pdf_of(sch, tag):
    outdir = os.path.dirname(os.path.abspath(A.out))
    key = hashlib.md5(os.path.abspath(sch).encode()).hexdigest()[:8]   # one cache per project, not per tag
    pdf = os.path.join(outdir, '_sch_%s_%s.pdf' % (tag, key))
    d = os.path.dirname(os.path.abspath(sch))
    newest = max(os.path.getmtime(os.path.join(d, f)) for f in os.listdir(d) if f.endswith('.kicad_sch'))
    if not os.path.exists(pdf) or os.path.getmtime(pdf) < newest:
        r = subprocess.run([find_cli(), 'sch', 'export', 'pdf', '-o', pdf, sch],
                           stdin=subprocess.DEVNULL, capture_output=True, text=True)
        if r.returncode or not os.path.exists(pdf):
            sys.exit('kicad-cli failed on %s:\n%s' % (sch, r.stdout + r.stderr))
    return pdf


k = 72 / 25.4
x0, y0, x1, y1 = A.box
ims = []
for sch, tag in ((A.before, 'before'), (A.after, 'after')):
    doc = fitz.open(pdf_of(sch, tag))
    if A.page >= doc.page_count:
        sys.exit('%s has %d pages' % (sch, doc.page_count))
    pm = doc[A.page].get_pixmap(dpi=A.dpi, clip=fitz.Rect(x0 * k, y0 * k, x1 * k, y1 * k))
    ims.append(Image.frombytes('RGB', (pm.width, pm.height), pm.samples))
try:
    font = ImageFont.truetype('arialbd.ttf', 28)
except OSError:
    font = ImageFont.load_default()
w, h = ims[0].size
c = Image.new('RGB', (2 * w + 30, h + 50), 'white')
d = ImageDraw.Draw(c)
d.text((10, 8), 'BEFORE', fill=(160, 0, 0), font=font)
d.text((w + 40, 8), 'AFTER', fill=(0, 110, 60), font=font)
c.paste(ims[0], (0, 50))
c.paste(ims[1], (w + 30, 50))
d.line([(w + 15, 0), (w + 15, h + 50)], fill=(120, 120, 120), width=3)
os.makedirs(os.path.dirname(os.path.abspath(A.out)), exist_ok=True)
c.save(A.out)
print('%s  %dx%d' % (A.out, c.width, c.height))
