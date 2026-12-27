#!/usr/bin/env python3
"""ddr_audit.py - measure a routed DRAM interface on a KiCad board and check it against a rule profile.

Read-only. Run it with KiCad's bundled Python (it needs the pcbnew module):

    "<KiCad>/bin/python.exe" ddr_audit.py board.kicad_pcb [--profile profiles/x.json] [--json out.json] [--md out.md]

What it does
  1. Finds the DRAM nets by name (DQ, DQS, DM, CK, address, command), then finds the controller (the footprint
     that touches the most DQ nets) and the DRAM chips (other footprints touching DQ nets).
  2. Builds a copper graph per net (tracks, arcs, vias, pads; T-junctions included) and measures the routed length
     from the controller pad to every DRAM pad along the copper, including via barrel length taken from the
     board stackup. Stubs to other chips are not counted, so fly-by lengths are per chip.
  3. Reports byte lanes, strobe and clock pairs, address/command vs clock at each chip, layers and via counts.
  4. With --profile, compares against tolerances and exits 1 on any FAIL. Without a profile it only measures.
  5. With --ps-outer / --ps-inner (or the same keys in the profile), converts each path to picoseconds and reports
     and checks the skew in time as well. Get both numbers from a field solver or the fab for YOUR stackup.

What it does not do
  - Without the two ps/mm numbers it reports length only. Inner (stripline) and outer (microstrip) copper propagate
    at different speeds; the report flags lanes that mix them instead of guessing a delay.
  - It does not add package (pin-to-die) length unless you pass --pkg-len with a CSV from the vendor.
  - It does not check reference planes, spacing or impedance. Use DRC, the stackup calculator and layer images.
"""
import argparse
import csv
import heapq
import json
import math
import os
import re
import sys
from collections import defaultdict

try:
    import pcbnew
except ImportError:
    sys.exit("pcbnew not found: run this script with the Python that ships with KiCad (<KiCad>/bin/python.exe)")

NM_PER_MM = 1e6
SNAP_NM = 2000  # 2 um: endpoints closer than this are the same point


# ---------------------------------------------------------------- net name classification
POL_N = re.compile(r"(?:_?N|#|_C|_B|-)$")


def leaf(name):
    """Net name without hierarchy path, upper case."""
    return re.split(r"/", name)[-1].upper()


def channel_of(name):
    """LPDDR4/5 channel tag such as A / B / CHA / CH0, if the net name carries one."""
    m = re.search(r"(?:^|[./_\-])(CH[AB01]|CHA|CHB|[AB])(?=$|[./_\-])", name.upper())
    if m:
        return m.group(1).replace("CH", "")
    return ""


def classify(name):
    """Return (kind, index, polarity) or None. kind: DQ DM DQS CK ADDR CMD RST VREF ZQ."""
    lf = leaf(name)
    stripped = re.sub(r"[._\-](CH[AB01]|[AB])$", "", lf)  # drop a trailing channel tag
    tokens = re.split(r"[._/]", stripped)
    last = tokens[-1]
    joined = stripped

    m = re.search(r"(?:^|[^A-Z])DQS(?P<rest>[A-Z0-9_#\-]*)$", joined)
    if m:
        rest = m.group("rest")
        idx = re.search(r"\d+", rest)
        pol = "N" if re.search(r"(N|#|C|B)(?=\d|_|$)", rest.replace("DQS", "")) or rest.endswith("#") else "P"
        if re.search(r"(^|_)(P|T)(\d|_|$)", rest):
            pol = "P"
        return ("DQS", int(idx.group()) if idx else 0, pol)
    m = re.search(r"(?:^|[^A-Z])DQ(\d+)$", joined)
    if m:
        return ("DQ", int(m.group(1)), "")
    m = re.search(r"(?:^|[^A-Z])(?:DM|DQM|DMI|LDM|UDM)(\d*)(?:_?N|#)?$", joined)
    if m:
        return ("DM", int(m.group(1)) if m.group(1) else -1, "")
    m = re.search(r"(?:^|[^A-Z])(?:CK|CLK)(?!E)(?P<rest>[A-Z0-9_#\-]*)$", joined)
    if m and not re.search(r"CKE", joined[m.start():]):
        rest = m.group("rest")
        idx = re.search(r"\d+", rest)
        pol = "N" if re.search(r"(N|#|C|B)(?=\d|_|$)", rest) else "P"
        if re.search(r"(^|_)(P|T)(\d|_|$)", rest):
            pol = "P"
        return ("CK", int(idx.group()) if idx else 0, pol)
    if re.fullmatch(r"(A|BA|BG|CA)\d+", last):
        return ("ADDR", 0, "")
    if re.fullmatch(r"(RAS|CAS|WE|ACT|CS|CKE|ODT|PAR|CS\d|CKE\d|ODT\d)(\d*)(N|_N|#|B)?", last) or \
       re.fullmatch(r"(RAS|CAS|WE|ACT|CS|CKE|ODT|PAR)(\d*)", stripped.split("_")[-2] if "_" in stripped else ""):
        return ("CMD", 0, "")
    if re.fullmatch(r"(RESET|RST|RSTN|RESETN|RESET_N|RST_N)", last):
        return ("RST", 0, "")
    if "VREF" in joined:
        return ("VREF", 0, "")
    if re.search(r"(^|[^A-Z])ZQ\d*$", joined):
        return ("ZQ", 0, "")
    return None


# ---------------------------------------------------------------- stackup
def read_stackup(path, board):
    """Return {layer_id: z_mm} for copper layers (z of the copper centre from the top surface)."""
    with open(path, encoding="utf-8") as f:
        head = f.read(2_000_000)
    i = head.find("(stackup")
    z = {}
    if i >= 0:
        block = head[i:i + 200000]
        depth = 0
        for j, ch in enumerate(block):
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    block = block[:j]
                    break
        pos = 0.0
        for m in re.finditer(r'\(layer "([^"]+)"(.*?)\n\t\t\t\)', block, re.S):
            name, body = m.group(1), m.group(2)
            # a dielectric pressed from several sheets has one (thickness ...) per "addsublayer": sum them all
            th = sum(float(t) for t in re.findall(r"\(thickness ([\d.]+)", body))
            typ = re.search(r'\(type "([^"]+)"', body)
            typ = typ.group(1) if typ else ""
            if typ == "copper":
                lid = getattr(pcbnew, name.replace(".", "_"), None)
                if lid is not None:
                    z[lid] = pos + th / 2
            if "Mask" in name or "Silk" in name or "Paste" in name:
                continue
            pos += th
    if len(z) < board.GetCopperLayerCount():
        # fallback: spread copper layers evenly over the board thickness
        thick = board.GetDesignSettings().GetBoardThickness() / NM_PER_MM
        ids = [pcbnew.F_Cu] + [getattr(pcbnew, "In%d_Cu" % k) for k in range(1, board.GetCopperLayerCount() - 1)] + [pcbnew.B_Cu]
        z = {lid: thick * k / (len(ids) - 1) for k, lid in enumerate(ids)}
        z["_estimated"] = True
    return z


def layer_is_outer(lid):
    return lid in (pcbnew.F_Cu, pcbnew.B_Cu)


# ---------------------------------------------------------------- copper graph
class NetGraph:
    def __init__(self):
        self.adj = defaultdict(list)  # node -> [(node, length_mm, kind)]

    def edge(self, a, b, w, kind):
        self.adj[a].append((b, w, kind))
        self.adj[b].append((a, w, kind))

    def dijkstra(self, src):
        dist = {src: 0.0}
        info = {src: (0, set())}  # vias, layers
        prev = {}
        pq = [(0.0, src)]
        while pq:
            d, u = heapq.heappop(pq)
            if d > dist.get(u, 1e18):
                continue
            for v, w, kind in self.adj[u]:
                nd = d + w
                if nd < dist.get(v, 1e18) - 1e-9:
                    dist[v] = nd
                    prev[v] = (u, kind)
                    heapq.heappush(pq, (nd, v))
        return dist, prev


def pt_key(x, y, lid):
    return ("P", round(x / SNAP_NM), round(y / SNAP_NM), lid)


def seg_dist(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    if L2 == 0:
        return math.hypot(px - ax, py - ay), 0.0
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy)), t


def build_graph(net_items, net_pads, zmap, copper_ids, loose=False):
    """net_items: list of track/arc/via objects of one net. net_pads: list of PAD.
    loose: also join segment ends that already meet another segment end to the body of a third segment."""
    g = NetGraph()
    segs = []  # (lid, ax, ay, bx, by, length_mm, halfwidth, key_a, key_b)
    vias = []
    for it in net_items:
        if isinstance(it, pcbnew.PCB_VIA):
            vias.append(it)
            continue
        lid = it.GetLayer()
        s, e = it.GetStart(), it.GetEnd()
        L = it.GetLength() / NM_PER_MM
        ka, kb = pt_key(s.x, s.y, lid), pt_key(e.x, e.y, lid)
        g.edge(ka, kb, L, "track")
        segs.append((lid, s.x, s.y, e.x, e.y, L, it.GetWidth() / 2, ka, kb))

    # T-junctions: an endpoint landing in the middle of another segment on the same layer
    # Only free ends count: in a tuned bend made of segments shorter than half the track width, a corner also lies
    # inside the segment before last, and joining it there would cut the bend short.
    ends = [(sg[0], sg[1], sg[2], sg[7]) for sg in segs] + [(sg[0], sg[3], sg[4], sg[8]) for sg in segs]
    used = defaultdict(int)
    for e in ends:
        used[e[3]] += 1
    for lid, x, y, key in ends:
        if used[key] > 1 and not loose:
            continue
        for sg in segs:
            if sg[0] != lid or key in (sg[7], sg[8]):
                continue
            d, t = seg_dist(x, y, sg[1], sg[2], sg[3], sg[4])
            if d <= max(sg[6], SNAP_NM) and 0.001 < t < 0.999:
                g.edge(key, sg[7], sg[5] * t, "track")
                g.edge(key, sg[8], sg[5] * (1 - t), "track")

    # vias: one node per copper layer, chained by barrel length
    for v in vias:
        p = v.GetPosition()
        top, bot = v.TopLayer(), v.BottomLayer()
        span = sorted([lid for lid in copper_ids if zmap.get(top, 0) <= zmap.get(lid, 0) <= zmap.get(bot, 0)],
                      key=lambda l: zmap[l])
        r = v.GetWidth(top) / 2
        prevk = None
        for lid in span:
            k = ("V", p.x, p.y, lid)
            if prevk is not None:
                g.edge(prevk, k, abs(zmap[lid] - zmap[prevk[3]]), "via")
            prevk = k
            for sg in segs:
                if sg[0] != lid:
                    continue
                for (x, y, key) in ((sg[1], sg[2], sg[7]), (sg[3], sg[4], sg[8])):
                    if math.hypot(x - p.x, y - p.y) <= r + SNAP_NM:
                        g.edge(k, key, 0.0, "join")

    # pads: every track end on the pad joins its centre over the distance between them. A zero-length join would let the
    # path skip the last bends when several ends of one track lie on the same pad.
    for pad in net_pads:
        c = pad.GetPosition()
        pk = ("PAD", pad.GetParentFootprint().GetReference(), pad.GetNumber())
        for sg in segs:
            for (x, y, key) in ((sg[1], sg[2], sg[7]), (sg[3], sg[4], sg[8])):
                if pad.IsOnLayer(sg[0]) and pad.HitTest(pcbnew.VECTOR2I(int(x), int(y))):
                    g.edge(pk, key, math.hypot(x - c.x, y - c.y) / NM_PER_MM, "track")
        for v in vias:  # via-in-pad
            p = v.GetPosition()
            for lid in copper_ids:
                if pad.IsOnLayer(lid) and pad.HitTest(p) and v.IsOnLayer(lid):
                    g.edge(pk, ("V", p.x, p.y, lid), 0.0, "join")
    return g


def path_stats(prev, dist, target):
    """Walk back from target: vias crossed, copper layers used, length on outer / inner layers and in via barrels (mm)."""
    vias, layers, outer, inner, barrel, node = set(), set(), 0.0, 0.0, 0.0, target
    while node in prev:
        u, kind = prev[node]
        if kind == "via":
            vias.add((node[1], node[2]))  # one via = one position, however many layers it crosses
            barrel += dist[node] - dist[u]
        if kind == "track":
            if layer_is_outer((node if node[0] == "P" else u)[3]):
                outer += dist[node] - dist[u]
            else:
                inner += dist[node] - dist[u]
        for n in (u, node):
            if n[0] == "P":
                layers.add(n[3])
        node = u
    return len(vias), layers, outer, inner, barrel


# ---------------------------------------------------------------- main
def load_pkg(path):
    """CSV with columns net,length_mm (pin-to-die length on the controller side)."""
    out = {}
    if path:
        with open(path, newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                out[row["net"].strip()] = float(row["length_mm"])
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("board")
    ap.add_argument("--profile", help="JSON tolerance profile (see profiles/). Without it: measure only.")
    ap.add_argument("--net-filter", help="regex on full net name to pick one interface (for boards with two)")
    ap.add_argument("--controller", help="reference of the memory controller (auto: most DQ pads)")
    ap.add_argument("--pkg-len", help="CSV net,length_mm of controller package length to add")
    ap.add_argument("--ps-outer", type=float, help="delay of outer-layer tracks, ps/mm (overrides delay_ps_per_mm_outer)")
    ap.add_argument("--ps-inner", type=float, help="delay of inner-layer tracks, ps/mm (overrides delay_ps_per_mm_inner)")
    ap.add_argument("--ps-via", type=float, help="delay of via barrels, ps/mm (default: the inner number)")
    ap.add_argument("--json", help="write full results as JSON")
    ap.add_argument("--md", help="write the report as Markdown (default: print to stdout)")
    a = ap.parse_args()

    board = pcbnew.LoadBoard(a.board)
    zmap = read_stackup(a.board, board)
    copper_ids = [k for k in zmap if k != "_estimated"]
    pkg = load_pkg(a.pkg_len)
    flt = re.compile(a.net_filter) if a.net_filter else None

    # classify nets
    nets = {}
    for name in board.GetNetsByName().keys():
        name = str(name)
        if not name or (flt and not flt.search(name)):
            continue
        c = classify(name)
        if c:
            nets[name] = c

    pads_by_net = defaultdict(list)
    for pad in board.GetPads():
        n = pad.GetNetname()
        if n in nets:
            pads_by_net[n].append(pad)

    dq_touch = defaultdict(int)
    dqs_touch = defaultdict(int)
    for n, (k, _, _) in nets.items():
        for ref in {p.GetParentFootprint().GetReference() for p in pads_by_net[n]}:
            if k == "DQ":
                dq_touch[ref] += 1
            elif k == "DQS":
                dqs_touch[ref] += 1
    if not dq_touch:
        sys.exit("no DQ nets found - check net names or use --net-filter")
    # a DRAM has data AND a strobe; this keeps QSPI/eMMC parts whose pins are also called DQ0..DQ3 out
    cand = {r: c for r, c in dq_touch.items() if dqs_touch.get(r)} or dq_touch
    ctrl = a.controller or max(cand, key=cand.get)
    drams = sorted([r for r, c in cand.items() if r != ctrl and c >= 4])

    # keep only nets that run from the controller to at least one DRAM (drops look-alike names)
    def refs(n):
        return {p.GetParentFootprint().GetReference() for p in pads_by_net[n]}
    nets = {n: c for n, c in nets.items() if ctrl in refs(n) and (refs(n) & set(drams) or c[0] in ("VREF", "ZQ"))}
    # a net that also lands on a non-DRAM part with DQ-like pins (flash) is not part of this interface
    others = set(dq_touch) - set(drams) - {ctrl}
    nets = {n: c for n, c in nets.items() if c[0] not in ("DQ", "CK", "DQS", "DM") or not (refs(n) & others)}

    items_by_net = defaultdict(list)
    for it in board.GetTracks():
        n = it.GetNetname()
        if n in nets:
            items_by_net[n].append(it)

    prof = {}
    if a.profile:
        with open(a.profile, encoding="utf-8") as f:
            prof = json.load(f)
    ps_o = a.ps_outer if a.ps_outer is not None else prof.get("delay_ps_per_mm_outer")
    ps_i = a.ps_inner if a.ps_inner is not None else prof.get("delay_ps_per_mm_inner")
    ps_v = a.ps_via if a.ps_via is not None else prof.get("delay_ps_per_mm_via") or ps_i
    timed = ps_o is not None and ps_i is not None
    if (ps_o is None) != (ps_i is None):
        sys.exit("give both the outer and the inner delay (ps/mm), or neither")
    asked = [k for k in prof if k.endswith("_ps") and prof[k] is not None]
    if asked and not timed:
        sys.exit("the profile has limits in ps (%s) but no delay_ps_per_mm_outer / _inner" % ", ".join(asked))

    # measure every net: controller pad -> each DRAM pad
    meas = {}
    for n, (kind, idx, pol) in sorted(nets.items()):
        if kind in ("VREF", "ZQ", "RST"):
            continue
        g = build_graph(items_by_net[n], pads_by_net[n], zmap, copper_ids)
        src = [p for p in pads_by_net[n] if p.GetParentFootprint().GetReference() == ctrl]
        if not src:
            continue
        sk = ("PAD", ctrl, src[0].GetNumber())
        dist, prev = g.dijkstra(sk)
        if any(("PAD", p.GetParentFootprint().GetReference(), p.GetNumber()) not in dist for p in pads_by_net[n]):
            g = build_graph(items_by_net[n], pads_by_net[n], zmap, copper_ids, loose=True)
            dist, prev = g.dijkstra(sk)
        per = {}
        for p in pads_by_net[n]:
            ref = p.GetParentFootprint().GetReference()
            if ref == ctrl:
                continue
            k = ("PAD", ref, p.GetNumber())
            if k in dist:
                v, layers, outer, inner, barrel = path_stats(prev, dist, k)
                per[ref] = {"len_mm": round(dist[k] + pkg.get(n, 0.0), 3), "vias": v,
                            "layers": sorted(board.GetLayerName(l) for l in layers),
                            "outer_mm": round(outer, 3)}
                if timed:  # package length, when given, is counted at the inner speed
                    per[ref]["ps"] = round(outer * ps_o + (inner + pkg.get(n, 0.0)) * ps_i + barrel * ps_v, 2)
            else:
                per[ref] = None
        total = sum(it.GetLength() for it in items_by_net[n] if not isinstance(it, pcbnew.PCB_VIA)) / NM_PER_MM
        meas[n] = {"kind": kind, "idx": idx, "pol": pol, "ch": channel_of(n), "to": per,
                   "track_total_mm": round(total, 3)}

    findings = []

    def check(key, value, label, where):
        """value is a measured magnitude; FAIL if above profile[key]."""
        lim = prof.get(key)
        if lim is None or value is None:
            return ""
        ok = value <= lim + 1e-9
        if not ok:
            findings.append({"level": "FAIL", "rule": key, "where": where, "value": value, "limit": lim, "what": label})
        return "ok" if ok else "FAIL"

    def L(n, ref, what="len_mm"):
        t = meas.get(n, {}).get("to", {}).get(ref)
        return t.get(what) if t else None

    def mean(*v):
        v = [x for x in v if x is not None]
        return sum(v) / len(v) if v else None

    time_rows = []

    def timing(where, ref, members, p, n, key_skew, key_pn, what):
        """Skew in ps of members against the mean of a strobe / clock pair, and the pair's own P/N skew."""
        if not timed:
            return
        tp, tn = L(p, ref, "ps") if p else None, L(n, ref, "ps") if n else None
        base = mean(tp, tn)
        d = [(L(m, ref, "ps") - base, m) for m in members if base is not None and L(m, ref, "ps") is not None]
        worst = max(d, key=lambda t: abs(t[0])) if d else None
        pn = round(abs(tp - tn), 2) if tp is not None and tn is not None else None
        st = [check(key_skew, round(abs(worst[0]), 2) if worst else None, what + " in time (%s)" % (worst[1] if worst else ""), where),
              check(key_pn, pn, "P/N in time", where) if key_pn else ""]
        time_rows.append({"group": where, "dram": ref, "ref_ps": base and round(base, 1),
                          "min_ps": round(min(d)[0], 1) if d else None, "max_ps": round(max(d)[0], 1) if d else None,
                          "worst_net": worst[1] if worst else None, "pn_ps": pn, "status": "/".join(x for x in st if x)})

    # unreachable pads = broken or unrouted
    for n, m in meas.items():
        for ref, t in m["to"].items():
            if t is None and ref in drams:
                findings.append({"level": "FAIL", "rule": "connectivity", "where": n, "value": None, "limit": None,
                                 "what": "no copper path controller -> %s (unrouted, broken, or a series part in between)" % ref})

    # ---- byte lanes
    lanes = defaultdict(lambda: {"dq": [], "dm": [], "dqs": {}})
    for n, m in meas.items():
        if m["kind"] == "DQ":
            lanes[(m["ch"], m["idx"] // 8)]["dq"].append(n)
        elif m["kind"] == "DM":
            lanes[(m["ch"], m["idx"] if m["idx"] >= 0 else 0)]["dm"].append(n)
        elif m["kind"] == "DQS":
            lanes[(m["ch"], m["idx"])]["dqs"][m["pol"]] = n
    lane_rows = []
    lane_avgs = []
    for key in sorted(lanes):
        ln = lanes[key]
        members = ln["dq"] + ln["dm"]
        dqs_p, dqs_n = ln["dqs"].get("P"), ln["dqs"].get("N")
        # the DRAM that holds this lane = the DRAM the DQS goes to
        ref = None
        if dqs_p and meas[dqs_p]["to"]:
            ref = next(iter(r for r in meas[dqs_p]["to"] if r in drams), None)
        if ref is None and members:
            ref = next(iter(r for r in meas[members[0]]["to"] if r in drams), None)
        if ref is None:
            continue
        lp, lnn = L(dqs_p, ref) if dqs_p else None, L(dqs_n, ref) if dqs_n else None
        dqs_len = (lp + lnn) / 2 if lp is not None and lnn is not None else (lp if lp is not None else lnn)
        vals = [(n, L(n, ref)) for n in members if L(n, ref) is not None]
        worst = max((abs(v - dqs_len) for _, v in vals), default=None) if dqs_len is not None else None
        pn = abs(lp - lnn) if lp is not None and lnn is not None else None
        allmem = members + [x for x in (dqs_p, dqs_n) if x]
        layersets = {tuple(meas[n]["to"][ref]["layers"]) for n in allmem if meas[n]["to"].get(ref)}
        viac = {meas[n]["to"][ref]["vias"] for n in allmem if meas[n]["to"].get(ref)}
        outers = [meas[n]["to"][ref]["outer_mm"] for n in allmem if meas[n]["to"].get(ref)]
        outer_spread = round(max(outers) - min(outers), 3) if outers else None
        lane_name = "%sL%d" % (key[0] + ":" if key[0] else "", key[1])
        st_skew = check("dq_to_dqs_max_mm", round(worst, 3) if worst is not None else None, "DQ/DM vs DQS in lane", lane_name)
        st_pn = check("dqs_pn_max_mm", round(pn, 3) if pn is not None else None, "DQS P/N", lane_name)
        timing(lane_name, ref, members, dqs_p, dqs_n, "dq_to_dqs_max_ps", "dqs_pn_max_ps", "DQ/DM vs DQS")
        lim = prof.get("max_vias_per_net")
        if lim is not None and viac and max(viac) > lim:
            findings.append({"level": "FAIL", "rule": "max_vias_per_net", "where": lane_name, "value": max(viac),
                             "limit": lim, "what": "more vias on one data net than the guide allows"})
        if prof.get("same_layers_in_lane") and len(layersets) > 1:
            findings.append({"level": "WARN", "rule": "same_layers_in_lane", "where": lane_name, "value": len(layersets),
                             "limit": 1, "what": "signals of one lane run on different layer sets"})
        if prof.get("same_via_count_in_lane") and len(viac) > 1:
            findings.append({"level": "WARN", "rule": "same_via_count_in_lane", "where": lane_name,
                             "value": sorted(viac), "limit": "one value", "what": "via count differs inside the lane"})
        lim = prof.get("outer_len_spread_max_mm")
        if lim is not None and outer_spread is not None and outer_spread > lim:
            findings.append({"level": "WARN", "rule": "outer_len_spread_max_mm", "where": lane_name, "value": outer_spread,
                             "limit": lim, "what": "signals of the lane run different lengths on outer (microstrip) "
                                                   "layers: equal length is not equal delay"})
        if dqs_len is not None:
            lane_avgs.append((lane_name, dqs_len))
        lane_rows.append({"lane": lane_name, "dram": ref, "n_signals": len(allmem), "dqs_mm": dqs_len and round(dqs_len, 3),
                          "dq_min_mm": min((v for _, v in vals), default=None), "dq_max_mm": max((v for _, v in vals), default=None),
                          "dq_dqs_worst_mm": worst and round(worst, 3), "dqs_pn_mm": pn and round(pn, 3),
                          "vias": sorted(viac), "layers": sorted({l for s in layersets for l in s}),
                          "outer_min_mm": min(outers) if outers else None, "outer_max_mm": max(outers) if outers else None,
                          "status": "/".join(s for s in (st_skew, st_pn) if s)})
    spread = None
    if len(lane_avgs) > 1:
        spread = round(max(v for _, v in lane_avgs) - min(v for _, v in lane_avgs), 3)
        check("lane_to_lane_max_mm", spread, "strobe length spread across lanes", "all lanes")

    # ---- clocks and fly-by
    ck = defaultdict(dict)
    for n, m in meas.items():
        if m["kind"] == "CK":
            ck[(m["ch"], m["idx"])][m["pol"]] = n
    clk_rows = []
    ck_at = {}  # (ch, dram) -> clock length
    for key, pr in sorted(ck.items()):
        p, nn = pr.get("P"), pr.get("N")
        for ref in drams:
            lp, lq = (L(p, ref) if p else None), (L(nn, ref) if nn else None)
            if lp is None and lq is None:
                continue
            avg = (lp + lq) / 2 if lp is not None and lq is not None else (lp if lp is not None else lq)
            pn = abs(lp - lq) if lp is not None and lq is not None else None
            ck_at[(key[0], ref)] = avg
            st = check("ck_pn_max_mm", pn and round(pn, 3), "CK P/N", "%s@%s" % (p or nn, ref))
            clk_rows.append({"clock": p or nn, "dram": ref, "ck_mm": round(avg, 3), "pn_mm": pn and round(pn, 3), "status": st})
    first_ck = min(ck_at.values()) if ck_at else None

    fly_rows = []
    for ref in drams:
      # LPDDR: each channel has its own clock, so its CA bus is compared with that clock only
      chans = sorted({c for (c, r) in ck_at if r == ref}) or [""]
      for ch in chans:
        cl = ck_at.get((ch, ref))
        rows = [(n, L(n, ref)) for n, m in meas.items() if m["kind"] in ("ADDR", "CMD") and L(n, ref) is not None
                and (len(chans) == 1 or m["ch"] == ch)]
        if not rows:
            continue
        where = ref + (":" + ch if len(chans) > 1 else "")
        lens = [v for _, v in rows]
        worst_n, worst = None, None
        if cl is not None:
            worst_n, worst = max(((n, abs(v - cl)) for n, v in rows), key=lambda t: t[1])
        st = check("addr_to_ck_max_mm", worst and round(worst, 3), "address/command vs CK at this chip (%s)" % worst_n, where)
        pair = next((pr for (c, _), pr in sorted(ck.items()) if c == ch), {})
        timing("CA " + where, ref, [n for n, _ in rows], pair.get("P"), pair.get("N"), "addr_to_ck_max_ps", "ck_pn_max_ps",
               "address/command vs CK")
        fly_rows.append({"dram": where, "ck_mm": cl and round(cl, 3), "addr_min_mm": round(min(lens), 3),
                         "addr_max_mm": round(max(lens), 3), "addr_vs_ck_worst_mm": worst and round(worst, 3),
                         "worst_net": worst_n, "n": len(rows), "status": st})
    if first_ck is not None and prof.get("max_lead_mm"):
        check("max_lead_mm", round(first_ck, 3), "controller to first chip (clock)", "lead-in")

    # write-leveling window: clock vs strobe per lane (DDR3 and later fly-by)
    for r in lane_rows:
        ch = r["lane"].split(":")[0] if ":" in r["lane"] else ""
        cl = ck_at.get((ch, r["dram"])) or next((v for (c, rr), v in ck_at.items() if rr == r["dram"]), None)
        r["ck_minus_dqs_mm"] = round(cl - r["dqs_mm"], 3) if cl is not None and r["dqs_mm"] is not None else None
        lim = prof.get("ck_minus_dqs_min_mm")
        if lim is not None and r["ck_minus_dqs_mm"] is not None and r["ck_minus_dqs_mm"] < lim:
            findings.append({"level": "FAIL", "rule": "ck_minus_dqs_min_mm", "where": r["lane"],
                             "value": r["ck_minus_dqs_mm"], "limit": lim, "what": "clock shorter than strobe beyond the write-leveling window"})

    # ---- report
    out = []
    w = out.append
    w("# DDR layout audit - %s" % os.path.basename(a.board))
    w("")
    w("Measured from the design file, not from a built board. Lengths are copper path controller pad -> DRAM pad, "
      "including via barrels from the stackup%s; package length %s." %
      (" (stackup missing: layer depth ESTIMATED)" if zmap.get("_estimated") else "",
       "added from %s" % a.pkg_len if pkg else "NOT included"))
    w("")
    w("- Controller: **%s**; DRAMs: %s; nets measured: %d; profile: %s" %
      (ctrl, ", ".join(drams) or "none", len(meas), prof.get("name", "none (measure only)")))
    kinds = defaultdict(int)
    for m in meas.values():
        kinds[m["kind"]] += 1
    w("- Nets by group: " + ", ".join("%s %d" % (k, v) for k, v in sorted(kinds.items())))
    # self-check: on a two-pad net every track lies on the one path, so path length >= sum of track lengths.
    # A shorter path means the graph skipped copper (a missed junction) and the numbers above are not trustworthy.
    short = []
    for n, m in meas.items():
        if len(pads_by_net[n]) == 2:
            t = next((v for v in m["to"].values() if v), None)
            if t and t["len_mm"] - pkg.get(n, 0.0) < m["track_total_mm"] - 0.05:
                short.append((n, t["len_mm"], m["track_total_mm"]))
    if short:
        for n, pl, tt in short:
            findings.append({"level": "WARN", "rule": "self_check", "where": n, "value": pl, "limit": tt,
                             "what": "path shorter than the sum of its tracks: unconnected stub or a missed junction"})
    nf = sum(1 for f in findings if f["level"] == "FAIL")
    nw = sum(1 for f in findings if f["level"] == "WARN")
    two = sum(1 for n in meas if len(pads_by_net[n]) == 2)
    w("- Self-check on %d two-pad nets: %d with path shorter than their copper" % (two, len(short)))
    w("- Result: **%d FAIL, %d WARN**" % (nf, nw))
    w("")
    w("## Byte lanes")
    w("")
    w("| Lane | DRAM | Signals | DQS mm | DQ min..max mm | worst DQ-DQS mm | DQS P/N mm | CK-DQS mm | Vias | Outer mm min..max | Layers | Status |")
    w("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for r in lane_rows:
        w("| %s | %s | %d | %s | %s..%s | %s | %s | %s | %s | %s..%s | %s | %s |" % (
            r["lane"], r["dram"], r["n_signals"], r["dqs_mm"], r["dq_min_mm"], r["dq_max_mm"], r["dq_dqs_worst_mm"],
            r["dqs_pn_mm"], r["ck_minus_dqs_mm"], ",".join(map(str, r["vias"])), r["outer_min_mm"], r["outer_max_mm"],
            " ".join(r["layers"]), r["status"] or "-"))
    if spread is not None:
        w("")
        w("Strobe length spread across lanes: %.3f mm" % spread)
    w("")
    w("## Clock pairs at each DRAM")
    w("")
    w("| Clock | DRAM | CK mm | P/N mm | Status |")
    w("|---|---|---|---|---|")
    for r in clk_rows:
        w("| %s | %s | %s | %s | %s |" % (r["clock"], r["dram"], r["ck_mm"], r["pn_mm"], r["status"] or "-"))
    w("")
    w("## Address / command vs clock at each DRAM (fly-by)")
    w("")
    w("| DRAM | CK mm | addr/cmd min..max mm | worst vs CK mm | worst net | nets | Status |")
    w("|---|---|---|---|---|---|---|")
    for r in fly_rows:
        w("| %s | %s | %s..%s | %s | %s | %d | %s |" % (r["dram"], r["ck_mm"], r["addr_min_mm"], r["addr_max_mm"],
                                                       r["addr_vs_ck_worst_mm"], r["worst_net"], r["n"], r["status"] or "-"))
    w("")
    if timed:
        w("## Skew in time (outer %.3g, inner %.3g, via %.3g ps/mm)" % (ps_o, ps_i, ps_v))
        w("")
        w("| Group | DRAM | strobe / clock ps | members min..max ps | worst net | P/N ps | Status |")
        w("|---|---|---|---|---|---|---|")
        for r in time_rows:
            w("| %s | %s | %s | %s..%s | %s | %s | %s |" % (r["group"], r["dram"], r["ref_ps"], r["min_ps"], r["max_ps"],
                                                            r["worst_net"], r["pn_ps"], r["status"] or "-"))
        w("")
    w("## Findings")
    w("")
    if not findings:
        w("None%s." % ("" if prof else " (no profile given: nothing was checked against limits)"))
    for f in findings:
        w("- **%s** `%s` %s: %s (value %s, limit %s)" % (f["level"], f["rule"], f["where"], f["what"], f["value"], f["limit"]))
    text = "\n".join(out) + "\n"
    if a.md:
        with open(a.md, "w", encoding="utf-8") as fh:
            fh.write(text)
    else:
        sys.stdout.write(text)
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump({"board": a.board, "controller": ctrl, "drams": drams, "profile": prof, "lanes": lane_rows,
                       "clocks": clk_rows, "flyby": fly_rows, "timing": time_rows, "findings": findings, "nets": meas,
                       "stackup_estimated": bool(zmap.get("_estimated"))}, fh, indent=1, default=str)
    return 1 if nf else 0


if __name__ == "__main__":
    sys.exit(main())
