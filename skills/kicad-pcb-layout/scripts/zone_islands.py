"""Each copper zone: island count and area on each layer (read only). Usage: <kicad python> zone_islands.py <board.kicad_pcb>"""
import sys, pcbnew
sys.stdout.reconfigure(encoding='utf-8')
b = pcbnew.LoadBoard(sys.argv[1]); mm = pcbnew.ToMM
for i, z in enumerate(b.Zones()):
    if z.GetIsRuleArea(): continue
    for L in z.GetLayerSet().Seq():
        fp = z.GetFilledPolysList(L); bb = z.GetBoundingBox()
        big = sorted((abs(fp.Outline(k).Area()) / 1e12 for k in range(fp.OutlineCount())), reverse=True)
        print('%-14s|%-22s|%-12s|%d islands|%.1f|%s' % (z.GetNetname().split('/')[-1], z.GetZoneName(), b.GetLayerName(L), fp.OutlineCount(), fp.Area() / 1e12, ' '.join('%.1f' % a for a in big[:4])))
