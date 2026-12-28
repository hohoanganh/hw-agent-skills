# handroute: place and route by hand-written scripts (KiCad 10, pcbnew)

Collected from a 4-layer, 263-part board. Every net was routed this way, ending with 0 DRC errors, 0 unconnected
items and 0 audit errors. The result was far tidier than Freerouting's. On a denser 4-layer ESC board, Freerouting ran
for 49 minutes and still left 240 unconnected items and 131 dangling fanout vias, so that board was switched to this
method.

The idea: the agent **writes coordinates by hand**, one script per functional block (`place_<block>.py`,
`route_<block>.py`), reading positions off `view.py` images that carry a 1 mm grid. The board is always rebuilt from a
base copy by running the whole chain. To change one block, you edit its script and rebuild; nothing is ripped up by
hand.

## Files

| File | Runs with | Does |
|---|---|---|
| `rt.py` | imported by block scripts | Class `Brd`: mm coordinates, origin at the bottom-left of the board, y up. A point is `(x, y)` or `'U3.12'` (pad centre). `track(net, layer, width, *points)`, `via(net, point, d, drill)`, `put(ref, x, y, angle, bottom)`, `clear(nets)`, `pt('R5.1')`, `save()`. `hd/dh/vd/dv(a, c)` return the corner point of a 45 degree dog-leg (horizontal / diagonal / vertical first) |
| `dump.py` | KiCad's Python | Board to `dump.json`: pads (net, box), tracks, vias, filled zones, origin |
| `view.py` | system Python (Pillow) | Draws one area: 1 mm grid numbered every 5 mm, pads labelled with their net, tracks per layer. `--drc=drc.json` also draws the ratsnest (unconnected pairs) |
| `drc_sum.py` | system Python | DRC count per type, violations with board coordinates; `--all` also lists every unconnected pair |
| `legal.py` | KiCad's Python | Pushes the listed parts apart until the courtyard gaps meet the "JLC spacing" rules in `.kicad_dru` (see `jlc_rules.py`) |
| `silk.py` | KiCad's Python | Re-places overlapping designators; when nothing fits next to the part, puts the text further away with a 0.15 mm silk leader |
| `build.sh` | bash | `base.kicad_pcb` → `rt0/<board>`, runs the script chain, then DRC + dump + summary |

## Workflow

1. Work folder outside any cloud-synced folder. Copy the board approved at gate A (with the critical S3 routes, if any)
   to `base.kicad_pcb`. Copy `.kicad_pro`, `.kicad_dru` and the project libraries into `rt0/`.
2. For each block:
   - Run `dump.py`, then `view.py` on the block area, layers `F` and `B`, with `--drc`. Read pad coordinates and free
     space off the image.
   - If the ratsnest is a tangle, move small parts along the signal flow with `B.put` first. Examples: gate resistors
     next to the gate pin, bootstrap capacitors next to the driver pin. Then run `legal.py <board> <refs>`.
   - Write `route_<block>.py`. Start it with `B.clear([...nets of the block...])`, then add every track and via. Put a
     comment wherever there is a reason (why the layer changes, why a track detours).
   - Run `build.sh` with the scripts up to this block, then read `drc_sum.py`. New violations may only appear inside
     the block just routed. Look at the image again.
3. Repeated blocks (several motor channels, identical ports): route one, then write the others by mirroring or
   shifting its coordinates (a `mirror` / `shift` helper in the block script). Still run DRC on each.
4. Finish with zones / pour and stitching, silkscreen, then `layout_audit.py`. When the result goes back to the
   project, copy the block scripts along with it, so the board can be rebuilt later.

## Traps

- Script coordinates are board coordinates (origin bottom-left, y up). They differ from KiCad's (y down) and from
  `drc.json`.
- `B.clear(nets)` removes **every** track and via of those nets, including other blocks' routing of a shared net
  (`GND`, `+3V3`). Do not clear shared nets; rebuilding from `base` with `build.sh` is enough.
- Leaving a 0.5 mm pitch QFN pad: go straight out along the pin axis for at least 0.3 mm before bending, otherwise the
  track violates clearance to the neighbouring pin.
- A via next to a pad must keep the clearance of the net class (for example 0.3 mm for power nets), even when the
  copper around it is a soft zone that will be refilled.
