"""The real mate engine (asm_model.py) is as robust as the Constraint Lab's experimental one (AUD-1): the Mate Matrix (every pick type x pick type x mate type, each from
several start poses, including exactly half a turn away and 1.5 m away) has no solvable cell that fails and none that crashes, several mates together (a pin in a hole,
a chain, a redundant mate, a conflict) come out right, an angle between points is a plain MateError (it used to crash with a non-MateError), a solve that hits something
unexpected puts every part back and says so as a MateError, a position that is not a number is refused, and a solve gives the same answer twice.  No Qt."""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "dev_addons", "constraint_lab")]
from build123d import Box
import asm_model as am, lab_matrix as lm

# ---- the Mate Matrix on the real engine: nothing solvable fails, nothing crashes
r = lm.run(am)
t = lm.totals(r)
assert t["FAIL"] == 0 and t["STILL"] == 0 and t["EXC"] == 0 and t["ok"] > 1400 and t["score"] == 1.0, dict(t)
assert lm.run(am, mates=["angle"], kinds=["point", "plane"], n_starts=2)["cells"][("point", "point", "angle")] == ["ERR", "ERR"], "angle on a point: a message, not a crash"

# ---- several mates together, from every start pose
sc = lm.run_scenarios(am)
for name, outs in sc["outcomes"].items():
    assert outs == ["ok"] * len(outs), (name, outs)
assert len(sc["outcomes"]) == len(lm.SCENARIOS)


def corner():
    P = {"plate": Box(80, 80, 10), "block": Box(30, 30, 30)}
    A = am.Assembly(); A.solid_fn = lambda c: P[c["path"]]
    plate = A.add_component("plate", fixed=True); blk = A.add_component("block", pos=(100, 40, 70), fixed=False); blk["rv"] = [0.4, -0.2, 0.3]
    face = lambda s, k: lm._face(P[s], k)
    m = A.add_mate("coincident", [{"c": blk["id"], "k": "face", "r": am.face_ref(face("block", "-z"))}, {"c": plate["id"], "k": "face", "r": am.face_ref(face("plate", "+z"))}])
    return P, A, plate, blk, m


# ---- an unexpected error in the middle of a solve: every part is put back, and it is a MateError the window can show
P, A, plate, blk, m = corner()
A.prepare(m); assert A.solve() and abs(blk["pos"][2] - 20) < 1e-6
blk["pos"], blk["rv"] = [100.0, 40.0, 70.0], [0.4, -0.2, 0.3]
orig, n = am.Assembly.mate_residual, {"calls": 0}
def flaky(self, mate, poses=None):
    n["calls"] += 1
    if n["calls"] > 25:
        raise ValueError("boom")
    return orig(self, mate, poses)
am.Assembly.mate_residual = flaky
try:
    try:
        A.solve(); raise SystemExit("a Python error inside the solve must come out as a MateError")
    except am.MateError as ex:
        assert "put back" in str(ex) and "boom" in str(ex), str(ex)
finally:
    am.Assembly.mate_residual = orig
assert blk["pos"] == [100.0, 40.0, 70.0] and blk["rv"] == [0.4, -0.2, 0.3], "nothing is left half moved"

# ---- a position that is not a number is refused up front
blk["pos"][0] = float("nan")
try:
    A.solve(); raise SystemExit("a NaN pose must be refused")
except am.MateError as ex:
    assert "not a number" in str(ex)
blk["pos"][0] = 100.0


# ---- the same solve twice from the same start gives the same poses
def poses():
    P, A, plate, blk, m = corner(); A.prepare(m); A.solve(); return blk["pos"], blk["rv"]
assert poses() == poses()

print("OK asm robust")
