"""
sim_step_icons.py - the pictures of the steps in the ribbon of the analysis windows (FEA, CFD, thermal, Coupled Physics, Study), in the program's icon look (icon_kit.py,
"2000 bevel": grid of 24, body / paper / accent / ink line roles).

    icon(title, px=36) -> QIcon, or None when the program has no icon_kit or the step has no picture      KEYS  {step title, lower case: drawing name}
Drawing names are sp_<what>.  Each picture is the usual sign for its step in a drawing or in an analysis program: the part with a dimension, a hatched block (material), a drop (the fluid),
the box round a body (the flow domain), two members at a pin, two blocks held together, a triangle mesh, the hatched wall of a support, arrows on a beam, a thermometer, the play sign
(solve), contour rings (results), a clipboard with a tick (tests).
"""
try:
    import icon_kit
except ImportError:                                         # a program older than this add-on: the ribbon has no pictures
    icon_kit = None

ICONS = {
    # the part: an angle bracket with a hole, a dimension line over it
    "sp_geometry": ('<path class="b" d="M3 7.500H14.500V12H21V21H3Z"/><circle class="p" cx="8.500" cy="15.800" r="2.600"/>'
                    '<path class="n" stroke-width="1.100" d="M3 3.300H14.500M3 2V4.600M14.500 2V4.600"/>', "feat"),
    # a block hatched as a section is drawn: the material
    "sp_material": ('<rect class="b" x="3" y="4" width="18" height="16" rx="1"/>'
                    '<path class="n" stroke-width="1.300" d="M3 12L11 4M3 19L18 4M8 20L21 7M14 20L21 13"/>', "ref"),
    # a drop: the fluid
    "sp_fluid": ('<path class="a" d="M12 2.500C12 2.500 5 10.200 5 15A7 7 0 0 0 19 15C19 10.200 12 2.500 12 2.500Z"/>'
                 '<path class="p" d="M8.200 14.800A4 4 0 0 0 11 18.800L10.600 19.800A5 5 0 0 1 7.200 14.800Z"/>', "feat"),
    # the box that holds the flow round a body, the inflow on its left
    "sp_domain": ('<rect class="p" x="8" y="4.500" width="14" height="15"/><circle class="b" cx="15.500" cy="12" r="3.600"/>'
                  '<path class="n" stroke-width="1.500" d="M1.800 8.500H5.800M1.800 15.500H5.800"/><path class="a" d="M5.500 6.700L8.200 8.500L5.500 10.300ZM5.500 13.700L8.200 15.500L5.500 17.300Z"/>', "feat"),
    # two members joined at a pin
    "sp_joints": ('<rect class="b" x="2" y="13" width="14" height="4.500" rx="1"/><rect class="b" x="11.500" y="3" width="4.500" height="14.500" rx="1"/>'
                  '<circle class="a" cx="13.750" cy="15.250" r="2.700"/><circle class="k" cx="13.750" cy="15.250" r="0.800"/>', "asm"),
    # two blocks held together: the bond between them
    "sp_ties": ('<rect class="b" x="2" y="6" width="7.500" height="12"/><rect class="b" x="14.500" y="6" width="7.500" height="12"/>'
                '<path class="n" stroke-width="2" d="M9.500 10H14.500M9.500 14H14.500"/><circle class="a" cx="12" cy="12" r="1.500"/>', "asm"),
    # a patch cut into triangles
    "sp_mesh": ('<path class="p" d="M2.500 19L5 5L13 3L21.500 8L19.500 20Z"/>'
                '<path class="l" stroke-width="0.900" d="M5 5L9 12L13 3M9 12L2.500 19M9 12L16 13L21.500 8M16 13L19.500 20M9 12L12 20M16 13L12 20M13 3L16 13"/>'
                '<path class="a" d="M9 12L16 13L12 20Z"/>', "ana"),
    # a beam held in a hatched wall
    "sp_supports": ('<rect class="b" x="2" y="3" width="4.500" height="18"/><path class="l" stroke-width="1" d="M2 8.500L6.500 4M2 14L6.500 9.500M2 19.500L6.500 15"/>'
                    '<rect class="a" x="6.500" y="9.500" width="15" height="5"/>', "asm"),
    # arrows pushing on a beam
    "sp_loads": ('<rect class="b" x="2.500" y="16" width="19" height="4.500" rx="1"/><path class="n" stroke-width="1.600" d="M6.500 3V11.500M12 3V11.500M17.500 3V11.500"/>'
                 '<path class="a" d="M4 10.500L6.500 14.500L9 10.500ZM9.500 10.500L12 14.500L14.500 10.500ZM15 10.500L17.500 14.500L20 10.500Z"/>', "cut"),
    # a thermometer: what is imposed on the model besides supports and loads
    "sp_conditions": ('<rect class="p" x="9.500" y="2.500" width="5" height="12.500" rx="2.500"/><circle class="a" cx="12" cy="17.800" r="3.900"/>'
                      '<path class="n" stroke-width="2" d="M12 7V17"/><path class="l" stroke-width="0.900" d="M16.800 5H19.500M16.800 8H18.800M16.800 11H19.500"/>', "cut"),
    # the play sign: solve
    "sp_solver": ('<rect class="b" x="2.500" y="3.500" width="19" height="17" rx="2"/><path class="a" d="M9.500 7.500L17 12L9.500 16.500Z"/>', "dat"),
    # contour rings round a hole: a stress field
    "sp_results": ('<rect class="p" x="2.500" y="4" width="19" height="16" rx="1"/><ellipse class="a" cx="12" cy="12" rx="8.200" ry="6.400"/>'
                   '<ellipse class="b" cx="12" cy="12" rx="5.400" ry="4.200"/><ellipse class="p" cx="12" cy="12" rx="2.600" ry="2"/>', "ana"),
    # a clipboard with a tick: the tests and the report
    "sp_tests": ('<rect class="b" x="4.500" y="4" width="15" height="17.500" rx="1.500"/><rect class="p" x="7" y="7" width="10" height="12.500"/>'
                 '<rect class="b" x="9" y="2.500" width="6" height="3.500" rx="1"/><path class="n" stroke-width="1.800" d="M8.800 13.500L11 15.700L15.500 10.500"/>', "dat"),
    # the Study tab: sliders (inputs that change from case to case)
    "sp_inputs": ('<path class="l" stroke-width="1.200" d="M3 6.500H21M3 12H21M3 17.500H21"/><circle class="a" cx="8" cy="6.500" r="2.300"/>'
                  '<circle class="a" cx="15.500" cy="12" r="2.300"/><circle class="a" cx="10.500" cy="17.500" r="2.300"/>', "ref"),
    # a table with an arrow leaving it: what is recorded
    "sp_outputs": ('<rect class="p" x="2" y="4" width="14.500" height="15"/><path class="l" stroke-width="0.900" d="M2 9H16.500M2 14H16.500M9.200 4V19"/>'
                   '<path class="n" stroke-width="1.800" d="M16.500 11.500H20.500"/><path class="a" d="M19 8.500L23 11.500L19 14.500Z"/>', "dat"),
    # a stop sign: the cases stop when
    "sp_stop": ('<path class="a" d="M8 2.500H16L21.500 8V16L16 21.500H8L2.500 16V8Z"/><path class="p" d="M6.500 10.500H17.500V13.500H6.500Z"/>', "cut"),
    # two analyses that overlap: the coupling
    "sp_coupling": ('<circle class="b" cx="8.800" cy="12" r="6.600"/><circle class="a" cx="15.200" cy="12" r="6.600"/>', "ana"),
    # a gear: the options (flat, a slate disc with its outline and a white hole, no raised edge: ICN-5)
    "sp_options": ('<path class="a" style="stroke:none" d="M9.84 4.92L10.40 2.43L13.60 2.43L14.16 4.92L15.47 5.47L17.63 4.10L19.90 6.37L18.53 8.53L19.08 9.84L21.57 10.40L21.57 13.60L19.08 14.16L18.53 15.47L19.90 17.63L17.63 19.90L15.47 18.53L14.16 19.08L13.60 21.57L10.40 21.57L9.84 19.08L8.53 18.53L6.37 19.90L4.10 17.63L5.47 15.47L4.92 14.16L2.43 13.60L2.43 10.40L4.92 9.84L5.47 8.53L4.10 6.37L6.37 4.10L8.53 5.47Z"/><path class="l" stroke-width="1.500" stroke-linejoin="round" d="M9.84 4.92L10.40 2.43L13.60 2.43L14.16 4.92L15.47 5.47L17.63 4.10L19.90 6.37L18.53 8.53L19.08 9.84L21.57 10.40L21.57 13.60L19.08 14.16L18.53 15.47L19.90 17.63L17.63 19.90L15.47 18.53L14.16 19.08L13.60 21.57L10.40 21.57L9.84 19.08L8.53 18.53L6.37 19.90L4.10 17.63L5.47 15.47L4.92 14.16L2.43 13.60L2.43 10.40L4.92 9.84L5.47 8.53L4.10 6.37L6.37 4.10L8.53 5.47Z"/>'
                   '<circle class="p" style="stroke:none" cx="12" cy="12" r="3.200"/><circle class="l" stroke-width="1.500" cx="12" cy="12" r="3.200"/>', "cfg"),
    # a circle with a tick: the self-check (flat, a white disc and its outline without the raised edge: ICN-5)
    "sp_selfcheck": ('<circle class="p" style="stroke:none" cx="12" cy="12" r="9.500"/><circle class="l" stroke-width="1.500" cx="12" cy="12" r="9.500"/>'
                     '<path class="n" stroke-width="2.200" d="M7 12.500L10.500 16L17 8.500"/>', "dat"),
    # a report with a pulse line: the diagnostics
    "sp_diagnostics": ('<path class="p" d="M5 2.500H15L19.500 7V21.500H5Z"/><path class="b" d="M15 2.500V7H19.500Z"/>'
                       '<path class="n" stroke-width="1.500" d="M7 15H10L11.500 11.500L13.500 18L15 15H17.500"/>', "cfg"),
    # three layers on top of each other
    "sp_layers": ('<path class="a" d="M12 3L22 8L12 13L2 8Z"/><path class="n" stroke-width="1.600" d="M2 12.200L12 17.200L22 12.200M2 16.200L12 21.200L22 16.200"/>', "ana"),
    # streamlines with their particles
    "sp_tracers": ('<path class="n" stroke-width="1.600" d="M2.500 8C8 4 14 12 21 8M2.500 14C8 10 14 18 21 14M2.500 19.500C8 16 14 22 21 19.500"/>'
                   '<circle class="d" cx="4.600" cy="7" r="1.400"/><circle class="d" cx="4.600" cy="13" r="1.400"/><circle class="d" cx="4.600" cy="18.700" r="1.400"/>', "feat"),
    # a film: the animation
    "sp_animation": ('<rect class="b" x="2.500" y="5" width="19" height="14" rx="1.500"/><path class="l" stroke-width="1" d="M5.500 5V19M18.500 5V19"/>'
                     '<path class="a" d="M9.800 8.500L15 12L9.800 15.500Z"/>', "ana"),
}
KEYS = {
    "geometry": "sp_geometry", "material and analysis": "sp_material", "fluid and flow": "sp_fluid", "domain": "sp_domain", "joints": "sp_joints", "ties": "sp_ties", "mesh": "sp_mesh",
    "supports": "sp_supports", "loads": "sp_loads", "conditions": "sp_conditions", "solver": "sp_solver", "results": "sp_results", "test and diagnostics": "sp_tests",
    "inputs to vary": "sp_inputs", "outputs to record": "sp_outputs", "stop early when": "sp_stop",
    "coupling": "sp_coupling", "options": "sp_options", "solve": "sp_solver", "self-check": "sp_selfcheck", "diagnostics report": "sp_diagnostics",
    "layers": "sp_layers", "tracers": "sp_tracers", "animation and export": "sp_animation",
}
_done = False


def register():
    global _done
    if icon_kit is not None and not _done:
        icon_kit.register(ICONS)
        _done = True


def icon(title, px=36):
    """The QIcon of a step by its title (any case), or None."""
    name = KEYS.get((title or "").strip().lower())
    if icon_kit is None or name is None:
        return None
    register()
    return icon_kit.qicon(name, px)
