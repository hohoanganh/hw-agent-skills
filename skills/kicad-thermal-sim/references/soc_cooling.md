# Cooling an SoC with an exposed pad: check, add, verify

Applies to a chip whose heat leaves through a ground pad under the body (QFN, QFP-EP, DFN) on a small board in a closed box. Rows marked
**(house default)** are practice, not a published limit. The temperature figures come from one simulated case: 4 layers, 38 x 38 mm, 1.6 mm,
10 x 10 mm QFN, 1.5 W assumed, still air on both faces. They show the order of the effects. Run the scripts on your own board.

## 1. Order of work

1. **Power.** Take it from the datasheet or a measured board. Many SoC datasheets say "TBD": then write "assumed" next to the number, keep
   it the same for every case, and put "measure the core rail current" on the bring-up list.
2. **Measure what is there**: `pad_heat_export.py`.
3. **Rank the changes**: `pad_heat.py`. Read the ceiling line before moving any track.
4. **Fill the free via sites** and fix cheap gaps in the copper (section 2).
5. **Choose the way out of the board** (section 3). This is the decision that matters and it belongs to the designer: it touches the
   enclosure, the parts next to the chip and the assembly.
6. **Check** (section 4) and say what is simulated and what is measured.

## 2. Copper and vias under the chip

| Rule | Why |
|---|---|
| Spread the vias over the **whole** pad, pitch about 1.0-1.2 mm, 0.3 mm drill **(house default)**. Look for an empty quarter, not only at the count | Signals routed under the pad on inner layers push vias out of one corner and nobody comes back to it. Seen: 27 vias with one quarter of the pad almost empty |
| Vias in the pad join every GND layer **solid**, no spokes | Spokes are for soldering, these carry heat |
| The first inner layer is whole GND under and around the chip | It spreads the heat over the board. On a small board it does more than the far side |
| Few signals across the far side under the pad; keep one continuous GND area reaching past the body | Each track cuts the sheet. Check the gain first: on a board that already has a whole GND plane it was under 1 K, not worth re-routing a pair |
| No fill between the pin row and the exposed pad on the part side | Solder bridges and rework (layout rules, section 4) |
| Open vias in the pad drain solder. Ask the user: tented or plugged on the far side, filled and capped (extra cost), or small drills | An order parameter, and a hand-soldered prototype behaves differently from a reflowed batch |
| A new via punches the rail planes it passes. Compare drop and impedance of that rail before / after (`kicad-pdn-sim`) | Four vias through a 0.8 V plane: drop 10.5 to 10.8 mV, harmless there; a narrow neck would not be |

**Copper saturates.** In the case above: no vias 73.6 K above air, 27 vias 69.3 K, 31 vias 69.0 K, every free site used plus a solid far side
68.8 K. The board as a whole was the bottleneck: 1,450 mm2 per side cannot hand 1.5 W to still air at a small rise.

## 3. Getting the heat out of the board

| Way out | Rise in the example | Needs |
|---|---|---|
| Heat sink on the chip, 14 x 14 mm, 58 K/W to the air of the box (assumed) | 69 to 39 K | Free area on the part side around the chip, no part taller than the chip under the fins, free height to the next board or the housing, and glue or clip that holds |
| Metal posts at 4 screw holes into a metal housing, 30 K/W each (assumed) | 69 to 37 K | Plated holes on GND, joined solid to the planes; posts and housing of metal. Ask first if the housing may be tied to GND: it changes ESD and isolation |
| Gap pad on the far side to metal | up to 69 to 31 K if that metal stays at air temperature | A flat zone without parts, metal within a few mm, pad compression inside its datasheet range |
| Both the first and the second | 26 K | |

- **Opening the solder mask does not cool by itself.** Bare metal radiates less than mask: 69.7 K instead of 69.3 K. Mask is 25 um thick and
  hardly resists heat. Open it only where a gap pad or a solder joint sits on it, and even there it gave about 2 K of the gain. Keep the mask
  over every track that crosses the window.
- **On a camera board the far side is often the lens side.** Bare plated copper next to the sensor reflects light, and the lens mount may be
  plastic. Then leave the mask on and cool from the part side.
- **A heat sink covers silkscreen**: logo, pin 1 mark, designators.
- A box without air exchange heats up inside. Add its rise to the ambient; a heat sink that only stirs the same air helps less than a path into
  the housing.

Put the chosen way out into the placement gate (height budget, keep-out for the heat sink, posts). After routing it is expensive.

## 4. Checks after the change

- DRC with refilled zones, unconnected 0, parity 0, compared by type with the run before the change.
- Nets checked on the exported Gerbers (`kicad-jlc-fab`, `gerber_net_check.py`).
- Drop and impedance of each rail whose plane got new holes.
- `pad_heat.py` before / after, same power, same `--h`.
- Bring-up list: core rail current at full load, chip temperature by its internal sensor and by a thermocouple or camera, in the closed
  box after it has settled (30 min or more), ambient inside the box noted. Then replace the assumed power and compare.

## 5. Traps

| Trap | Fix |
|---|---|
| Theta-JA of the datasheet used for the board | It is for the JEDEC test board, much larger than a 38 mm module (26 K/W there, 46 K/W pad to air simulated here). Use the real copper |
| "More vias" sold as a cooling fix | Show the ceiling line first |
| Absolute temperature quoted from `pad_heat.py` | It has one air coefficient and no other hot parts. Quote the difference between cases |
| Gap pad and heat sink resistances taken as given | They are assumptions until a part is chosen. Name them so in the report |
