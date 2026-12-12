# Trainer: "insufficient LiDAR support" (TRN-22)

**Status:** asked for by Ian on Fri 2026-12-11 (20:37). Reading confirmed by him at 20:42 ("Just say, quote, insufficient LiDAR support, unquote. That's pretty general. Otherwise, go for it. Test locally for speed, and then go ahead and push to dev"). Built and tested on made-up recordings on a CPU; never run on Ian's recordings or on a GPU (see **TRN-23**).

## What Ian saw, and why it happens

The LiDAR network gave a distance for a far building that had no LiDAR dots on it. The loss of the distance answer exists **only at cells that hold a dot**; a cell with no dot was never asked anything, so the network extrapolates there from what the picture looks like. The held-out score is also only at dots, so those guesses were never scored either. (TRN-9's trust weights only change how hard a cell with dots pulls; they never touched empty cells.)

## What Ian decided

1. Where a cell has no data, or very sparse data, the network should say **"insufficient LiDAR support"** instead of a distance. Not "far", not "nothing is there": it is outside what the network can predict. The words are the ones he chose, and they cover **any** reason (beyond the range, dots too sparse, the corner of the lens, glass, a dark surface).
2. Such cells are drawn **black**.
3. Test locally for speed, then push to `dev`.

## What was built

A second answer next to the distance: for every cell, **the chance that LiDAR dots lie close enough around it for a distance there to mean something**. A cell below the threshold (0.5) is blank.

| Part | How |
|---|---|
| The network | One more 1 x 1 layer (`sup`) on the same features as the distance head, so it works with both heads (distance ranges and one number) and the distances do not depend on it. A model file made before this has no such layer and loads as before. |
| The answer key | Made from the picture's own dots, after the mirror and the shift: **supported** = a dot within `r1` = 1 cell (the dot's own cell or one of the eight around it); **empty** = no dot within `r2` cells; the cells in between (gaps between dots) are **not asked at all**. An empty cell is not "far": a gap in a sparse fill is not a far building, which is why the in-between ring exists. |
| `r2` | Set from the training frames, like the TRN-9 weights: the gap (in cells) from a dot to the nearest other dot that 95 % of the dots stay within, plus 2, held between 3 and 12. A sparser rig gets a wider empty patch. Printed in the log. |
| The loss | Cross-entropy at the labelled cells, the supported cells and the empty cells **counting half each** (so a picture that is mostly sky does not teach "always blank"), times 0.5, added to the distance loss. The distance loss, the weights, the held-out score and the choice of the best epoch are unchanged. |
| The setting | A tick box on the Trainer's Model page, **Say "insufficient LiDAR support" where it cannot tell**, on by default. Unticked, the network answers a distance everywhere, as every run did before. Also a Parametric Study input. |
| The model file | The header keeps `support: {r1, r2, threshold}` (null when off). A Trainer that does not know the key cannot read the file (its network lacks the layer). |
| Showing it | `lidar_predict.py` writes the chances next to each map (`<n>_support.npy`, float16); the viewer, the examples sheet and Model testing blank the cells below the threshold (NaN). The heat map draws them **black** with the legend "insufficient LiDAR support" (not the navy of "far", not the grey of "no data"). The readout says it under the pointer. |
| Model testing | A dot in a blank cell is **not answered**: it is not an error, it is counted (the dot test's line, the CSV and the report's findings say how many). A box whose middle is all blank has no distance. The error is worked out at the dots that were answered. |
| Scores in a run | The share of held-out dots in blank cells, the error at the dots that **were** answered (next to the error at all dots, which is the run's own score), the share of **empty** cells left blank (the higher the better) and of **supported** cells left blank (the lower the better). They are in the log, the diagnostic, the model file, `result.json`, the sweep's `runs.csv` and its outputs. |

## What it cannot do (and the caution)

* **Blanking more can lower the error.** A network that blanks everything has no error at the dots it answered. Read the share of dots left blank **with** the error at the others; the run's own score (error at all dots, blank or not) is unchanged and cannot be gamed this way.
* The label says "no dot nearby", not "far". A cell can be empty because the LiDAR missed a near dark car; the network will say "insufficient LiDAR support" there too, which is what Ian asked for.
* The threshold is fixed at 0.5 (saved in the file). It is not tuned to a target.

## Speed (the sandbox, CPU, 640 x 480 pictures, a 320 x 240 network, size n)

| | without | with |
|---|---|---|
| a training picture (load, dots, mirror) | 9.0 ms | 10.7 ms |
| setting the radii (300 frames, one thread) | none | about 1.4 s, once per run |
| a training step, batch 8 | 1904 ms | 1874 ms (no difference beyond noise) |
| scoring one held-out picture | 109 ms | 114 ms |

On made-up pictures (dots only below the horizon) the network learned to leave the sky blank (99 % of empty cells) and the ground answered (0 % of supported cells, 0 % of dots blank), with the same distance error as without.
