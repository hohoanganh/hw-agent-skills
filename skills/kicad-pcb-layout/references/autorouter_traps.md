# Freerouting and home-made router traps

Seen with KiCad 10.0.1 and Freerouting 2.5.0.

| Trap | How to avoid it |
|---|---|
| The "unrouted" count in the Freerouting log is far from the real number of unconnected items | Import the SES, refill zones, run DRC |
| A home-made router that does not treat zone fill as an obstacle: tracks of another net run through the fill | Count copper fragments again after routing |
| Freerouting track ends that miss each other by a few micrometres (<= 6 um): the audit reports false T-junctions, and after snapping the ends together hundreds of zero-length segments appear (one board: 179 ends, 121 segments) | Snap track ends of the same layer / net within 6 um to one point (prefer a pad or via centre), then delete segments shorter than 2 um. A short tidy script does both steps |
| Removing staircases (a micro segment joining two parallel segments offset by 0.1 mm) by sliding the adjacent segment: 8 of 12 places violated clearance, one of them a 2 mm isolation rule. Freerouting staircases usually exist to dodge a neighbouring net | Fix place by place, run DRC after each group, keep only the places where DRC is clean. Two pads slightly offset: let the track enter the pad off-centre within the audit threshold instead of a staircase. Tight bus: align the whole run and move the via at the end, do not move the long track |
| A home-made grid router puts track ends at the cell centre next to the copper edge: KiCad treats them as dangling, and the dangling cleanup that follows deletes the whole newly routed chain | After importing the tracks, extend every end that does not touch copper along the segment direction (<= 0.4 mm) until it is inside the copper. Do not mass "pull ends to the via centre" (it makes tracks cross) |
| Freerouting 2.5 ran 100 passes without connecting one more net (open count unchanged) when the DSN kept only a few nets and the rest were deleted from the network section (log: `via net 'GND' not found`) | Do not raise the pass count. Route the last few connections by script / hand and verify with DRC |
| `ExportSpecctraDSN` exports zones by their **outline**, and Freerouting knows nothing about zone priority: a GND plane on In1 covering the whole board overlapped the isolated ground zone. With a 1 mm isolation clearance no via could be placed in the isolated area, and the isolated 3.3 V rail stayed open at 31 connections in every run | In the DSN, replace the outline with the outline minus the higher-priority zones (+ isolation clearance): `SHAPE_POLY_SET.BooleanSubtract`, then `Fracture` |
| A keepout between two pads that fills the gap up to the pad edges: Freerouting adds its 0.2 mm clearance to the keepout and blocks the escape from the pads as well. Fanout escaped only 50 % of the SMD pins | Make the keepout a thin 50 um strip in the middle of the gap, and only for gaps >= 0.45 mm (in a narrower gap DRC already keeps tracks out) |
| Freerouting 2.5: pass 2 onward is worse than pass 1 (389 -> 590 to 616 unrouted) and then falls back to pass 1. Exporting a DSN from the routed board to continue makes fanout rip up the old tracks, with a worse result (213 -> 625) | Run `max_passes=1` and compare variants by DRC after import. Patch the rest by script. `(fanout off)` in the `-dr` file has no effect |
| A home-made grid router gives up at the start point (opens 1 cell) when the start is a track end / zone that sits exactly one clearance away from copper of another net. With 0.5 mm pitch pins, a 0.1 mm grid puts the pad centre off-grid and violates clearance | Open the cells that lie on copper of the net itself (tracks, vias, filled zone) around the start / end point. For 0.5 mm pitch pins use a 0.05 mm grid |
| Freerouting 2.5.0 does not run on Java 21 | Use Java 25 |
## Large boards, second pass (home-made router, 8 layers, about 660 parts, 2026-12)

| Trap | How to avoid it |
|---|---|
| The router ripped up all 9 supply vias of the core rail and used the room for signals. Connectivity stayed complete through one thin path | **Lock supply vias and pours before the router starts.** Rerun `rail_drop.py` after every routing stage, not once at the end |
| The number of open nets stops falling and more random seeds do not help | It is a lack of room, not bad luck. Count per pin whether any exit is left, then change the board: swap pins, open a layer, move a part |
| Rip-up of whole nets makes other nets fail | Rip up only what lies within a few mm of the blocked pin |
| The router treats vias of its own net as obstacles and adds a second one beside them | Same-net vias are targets. Hole-to-hole and hole-to-copper distances still apply to them |
| More worker processes than cores or memory allow: 4 times slower | Measure one, then add workers while the total still gets faster |
| A signal lands on the plane layer under the DRAM bus and cuts its reference | Rule area on that layer over the bus, tracks and vias of other nets not allowed |
| Automatic GND stitching puts vias into the switch node area and across an isolation gap | Exclude both areas by rule area before stitching |

Report open nets by name in every status message, including the ones you believe are easy.
