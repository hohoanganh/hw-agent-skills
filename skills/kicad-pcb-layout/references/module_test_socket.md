# Test socket for a castellated module

How to give a development or test board a socket for a module with half-hole (castellated) edges, so the module can be swapped by
hand. Worked out on one design: a 30 x 30 mm module, 80 half holes at 1.27 mm pitch, 1.6 mm thick. **Status: design files checked
(DRC, 3D interference, printed-part mesh); no board or socket has been built yet.** Replace this line when one has.

## 1. Ask first

1. How often is the module swapped, and by whom? A bring-up board and a production fixture need different sockets.
2. Who solders the contacts, by hand or by the assembly house? Eighty loose spring pins by hand is a lot of work; strips are not.
3. Is a drawing of the contact available, or only shop photos? Order **one sample before the PCB** when it is only photos.
4. Which headers around the socket will really be fitted? The programming port must stay reachable (section 6).

## 2. Contact types

| Type | Good | Bad |
|---|---|---|
| **Pogo strip, single row, through hole** (1x20 at 1.27 mm), pressing on the module's bottom pads | Self-aligning: 4 strips instead of 80 parts. Fast to solder. Cheap | Needs a frame and a lid with screws. Module sits about 6 mm above the board |
| **Bent spring pin** (J-shaped wire, 0.35 mm) pushing on the half hole from the side | No lid: the module drops in from the top. Low height | One pin at a time, each aligned with a gauge. Elastic travel is only about 0.3-0.7 mm: a placement error uses it up |
| Ready-made clamshell socket | Nothing to design | Custom made per outline, expensive in ones and twos |

Do not stack an intermediate socket board on the main board unless there is a reason: strips soldered straight on the main board
need fewer parts and one less row of joints.

Check that the pogo row lands on copper: the bottom pad of a half hole is short (0.65 mm on the reference module, from 14.0 to
14.65 mm from the centre). Put the pin axis near the middle of that strip of copper, not on the module edge.

## 3. One footprint for both types

When it is not certain which contact will be used, both fit in one footprint, one type per board:

- **Inner slot** = pogo tail and spring arm. Its **inner end** is the stop for the pogo tail: push the strip inwards until the tail
  touches it, and the row is in place. Inner end = pin axis - tail radius (slot width 0.65 mm for a 0.41 mm tail).
- **Outer slot** = solder leg of the bent pin. A slot, not a hole, so the leg can be moved to set the preload.
- The arm of a bent pin rests at (module contact line - preload), whatever its reach, when the leg is set for that preload. So the
  inner slot does not have to be long. Check free and compressed positions for the shortest and longest pin.
- Both pads carry the same pad number. KiCad still wants copper between them: one short track per pin, **the no-connect pin too**
  (DRC reports it as an unconnected item).

Reference numbers (distance from the socket centre): inner slot 14.05 to 15.85 mm, 0.65 wide, pad 2.12 x 0.97; outer slot centred at
17.045, 1.43 x 0.50, pad 1.74 x 0.81.

## 4. What the rows do to the inner layers

At 1.27 mm pitch, pads of 0.97 mm leave 0.30 mm between them. With 0.2 mm clearance **no plane copper passes between two pins**: a
ground plane is cut along each row and joins only around the corners. Put the return paths, the decoupling and its GND vias outside
the ring, on the same side as the parts. A power ring inside the ring is fine for pins that share one rail.

## 5. Frame and lid

- **3D print them** when a printer is at hand. The pin height is the least certain number, and a new frame costs an hour; FR4 plates
  mean new orders and loose spacers. Print in PETG or ABS, not PLA: the frame is on the board while the strips are soldered.
- Make the frame one piece with its legs. Let its inner wall touch the **outer face of the strips** (0.2 mm gap): it then replaces
  the soldering gauge.
- Heights: frame top = free pin height - compression + module thickness. Take compression at about half the stroke. A 0.2 mm lip
  under the lid makes sure the lid presses the module and not only the frame.
- Window 0.4 mm larger than the module for FDM. Print a second frame 0.2 mm looser to save an iteration. Chamfer the top edge.
- FR4 lid 2 mm is about as stiff as 4 mm of PETG.
- Four screw holes **not symmetrical**, so frame and lid only fit one way. Mark pin 1 on board, frame and lid.
- Hex spacers are wider than their nominal size across the corners (5.5 mm AF = 6.35 mm): check against parts next to the hole.
- Keep a script with the pin height as one parameter. When the sample arrives, change the number and export again.

Check in 3D before ordering: frame to parts underneath, screw and nut to header pins, lid to bond wires or parts on the module,
screw length against the full stack.

## 6. Do not lose the programming port

Breakout headers around the socket are often left unsoldered to save space. If the debug port exists only on one of them, that
header must be fitted, or the port needs its own connector. Re-check this whenever a part is moved to "not fitted".

## 7. Soldering order, pogo strips

Strips in, frame on, module in, lid tightened so the strips stand straight. Tack both ends of each strip from the bottom, inspect,
then solder the rest. Keep the iron off the plastic.
