# Polarity marks and surcharged vias

Two scripts read the board through `pcbnew`. Run them with KiCad's Python on a **copy** (the `_work` folder from step 1 works):

```
"<KiCad>\bin\python.exe" scripts/pin1_dir.py <_work> T
"<KiCad>\bin\python.exe" scripts/pin1_dir.py <_work> B
"<KiCad>\bin\python.exe" scripts/via_fee.py <_work>
```

**The polarity marks on the silkscreen must match the circuit before rotation is discussed at all.** JLC (and anyone hand-soldering) orients parts by the silkscreen mark. If the mark is wrong, no rotation offset will stop the part going in backwards.

- `pin1_dir.py` prints every diode, LED, polarized capacitor and IC: which pad carries which pin name, which net it connects to, and which side of the part it sits on (mirrored for the bottom side, as in JLC's viewer).
- For every diode and LED: the cathode in the table must be the pad with the bar / mark on the silkscreen, **and** its net must match the circuit (flyback or clamp diode: cathode toward the positive supply).
- **Fix the footprint before exporting if any oriented part has no silkscreen mark**: an IC without a pin 1 dot or chamfer, a diode without a cathode bar, a polarized capacitor without a +. A silkscreen outline clipped around the pads with no pin 1 mark left counts as missing. JLC emails a question about such a part and holds the order even when the CPL rotation is right (seen 08/12/2026 on an SO-8 PowerPAD regulator).
- Line `CHECK: pad 1 = anode`: most diode footprints number pad 1 = cathode and draw the bar at pad 1. A symbol that numbers pin 1 = anode paired with such a footprint still gives a "correct" netlist, DRC and schematic/PCB parity are clean, but the silkscreen and the CPL show the polarity reversed. Seen on a relay flyback diode: assembled by the silkscreen, switching the relay on would short the supply (04/12/2026). Fix it by rotating the footprint 180 degrees in place and swapping the two pad numbers, keeping the nets on the existing copper.
- Write the result into the fabrication notes: which part uses which kind of mark (bar, chamfered corner, + sign, arrow), so there is something to compare against when approving the assembly drawing.
- **Panel and cover boards (a PCB used as an enclosure face, no parts): the solder mask file must contain at least one opening.** With mask over the whole board on purpose, KiCad writes `F_Mask` / `B_Mask` files with no shapes, and Altium may not write `.GTS` / `.GBS` at all. JLC's file audit reads both as "There is no both top & bottom solder mask in your file" and cancels that item after payment; the rest of the batch waits. Seen 12/2026 on three panels at once, two from KiCad and one from Altium. Fix: a small mask opening on both sides where nothing shows, for example a ring around each screw hole slightly larger than the hole and still inside the copper keep-back, so only bare laminate is exposed and the screw head covers it. Check that each mask Gerber in the zip has at least one flash or draw before uploading. For an order already cancelled, "Replace File" with the fixed zip keeps the price and options of the original item.
- 0402 LEDs and small dual LEDs look smaller than their pads in JLC's preview. Before suspecting a wrong footprint, compare the body size in the datasheet with the pads.

**Vias that cost extra.** `via_fee.py` prints a table of via sizes and lists every via with a hole below 0.3 mm with its position. JLC's rule (tooltip of the "Min via hole size/diameter" field, 04/12/2026): hole >= 0.3 mm and diameter >= 0.4 mm costs nothing extra; hole < 0.3 mm with diameter <= 0.4 mm costs extra; on a multilayer board with diameter >= 0.45 mm a 0.2 - 0.25 mm hole also costs nothing extra. If no via falls into the extra-cost case, select 0.3 mm when ordering. JLC's price table can change: if the tooltip on the page differs from this paragraph, update the script and this paragraph.
