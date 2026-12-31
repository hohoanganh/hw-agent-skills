# Power check of a routed board

Run it after S5 (zones), before Gate B, and again after **every** later edit that touches a rail, its vias or its zones. A
board can pass DRC with 0 violations and still fail every section below. Work on a copy with refilled zones.

Thresholds marked (house) come from a few real boards and are starting points, not standards.

## 1. Current table

One row per rail, written before routing and kept with the project: source pad, load pads, peak current of each load, where
the number comes from (datasheet, measurement, **assumed**), allowed range at the load.

- Trace the rail in the schematic from pin to pin. Leave out pins that only sense a level (FB, EN, ADC, pull-ups).
- Peak current, not average: radio transmit burst, audio peak, motor, lamp, inrush.
- Input current of a regulator: output power / efficiency / **lowest** input voltage, added to the rail before it.

## 2. Drop, vias and necks

| Question | Tool | Limit (house) |
|---|---|---|
| Drop from the source to the worst load pin, zones included | `rail_drop.py` | 2 to 3 % of the rail; for rails below 1.5 V use the budget of section 5 |
| Current through the hottest via | `rail_drop.py` | 0.5 A for a 0.2 to 0.3 mm hole |
| Vias where a rail changes layer | current / 0.5 A | at least 2; also for the **ground** pin of every buck, bulk capacitor and input filter |
| Bulk input capacitor to VIN **and** GND of the buck | `power_net_check.py --ics` | 2 to 3 mm, same layer. A 100 nF at the pin with the bulk 8 mm away is still a large loop |
| Neck of a zone between source and load | layer image | width for the current; look between rows of vias and beside signal tracks laid on the power layer |

The ground return carries the same current as the rail. Run the ground net as a rail once.

## 3. Tidy copper: one rail, one piece

`power_copper.py <board>` counts pieces per layer, touching zones of one net, vias with no use and vias too close. Run it
before and after, and give both numbers.

| Rule | Why |
|---|---|
| Zones of the same net on the same layer that touch are **one outline** | Seams hide necks, and each zone removes its islands on its own |
| A rail crosses the power layer as one continuous area, sized by its current. Decide the areas from the current table, largest current first | One board had 21 loose zones on its power layer; redrawn as 6, the worst drop of the DDR rail went from 14.8 to 8.6 mV (simulated) |
| **A load of a few tens of mA gets a track, not a strip of zone** | A strip for one 20 mA pin had cut the 3.3 V area into three pieces |
| Rings of vias on one net keep >= 0.10 mm, better 0.15 mm (house). Spread the vias over the area the current comes from | A tight cluster perforates the planes it passes and shares one spot of copper. Same count, spread out, carries more |
| Remove a power via that has copper of its net on one layer only, or that ends in a dead corner | It carries nothing and makes a hole in every plane |
| **Every power via has a track to a pad or a track of its own net**, even inside a zone. `anchor_power_vias.py` adds them: horizontal, vertical or 45 degree, at most one bend, straight into the pad centre. A via it cannot reach that way stays unanchored and is listed in the report | A via held by fill alone can change net when the fill is redone (`kicad_traps.md`). An anchor drawn at any angle to the nearest pad is worse than none: on one board the first pass added 11 off-45 segments and 10 oblique pad entries, all reported by `layout_audit.py` |
| No power or ground fill between the pin row and the exposed pad of a QFN. Supply pins leave with a short track to a via or a capacitor. Block the area with a rule area so a refill does not bring it back | Slivers there invite solder bridges, hide what is connected and make rework by hand harder. Check section 5 afterwards: this copper was also inductance |
| Fast signals do not run over the seam between two power areas when that layer is their reference | The return current has to go round the gap. Count the crossings before / after |

## 4. What must stay the same

After a change of power copper alone: netlist, pads, positions and signal tracks unchanged except those on a written list; DRC by
type equal or lower; 0 unconnected; differential pairs with the same length and via count.

## 5. The budget at the pin

For every rail that feeds an SoC, DDR, FPGA, radio or image sensor run `kicad-pdn-sim`. The number that counts is the lowest voltage
at the pin, with worst-case tolerance, against the range in the load's datasheet.

- **A good DC result does not cover AC.** On one board tidying the power layer left the drops equal or better, while the
  impedance of one lightly loaded pin rose from 74 to 285 mohm at 1 MHz. It was acceptable there; it had to be looked at.
- Report three values for a tight rail: typical, worst case, and pessimistic assumptions. If only the last one fails, say by how
  many mV and which assumption decides it.
- Never call a rail good because its copper is wide. On the same board the copper was fine and the set-point and the
  capacitors at the pins were not.

## 6. Report

| Rail | Set | Range at the load | Current (source of the number) | Drop | Hottest via | Lowest at the pin: typ / worst / pessimistic | Verdict |
|---|---|---|---|---|---|---|---|

Then: the rail with the least margin, named first in the measuring plan of the first board, with the place for the probe;
what got worse; what is simulated or assumed. Exported order files older than this change are listed as out of date.
