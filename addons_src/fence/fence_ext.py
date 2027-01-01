"""fence_ext.py - plugs the Fencing Generator add-on into the program (see core/ext.py): the part kind of a wire mesh panel ("fencemesh", built from the recipe kept in the part).  A fence
takes its input from the Workbench block wired into its Source cell, so there is no Add command for it."""
import fence_core as fc


def build(doc, f, solid):
    """The wires of a panel as solids (six-sided prisms of the area of the round wire).  The mesh itself is kept in doc.ext_out[feature id] for the read-outs."""
    from pm_model import ModelError
    try:
        comp, res, fr = fc.mesh_solid(f["recipe"], (getattr(doc, "cfg", None) or {}).get("active"))
    except fc.FenceError as ex:
        raise ModelError(str(ex))
    except (KeyError, ValueError, TypeError) as ex:
        raise ModelError(f"the wire mesh panel could not be made: {ex}")
    doc.ext_out[f["id"]] = {"kind": "fencemesh", "mesh": res, "frame": fr}
    return comp


def panel(win, form, f):
    """The panel of the feature in the Part window: what the mesh is (it is changed in the Fencing Generator window that made it)."""
    import unitctl
    from PyQt6.QtWidgets import QLabel
    out = getattr(win.doc, "ext_out", {}).get(f["id"]) or {}
    p = f.get("recipe", {}).get("params", {})
    form.addRow("Type", QLabel("Wire mesh panel (made by Fencing Generator)"))
    pat = p.get("pattern")
    size = f"mesh {p.get('mesh', '?')} mm"
    if pat in ("welded", "chain"):
        try:
            w, h = fc.W.openings(pat, float(fc.num(p.get("mesh", 25))), fc.opening(fc.numbers({**fc.defaults(), **p})))
            size = f"opening {w:.4g} x {h:.4g} mm (width x height)"
        except Exception:                                                    # noqa: BLE001
            pass
    form.addRow("Pattern", QLabel(f"{fc.CHOICE_TEXT.get(pat, pat or '?')}, {size}, wire {p.get('wire', '?')} mm"))
    s = (out.get("mesh") or {}).get("stats")
    if s:
        L, mu, _du, per_kg, _dd = unitctl.mass_units()
        form.addRow("Mesh area", QLabel(unitctl.area_text(s["area"], 5)))
        form.addRow("Wires (pieces)", QLabel(f"{s['pieces']:,}"))
        form.addRow("Mass", QLabel(f"{s['mass'] * per_kg:.4g} {mu}"))
    note = QLabel("To change the mesh, open the Fencing Generator project that made it.  The wires are six-sided prisms with the same cross-section area as the round wire, so the mass is the mesh's.")
    note.setWordWrap(True)
    form.addRow(note)


def register(ext):
    ext.add_feature("fencemesh", build=build, panel=panel)
