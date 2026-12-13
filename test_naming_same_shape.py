"""Names change no geometry.  Every part of naming_cases, at its default and at every value of every parameter (naming_cases.SWEEP, about 190 builds), is built and compared with
test_data/naming/golden_shapes.json, which was recorded with the program as it was BEFORE persistent names (volume, area, box, counts of faces, edges, points and solids, and the kind, area and
centre of every face).  A build that worked then still works and gives the same shape; the builds that did not work then (null in the file) are not allowed to be a problem now.  The builds are
spread over every core."""
import faulthandler; faulthandler.dump_traceback_later(290, exit=True)
import json
import multiprocessing as mp
import os
import sys

os.environ["QT_QPA_PLATFORM"] = "offscreen"
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE, os.path.join(HERE, "shared")]


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    assert cond, msg


import naming_cases as nc
same = nc.same_shape


if __name__ == "__main__":
    golden = json.load(open(os.path.join(HERE, "test_data", "naming", "golden_shapes.json")))
    check(set(golden) == set(nc.CASES), f"the recording has every case ({len(golden)})")
    n = max(1, min(os.cpu_count() or 1, 8))
    with mp.get_context("spawn").Pool(n) as pool:
        results = dict(pool.map(nc.case_signatures, list(nc.CASES), chunksize=1))
    total = same_n = was_none = now_ok = 0
    for name in nc.CASES:
        gold, now = golden[name], results[name]
        check(set(gold) == set(now), f"{name}: the same {len(gold)} builds as when it was recorded")
        bad = []
        for key in gold:
            total += 1
            if gold[key] is None:
                was_none += 1
                if now[key] is not None:
                    now_ok += 1
                continue
            if now[key] is None:
                bad.append(f"{key}: used to build, now it does not")
                continue
            why = same(gold[key], now[key])
            if why:
                bad.append(f"{key}: {why}")
            else:
                same_n += 1
        check(not bad, f"{name}: {len(gold)} builds give the shapes they gave before names {bad[:3]}")
    check(same_n + was_none == total, f"{same_n} of {total} builds are the same shape ({was_none} did not build before; {now_ok} of them build now)")
    print("OK naming same shape")
