"""Render a PDF (schematic) to PNG with PyMuPDF. Works where pdftoppm is not installed.

Usage:
  python render_pdf.py <file.pdf> <outdir> [dpi]
  python render_pdf.py <file.pdf> <outdir> <dpi> <page> <x0> <y0> <x1> <y1>
The second form crops one page. Page numbers start at 1. Coordinates are in PDF points.
"""
import argparse
import os
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass

ap = argparse.ArgumentParser(
    description="Render a PDF to PNG with PyMuPDF: all pages, or a crop of one page.",
    epilog="Crop example: render_pdf.py sch.pdf out 600 2 100 200 400 350")
ap.add_argument("pdf", help="input PDF")
ap.add_argument("outdir", help="output folder, created if missing")
ap.add_argument("dpi", nargs="?", type=int, default=180, help="resolution, default 180")
ap.add_argument("crop", nargs="*", default=[], metavar="page x0 y0 x1 y1",
                help="crop mode: page number (from 1) and rectangle in PDF points")
args = ap.parse_args()
if args.crop and len(args.crop) < 5:
    ap.error("crop mode needs: <page> <x0> <y0> <x1> <y1>")

import fitz  # PyMuPDF. Imported after argument parsing so --help works without it.

pdf, outdir, dpi = args.pdf, args.outdir, args.dpi
os.makedirs(outdir, exist_ok=True)
d = fitz.open(pdf)
print("pages:", d.page_count)

if args.crop:  # crop mode
    pg = d[int(args.crop[0]) - 1]
    r = fitz.Rect(*map(float, args.crop[1:5]))
    out = os.path.join(outdir, "crop_p%s.png" % args.crop[0])
    pg.get_pixmap(clip=r, dpi=dpi).save(out)
    print("saved", out)
else:
    base = os.path.splitext(os.path.basename(pdf))[0][:20]
    for i, pg in enumerate(d):
        print("page", i + 1, "size", pg.rect)
        out = os.path.join(outdir, "%s_p%d.png" % (base, i + 1))
        pg.get_pixmap(dpi=dpi).save(out)
        print("saved", out)
