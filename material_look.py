"""
material_look.py - how a part looks in a picture: colour, metallic and roughness.  No windows here; the Part and Assembly Display tabs, the link
into Visualize and Visualize itself all use these few functions, so they agree.

  look_of(material name)      the look that goes with a material ("Stainless steel" -> shiny grey metal): {"color", "roughness", "metallic"}
  explicit(store)             what a Display store (a part's doc.display, an assembly component) sets by itself: only the keys that are set
  combine(*looks)             several partial looks laid over each other (the last one wins)
  resolve(material, *looks)   the look to draw: the material's, with what the part and then the component set laid over it
  number(v)                   a Metallic / Roughness value as it is kept: a float from 0 to 1, or None when empty or not a number

Colour is three numbers 0..1 (red, green, blue); metallic 0 = a paint or plastic, 1 = a bare metal; roughness 0 = a mirror, 1 = completely matt.
"""
LOOKS = [
    # (a word in the material's name, colour 0..1, roughness, metallic).  The first match wins.
    ("stainless", (0.72, 0.73, 0.75), 0.30, 1.0),
    ("aluminum", (0.80, 0.81, 0.82), 0.32, 1.0),
    ("titanium", (0.62, 0.62, 0.64), 0.35, 1.0),
    ("brass", (0.80, 0.65, 0.28), 0.28, 1.0),
    ("copper", (0.80, 0.45, 0.30), 0.28, 1.0),
    ("magnesium", (0.74, 0.75, 0.76), 0.40, 1.0),
    ("nickel", (0.62, 0.64, 0.66), 0.33, 1.0),
    ("cast iron", (0.36, 0.37, 0.39), 0.55, 0.9),
    ("steel", (0.60, 0.62, 0.65), 0.36, 1.0),
    ("abs", (0.85, 0.85, 0.82), 0.45, 0.0),
    ("nylon", (0.93, 0.92, 0.86), 0.50, 0.0),
    ("wood", (0.66, 0.48, 0.30), 0.70, 0.0),
    ("water", (0.55, 0.75, 0.95), 0.05, 0.0),
]
DEFAULT_LOOK = ((0.70, 0.72, 0.75), 0.45, 0.0)
KEYS = ("color", "roughness", "metallic")


def look_of(material_name):
    """The look that goes with a material name (a word of it is looked for, so "AISI 304 stainless steel" and "Stainless" both match)."""
    n = (material_name or "").lower()
    for key, col, rough, met in LOOKS:
        if key in n:
            return {"color": list(col), "roughness": rough, "metallic": met}
    col, rough, met = DEFAULT_LOOK
    return {"color": list(col), "roughness": rough, "metallic": met}


def number(v):
    """A Metallic / Roughness value: a float clamped to 0..1, or None for "not set" (None, empty, text that is not a number)."""
    if v is None or isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    if x != x:                                              # NaN
        return None
    return min(1.0, max(0.0, x))


def colour(v):
    """A colour as it is kept: [r, g, b] each 0..1, or None for "not set" (anything that is not three numbers)."""
    try:
        c = [float(x) for x in v]
    except (TypeError, ValueError):
        return None
    if len(c) != 3 or any(x != x for x in c):
        return None
    return [min(1.0, max(0.0, x)) for x in c]


def explicit(store):
    """What a Display store sets by itself: {"color", "roughness", "metallic"} with only the keys that are set (None / absent = left to the material)."""
    out = {}
    if not isinstance(store, dict):
        return out
    c = colour(store.get("color")) if store.get("color") is not None else None
    if c is not None:
        out["color"] = c
    for k in ("roughness", "metallic"):
        v = number(store.get(k))
        if v is not None:
            out[k] = v
    return out


def combine(*looks):
    """Partial looks laid over each other: later ones win, key by key."""
    out = {}
    for lk in looks:
        for k in KEYS:
            if lk and lk.get(k) is not None:
                out[k] = list(lk[k]) if k == "color" else lk[k]
    return out


def resolve(material_name, *looks):
    """The whole look to draw: the material's, then each partial look over it (first the part's own, then the assembly component's)."""
    return combine(look_of(material_name), *looks)
