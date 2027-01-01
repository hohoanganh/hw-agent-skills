# Review gates: what each gate is for, what goes in, what comes out

The agent places and routes; the human reviewer does not route along. The reviewer sees the board only at three
gates, so each gate must be a self-contained package the reviewer can judge from numbers and images alone,
without opening the board and without re-reading earlier conversations.

```
S1 Setup -> S2 Placement -> [GATE A] -> S3..S5 Routing, zones, stitching -> S6 Silkscreen -> [GATE B]
   -> fix review comments -> [GATE C] -> design review (kicad-design-review) -> order package (kicad-jlc-fab)
```

A gate is passed only by an explicit "approved" from the reviewer for that gate. A comment, a question or a new
request is not an approval. If the reviewer writes only the gate name ("GATE B"), ask what is meant (approve,
re-deliver, explain) instead of assuming.

## Summary

| Gate | Question the reviewer answers | Cost of a change after this gate |
|---|---|---|
| A, placement | Is every part in the right place and on the right side, for the right reason? | Low before routing; after A, moving a part means re-routing its block |
| B, complete layout | Is the routed board correct, clean and manufacturable, and are the agent's own decisions acceptable? | Medium; block scripts make a re-route a rebuild, but every check must run again |
| C, after fixes | Was every comment of B handled, and did nothing else change? | After C the board goes to design review and ordering; changes reopen B |

## GATE A: placement

**Enter when:** all parts are on the board, courtyard DRC is clean (or each overlap is explained), the board
outline, mounting holes and keep-outs match the enclosure drawing, and the stackup and net classes of S1 are in
the rule file.

**Package:**

1. Top and bottom images with designators (SVG export, or the 3D render if the reviewer wants it at this point).
2. Table "block, position, side, why it is there", one row per functional block.
3. Measured distances for the critical pairs: decoupling capacitor to its pin, crystal to chip, switching power
   loop size, RF path length, ESD part to connector.
4. Height budget per side when the board sits in an enclosure: free height above each side, tallest part on that
   side. A part that does not fit is moved to the other side here, not after routing.
   An SoC or power IC that needs a heat sink, posts or a gap pad has its area and height reserved here
   (`kicad-thermal-sim`, `references/soc_cooling.md`).
5. Assembly sides: which side the assembler populates, which parts are hand-soldered and why.
6. Parts that have no good place yet, and open questions.

**The reviewer checks:** connector and button positions against the enclosure, antenna keep-out, thermal and
noise neighbours, polarity orientation consistent across the board, test access, hand-soldered parts reachable.

**Outcomes:** approved (start routing), approved with listed moves (apply, then route without a second A), or
rejected (new placement, new A).

## GATE B: complete layout

**Enter when** the numbers table of `SKILL.md` section 3 is met: 0 DRC errors including unconnected items, every
remaining warning type explained, 0 pads on the wrong net, 0 audit errors.

**Package** (`SKILL.md` section 3), written as one report file in the project folder plus images:

1. Numbers table with the exact tool output counts, and the tool versions.
2. Images: each copper layer, silkscreen top and bottom, close-ups of the critical blocks.
3. Layer usage table (what each copper layer carries and what is forbidden on it).
4. Changes since GATE A: every part moved, rotated, swapped or added, with the reason.
5. Decisions the agent took alone: pin swaps, rule deviations, footprint edits, accepted audit warnings.
6. "Cannot be verified by a tool" list: power loop quality, RF performance, voltage drop, noise. These are for
   the reviewer or for measurement on real hardware, and the report says so.
7. Open questions, numbered, so the reviewer can answer by number.

**The reviewer checks:** the critical blocks in the close-ups, the decision list, the open questions. The
reviewer does not hunt for DRC errors; the numbers table already proves there are none.

**Outcomes:** approved (go to C only if there were comments, otherwise straight to design review), or a list of
comments (fix, then C).

## GATE C: after the fixes

**Package:** the full B package rebuilt from scratch (not patched images), plus a table "comment -> what was
changed -> how it was verified". Add a short diff against the B delivery: audit counts per category before and
after, DRC warning counts before and after. A category whose count went up must be explained even if it is only
a warning.

**The reviewer checks:** each comment row, and the diff for side effects.

**Outcome:** approved -> hand over to the design review and fab export skills.

## A design change arrives while a gate is open

Typical case: the package for GATE B is ready, then a part is replaced (out of stock, different size, different
supply). Treat it as a small engineering change inside the open gate, not as a silent edit:

1. Back up the delivered state first (schematic, board, library files, report) under a name that says what came
   next (for example `before_<change>_<date>`), so the reviewer can compare.
2. Change the schematic first, prove it with ERC and a pin-by-pin netlist diff before/after. The diff must list
   exactly the nets the change was meant to touch.
3. Change the library (new symbol, new footprint, 3D model) inside the project library; remove parts that are
   no longer used.
4. Change placement and routing through the block scripts, rebuild from the base, and rerun every check of the
   numbers table, not only the ones near the change.
5. Compare against the delivered state: DRC counts per type and `layout_audit.py` counts per category. Every
   count that went up gets one line of explanation in the report; often it is an old issue that the removed
   copper used to hide.
6. Add a section "change after the gate was prepared" to the open gate's report: what changed, why, the numbers,
   the new risks (assembly side, height, supply load, footprint not yet compared with the vendor drawing).
7. Tell the people downstream whose work depends on the change (firmware: pin, supply voltage, drive level).
8. The gate stays open; the reviewer approves the updated package, not the old one.

## Traps seen at the gates

- **A new footprint field is visible silkscreen by default.** Adding a field (for example a supplier part
  number) to a footprint by script creates it on the silkscreen layer and visible. It printed over a mechanical
  pad on the bottom side and DRC reported `silk_over_copper` with only the pad as item. Set the layer to Fab and
  hide every field except reference and value right after creating it.
- **The board outline is not a rectangle.** The bounding box said the board was 32 mm wide; above a certain
  height it was 29 mm. A part and two vias placed from the bounding box landed outside the outline. Read the
  `Edge.Cuts` segments before placing anything near an edge.
- **Footprints from a part vendor's library.** Courtyards drawn on the body (inside the pad edges), silkscreen
  lines across a mechanical pad, a pin 1 dot touching pad 1. Redraw the courtyard around pads and body, remove
  silkscreen that touches copper, move the pin 1 mark outside the pad, and compare the land pattern with the
  vendor drawing before ordering (say so in the report if not done).
- **Removing a branch exposes an old corner.** When a net loses a branch, a 90 degree corner or a T that was
  hidden by the branch shows up in the audit. Fix it if the fix does not create two new findings; otherwise keep
  it and write the reason.
- **Do not render 3D while the layout is still moving** if the reviewer asked for that; renders are slow and go
  stale with every rebuild. Ask at GATE A which images the reviewer wants at which gate.
