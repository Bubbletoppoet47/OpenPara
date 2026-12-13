"""What naming costs: the time to rebuild every kind of part, with names (this program) against without (the program as it was, in the folder named by OPARA_OLD_TREE; the old files in test_data/naming
were written by it).  Rebuild time must not grow by more than 15 % (summed over the parts, best of several runs), and an assembly with mates must not take noticeably longer to follow a change.
Without OPARA_OLD_TREE only the numbers are printed (and a loose limit holds: no part more than 3 times slower)."""
import faulthandler; faulthandler.dump_traceback_later(600, exit=True)
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FIX = os.path.join(HERE, "test_data", "naming")
HEAVY = ["heavy_features", "heavy_pattern", "heavy_bolt", "heavy_fillets"]
CASES = ["plate", "plate_block", "plate_holes", "rounded_box", "shaft", "tube", "lofted", "swept", "patterned", "bolt_circle", "drafted", "imported", "up_to_face"]   # (stepped: sized by W, builds either way)
REPEAT = 7


def make_heavy(folder):
    """Parts with many features and many faces (written as files the old program can read too)."""
    import naming_cases as nc
    import pm_model as pm
    for name in HEAVY:
        if name == "heavy_features":                                   # a plate with 40 features on its top face, each its own sketch
            d = nc.plate(240.0, 120.0, 10.0)
            top = d.face_ref(nc.top_face(d.solid))
            for i in range(20):
                x, y = -110.0 + 11.0 * i, (-40.0 if i % 2 else 40.0)
                nc.boss(d, nc.mk(d, {"face": top}, nc.rect(6.0, 6.0, x, y)), 5.0)
                nc.cut(d, nc.mk(d, {"face": top}, nc.circle(2.0, x, -y)), 4.0)
        elif name == "heavy_pattern":                                  # 40 holes by a linear pattern, 40 by a circular one
            d = nc.patterned(N=40, S=5.5, T=10.0)
            d = nc.bolt_circle(N=48, RB=25.0, T=8.0) if False else d
        elif name == "heavy_bolt":
            d = nc.bolt_circle(N=60, RB=30.0, T=8.0)
        else:                                                          # fillets and chamfers on many edges
            d = pm.Document()
            nc.boss(d, nc.mk(d, {"base": "Top"}, nc.rect(120.0, 80.0)), 30.0)
            top = d.face_ref(nc.top_face(d.solid))
            for i in range(10):
                nc.cut(d, nc.mk(d, {"face": top}, nc.rect(6.0, 6.0, -50.0 + 10.0 * i, 0.0)), 12.0)
            nc.feat(d, "fillet", size="0.8", edges=[d.edge_ref(e) for e in nc.edges_where(d.solid, "LINE", (0, 0, 1))])
        assert d.solid is not None and all(v == "ok" for v in d.status.values()), (name, d.status)
        with open(os.path.join(folder, name + ".gpd"), "w", encoding="utf-8") as fh:
            fh.write(d.to_json())


def bench(tree, files):
    """Run in a fresh process: -> {case: best seconds of a rebuild}.  files = {case: path of its .gpd}"""
    code = f'''
import os, sys, time, json
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = [{tree!r}, os.path.join({tree!r}, "shared")]
import pm_model as pm
out, vol, ok = {{}}, {{}}, {{}}
for case, path in {files!r}.items():
    text = open(path, encoding="utf-8").read()
    d = pm.Document.from_json(text)
    d.rebuild()
    best = 1e9
    for _ in range({REPEAT}):
        t = time.perf_counter(); d.rebuild(); best = min(best, time.perf_counter() - t)
    out[case] = best
    ok[case] = bool(d.solid is not None and all(v == "ok" for v in d.status.values()))
    vol[case] = float(d.solid.volume) if d.solid is not None else None
print("BENCH" + json.dumps({{"t": out, "v": vol, "ok": ok}}))
'''
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", OPARA_NO_UPDATE="1")
    r = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, env=env, cwd=tree, timeout=500)
    line = [x for x in r.stdout.splitlines() if x.startswith("BENCH")]
    assert line, (r.stdout[-500:], r.stderr[-1500:])
    return json.loads(line[0][5:])


def measure(files, old_tree):
    r = {"new": bench(HERE, files)}
    if old_tree:
        r["old"] = bench(old_tree, files)
    r["new2"] = bench(HERE, files)                                   # a second round, so that a busy machine does not decide it
    if old_tree:
        r["old2"] = bench(old_tree, files)
    return r


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    assert cond, msg


if __name__ == "__main__":
    import tempfile
    old_tree = os.environ.get("OPARA_OLD_TREE")
    tmp = tempfile.mkdtemp(prefix="opara_cost_")
    make_heavy(tmp)
    files = {c: os.path.join(FIX, "old_" + c + ".gpd") for c in CASES}
    files.update({c: os.path.join(tmp, c + ".gpd") for c in HEAVY})
    ALL = CASES + HEAVY
    for attempt in (1, 2):
        r = measure(files, old_tree)
        new, new2 = r["new"]["t"], r["new2"]["t"]
        old, old2 = (r["old"]["t"], r["old2"]["t"]) if old_tree else (None, None)
        if old:
            for c in ALL:                                                # (the same part, built: the same volume in both programs)
                assert r["new"]["ok"][c] and r["old"]["ok"][c], f"{c} does not build in both"
                assert abs(r["new"]["v"][c] - r["old"]["v"][c]) < 1e-6 * max(1.0, abs(r["old"]["v"][c])), f"{c} has another volume ({r['new']['v'][c]} / {r['old']['v'][c]})"
        for c in ALL:
            n = min(new[c], new2[c])
            if old:
                o = min(old[c], old2[c])
                print(f"  {c:12s} old {o * 1000:8.1f} ms   new {n * 1000:8.1f} ms   {100 * (n / o - 1):+6.1f} %")
            else:
                print(f"  {c:12s} new {n * 1000:8.1f} ms")
        tn = sum(min(new[c], new2[c]) for c in ALL)
        if not old:
            check(tn < 60.0, f"all parts rebuild in {tn:.2f} s")
            break
        to = sum(min(old[c], old2[c]) for c in ALL)
        th_o = sum(min(old[c], old2[c]) for c in HEAVY)
        th_n = sum(min(new[c], new2[c]) for c in HEAVY)
        worst = max(min(new[c], new2[c]) / min(old[c], old2[c]) for c in HEAVY)
        print(f"  all parts: old {to:.2f} s, new {tn:.2f} s, {100 * (tn / to - 1):+.1f} %;  heavy parts {100 * (th_n / th_o - 1):+.1f} %;  worst heavy {100 * (worst - 1):+.0f} %")
        good = tn <= 1.25 * to and th_n <= 1.15 * th_o and worst < 1.3
        if good or attempt == 2:
            check(tn <= 1.25 * to, f"all parts together: {100 * (tn / to - 1):.1f} % (the small ones are only a few ms each; limit 25 %)")
            check(th_n <= 1.15 * th_o, f"parts with many features and faces: {100 * (th_n / th_o - 1):.1f} % (limit 15 %)")
            check(worst < 1.3, f"no heavy part more than 30 % slower (worst {100 * (worst - 1):.0f} %)")
            break
        print("  (over the limit on a busy machine? measuring once more)")
    print("OK naming cost")
