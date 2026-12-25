"""fence_ext.py - plugs the Fencing Generator add-on into the program (see core/ext.py): the part kind of a wire mesh panel ("fencemesh", built from the recipe kept in the part) and the
command that starts a fence from the part or assembly on screen."""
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


def fence_from_screen(shell):
    """Add > Fencing Generator: a new fence project whose input is the part or assembly on screen (as it is now, unsaved edits included)."""
    from PyQt6.QtWidgets import QMessageBox
    src = shell.cur()
    text, name, origin = None, "Input", None
    try:
        if hasattr(src, "asm") and hasattr(src.asm, "components"):
            import json
            import os

            import asm_embed
            import asm_model as am
            a = am.Assembly.from_json(src.asm.to_json())
            base = os.path.dirname(os.path.abspath(getattr(src, "path", None) or ".")) if getattr(src, "path", None) else os.getcwd()
            asm_embed.embed_references(a, base)
            text, origin = a.to_json(), "assembly"
            name = os.path.splitext(os.path.basename(src.path))[0] if getattr(src, "path", None) else "Assembly"
            json.loads(text)
        elif getattr(src, "doc", None) is not None and hasattr(src.doc, "features"):
            import os
            text, origin = src.doc.to_json(), "part"
            name = os.path.splitext(os.path.basename(src.path))[0] if getattr(src, "path", None) else "Part"
    except Exception as ex:                                                  # noqa: BLE001
        QMessageBox.information(shell, "Fencing Generator", f"The part on screen could not be read: {ex}")
        return None
    if text is None:
        QMessageBox.information(shell, "Fencing Generator", "Show the part, assembly or truss the fence goes on first, then choose Add > Fencing Generator again.\n\n"
                                "File > New Fencing Generator starts an empty fence project.")
        return None
    t = shell.new_addon_tab("fence")
    if t is None:
        return None
    if not t.need_folder("The fence gets its own .fence folder, with a copy of its input inside."):
        return t
    t.set_source_text(text, name, origin)
    return t


def register(ext):
    ext.add_feature("fencemesh", build=build, panel=panel)
    ext.add_command("add", "Fencing Generator - a fence for this part or assembly", fence_from_screen,
                    tip="Makes a fence project (wire mesh panels) over the part or assembly on screen")
