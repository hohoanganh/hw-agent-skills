# Enclosure rules and traps

From one two-part milled aluminium case, about 102 x 90 mm, ports on several sides (2026-12). **Design files only: neither the case nor the board
has been built yet.** Numbers marked (used) are what that design used, not proven limits. The shop's own limits win.

## Getting the board in

| Rule | Why |
|---|---|
| The board must have a straight way in. A connector that reaches into a closed window in the wall cannot be assembled when the board comes from above: open the window to the edge and close it with the lid, or put the connector behind the wall | A closed window looks perfect in every picture of the finished case |
| Screws from below, when the top is to stay clean | Visible surface |
| Decide the order of assembly early. Here two antenna jacks had to go in before the plug-in card, because the card blocked their way | Some orders are impossible |
| `--seat 0.1`: faces that rest on each other are contacts by design, look at them separately | False alarms |

## Port openings

| Rule | Number (used) |
|---|---|
| The opening follows the outline of each connector, not a rectangle around it | gap 0.14-0.25 mm |
| Total position error of the board (hole play, outline, assembly) must be smaller than the gap | play about 0.2 mm |
| The plug has to fit too: overmould of USB and HDMI cables is wider than the socket. Recess the outside of the wall around the port | check with real cables |
| Distance from socket face to outer surface: the plug must reach full depth | datasheet of the plug |
| Take pegs, posts and shell positions from the **datasheet**. 3D models from libraries were off by 0.65 and 0.95 mm | |

## Milling

| Rule | Number (used) |
|---|---|
| Vertical inside corners get a radius the tool can reach at that depth | R3 at 16.4 mm depth (2.7 tool diameters) |
| Where a square part sits in a rounded corner, add a relief or move the part | |
| Walls 0.8 mm or more, small areas not below 0.5 mm | thinnest 0.55 mm, under a port recess |
| A cut that ends almost at the other side leaves a **skin**: 0.0x mm of metal in the model, a torn flake in reality. `wall` shows it | cut through, or leave a real wall |
| Side openings need another clamping. Count the directions `cnc_check.py` prints: each is a setup you pay for | |
| Read the STEP file back after the export: one solid, valid, same volume | `cnc_check.py` does it |

## Electrical and thermal

- Bare metal where the case is a heat path or a ground contact: mark it as masked on the drawing, anodizing insulates.
- Thermal pad: work out the gap for the highest and the lowest part height, and keep the compression inside the range in the pad's datasheet.
- Clearance from the case to every pin on the bottom side, more for mains or field voltage. The board can bend.
- Antennas do not work inside a metal case: external jacks, and check the isolation of their shells against the case.

## After a change

- Port moved to another side: polarity and pin names on the lid turn round with it. Compare the text with the netlist, port by port.
- New model name: file names, text on the case, drawing and manual in one go.
- Rendered pictures come from the same files as the order. A picture with an old connector gets approved by mistake.
