# Method, inputs and limits

## Model

- **Copper.** Every rail layer is cut into square cells (0.1 mm by default) from the filled zones, tracks, pads and vias
  in the board file. Each cell edge is a resistor (sheet resistance, copper at about 45 °C, skin effect) in series with an
  inductor. The inductance per square follows the microstrip formula for the local copper width and the distance to the
  nearest ground copper above and below, so narrow tracks and pours over a plane are both covered.
- **Vias.** Plated barrel resistance (20 µm wall) and partial inductance with the nearest ground via as return.
- **Capacitors.** Series C (at the rail voltage, from a bias curve), ESR and ESL, plus the inductance from the ground pad
  to the ground plane through up to four near vias. Parts marked DNP are left out.
- **Regulator.** Buck: a closed loop seen as `rg` (droop per ampere right after a step), an integrator that brings the
  voltage back, and a pole at half the switching frequency. LDO: resistance plus inductance.
- **DC.** Same mesh, rail copper only, source at the regulator pad, currents spread over the load pads.
- **AC.** The ground return resistance is set equal to the rail's: on the safe side with a solid plane.
- **Load step.** Computed from Re Z(f), so it includes every resonance below 300 MHz.

## Voltage budget

`min = vset - max(all resistive drop, resistive drop before the step + droop of the step)`, and the worst case also takes
off the reference and divider tolerance added arithmetically. `i_dc` is the full current and already contains `i_step`:
adding the droop to the drop at full current counts the resistance of the step twice.

## Where each input comes from

| Input | Source |
|---|---|
| `vset` | `vref x (1 + Rtop / Rbottom)` from the netlist, never the net name |
| `vref`, its tolerance | datasheet of the exact regulator |
| `rg_mohm` | load-transient plot: droop / current step, then multiply by `Vout(plot) / Vout(rail)`. The feedback divider sets this: a lower output has a stiffer loop |
| `vmin`, `vmax` | recommended operating conditions of the load chip |
| `i_dc`, `i_step` | datasheet, a measurement on a similar board, or an assumption that the report labels as one |
| capacitor curves | the maker's DC-bias curve of the real part. The built-in table is a typical X5R estimate |
| `gnd_drop_mV` | run the ground net as a rail once, or keep 5 mV for a solid plane on a small board |
| `links` | 0 ohm resistor or ferrite between two nets: `[pad, pad, mohm, nH]` |

When the load current is unknown, read "step limit" instead of the verdict: the largest step the rail takes before it
leaves the range. It turns "is 0.5 A right?" into a number the designer can compare with a measurement.

## Limits

- Bare board up to the package pins. Package, die capacitance and on-package decoupling are not in the model, so above
  roughly 20-50 MHz the board curve is not what the die sees. Do not chase a target there.
- Plane spreading in the ground net itself is not solved, only folded into the inductance. Boards without a ground plane
  are outside the method.
- Inductance error against closed-form strips: up to 13 % (selftest). With the capacitor data on top, take AC numbers as
  +/- 30 %, and compare variants of one board rather than trusting an absolute value.
- Switching ripple and noise coupled from other rails are not included.
- Current density in one cell at a corner depends on the grid. The tool averages over about 0.3 mm; confirm a hot spot
  with `--grid 0.05`. If it vanishes, it was a sliver.
