"""Geometry audit of a KiCad board layout: the rules KiCad's DRC does not catch.

Run with KiCad's bundled Python (it has the pcbnew module). The script only READS the board:

    "<KiCad>/bin/python" layout_audit.py <board.kicad_pcb> [--json out.json]

    Windows per-user install, for example:
    "%LOCALAPPDATA%\\Programs\\KiCad\\10.0\\bin\\python.exe" layout_audit.py board.kicad_pcb

Checks:
  - acute angles (< 90 deg), hard 90 deg corners, collinear segments not merged
  - segments off the 45 deg grid (not a multiple of 45 deg)
  - micro segments (tiny jogs) between two other segments
  - dangling track ends (not touching a pad, a via or another track)
  - tracks entering a pad off-centre or at an oblique angle
  - tracks passing between two pads of the same component (forbidden unless approved: --allow-between)
  - signal vias without a nearby GND via
  - nets using more than 2 track widths
  - silkscreen text lower than 0.8 mm or with a stroke thinner than 0.15 mm
  - pad connection style and island removal mode of each zone, teardrop count

Exit code: 0 when there is no ERROR-level finding, 1 when there is. WARNING-level findings do not
change the exit code.
"""
import argparse
import json
import math
import re
import sys
from collections import defaultdict

import pcbnew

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

try:  # pcbnew can open a modal box (missing font, for example) that blocks an unattended run
    import wx
    _no_popup = wx.LogNull()
except Exception:
    pass

NM = 1e6  # nm per mm
GND_RE = re.compile(r"(^|/)(A|D|P|S)?GND\w*$|(^|/)(VSS|EARTH)$", re.I)
PWR_RE = re.compile(r"(^|/)(\+|-|V(CC|DD|IN|BAT|BUS|SYS)|VBUS|\d+V\d*|V\d+)", re.I)


def mm(v):
    return round(v / NM, 3)


def pt(p):
    return (mm(p.x), mm(p.y))


def key(layer, net, p, tol=1000):
    return (layer, net, round(p.x / tol), round(p.y / tol))


def angle_deg(dx, dy):
    return math.degrees(math.atan2(dy, dx))


def off45(dx, dy, tol):
    a = angle_deg(dx, dy) % 45.0
    return min(a, 45.0 - a) > tol


def interior_angle(p, a, b):
    """Interior angle at p between segments p->a and p->b (180 = collinear)."""
    v1 = (a.x - p.x, a.y - p.y)
    v2 = (b.x - p.x, b.y - p.y)
    n1 = math.hypot(*v1)
    n2 = math.hypot(*v2)
    if n1 == 0 or n2 == 0:
        return 180.0
    c = max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / (n1 * n2)))
    return math.degrees(math.acos(c))


def main():
    # A Windows console with a non-UTF-8 code page must not crash the report.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass

    ap = argparse.ArgumentParser(description="Geometry audit of a KiCad board (read-only).")
    ap.add_argument("board", help="path to the .kicad_pcb file")
    ap.add_argument("--json", help="write the full details to a JSON file")
    ap.add_argument("--min-seg", type=float, default=0.25,
                    help="a segment shorter than this (mm) between two other segments is a micro segment")
    ap.add_argument("--angle-tol", type=float, default=0.5, help="angle tolerance (degrees)")
    ap.add_argument("--return-radius", type=float, default=1.0,
                    help="search radius for the accompanying GND via (mm)")
    ap.add_argument("--min-text-h", type=float, default=0.8, help="minimum silkscreen text height (mm)")
    ap.add_argument("--min-text-w", type=float, default=0.15, help="minimum silkscreen stroke width (mm)")
    ap.add_argument("--min-courtyard", type=float, default=0.1,
                    help="SMD footprint courtyard must sit at least this far outside its pads (mm); target 0.15 for 0201/0402, 0.25 for other parts")
    ap.add_argument("--limit", type=int, default=40, help="maximum number of items printed per finding type")
    ap.add_argument("--between-gap", type=float, default=2.5,
                    help="pad-to-pad gap (mm) at or below which routing a track through the gap is forbidden")
    ap.add_argument("--allow-between", default="",
                    help="approved pass-through places, separated by ';'  e.g. \"U7:6-7;R5\" "
                         "(REF alone = every pad pair of that component)")
    args = ap.parse_args()

    board = pcbnew.LoadBoard(args.board)
    lname = board.GetLayerName
    netname = lambda code: board.FindNet(code).GetNetname() if board.FindNet(code) else ""

    tracks, vias, arcs = [], [], []
    for t in board.GetTracks():
        if isinstance(t, pcbnew.PCB_VIA):
            vias.append(t)
        elif isinstance(t, pcbnew.PCB_ARC):
            arcs.append(t)
        else:
            tracks.append(t)

    pads = list(board.GetPads())
    pads_by_net = defaultdict(list)
    for p in pads:
        pads_by_net[p.GetNetCode()].append(p)

    # endpoint index: (layer, net, x, y) -> [(item, which end)]
    ends = defaultdict(list)
    for t in tracks + arcs:
        for which, p in (("s", t.GetStart()), ("e", t.GetEnd())):
            ends[key(t.GetLayer(), t.GetNetCode(), p)].append((t, which))
    via_at = defaultdict(list)
    for v in vias:
        via_at[(v.GetNetCode(), round(v.GetPosition().x / 1000), round(v.GetPosition().y / 1000))].append(v)

    def pads_at(layer, net, p):
        out = []
        for pad in pads_by_net[net]:
            if pad.IsOnLayer(layer) and pad.HitTest(p):
                out.append(pad)
        return out

    def via_here(t, p):
        for v in via_at.get((t.GetNetCode(), round(p.x / 1000), round(p.y / 1000)), []):
            if v.IsOnLayer(t.GetLayer()):
                return True
        # via off by a few micrometres: fall back to HitTest
        for v in vias:
            if v.GetNetCode() == t.GetNetCode() and v.IsOnLayer(t.GetLayer()) and v.HitTest(p):
                return True
        return False

    tracks_by_ln = defaultdict(list)
    for t in tracks + arcs:
        tracks_by_ln[(t.GetLayer(), t.GetNetCode())].append(t)
    zones_by_net = defaultdict(list)
    for z in board.Zones():
        if not z.GetIsRuleArea() and not z.IsTeardropArea():
            zones_by_net[z.GetNetCode()].append(z)

    def on_track_body(t, p):
        """The track end lands on the body of another track (T-junction)."""
        for o in tracks_by_ln[(t.GetLayer(), t.GetNetCode())]:
            if o is not t and o.HitTest(p, 0):
                return True
        return False

    def in_zone(t, p):
        for z in zones_by_net[t.GetNetCode()]:
            if z.IsOnLayer(t.GetLayer()) and z.HitTestFilledArea(t.GetLayer(), p):
                return True
        return False

    def other_end(t, which):
        return t.GetEnd() if which == "s" else t.GetStart()

    F = defaultdict(list)  # finding type -> list of items

    def add(kind, **kw):
        F[kind].append(kw)

    # --- segment direction, micro segments, dangling ends, pad entry ---
    for t in tracks:
        s, e = t.GetStart(), t.GetEnd()
        dx, dy = e.x - s.x, e.y - s.y
        length = math.hypot(dx, dy)
        L, net = t.GetLayer(), t.GetNetCode()
        if length > 0 and off45(dx, dy, args.angle_tol):
            add("off_45", net=netname(net), layer=lname(L), start=pt(s), end=pt(e),
                angle=round(angle_deg(dx, dy), 1))

        end_info = {}
        for which, p in (("s", s), ("e", e)):
            mates = [m for m in ends[key(L, net, p)] if m[0] is not t]
            pd = pads_at(L, net, p)
            vh = via_here(t, p)
            end_info[which] = (mates, pd, vh)
            if not mates and not pd and not vh:
                if on_track_body(t, p):
                    add("t_junction", net=netname(net), layer=lname(L), at=pt(p))
                elif in_zone(t, p):
                    pass  # track ends inside a zone of the same net: connected
                else:
                    add("dangling", net=netname(net), layer=lname(L), at=pt(p))
            # pad entry: small pad, track end inside the pad
            for pad in pd:
                sz = pad.GetSize()
                if min(sz.x, sz.y) > 2 * NM or pad.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:
                    continue
                c = pad.GetPosition()
                off = math.hypot(p.x - c.x, p.y - c.y)
                if off > max(0.05 * NM, 0.15 * min(sz.x, sz.y)):
                    add("pad_entry_off_center", net=netname(net), layer=lname(L),
                        pad=f"{pad.GetParentFootprint().GetReference()}.{pad.GetNumber()}",
                        at=pt(p), offset_mm=mm(off))
                try:
                    shape = pad.GetShape(L)
                except TypeError:
                    shape = pad.GetShape()
                if length > 0 and shape != pcbnew.PAD_SHAPE_CIRCLE:  # round pad: entry direction does not matter
                    rel = (angle_deg(dx, dy) - pad.GetOrientationDegrees()) % 90.0
                    if min(rel, 90.0 - rel) > args.angle_tol:
                        add("pad_entry_oblique", net=netname(net), layer=lname(L),
                            pad=f"{pad.GetParentFootprint().GetReference()}.{pad.GetNumber()}",
                            at=pt(p), rel_angle=round(rel, 1))

        # micro segment: short, both ends join other tracks, touches no pad/via
        if 0 < length < args.min_seg * NM:
            ms, ps, vs = end_info["s"]
            me, pe, ve = end_info["e"]
            if ms and me and not (ps or pe or vs or ve):
                add("micro_segment", net=netname(net), layer=lname(L), start=pt(s), end=pt(e),
                    length_mm=mm(length))

    # --- tracks passing between two pads of the same component ---
    allow = {}
    for a in [x.strip() for x in args.allow_between.split(";") if x.strip()]:
        ref, _, pp = a.partition(":")
        allow.setdefault(ref, set()).add(tuple(sorted(pp.split("-"))) if pp else "*")

    def seg_hits_rect(s, e, r):
        """Liang-Barsky: does segment s-e intersect rectangle r = (x0, y0, x1, y1)."""
        x0, y0, x1, y1 = r
        dx, dy = e.x - s.x, e.y - s.y
        t0, t1 = 0.0, 1.0
        for p, q in ((-dx, s.x - x0), (dx, x1 - s.x), (-dy, s.y - y0), (dy, y1 - s.y)):
            if p == 0:
                if q < 0:
                    return False
            else:
                t = q / p
                if p < 0:
                    t0 = max(t0, t)
                else:
                    t1 = min(t1, t)
                if t0 > t1:
                    return False
        return True

    gapmax = args.between_gap * NM
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        fpads = [p for p in fp.Pads() if p.GetAttribute() != pcbnew.PAD_ATTRIB_NPTH]
        for i in range(len(fpads)):
            for j in range(i + 1, len(fpads)):
                a, c = fpads[i], fpads[j]
                ba, bc = a.GetBoundingBox(), c.GetBoundingBox()
                xov = min(ba.GetRight(), bc.GetRight()) - max(ba.GetLeft(), bc.GetLeft())
                yov = min(ba.GetBottom(), bc.GetBottom()) - max(ba.GetTop(), bc.GetTop())
                if xov > 0 and yov < 0 and -yov <= gapmax:      # stacked vertically: gap along y
                    rect = (max(ba.GetLeft(), bc.GetLeft()), min(ba.GetBottom(), bc.GetBottom()),
                            min(ba.GetRight(), bc.GetRight()), max(ba.GetTop(), bc.GetTop()))
                elif yov > 0 and xov < 0 and -xov <= gapmax:    # side by side: gap along x
                    rect = (min(ba.GetRight(), bc.GetRight()), max(ba.GetTop(), bc.GetTop()),
                            max(ba.GetLeft(), bc.GetLeft()), min(ba.GetBottom(), bc.GetBottom()))
                else:
                    continue
                # adjacent pads only: skip the pair when a third pad of the component sits in the gap
                if any(o is not a and o is not c and seg_hits_rect(o.GetBoundingBox().GetOrigin(), o.GetBoundingBox().GetEnd(), rect)
                       for o in fpads):
                    continue
                pair = tuple(sorted((a.GetNumber(), c.GetNumber())))
                if ref in allow and ("*" in allow[ref] or pair in allow[ref]):
                    continue
                for t in tracks:
                    L = t.GetLayer()
                    if not (a.IsOnLayer(L) and c.IsOnLayer(L)):
                        continue
                    if t.GetNetCode() in (a.GetNetCode(), c.GetNetCode()):
                        continue   # track of one of the two pads (entering / leaving, possibly over several segments)
                    s, e = t.GetStart(), t.GetEnd()
                    if seg_hits_rect(s, e, rect):
                        add("track_between_pads", net=netname(t.GetNetCode()), layer=lname(L),
                            between=f"{ref}.{pair[0]}-{pair[1]}", start=pt(s), end=pt(e))
    # --- angle at a vertex joining exactly 2 straight segments, no pad/via there ---
    seen = set()
    for k, lst in ends.items():
        segs = [(t, w) for t, w in lst if not isinstance(t, pcbnew.PCB_ARC)]
        if len(lst) != 2 or len(segs) != 2:
            continue
        (t1, w1), (t2, w2) = segs
        p = t1.GetStart() if w1 == "s" else t1.GetEnd()
        if pads_at(t1.GetLayer(), t1.GetNetCode(), p) or via_here(t1, p):
            continue
        ia = interior_angle(p, other_end(t1, w1), other_end(t2, w2))
        rec = dict(net=netname(t1.GetNetCode()), layer=lname(t1.GetLayer()), at=pt(p), angle=round(ia, 1))
        if ia < 90.0 - args.angle_tol:
            add("acute_angle", **rec)
        elif abs(ia - 90.0) <= args.angle_tol:
            add("corner_90", **rec)
        elif ia > 180.0 - args.angle_tol and t1.GetWidth() == t2.GetWidth():
            add("collinear_unmerged", **rec)

    # --- signal vias without an accompanying GND via ---
    gnd_vias = [v for v in vias if GND_RE.search(netname(v.GetNetCode()) or "")]
    r = args.return_radius * NM
    sig_vias = [v for v in vias if not GND_RE.search(netname(v.GetNetCode()) or "")
                and not PWR_RE.search(netname(v.GetNetCode()) or "")]
    for v in sig_vias:
        p = v.GetPosition()
        if not any(math.hypot(g.GetPosition().x - p.x, g.GetPosition().y - p.y) <= r for g in gnd_vias):
            add("signal_via_no_return", net=netname(v.GetNetCode()), at=pt(p))

    # --- track widths per net ---
    widths = defaultdict(set)
    for t in tracks + arcs:
        widths[t.GetNetCode()].add(mm(t.GetWidth()))
    for net, ws in widths.items():
        if len(ws) > 2:
            add("net_many_widths", net=netname(net), widths=sorted(ws))

    # --- silkscreen text ---
    silk = {pcbnew.F_SilkS, pcbnew.B_SilkS}
    texts = []
    for fp in board.GetFootprints():
        for f in fp.GetFields():
            if f.IsVisible() and f.GetLayer() in silk and f.GetText():
                texts.append((fp.GetReference(), f))
        for g in fp.GraphicalItems():
            if isinstance(g, pcbnew.PCB_TEXT) and g.GetLayer() in silk:
                texts.append((fp.GetReference(), g))
    for d in board.GetDrawings():
        if isinstance(d, pcbnew.PCB_TEXT) and d.GetLayer() in silk:
            texts.append(("board", d))
    for owner, t in texts:
        h, w = mm(t.GetTextHeight()), mm(t.GetTextThickness())
        if h < args.min_text_h - 1e-6 or w < args.min_text_w - 1e-6:
            add("silk_text_small", owner=owner, text=t.GetShownText(False)[:30], layer=lname(t.GetLayer()),
                height_mm=h, stroke_mm=w, at=pt(t.GetPosition()))
        # angle the text is actually drawn at (footprint angle and Keep upright included): only
        # 0 (left to right) and 90 (bottom to top) read; 180 is upside down, 270 reads top to bottom.
        # Symbols with no letter or digit ("+", "-", "~") look the same either way: skipped.
        # Mirrored (bottom) text is read from behind, where 90 and 270 trade places. KiCad's own "keep upright" leaves
        # bottom text at 90, so on the bottom both vertical directions pass and only upside down is reported.
        d = round(t.GetDrawRotation().AsDegrees()) % 360
        if t.IsMirrored() and d in (90, 270):
            continue
        if 90 < d < 360 and any(ch.isalnum() for ch in t.GetShownText(False)):
            add("silk_text_upside_down", owner=owner, text=t.GetShownText(False)[:30], layer=lname(t.GetLayer()),
                drawn_deg=d, keep_upright=t.IsKeepUpright(), at=pt(t.GetPosition()))

    # --- text that is not English: every text on every layer, every footprint field, rule names and comments ---
    def chk_lang(where, txt, units_ok=False):
        why = lang_issue(txt, units_ok)
        if why:
            add("text_not_english", where=where, text=txt[:60], why=why)
    seen = set()
    for fp in board.GetFootprints():
        for f in fp.GetFields():
            key_ = (f.GetName(), f.GetText())
            if f.GetText() and key_ not in seen:
                seen.add(key_)
                chk_lang("%s field %s" % (fp.GetReference(), f.GetName()), f.GetText(), units_ok=True)
        for g in fp.GraphicalItems():
            if isinstance(g, pcbnew.PCB_TEXT):
                chk_lang("%s text on %s" % (fp.GetReference(), lname(g.GetLayer())), g.GetText())
    for d in board.GetDrawings():
        if isinstance(d, pcbnew.PCB_TEXT):
            chk_lang("board text on %s" % lname(d.GetLayer()), d.GetText())
    import os
    dru = os.path.splitext(args.board)[0] + ".kicad_dru"
    if os.path.exists(dru):
        for i, line in enumerate(open(dru, encoding="utf-8", errors="replace"), 1):
            m = re.match(r'\s*(#.*|\(rule\s+"[^"]*")', line)
            if m:
                chk_lang("%s line %d" % (os.path.basename(dru), i), m.group(1))

    # --- courtyard drawn on the pad edge (EasyEDA imports): the JLC spacing rules then measure pad to pad ---
    for fp in board.GetFootprints():
        pads = list(fp.Pads())
        if not pads or any(q.GetAttribute() == pcbnew.PAD_ATTRIB_PTH for q in pads):
            continue
        # net tie, or a footprint that declares allow_missing_courtyard: copper only, not assembled, KiCad asks no courtyard
        if getattr(fp, "AllowMissingCourtyard", lambda: False)() or getattr(fp, "IsNetTie", lambda: False)():
            continue
        cy_layer = pcbnew.B_CrtYd if fp.IsFlipped() else pcbnew.F_CrtYd
        cy = [g.GetBoundingBox() for g in fp.GraphicalItems() if g.GetLayer() == cy_layer]
        if not cy:
            add("courtyard_tight", ref=fp.GetReference(), footprint=str(fp.GetFPID().GetLibItemName()), margin_mm=None)
            continue
        pb = [q.GetBoundingBox() for q in pads]
        cx0, cy0 = min(b.GetLeft() for b in cy), min(b.GetTop() for b in cy)
        cx1, cy1 = max(b.GetRight() for b in cy), max(b.GetBottom() for b in cy)
        px0, py0 = min(b.GetLeft() for b in pb), min(b.GetTop() for b in pb)
        px1, py1 = max(b.GetRight() for b in pb), max(b.GetBottom() for b in pb)
        m = mm(min(px0 - cx0, cx1 - px1, py0 - cy0, cy1 - py1))
        if m < args.min_courtyard - 1e-6:
            add("courtyard_tight", ref=fp.GetReference(), footprint=str(fp.GetFPID().GetLibItemName()),
                margin_mm=round(m, 3))

    # --- zones ---
    pc_names = {pcbnew.ZONE_CONNECTION_FULL: "Solid", pcbnew.ZONE_CONNECTION_THERMAL: "Thermal",
                pcbnew.ZONE_CONNECTION_NONE: "None"}
    if hasattr(pcbnew, "ZONE_CONNECTION_THT_THERMAL"):
        # KiCad: thermal relief for through-hole pads, SOLID for SMD pads
        pc_names[pcbnew.ZONE_CONNECTION_THT_THERMAL] = "THT-Thermal/SMD-Solid"
    zones, teardrops = [], 0
    for z in board.Zones():
        if z.IsTeardropArea():
            teardrops += 1
            continue
        if z.GetIsRuleArea():
            continue
        zones.append(dict(net=z.GetNetname(), layers=[lname(l) for l in z.GetLayerSet().Seq()],
                          pad_connection=pc_names.get(z.GetPadConnection(), str(z.GetPadConnection())),
                          island_removal={0: "Always", 1: "Never", 2: "BelowArea"}.get(
                              int(z.GetIslandRemovalMode()), str(z.GetIslandRemovalMode()))))
    for z in zones:
        if z["island_removal"] == "Never":
            add("zone_islands_kept", **z)
        if GND_RE.search(z["net"] or "") and z["pad_connection"] in ("Solid", "THT-Thermal/SMD-Solid"):
            add("gnd_zone_smd_solid", **z)

    # --- summary ---
    ERR, WARN = "ERROR", "WARNING"
    levels = {
        "acute_angle": ERR, "off_45": ERR, "micro_segment": ERR, "dangling": ERR,
        "silk_text_small": ERR, "silk_text_upside_down": ERR, "track_between_pads": ERR, "courtyard_tight": ERR,
        "corner_90": WARN, "collinear_unmerged": WARN, "pad_entry_off_center": WARN,
        "pad_entry_oblique": WARN, "signal_via_no_return": WARN, "net_many_widths": WARN,
        "zone_islands_kept": WARN, "t_junction": WARN, "gnd_zone_smd_solid": WARN,
        "text_not_english": WARN,
    }
    labels = {
        "acute_angle": "Acute angle < 90 deg", "off_45": "Segment off the 45 deg grid",
        "micro_segment": f"Micro segment < {args.min_seg} mm", "dangling": "Dangling track end",
        "track_between_pads": f"Track between two pads of one component (gap <= {args.between_gap} mm), needs approval first",
        "silk_text_small": f"Silkscreen text < {args.min_text_h} mm / stroke < {args.min_text_w} mm",
        "silk_text_upside_down": "Silkscreen text upside down / reading top to bottom (drawn at 180 or 270 degrees)",
        "courtyard_tight": f"SMD courtyard missing or < {args.min_courtyard} mm outside the pads (target 0.15 for 0201/0402, 0.25 otherwise)",
        "corner_90": "Hard 90 deg corner", "collinear_unmerged": "Collinear segments not merged",
        "pad_entry_off_center": "Pad entry off-centre", "pad_entry_oblique": "Pad entry at an oblique angle",
        "signal_via_no_return": f"Signal via with no GND via within {args.return_radius} mm",
        "net_many_widths": "Net with > 2 track widths", "zone_islands_kept": "Zone keeps islands (Never)",
        "t_junction": "T-junction (track end lands on the body of another track)",
        "gnd_zone_smd_solid": "GND zone connects Solid to SMD pads (tombstoning risk on 0402/0603)",
        "text_not_english": "Text not in English (non-ASCII, or Vietnamese without diacritics): texts, fields, rule names, rule comments",
    }
    summary = {
        "board": args.board, "kicad": pcbnew.Version(),
        "counts": {"tracks": len(tracks), "arcs": len(arcs), "vias": len(vias),
                   "signal_vias": len(sig_vias), "teardrops": teardrops, "zones": len(zones)},
        "findings": {k: len(F.get(k, [])) for k in levels},
        "zones": zones,
    }
    print(f"Board : {args.board}")
    print(f"KiCad : {pcbnew.Version()}")
    c = summary["counts"]
    print(f"Tracks {c['tracks']} segments + {c['arcs']} arcs, vias {c['vias']} (signal {c['signal_vias']}), "
          f"teardrops {c['teardrops']}, zones {c['zones']}")
    print()
    for k in levels:
        n = len(F.get(k, []))
        mark = "  " if n == 0 else ("!!" if levels[k] == ERR else " ~")
        print(f"{mark} {levels[k]:<9} {n:>5}  {labels[k]}")
    print()
    for z in zones:
        print(f"   zone {z['net']:<14} {','.join(z['layers']):<22} pad={z['pad_connection']:<8} islands={z['island_removal']}")
    for k in levels:
        items = F.get(k, [])
        if not items:
            continue
        print(f"\n--- {labels[k]} ({len(items)}) ---")
        for it in items[:args.limit]:
            print("   " + ", ".join(f"{a}={b}" for a, b in it.items()))
        if len(items) > args.limit:
            print(f"   ... {len(items) - args.limit} more (see --json)")

    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump({"summary": summary, "items": F}, fh, ensure_ascii=False, indent=1)
    errors = sum(len(F.get(k, [])) for k, lv in levels.items() if lv == ERR)
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
