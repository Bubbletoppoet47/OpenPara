"""
icon_set.py - the picked icon set: one style for the ribbon, the part tree and the assembly tree.

Each icon is a small drawing on a 24 x 24 grid.  The shapes carry a role in their class (b body, a accent, l line, n accent line, d dot, th pipe);
icon_kit.py dresses them in the program's look (flat blue-grey bodies, raised edge, navy outline).  Colour says what the thing is: blue = features that
add material, red = cuts, amber = reference geometry, teal = assembly structure, purple = simulation and render, grey = configurations.

qicon(key, size) -> QIcon;  by_label(button text) -> QIcon or None;  decorate_tree(tree, root_key) puts icons on tree rows that start with a glyph.
"""
from PyQt6.QtCore import QSize

PICKS = {
    'assembly': ('<path class="b" d="M12 3l9 4.5-9 4.5-9-4.5z"/><path class="l" d="M3 12l9 4.5 9-4.5M3 16.5l9 4.5 9-4.5"/>', 'asm'),
    'component': ('<path class="b" d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/><path class="l" d="M4 7.5l8 4.5 8-4.5M12 12v9"/>', 'asm'),
    'subassembly': ('<rect class="b" x="8.5" y="2.5" width="7" height="6" rx="1"/><rect class="a" x="2.5" y="15.5" width="7" height="6" rx="1"/><rect class="a" x="14.5" y="15.5" width="7" height="6" rx="1"/><path class="l" d="M12 8.5v3.5M6 15.5V12h12v3.5"/>', 'asm'),
    'plane': ('<path class="b" d="M7 5h13l-3 14H4z"/>', 'ref'),
    'origin': ('<path class="l" d="M5 19V4.5M5 19h14.5M5 4.5L3.5 7M5 4.5L6.5 7M19.5 19L17 17.5M19.5 19L17 20.5"/><circle class="a" cx="5" cy="19" r="2.2"/>', 'ref'),
    'refpoint': ('<circle class="a" cx="12" cy="12" r="3.2"/><path class="l" d="M12 3v4M12 17v4M3 12h4M17 12h4"/>', 'ref'),
    'refaxis': ('<path class="l" stroke-dasharray="3 2" d="M4 20L20 4"/><circle class="a" cx="4" cy="20" r="1.8"/><circle class="a" cx="20" cy="4" r="1.8"/>', 'ref'),
    'refgeo': ('<path class="l" stroke-dasharray="3 2" d="M4 6h16v12H4z"/><path class="n" d="M2.5 21.5l19-19"/>', 'ref'),
    'pattern': ('<rect class="b" x="2.5" y="8" width="5" height="8" rx="1"/><rect class="b" x="9.5" y="8" width="5" height="8" rx="1" style="opacity:.7"/><rect class="b" x="16.5" y="8" width="5" height="8" rx="1" style="opacity:.4"/>', 'feat'),
    'simulation': ('<path class="n" d="M2 12c2-8 4-8 6 0s4 8 6 0 4-8 6 0"/>', 'ana'),
    'render': ('<rect class="b" x="2.5" y="6.5" width="19" height="13" rx="2"/><circle class="a" cx="12" cy="13" r="3.6"/><path class="l" d="M8 6.5L9.2 4h5.6L16 6.5"/>', 'ana'),
    'mate': ('<rect class="b" x="2.5" y="8" width="12" height="8" rx="4"/><rect class="a" x="9.5" y="8" width="12" height="8" rx="4"/>', 'asm'),
    'config': ('<circle class="a" cx="5" cy="12" r="2.4"/><circle class="b" cx="19" cy="5.5" r="2.4"/><circle class="b" cx="19" cy="18.5" r="2.4"/><path class="l" d="M7.4 12h3c3 0 3-6.5 6.2-6.5M10.4 12c3 0 3 6.5 6.2 6.5"/>', 'cfg'),
    'boss_extrude': ('<path class="b" d="M9.8 3.8L20.2 3.8L20.2 14.2L9.8 14.2z"/><path class="l" d="M4 9.6L9.8 3.8"/><path class="l" d="M14.4 9.6L20.2 3.8"/><path class="l" d="M14.4 20L20.2 14.2"/><path class="l" d="M4 20L9.8 14.2"/><path class="a" d="M4 9.6L14.4 9.6L14.4 20L4 20z"/>', 'feat'),
    'boss_revolve': ('<path class="b" d="M7.5 4L5.3 4.27L3.25 5.07L1.49 6.34L0.14 8L-0.71 9.93L-1 12L-0.71 14.07L0.14 16L1.49 17.66L3.25 18.93L5.3 19.73L7.5 20z" style="opacity:.35"/><path class="b" d="M7.5 4L9.7 4.27L11.75 5.07L13.51 6.34L14.86 8L15.71 9.93L16 12L15.71 14.07L14.86 16L13.51 17.66L11.75 18.93L9.7 19.73L7.5 20z"/><path class="n" d="M7.5 1.5v21" stroke-dasharray="3 1.6"/><path class="l" d="M17.5 3.2a9 3 0 0 0-20 0" style="opacity:.0"/>', 'feat'),
    'boss_sweep': ('<path class="th" d="M6 20C19 20 20 12 12 12C4 12 5 4 19 4"/><path class="l" d="M6 20C19 20 20 12 12 12C4 12 5 4 19 4"/><circle class="a" cx="6" cy="20" r="2.7"/>', 'feat'),
    'boss_loft': ('<path class="b" d="M8 6.5L16 6.5L21 17L3 17z" style="stroke:none"/><path class="l" d="M8 6.5L3 17"/><path class="l" d="M16 6.5L21 17"/><ellipse class="b" cx="12" cy="17" rx="9" ry="4.5"/><ellipse class="a" cx="12" cy="6.5" rx="4" ry="2"/>', 'feat'),
    'cut_extrude': ('<path class="b" d="M9 3L21 3L21 15L9 15z"/><path class="l" d="M3.4 8.6L9 3"/><path class="l" d="M15.4 8.6L21 3"/><path class="l" d="M15.4 20.6L21 15"/><path class="l" d="M3.4 20.6L9 15"/><path class="b" d="M3.4 8.6L15.4 8.6L15.4 20.6L3.4 20.6z"/><circle class="a" cx="9.4" cy="14.6" r="2.8"/>', 'cut'),
    'cut_revolve': ('<rect class="b" x="4" y="4" width="16" height="16" rx="0.8"/><path class="a" d="M4 8.6a3.4 3.4 0 0 1 0 6.8z"/><path class="a" d="M20 15.4a3.4 3.4 0 0 1 0-6.8z"/><path class="n" stroke-dasharray="3 1.6" d="M12 1.5v21"/>', 'cut'),
    'cut_sweep': ('<path class="b" d="M2.5 2.5L21.5 2.5L21.5 21.5L2.5 21.5z"/><path class="th" d="M6 20C19 20 20 12 12 12C4 12 5 4 19 4"/><path class="l" d="M6 20C19 20 20 12 12 12C4 12 5 4 19 4"/><circle class="a" cx="6" cy="20" r="2.7"/>', 'cut'),
    'cut_loft': ('<path class="b" d="M2.5 3L21.5 3L21.5 21.5L2.5 21.5z"/><path class="b" d="M8 6.5L16 6.5L21 17L3 17z" style="stroke:none"/><path class="l" d="M8 6.5L3 17"/><path class="l" d="M16 6.5L21 17"/><ellipse class="b" cx="12" cy="17" rx="9" ry="4.5"/><ellipse class="a" cx="12" cy="6.5" rx="4" ry="2"/>', 'cut'),
    'tb_refgeo': ('<path class="b" d="M2.5 17L7 10.5L21.5 10.5L17 17z"/><path class="l" d="M11.83 10.5L7.33 17" style="opacity:.45"/><path class="l" d="M16.67 10.5L12.17 17" style="opacity:.45"/><path class="l" d="M4.75 13.75L19.25 13.75" style="opacity:.45"/><path class="n" d="M12 2.5v17M9.4 5.2L12 2.5l2.6 2.7"/><circle class="a" cx="12" cy="13.75" r="1.6"/>', 'ref'),
    'sketch': ('<path class="n" d="M3.5 19.5c2-6 5-8 8-5.5s5.500-4 8.500-8"/><path class="a" d="M15 3.8l5.200 5.200-7.700 7.700-5.800.6.600-5.800z" style="display:none"/><circle class="a" cx="3.5" cy="19.5" r="1.6"/><circle class="a" cx="20.5" cy="6.5" r="1.6"/>', 'feat'),
    'fillet': ('<path class="b" d="M3 4h12a6 6 0 0 1 6 6v10H3z"/><path class="n" d="M15 4a6 6 0 0 1 6 6"/>', 'feat'),
    'chamfer': ('<path class="b" d="M3 4h12l6 6v10H3z"/><path class="n" d="M15 4l6 6"/>', 'feat'),
    'mirror': ('<path class="a" d="M3 5l7 7-7 7z"/><path class="b" d="M21 5l-7 7 7 7z"/><path class="n" stroke-dasharray="2 2" d="M12 2.5v19"/>', 'feat'),
    'partgen': ('<path class="b" d="M21.02 10.21L21.02 13.79L17.74 15.83L15.83 17.74L13.79 21.02L10.21 21.02L8.17 17.74L6.26 15.83L2.98 13.79L2.98 10.21L6.26 8.17L8.17 6.26L10.21 2.98L13.79 2.98L15.83 6.26L17.74 8.17z"/><circle class="a" cx="12" cy="12" r="2.6"/>', 'feat'),
    'weld': ('<path class="b" d="M2.5 17.5h19v4h-19z"/><path class="b" d="M10 3.5h4v14h-4z"/><path class="a" d="M10 10.5c-1 1.5-1 2.500-2.200 3.500-1.200 1-2.300 1.800-3.300 3.500H10z"/><path class="a" d="M14 10.5c1 1.5 1 2.500 2.200 3.500 1.200 1 2.300 1.800 3.300 3.500H14z"/>', 'feat'),
    'imported': ('<path class="b" d="M4 12.5h16v8H4z"/><path class="n" d="M12 3v9M8.500 8.500L12 12l3.500-3.500"/>', 'feat'),
    'refplane': ('<path class="b" d="M7 5h13l-3 14H4z"/>', 'ref'),
    'equations': ('<rect class="b" x="3.5" y="3.5" width="17" height="17" rx="3"/><path class="n" d="M16.5 7.5h-8l3.5 4.5-3.5 4.5h8"/>', 'cfg'),
    'material': ('<rect class="b" x="3.5" y="3.5" width="17" height="17" rx="3"/><path class="n" d="M3.5 14.500l11-11M3.5 20.500l17-17M9.500 20.500l11-11"/>', 'cfg'),
}

# the icons of the document tabs (what kind of document a tab is): modelling blue / teal, analysis purple, data and AI magenta, tools grey
PICKS.update({
    'tab_part': ('<path class="b" d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/><path class="l" d="M4 7.5l8 4.5 8-4.5M12 12v9"/>', 'feat'),
    'tab_truss': ('<path class="b" d="M3 18L7.5 7h9L21 18z"/><path class="n" d="M7.5 7L12 18l4.5-11"/>', 'feat'),
    'tab_beam': ('<path class="b" d="M5 11l-2.500 5h5z"/><path class="b" d="M19 11l-2.500 5h5z"/><path class="l" d="M2 19h6M16 19h6M12 3v5M10 6l2 2 2-2"/>'
                 '<path class="n" stroke-width="2.200" d="M3 11h18"/>', 'ana'),
    'tab_fea': ('<path class="b" d="M3 5h18v14H3z"/><path class="n" d="M3 12h18M12 5v14M3 12l9-7M12 19l9-7"/>', 'ana'),
    'tab_cfd': ('<circle class="b" cx="9" cy="12" r="3.200"/><path class="n" d="M2 6h8c5 0 6 2 12 2M2 18h8c5 0 6-2 12-2M15 12h7"/>', 'ana'),
    'tab_study': ('<path class="l" d="M3 7h18M3 12h18M3 17h18"/><rect class="a" x="7" y="4.500" width="4" height="5"/><rect class="a" x="14" y="9.500" width="4" height="5"/>'
                  '<rect class="a" x="5" y="14.500" width="4" height="5"/>', 'ana'),
    'tab_tet': ('<path class="b" d="M11 3L2.500 17l10.500 4 8.500-6.500z"/><path class="n" d="M11 3l2 18"/>', 'ana'),
    'tab_voxel': ('<rect class="b" x="4" y="4" width="16" height="16" rx="1"/><path class="n" d="M4 12h16M12 4v16"/>', 'ana'),
    'tab_solid': ('<path class="b" d="M12 3l8 4.500v9L12 21l-8-4.500v-9z"/><path class="n" d="M4 7.500l8 4.500 8-4.500M12 12v9M4 16.500l8-4.500 8 4.500"/>', 'ana'),
    'tab_fence': ('<path class="b" d="M3 5h18v14H3z"/><path class="n" d="M12 5l9 7-9 7-9-7z"/><path class="l" d="M3 5l9 7 9-7M3 19l9-7 9 7"/>', 'feat'),
    # three links of a chain that really interlock (drawn from 3D links: at every crossing the nearer one passes over, with a gap round it), turned on the diagonal
    'tab_chain': ('<path class="l" stroke-width="2.55" d="M6.65 19.16L8.97 15.74L9.23 15.26L9.44 14.66L9.53 14.17L9.54 13.80L9.50 13.45L9.36 13.06L9.20 12.79L8.99 12.56L8.67 12.36L8.37 12.25L8.04 12.21L7.69 12.22L6.96 12.43L6.23 12.85L5.58 13.45L5.24 13.89L2.82 17.50L2.48 18.28L2.35 19.06L2.44 19.76L2.57 20.06L2.74 20.32L2.96 20.53L3.23 20.69L3.53 20.79L3.86 20.84L4.20 20.82L4.66 20.72L5.39 20.38L6.08 19.84z"/>'
                 '<path class="l" stroke-width="2.55" d="M16.02 9.72L19.62 8.10L20.23 7.67L20.77 7.11L21.10 6.65L21.35 6.17L21.53 5.68L21.64 5.09L21.64 4.63L21.55 4.21L21.38 3.84L21.07 3.50L20.67 3.27L20.20 3.16L19.76 3.18L19.21 3.32L15.52 4.96L14.81 5.44L14.27 6.00L13.74 6.84L13.46 7.64L13.40 8.40L13.55 9.06L13.71 9.34L13.92 9.57L14.16 9.75L14.53 9.90L14.93 9.95L15.29 9.93z"/>'
                 '<path class="n" stroke-width="2.55" d="M11.42 13.30L14.50 10.64L14.94 10.17L15.21 9.74L15.40 9.30L15.49 8.95L15.51 8.60L15.47 8.28L15.37 7.97L15.16 7.64L14.93 7.41L14.65 7.23L13.97 7.00L13.18 6.99L12.34 7.18L11.54 7.56L11.00 7.96L7.83 10.69L7.30 11.34L6.99 12.05L6.92 12.40L6.92 12.82L6.99 13.14L7.12 13.43L7.31 13.68L7.55 13.90L7.84 14.07L8.17 14.20L8.93 14.29L9.76 14.18L10.58 13.86z"/>'
                 '<path class="p" style="stroke:none" d="M9.59 11.33L8.93 11.01L8.27 10.87L7.55 10.88L6.85 11.03L6.18 11.30L5.53 11.69L4.89 12.22L4.33 12.85L6.46 14.50L6.87 14.07L7.32 13.75L7.82 13.57L8.13 13.60z"/>'
                 '<path class="l" stroke-width="2.55" d="M8.86 12.47L8.44 12.27L8.04 12.21L7.60 12.24L7.14 12.35L6.68 12.56L6.23 12.85L5.82 13.20L5.40 13.67"/>'
                 '<path class="p" style="stroke:none" d="M6.85 15.06L7.42 15.36L8.06 15.56L8.68 15.64L9.40 15.61L10.12 15.48L10.81 15.24L11.47 14.91L12.13 14.46L10.45 12.35L9.90 12.69L9.29 12.90L8.75 12.93L8.33 12.80L8.36 12.84z"/>'
                 '<path class="n" stroke-width="2.55" d="M7.60 13.93L7.92 14.11L8.35 14.24L8.83 14.29L9.34 14.26L9.86 14.15L10.38 13.96L10.88 13.70L11.29 13.41"/>'
                 '<path class="p" style="stroke:none" d="M14.17 8.55L14.13 8.51L14.16 8.68L14.11 8.92L13.87 9.35L13.59 9.65L12.83 10.31L14.59 12.35L15.72 11.34L16.08 10.89L16.39 10.40L16.63 9.88L16.79 9.32L16.86 8.83L16.84 8.31L16.64 7.50z"/>'
                 '<path class="n" stroke-width="2.55" d="M13.71 11.33L14.73 10.41L15.06 10.00L15.26 9.65L15.43 9.21L15.51 8.77L15.49 8.36L15.40 8.03"/>'
                 '<path class="p" style="stroke:none" d="M13.98 4.38L13.42 4.92L12.95 5.52L12.58 6.15L12.29 6.81L12.11 7.51L12.04 8.18L12.09 8.80L12.23 9.37L14.75 8.46L14.79 8.51L14.76 8.03L14.93 7.49L15.27 6.91L15.72 6.45z"/>'
                 '<path class="l" stroke-width="2.55" d="M14.85 5.42L14.49 5.75L14.14 6.18L13.84 6.65L13.61 7.14L13.46 7.64L13.40 8.12L13.42 8.58L13.50 8.91"/>', 'asm'),
    'tab_mesh': ('<path class="b" d="M3 19L8 6l8 3 5 10z"/><path class="n" d="M8 6l4 13M16 9l-4 10M3 19l13-10"/>', 'cfg'),
    'tab_annotator': ('<rect class="b" x="2.500" y="4" width="19" height="16" rx="1.500"/><rect class="n" x="7" y="8.500" width="10" height="7.500"/>'
                      '<circle class="a" cx="7" cy="8.500" r="1.300"/><circle class="a" cx="17" cy="8.500" r="1.300"/><circle class="a" cx="7" cy="16" r="1.300"/>'
                      '<circle class="a" cx="17" cy="16" r="1.300"/>', 'ai'),
    'tab_trainer': ('<path class="l" d="M5 6l7 6-7 6M12 12h8"/><circle class="a" cx="5" cy="6" r="2.300"/><circle class="a" cx="5" cy="18" r="2.300"/><circle class="a" cx="12" cy="12" r="2.300"/>'
                    '<circle class="a" cx="20" cy="12" r="2.300"/>', 'ai'),
    'tab_motor': ('<circle class="b" cx="12" cy="12" r="8"/><path class="l" d="M8.500 15.500v-7l3.500 4.500 3.500-4.500v7"/><path class="l" d="M2 12h2M20 12h2"/>', 'cfg'),
    'tab_autotune': ('<path class="l" d="M3 19h5v-5h5V9h8"/><path class="n" d="M3 11c1.500-4 3-4 4.500 0s3 4 4.500 0"/>'
                     '<circle class="a" cx="13" cy="9" r="1.700"/>', 'cfg'),
    'tab_remote': ('<rect class="b" x="2.500" y="4" width="19" height="13" rx="1.500"/><path class="l" d="M8 20.500h8M12 17v3.500"/>'
                   '<path class="a" d="M10 7.500l5.500 3.800-2.500.500-1.100 2.400z"/>', 'cfg'),
})
# the kind of a document tab (its manifest "kind"; "part" / "assembly" for the program's own) -> icon key.  A manifest may name another with "icon".
TAB_KIND = {"part": "tab_part", "assembly": "assembly", "truss": "tab_truss", "fence": "tab_fence", "chain": "tab_chain", "visualize": "render", "render": "render", "beam": "tab_beam", "fea": "tab_fea",
            "cfd": "tab_cfd", "study": "tab_study", "tet": "tab_tet", "voxel": "tab_voxel", "solid": "tab_solid", "mesh": "tab_mesh",
            "annotator": "tab_annotator", "trainer": "tab_trainer", "motor": "tab_motor", "remote": "tab_remote", "autotune": "tab_autotune"}


def for_tab(kind, key=None):
    """The 16 px icon of a document tab of this kind (or of the icon key a manifest / tab names); None when there is none."""
    return qicon(key if key in PICKS else TAB_KIND.get(kind, ""), 16)


# toolbar button text (lower case, line breaks as spaces) -> icon key
LABELS = {
    "extruded boss/base": "boss_extrude", "revolved boss/base": "boss_revolve", "swept boss/base": "boss_sweep", "lofted boss/base": "boss_loft",
    "extruded cut": "cut_extrude", "revolved cut": "cut_revolve", "swept cut": "cut_sweep", "lofted cut": "cut_loft",
    "reference geometry": "tb_refgeo", "fillet": "fillet", "chamfer": "chamfer", "mirror": "mirror", "part generator": "partgen",
    "linear pattern": "pattern", "linear component pattern": "pattern", "mirror components": "mirror", "mate": "mate", "weld": "weld",
}
# part features (the "kind" of a feature) -> icon key
FEATURE = {"sketch": "sketch", "extrude": "boss_extrude", "cut": "cut_extrude", "fillet": "fillet", "chamfer": "chamfer", "revolve": "boss_revolve",
           "revolve_cut": "cut_revolve", "partgen": "partgen", "imported": "imported", "sweep": "boss_sweep", "sweep_cut": "cut_sweep", "loft": "boss_loft",
           "loft_cut": "cut_loft", "pattern": "pattern", "mirror": "mirror", "refplane": "refplane", "refaxis": "refaxis", "refpoint": "refpoint",
           "flatten": "feat_flat_pattern", "weld": "weld"}
# the glyph a tree row used to start with -> icon key
GLYPH = {"▯": "plane", "⊹": "origin", "∿": "simulation", "◉": "render", "▣": "component", "▱": "refplane", "⁞": "refaxis", "·": "refpoint", "☷": "pattern", "⚯": "mate", "∑": "equations", "◈": "material"}


def pixmap(key, size, ratio=2):
    import icon_kit
    return icon_kit.pixmap(key, size, ratio)


def qicon(key, size=40):
    """The QIcon of a drawing (this module's, or one another module registered with the kit); None when there is none."""
    import icon_kit
    return icon_kit.qicon(key, size)


def by_label(name, size=40):
    key = LABELS.get(name.lower().replace("\n", " "))
    return qicon(key, size) if key else None


# tree icons drawn in layers: key -> the ribbon drawing it repeats (a tree key is never an rb_ one; the layers are handed to the kit when the first row needs them)
LAYERED = {"feat_flat_pattern": "rb_flat_pattern"}


def for_feature(kind):
    key = FEATURE.get(kind, "")
    if key in LAYERED:
        import icon_kit
        import icon_ribbon
        icon_kit.register_layered({key: icon_ribbon.LAYERS[LAYERED[key]]})
    return qicon(key, 16)


def decorate_tree(tree, root_key="assembly"):
    """Take the old text glyph off the start of every row and give the row its icon instead; sets a 16 px icon size."""
    tree.setIconSize(QSize(16, 16))

    def walk(it, top):
        t = it.text(0)
        key = None
        if t[:1] == "⬢" and t[1:3] == "  ":
            key = root_key
        elif t[:1] in GLYPH and t[1:3] == "  ":
            key = GLYPH[t[0]]
            if t[0] == "▱" and t.startswith("▱  Reference Geometry"):
                key = "refgeo"
        if key is not None:
            it.setText(0, t[3:])
            it.setIcon(0, qicon(key, 16))
        for i in range(it.childCount()):
            walk(it.child(i), False)

    for i in range(tree.topLevelItemCount()):
        walk(tree.topLevelItem(i), True)


def register_shapes():
    """Hand the tree / tab drawings to the icon kit (icon_kit.py), which dresses every icon in the program's look."""
    import icon_kit
    icon_kit.register(PICKS)
