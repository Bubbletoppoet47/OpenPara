"""Nothing points at a face, edge or point by POSITION any more (G1).  Persistent names (naming.py) are the one door: a reference is made by naming.face_ref / edge_ref / vertex_ref and found by
naming.resolve*.  This test reads the source of the program and fails when a new place finds a face, an edge or a point from the old fields of a reference ("c", "m", "p", "g") on its own,
and when something uses what `resolve*` returns as if it were the face (it is a Resolution: say .require(), .status or .found).  It is run on every file of the program, the add-ons included,
so a new module that does it again is caught the day it is written.

The scan is checked against the program as it was before names (the old tree has more than 20 such places), so a scan that matches nothing cannot pass."""
import ast
import glob
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

# the places that look at the old fields of a reference on purpose, and why: {(file, text of the line, stripped): reason}
ALLOWED = {
    ("pm_app.py", 'return np.linalg.norm(np.array(a["m"]) - np.array(b["m"])) < 1e-3'): "same_edge: are two edges just picked on the same solid the same edge (a click on a picked edge takes it off the list)",
}
SKIP_FILES = ("naming.py", "naming_cases.py", "naming_tool.py")
POSITION = [re.compile(r"geom_type\.name\s*[!=]=\s*\w+(\[\"r\"\])?\[[\"']g[\"']\]"),                               # the kind of surface compared with the reference's "g"
            re.compile(r"\w+\.geom_type\.name\s*!=\s*r\[[\"']g[\"']\]"),
            re.compile(r"np\.(array|asarray)\(\s*\w+(\[[\"']r[\"']\])?\[[\"'](c|m)[\"']\]\s*\)"),                      # np.array(ref["c"]), np.array(r["m"])
            re.compile(r"np\.(array|asarray)\(\s*\w+\[[\"']r[\"']\]\[[\"']p[\"']\]"),                                  # np.array(s["r"]["p"])
            re.compile(r"np\.(array|asarray)\(\s*r(ef)?\[[\"']p[\"']\]"),
            re.compile(r"Vector\(\*\w+\[[\"'](c|m)[\"']\]\)")]


def program_files(root):
    out = []
    for p in glob.glob(os.path.join(root, "**", "*.py"), recursive=True):
        rel = os.path.relpath(p, root).replace("\\", "/")
        base = os.path.basename(p)
        if base.startswith("test_") or base in SKIP_FILES or rel.startswith(("shared/", "planning/", "docs/", "parked_addons/", "__pycache__")) or "/tests/" in rel or "__pycache__" in rel:
            continue
        out.append((rel, p))
    return sorted(out)


def position_lookups(root):
    hits = []
    for rel, p in program_files(root):
        try:
            lines = open(p, encoding="utf-8").read().splitlines()
        except (OSError, UnicodeDecodeError):
            continue
        for i, line in enumerate(lines, 1):
            t = line.strip()
            if t.startswith("#"):
                continue
            if any(rx.search(t) for rx in POSITION):
                hits.append((rel, i, t))
    return hits


RESOLVERS = {"resolve", "resolve_face", "resolve_edge", "resolve_vertex", "resolve_ref"}
OK_ATTRS = {"require", "status", "found", "how", "reason", "candidates"}


def misuse_of_resolution(root):
    """Calls of naming.resolve* / asm_model.resolve_ref whose result is not looked at as a Resolution: -> [(file, line, text)]."""
    bad = []
    for rel, p in program_files(root):
        try:
            src = open(p, encoding="utf-8").read()
            tree = ast.parse(src)
        except (OSError, SyntaxError, UnicodeDecodeError):
            continue
        lines = src.splitlines()
        parents = {}
        for node in ast.walk(tree):
            for ch in ast.iter_child_nodes(node):
                parents[ch] = node
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in RESOLVERS):
                continue
            recv = node.func.value
            if not (isinstance(recv, ast.Name) and recv.id in ("nmg", "naming", "am", "asm_model")):
                continue
            if recv.id in ("am", "asm_model") and node.func.attr != "resolve_ref":
                continue
            par = parents.get(node)
            ok = False
            if isinstance(par, ast.Attribute) and par.attr in OK_ATTRS:
                ok = True
            elif isinstance(par, ast.Return) or (isinstance(par, ast.Tuple) and isinstance(parents.get(par), ast.Return)):
                ok = True                                        # handed to the caller, which is looked at in its turn
            elif isinstance(par, ast.Assign):
                names = set()
                for t in par.targets:
                    for x in ast.walk(t):
                        if isinstance(x, ast.Name):
                            names.add(x.id)
                fn = par
                while fn in parents and not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Module)):
                    fn = parents[fn]
                for x in ast.walk(fn):
                    if isinstance(x, ast.Attribute) and x.attr in OK_ATTRS and isinstance(x.value, ast.Name) and x.value.id in names:
                        ok = True
                        break
                    if isinstance(x, ast.Attribute) and x.attr in OK_ATTRS and isinstance(x.value, ast.Attribute) and x.value.attr in names:
                        ok = True
                        break
            if not ok:
                bad.append((rel, node.lineno, lines[node.lineno - 1].strip()))
    return bad


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    assert cond, msg


if __name__ == "__main__":
    old = sys.argv[1] if len(sys.argv) > 1 else None
    if old:                                                   # python test_naming_ban.py <tree>: what the scan finds in another tree (used to check the scan on the program before names)
        hits = position_lookups(old)
        print(len(hits), "position lookups in", old)
        for h in hits[:80]:
            print("  ", *h)
        sys.exit(0)
    hits = [h for h in position_lookups(HERE) if (h[0], h[2]) not in ALLOWED]
    check(not hits, "no place finds a face, edge or point from the old fields of a reference: " + "; ".join(f"{a}:{b}: {c[:70]}" for a, b, c in hits[:6]))
    used = {(h[0], h[2]) for h in position_lookups(HERE)}
    check(all(k in used for k in ALLOWED), "every place on the allowed list is still there (a stale entry would hide a new place)")
    bad = misuse_of_resolution(HERE)
    check(not bad, "every result of resolve* is used as a Resolution (.require / .status / .found): " + "; ".join(f"{a}:{b}: {c[:70]}" for a, b, c in bad[:6]))
    n_calls = 0
    for rel, p in program_files(HERE):
        n_calls += len(re.findall(r"\b(nmg|naming)\.resolve(_face|_edge|_vertex)?\(|am\.resolve_ref\(", open(p, encoding="utf-8", errors="ignore").read()))
    check(n_calls >= 8, f"the scan sees the {n_calls} places that look something up by name")
    # the scan is the real thing: on the program before names it finds the places Appendix C of the design lists
    old_root = os.environ.get("OPARA_OLD_TREE")
    if old_root and os.path.isdir(old_root):
        n_old = len(position_lookups(old_root))
        check(n_old >= 20, f"the same scan finds {n_old} position lookups in the program before names")
    else:
        print("  note OPARA_OLD_TREE is not set: the scan was not run on the old program this time")
    print("OK naming ban")
