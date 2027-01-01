# Design: Offset Entities panel, Text in a sketch, Convert Entities that follows the part

Asked for by Ian, Fri 2027-01-01 13:00; shape agreed 13:18; "go" 13:28 (`PRT-10`, `PRT-11`, `PRT-12`; record `33_Offset_Text_And_Convert.docx`). The pictures here are the **real window** drawn under a virtual display by the code of the commit (not your screen; the font is Liberation Sans).

## Offset Entities (`PRT-10`)

A side panel like Sketch Pattern: *Entities to offset*, *Distance*, **Reverse direction** (outward is the default), **Both sides**, **Auto closed loop** (on). Live copies, OK = one undoable edit. The copies are always held to the originals by an offset dimension: **there is no option to turn that off** (Ian, 13:18 and 13:28).

## Text (`PRT-11`)

- **Where:** Tools > Text (Part window only, inside an open sketch; not on the Sketch tab, not in Assembly).
- **What:** an object of the sketch whose letters are closed loops, so Extrude and Cut take them.
- **Panel:** Text, Font with B and I, Letter height, Letter width %, Letter spacing %; Follow a curve (Curve to follow, Auto closed loop, Outside or Inside, Bend the letters, Position along the curve); straight text has Angle and Centre X, Y.
- **On a curve:** it centres itself where the curve was clicked and can be slid anywhere round a closed curve (upside down at the bottom is allowed); `1_oval_right_outside.png` is Ian's stress test (the word on the tight right end of an oval, outside) and `2_oval_bottom_upside_down.png` the bottom.
- **Cut:** `4_text_cut.png` is a Cut of a circle with the text inside it: the disc is removed and the letters stay standing in the pocket (a letter inside a loop is a hole of it, as for any nested profile).
- **Mouse:** left-click-hold on a letter drags it (on a curve: slides it); the round handle on its stalk turns straight text about its centre.


## Convert Entities (`PRT-12`)

Every converted edge keeps a persistent-name reference and is put back where the edge projects on every rebuild; an offset held to it follows. No switch (Ian, 13:28: "this should be the default").

Where: `sketch_offset_panel.py`, `sketch_offset_ui.py`, `sketch_text.py` (letters), `sketch_text_ui.py`, `sketch_text_panel.py`, `sketch_conv.py`, with hooks in `sketch_edit.py`, `sketcher_core.py`, `sk_tools.py`, `pm_model.py`, `pm_app.py`. Limits: `PRT-13` in `planning/ISSUES.md`.
