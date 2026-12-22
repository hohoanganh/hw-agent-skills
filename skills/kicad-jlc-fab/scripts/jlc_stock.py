# -*- coding: utf-8 -*-
"""Stock of every line of a JLC BOM, before ordering. Read only; sends nothing but the LCSC part numbers.

  python jlc_stock.py <..._BOM_JLC.csv> --boards 5 [--margin 2]

Reads the columns Designator and "JLCPCB Part #". Asks JLC's public part page (falls back to LCSC's), one line per part, lowest
stock first. Exit code 1 when a part is missing or has less than boards x quantity x margin.
The endpoints are the ones the web pages use, undocumented: when they change, every line reads ERR. Numbers are a snapshot; the
BOM tab on the order page decides. Keep it to one BOM at a time.
"""
import argparse
import concurrent.futures as cf
import csv
import json
import sys
import urllib.request

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
ap = argparse.ArgumentParser()
ap.add_argument('bom'); ap.add_argument('--boards', type=int, required=True); ap.add_argument('--margin', type=float, default=2.0)
a = ap.parse_args()
URLS = ('https://cart.jlcpcb.com/shoppingCart/smtGood/getComponentDetail?componentCode=%s',
        'https://wmsc.lcsc.com/ftps/wm/product/detail?productCode=%s')


def ask(row):
    code = (row.get('JLCPCB Part #') or '').strip()
    need = len([d for d in row['Designator'].split(',') if d.strip()]) * a.boards
    err = 'no part number'
    if code.startswith('C'):
        for u in URLS:
            try:
                rq = urllib.request.Request(u % code, headers={'User-Agent': 'Mozilla/5.0', 'Accept': 'application/json'})
                d = json.load(urllib.request.urlopen(rq, timeout=20))
                x = d.get('data') or d.get('result') or {}
                n = x.get('stockCount', x.get('stockNumber'))
                if n is not None:
                    return code, need, int(n), x.get('componentLibraryType') or '-', x.get('componentModelEn') or x.get('productModel') or '', row.get('Comment', '')
                err = 'empty answer'
            except Exception as e:
                err = str(e)[:60]
    return code or '-', need, None, 'ERR ' + err, '', row.get('Comment', '')


rows = list(csv.DictReader(open(a.bom, encoding='utf-8-sig')))
res = list(cf.ThreadPoolExecutor(4).map(ask, rows))
bad = 0
for code, need, n, lib, model, com in sorted(res, key=lambda r: -1 if r[2] is None else r[2]):
    low = n is None or n < need * a.margin
    bad += low
    print('%-11s need %5d  stock %9s  %-7s %-28s %s%s' % (code, need, '-' if n is None else n, lib, model[:28], com, '   <-- CHECK' if low else ''))
print('%d parts, %d to check (margin x%g)' % (len(res), bad, a.margin))
sys.exit(1 if bad else 0)
