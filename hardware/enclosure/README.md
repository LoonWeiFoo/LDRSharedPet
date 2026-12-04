# Enclosure (3D printed)

Print a two-part shell for each keychain: a back shell that holds the battery and Feather, and a front lid that holds the OLED and buttons. Stack the parts front to back (lid with OLED and buttons → perfboard → Feather → battery), so the keychain is roughly the Feather's footprint plus walls.

## Measure first

Measure every part with calipers before you start the CAD. The sizes below are approximate. Add 0.3 mm of clearance per side to every pocket.

| Part | Approx. size | Notes |
| --- | --- | --- |
| Feather ESP32-S3 | 51 × 23 mm (2.0 × 0.9 in) | USB-C at one short end; leave a cutout there and a hole over the CHG LED |
| 500 mAh LiPo | measure (about 30 × 36 × 5 mm class) | Keep the JST lead slack; nothing should press on the cell |
| OLED module | about 27 × 27 mm board; the visible area is smaller | Cut the window to the visible area, and add a ledge so the board sits behind it |
| Coin motor | 10 mm diameter | Glue it to the inside wall so the vibration carries through the case |
| PS1240 piezo | about 12 mm diameter | Put a grille of 1 mm holes over it |
| INMP441 module | small round board | Line up a 1–1.5 mm port hole with the mic's sound hole (check which side of your board it's on) |
| Tactile switches | 6 × 6 mm | On the perfboard, under printed button caps |
| KCD11 rocker | measure body and depth | Snap-in rectangular cutout on a side or end wall; it's deeper than a slide switch |

That gives an internal cavity of about 56 × 32 × 18 mm. With 2 mm walls the outside is about 60 × 36 × 22 mm. If that feels too thick, put the battery beside the Feather instead: the keychain gets wider but thinner.

## Printed parts (per keychain)

| File (in `stl/`) | Part | Key features |
| --- | --- | --- |
| `back_shell.stl` | Back shell | Battery pocket, rails or standoffs for the Feather, USB-C cutout, KCD11 rocker cutout, motor pocket on an inside wall, keyring lug with a 4 mm hole and at least 3 mm of wall around it |
| `lid.stl` | Front lid | OLED window and ledge, 4 button-cap holes, mic port hole, piezo grille. Print face-down so the front comes out smooth. |
| `button_cap.stl` (×4) | Button caps | Small flanged plungers that press the tactile switches; the flange stops them falling out |
| `perf_bracket.stl` (optional) | Perfboard bracket | Holds the perfboard at the right height so the buttons line up with the lid |
| `tolerance_test.stl` | Test coupon | USB-C cutout, one button hole + cap, one screw boss. Print this first. |

## Print and close

- **Closure:** M2 screws into heat-set inserts survive being opened over and over during debugging better than snap fits.
- **Material:** PLA for test fits, PETG for the finished keychains (they take knocks on keys).
- **Settings:** 0.2 mm layers, 3 walls, 20–30% infill.
- **Software:** Onshape (free education plan), Fusion 360 (education licence) or Tinkercad for CAD; PrusaSlicer, Cura or Bambu Studio for slicing.

## Folders

- `cad/` — source files (or a link to the Onshape document) plus a STEP export of each part
- `stl/` — print-ready meshes, named as in the table above
