"""The experimental drag solver (Settings > Assembly > Assembly drag solver: "Experimental (branch by branch)").

The current solver follows the mouse with ONE least-squares step over every part that is tied to the dragged one (its cluster): the cost grows
with the whole cluster even when only the dragged part has to move.  This one works the way a person would:

  1. the dragged part (the hub) goes to the mouse first, held only by the mates it has with parts that cannot move (fixed parts, the planes);
  2. the parts tied to it are then placed outward, ring by ring (a walk along the mates, a tree with branches), each ALONE against the parts
     that are already placed.  A part whose mates still hold after its neighbour moved is left where it is and nothing beyond it is touched,
     so a free slide costs the same in a 5-part and in a 500-part assembly;
  3. every mate of every part that moved is checked.

Anything it cannot follow is handed to the current solver for that one mouse move (the poses are put back first, so the current solver starts
from where it would have started): a part that is held back by something further along the chain (a push into a face, a chain whose far end is
fixed), a mate that cannot be met part by part, a Python error.  After two such moves in a row it stops trying for a few moves (2, 4, ... 32)
so a blocked drag costs about what the current solver costs.  The end of a drag, adding or editing a mate and everything else still use the
current solver, so the final poses are always the current solver's.

Only used from AssemblyWindow.drag_move (assembly.py).  It reaches asm_model only through Assembly.fit_component, the skip set of mates
(Assembly._skip_mates, empty except inside one call here), solve() and the drag memory (_drag_last).  No Qt, no file, nothing saved.
"""
import time
import numpy as np

HOLD = 1e-4          # a mate holds when its residual is within this (the same limit the solver itself uses)
SKIP = 1e-6          # a part whose mates are all within this needs no move
SAME = 1e-9          # a pose that changed by less than this has not moved (nothing beyond it is touched)
MAX_COOL = 32        # the longest rest, in mouse moves, after repeated failures


def worst(asm, mates):
    """The largest mate residual of the list (0 for none)."""
    w = 0.0
    for m in mates:
        r = np.asarray(asm.mate_residual(m), float)
        if r.size:
            w = max(w, float(np.max(np.abs(r))))
    return w


class Plan:
    """Built once when the drag starts: the walk outward from the hub and, for each part, the mates it takes into account when it is placed
    (those whose other floating parts are all placed before it) and the mates it leaves out (those of parts that come after it)."""

    def __init__(self, asm, hub, cluster):
        self.hub = hub
        cl = set(cluster) | {hub}
        mates = [m for m in asm.active_mates() if asm.drv_ids(m) & cl]
        pos = {c["id"]: i for i, c in enumerate(asm.components)}
        nbr = {k: set() for k in cl}
        for m in mates:
            ids = asm.drv_ids(m) & cl
            for a in ids:
                nbr[a] |= ids - {a}
        self.order, seen = [hub], {hub}
        for cur in self.order:                                    # a walk outward from the hub, nearest parts first
            for o in sorted(nbr[cur] - seen, key=lambda k: pos.get(k, 0)):
                seen.add(o)
                self.order.append(o)
        self.order += [k for k in sorted(cl, key=lambda k: pos.get(k, 0)) if k not in seen]       # (never: a cluster is one piece)
        self.rank = {k: i for i, k in enumerate(self.order)}
        self.by_comp = {k: [m for m in mates if k in asm.drv_ids(m)] for k in cl}
        self.enforce, self.skip, self.later = {}, {}, {}
        for k in cl:
            self.enforce[k] = [m for m in self.by_comp[k]
                               if all(self.rank[o] < self.rank[k] for o in (asm.drv_ids(m) & cl) - {k})]
            have = {m["id"] for m in self.enforce[k]}
            self.skip[k] = frozenset(m["id"] for m in self.by_comp[k] if m["id"] not in have)
            self.later[k] = [o for o in nbr[k] if self.rank[o] > self.rank[k]]
        self.size = len(self.order)


class BranchDrag:
    """One drag with the experimental solver.  step(R, t) does one mouse move (falling back to the current solver when it has to)."""

    def __init__(self, asm, cid, cluster, grab):
        self.asm, self.cid, self.grab = asm, cid, np.asarray(grab, float)
        self.cluster = set(cluster) | {cid}
        self.plan = Plan(asm, cid, self.cluster)
        self.fails = 0
        self.cool = 0
        self.mode = "start"                      # what the last move used: "branch", "current" (fell back), "rest" (not tried), "alone"
        self.stats = {"moves": 0, "branch": 0, "fallback": 0, "rest": 0, "placed": 0, "ms_branch": 0.0, "ms_current": 0.0}

    # -------------------------------------------------------------------------------------------------- one mouse move
    def step(self, R, t):
        s = self.stats
        s["moves"] += 1
        T0 = time.perf_counter()
        if self.plan.size < 2:                   # nothing else is tied to the dragged part: the current solver does exactly this
            self.mode = "alone"
            self.current(R, t)
            s["ms_current"] += 1000 * (time.perf_counter() - T0)
            return False
        if self.cool > 0:
            self.cool -= 1
            s["rest"] += 1
            self.mode = "rest"
            self.current(R, t)
            s["ms_current"] += 1000 * (time.perf_counter() - T0)
            return False
        asm = self.asm
        snap = {k: (list(asm.comp(k)["pos"]), list(asm.comp(k)["rv"])) for k in self.cluster}
        last = dict(getattr(asm, "_drag_last", None) or {})
        try:
            ok = self.branch(R, t, snap)
        except Exception:                        # noqa: BLE001  (a MateError, or anything else: the current solver decides)
            ok = False
        finally:
            asm._skip_mates = frozenset()
        if ok:
            self.fails = 0
            s["branch"] += 1
            self.mode = "branch"
            s["ms_branch"] += 1000 * (time.perf_counter() - T0)
            return True
        for k, (p, rv) in snap.items():          # back to where this move began, with the drag memory of then
            c = asm.comp(k)
            c["pos"], c["rv"] = list(p), list(rv)
        asm._drag_last = last
        self.fails += 1
        if self.fails >= 2:
            self.cool = min(MAX_COOL, 2 ** (self.fails - 1))
        s["fallback"] += 1
        self.mode = "current"
        T1 = time.perf_counter()
        self.current(R, t)
        s["ms_branch"] += 1000 * (T1 - T0)
        s["ms_current"] += 1000 * (time.perf_counter() - T1)
        return False

    def current(self, R, t):
        """The current solver's drag step for this move."""
        self.asm.solve(drag={self.cid: (R, t)}, limit=self.cluster, grab={self.cid: self.grab})

    # -------------------------------------------------------------------------------------------------- the walk
    def branch(self, R, t, snap):
        """Hub first, then the other parts outward.  True when every mate of every part that moved holds."""
        asm, pl, s = self.asm, self.plan, self.stats
        hub = self.cid
        moved = set()

        def changed(k):
            c = asm.comp(k)
            p, rv = snap[k]
            return not (np.allclose(c["pos"], p, atol=SAME, rtol=0) and np.allclose(c["rv"], rv, atol=SAME, rtol=0))

        asm._skip_mates = pl.skip[hub]           # the hub is held by what cannot move only; the mates it has with its neighbours are theirs to meet
        if not asm.solve(drag={hub: (R, t)}, limit={hub}, grab={hub: self.grab}):
            return False
        asm._skip_mates = frozenset()
        dirty = set()
        if changed(hub):
            moved.add(hub)
            dirty.update(pl.later[hub])
        for k in pl.order[1:]:
            if k not in dirty:
                continue
            ms = pl.enforce[k]
            if not ms or worst(asm, ms) <= SKIP:           # its mates still hold: it stays, and nothing beyond it is touched
                continue
            if not asm.fit_component(asm.comp(k), ms):
                return False
            s["placed"] += 1
            if changed(k):
                moved.add(k)
                dirty.update(pl.later[k])
        check = {}
        for k in moved:
            for m in pl.by_comp[k]:
                check[m["id"]] = m
        return worst(asm, list(check.values())) <= HOLD

    def summary(self):
        s = self.stats
        if self.plan.size < 2:
            return "Experimental solver: nothing else is mated to this part, so it moved exactly as with the current solver."
        n = max(1, s["moves"])
        text = (f"Experimental solver: {s['branch']} of {s['moves']} moves branch by branch, {s['fallback']} handed to the current solver"
                + (f", {s['rest']} left to it while it kept failing" if s["rest"] else "")
                + f"; {(s['ms_branch'] + s['ms_current']) / n:.1f} ms a move on average.")
        return text
