"""Gears with numbers that cannot make a gear: each says why in plain words and quickly (a very small helical or herringbone gear did not finish building, a pressure angle of 0 said
"float division by zero" and one of 90 an OpenCascade message)."""
import os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "addons_src", "partgen")]
import faulthandler; faulthandler.dump_traceback_later(120, exit=True)
import partgen

n_ok = 0


def ok(c, m):
    global n_ok
    assert c, m
    n_ok += 1


def build(kind, **ch):
    p = dict(partgen.defaults(kind)); p.update({k: str(v) for k, v in ch.items()})
    t0 = time.time()
    try:
        s = partgen.build(kind, partgen.numbers(kind, p, float))
        return ("ok" if s.is_valid else "invalid"), time.time() - t0
    except ValueError as ex:
        return str(ex), time.time() - t0


for kind in ("Spur gear", "Helical gear", "Herringbone gear"):
    for pa in (0, 90, 89, 40, -20):
        msg, dt = build(kind, pressure=pa)
        ok("pressure angle" in msg and "35" in msg, f"{kind}, pressure {pa}: {msg}")
    msg, dt = build(kind, pressure=20)
    ok(msg == "ok", f"{kind}: the usual 20 degrees still builds ({msg})")
    msg, dt = build(kind, size=0.001)
    ok(msg in ("the bore is as big as the root circle",) or msg.startswith("the teeth turn"), f"{kind}, module 0.001: {msg}")
    ok(dt < 5, f"{kind}, module 0.001 says so in {dt:.1f} s")
msg, dt = build("Helical gear", helix=90)
ok(msg == "the helix angle must be less than 90 degrees", msg)
msg, dt = build("Herringbone gear", size=0.005, bore=0)
ok(msg.startswith("the teeth turn") and dt < 5, f"a small gear without a bore: {msg} ({dt:.1f} s)")
msg, dt = build("Helical gear", helix=20)
ok(msg == "ok", f"an ordinary helical gear builds ({msg})")
msg, dt = build("Ring gear", pressure=0)
ok("pressure angle" in msg, f"ring gear: {msg}")
print("OK", n_ok, "checks")
