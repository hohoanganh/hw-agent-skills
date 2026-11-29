"""Board statistics from a .kicad_pcb file. Must run under a Python that has pcbnew
(KiCad's bundled interpreter). Read-only. Prints one JSON object to stdout.

Usage: python board_stats.py board.kicad_pcb
"""
import collections
import json
import sys

import pcbnew

try:  # pcbnew can open a modal box (missing font, for example) that blocks an unattended run
    import wx
    _no_popup = wx.LogNull()
except Exception:
    pass

mm = pcbnew.ToMM


def main(path):
    b = pcbnew.LoadBoard(path)
    bb = b.GetBoardEdgesBoundingBox()
    widths = collections.Counter()
    vias = collections.Counter()
    net_len = collections.defaultdict(float)
    net_widths = collections.defaultdict(set)
    net_vias = collections.Counter()
    for t in b.GetTracks():
        net = t.GetNetname()
        if t.Type() == pcbnew.PCB_VIA_T:
            vias["%.3f/%.3f" % (mm(t.GetWidth(pcbnew.F_Cu)), mm(t.GetDrillValue()))] += 1
            net_vias[net] += 1
        else:
            w = round(mm(t.GetWidth()), 3)
            widths[w] += 1
            net_len[net] += mm(t.GetLength())
            net_widths[net].add(w)
    fps = []
    for f in b.GetFootprints():
        p = f.GetPosition()
        fps.append({
            "ref": f.GetReference(), "value": f.GetValue(),
            "side": "bottom" if f.IsFlipped() else "top",
            "x": round(mm(p.x), 3), "y": round(mm(p.y), 3),
            "rot": f.GetOrientationDegrees(),
            "pads": f.GetPadCount(),
        })
    zones = []
    for z in b.Zones():
        zones.append({
            "net": z.GetNetname(), "rule_area": bool(z.GetIsRuleArea()),
            "layers": [b.GetLayerName(l) for l in z.GetLayerSet().Seq()],
        })
    ds = b.GetDesignSettings()
    out = {
        "size_mm": [round(mm(bb.GetWidth()), 3), round(mm(bb.GetHeight()), 3)],
        "edge_bbox_mm": [round(mm(v), 3) for v in (bb.GetLeft(), bb.GetTop(), bb.GetRight(), bb.GetBottom())],
        "copper_layers": b.GetCopperLayerCount(),
        "thickness_mm": round(mm(ds.GetBoardThickness()), 3),
        "rules": {"min_clearance_mm": mm(ds.m_MinClearance), "min_track_mm": mm(ds.m_TrackMinWidth),
                  "min_via_mm": mm(ds.m_ViasMinSize)},
        "track_widths_mm": {str(k): v for k, v in sorted(widths.items())},
        "vias_pad_drill_mm": dict(sorted(vias.items())),
        "nets": {n: {"length_mm": round(net_len[n], 2), "widths_mm": sorted(net_widths[n]), "vias": net_vias[n]}
                 for n in sorted(set(net_len) | set(net_vias)) if n},
        "footprints": fps,
        "zones": zones,
    }
    json.dump(out, sys.stdout)


if __name__ == "__main__":
    main(sys.argv[1])
