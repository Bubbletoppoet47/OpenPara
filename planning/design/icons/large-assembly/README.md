# Icon: Large Assembly Mode (VW-14)

Asked for by Ian, Sun 2026-12-27 22:07 ("go ahead and make the ribbon renderings along with the icon") and 22:12 ("build on the assembly icon that we have, but instead of 3 blocks we use 5"). Three arrangements of five cubes were shown at 22:13; Ian chose **C** at 22:15 ("I like option c"): two cubes, two cubes, then one, the teal one on top.

It is the chosen Assembly icon (`../block-icons/drawings/final_10_assembly.svg`, three shaded cubes, 2000 A bevel look) drawn with five cubes. Same light, same tone overlays, same outline (0.53), same colours as the palette has them (grey-blue `#cbd3e0`, paper white `#ffffff`, the assembly teal `#0e9488` on the top cube only; the first drawing used pale `#f3fbff` and logo teal `#12b5b0`, which are not palette colours, and was recoloured on 2027-01-01). The 19 Workbench block icons are not changed.

| File | What it is |
|---|---|
| `draw_large_assembly.py` | The generator. `python draw_large_assembly.py` writes `large_assembly_c.svg` here and `icon_lam.py` in the program folder. |
| `large_assembly_c.svg` | The drawing. |
| `../../../../icon_lam.py` | The same drawing as data for `icon_kit.register_layered`; the key is `large_assembly`, the ribbon label `Large Assembly\nMode` (`icon_set.LABELS`). |

`test_large_assembly_mode.py` checks that `icon_lam.py` and `large_assembly_c.svg` hold the same drawing, that it has five cubes and one teal one, and that the button shows it.
