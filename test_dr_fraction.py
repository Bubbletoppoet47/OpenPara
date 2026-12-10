"""Drawings (dev add-on drawings): the "Nearest" fractions of a dimension (DRW-11) - the maths only (no window): the fraction of an inch just below and above a length at 1/8, 1/16 and 1/32,
the exact case, reduced and unreduced text, values under an inch, the unit of the program written once (inches or millimetres, never both), the step kept between runs.
python test_dr_fraction.py"""
import faulthandler
faulthandler.dump_traceback_later(120, exit=True)
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "dev_addons", "drawings"), os.path.join(HERE, "shared"), HERE]
tmp = tempfile.mkdtemp(prefix="dr_fraction_")
os.environ["OPARA_USER_DIR"] = tmp
import dr_fraction as F

FAILS = []
MINUS = F.MINUS


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


IN = lambda mm: mm / 25.4                                         # the program in inches
MM = lambda mm: mm                                                # the program in millimetres

# ---------------------------------------------------------------------------------------------------------------------------- the text of a fraction
ok(F.frac_text(53, 16) == "3 5/16″", "53/16 = 3 5/16")
ok(F.frac_text(54, 16) == "3 3/8″", "54/16 reduces to 3 3/8")
ok(F.raw_text(54, 16) == "3 6/16", "... and the unreduced form is 3 6/16")
ok(F.raw_text(53, 16) == "", "3 5/16 has no other form")
ok(F.frac_text(11, 16) == "11/16″" and F.frac_text(12, 16) == "3/4″", "under an inch there is no whole number: 11/16, 3/4")
ok(F.raw_text(12, 16) == "12/16", "... 3/4 is 12/16 over the step")
ok(F.frac_text(48, 16) == "3″" and F.raw_text(48, 16) == "", "a whole inch is a whole number, no fraction")
ok(F.frac_text(0, 16) == "0″", "zero is 0")
ok(F.frac_text(1, 32) == "1/32″" and F.frac_text(2, 32) == "1/16″" and F.raw_text(2, 32) == "2/32", "thirty-seconds reduce too")
ok(F.frac_text(53, 16, F.INCH_PLAIN) == '3 5/16"', "the copied text uses the straight inch mark")

# ---------------------------------------------------------------------------------------------------------------------------- numbers
ok(F.fixed(85.725, 2) == "85.73", "85.725 writes 85.73 (half up on what is written)")
ok(F.fixed(-0.0001, 2) == "0.00", "no minus zero")
ok(F.signed(0.0325, 4) == "+0.0325" and F.signed(-0.03, 4) == MINUS + "0.0300" and F.signed(0.0, 4) == "0.0000", "the gap carries its sign (a real minus), none when there is none")
ok(F.trimmed(84.9, 2) == "84.9" and F.trimmed(3.34252, 4) == "3.3425" and F.trimmed(100.0, 2) == "100", "the measured length has no trailing zeros")

# ---------------------------------------------------------------------------------------------------------------------------- 84.9 mm = 3.34252 in, in inches
r8 = F.nearest(84.9, 8, IN, "in")
ok(not r8.exact and [x.label for x in r8.rows] == ["Lower", "Upper"], "84.9 mm is not on an eighth: Lower and Upper")
ok(r8.rows[0].text == "3 1/4″" and r8.rows[0].value == "3.2500" and r8.rows[0].raw == "3 2/8", "1/8: lower 3 1/4 (3.2500, 3 2/8)")
ok(r8.rows[0].gap == MINUS + "0.0925", "1/8: the lower gap is -0.0925 in")
ok(r8.rows[1].text == "3 3/8″" and r8.rows[1].value == "3.3750" and r8.rows[1].gap == "+0.0325" and r8.rows[1].raw == "", "1/8: upper 3 3/8 (3.3750, +0.0325)")
r16 = F.nearest(84.9, 16, IN, "in")
ok(r16.rows[0].text == "3 5/16″" and r16.rows[0].value == "3.3125" and r16.rows[0].gap == MINUS + "0.0300" and r16.rows[0].raw == "", "1/16: lower 3 5/16 (3.3125, -0.0300)")
ok(r16.rows[1].text == "3 3/8″" and r16.rows[1].value == "3.3750" and r16.rows[1].raw == "3 6/16" and r16.rows[1].gap == "+0.0325", "1/16: upper 3 3/8 (3.3750, 3 6/16, +0.0325)")
r32 = F.nearest(84.9, 32, IN, "in")
ok(r32.rows[0].text == "3 5/16″" and r32.rows[0].raw == "3 10/32" and r32.rows[0].gap == MINUS + "0.0300", "1/32: lower 3 5/16 (3 10/32, -0.0300)")
ok(r32.rows[1].text == "3 11/32″" and r32.rows[1].value == "3.3438" and r32.rows[1].gap == "+0.0012", "1/32: upper 3 11/32 (3.3438, +0.0012)")
ok(r16.measured == "3.3425 in" and r16.gap_head == "gap (in)", "inches: 'Measures 3.3425 in', the column says gap (in)")
ok(abs(r16.marker - (84.9 / 25.4 * 16 - 53)) < 1e-9 and 0.0 < r16.marker < 1.0, "the marker sits at its place between the two ticks")
ok(r16.labels == [(0.0, "3 5/16″"), (1.0, "3 3/8″")], "the ruler names its two ends")

# ---------------------------------------------------------------------------------------------------------------------------- the program in millimetres: one unit
m16 = F.nearest(84.9, 16, MM, "mm")
ok(m16.rows[0].text == "3 5/16″" and m16.rows[0].value == "84.14" and m16.rows[0].gap == MINUS + "0.76", "mm: lower 3 5/16 is 84.14 mm, gap -0.76")
ok(m16.rows[1].text == "3 3/8″" and m16.rows[1].value == "85.73" and m16.rows[1].raw == "3 6/16" and m16.rows[1].gap == "+0.83", "mm: upper 3 3/8 is 85.73 mm, gap +0.83")
ok(m16.gap_head == "gap (mm)" and m16.measured == "84.9 mm", "mm: 'Measures 84.9 mm', gap (mm)")
blob = " ".join([m16.measured, m16.gap_head] + [x.value + " " + x.gap for x in m16.rows])
ok(" in" not in blob and "inch" not in blob.lower(), "in millimetres no inch figure is written next to the fractions")
blob = " ".join([r16.measured, r16.gap_head] + [x.value + " " + x.gap for x in r16.rows])
ok("mm" not in blob, "in inches no millimetre figure is written")
ok(F.nearest(84.9, 16, lambda mm: mm / 1000.0, "m").gap_head == "gap (m)", "another unit (metres) is named once too")

# ---------------------------------------------------------------------------------------------------------------------------- a diameter of 19 mm
d = F.nearest(19.0, 16, IN, "in")
ok(d.rows[0].text == "11/16″" and d.rows[0].value == "0.6875" and d.rows[0].gap == MINUS + "0.0605", "diameter 19 mm: lower 11/16 (0.6875, -0.0605 in)")
ok(d.rows[1].text == "3/4″" and d.rows[1].value == "0.7500" and d.rows[1].raw == "12/16" and d.rows[1].gap == "+0.0020", "diameter 19 mm: upper 3/4 (0.7500, 12/16, +0.0020 in)")
dm = F.nearest(19.0, 16, MM, "mm")
ok(dm.rows[0].gap == MINUS + "1.54" and dm.rows[1].gap == "+0.05", "... in millimetres the gaps are -1.54 and +0.05")

# ---------------------------------------------------------------------------------------------------------------------------- exact
for mm in (88.9, 3.5 * 25.4, 88.9000000001):
    e = F.nearest(mm, 16, IN, "in")
    ok(e.exact and len(e.rows) == 1 and e.rows[0].label == "Exact", f"{mm} mm is exactly 3 1/2: one row, Exact")
e = F.nearest(88.9, 16, IN, "in")
ok(e.rows[0].text == "3 1/2″" and e.rows[0].raw == "3 8/16" and e.rows[0].value == "3.5000" and e.rows[0].gap == "0.0000", "exact: 3 1/2 (3 8/16), 3.5000, gap 0.0000")
ok(e.neighbours == "One step down is 3 7/16″, one step up is 3 9/16″.", "exact: the neighbours one step down and up are named")
ok(e.marker == 0.5 and [t for _p, t in e.labels] == ["3 7/16″", "3 1/2″", "3 9/16″"], "exact: the marker is on the middle tick of a ruler with three names")
e8 = F.nearest(88.9, 8, IN, "in")
ok(e8.exact and e8.rows[0].raw == "3 4/8" and e8.neighbours.startswith("One step down is 3 3/8"), "3 1/2 is on an eighth too")
ok(F.nearest(76.2, 16, IN, "in").rows[0].text == "3″", "76.2 mm is exactly 3 in: a whole number")
ok(not F.nearest(88.9 + 0.01, 16, IN, "in").exact, "0.01 mm off is not exact (the tolerance is far smaller)")
z = F.nearest(0.0, 16, IN, "in")
ok(z.exact and z.rows[0].text == "0″" and z.neighbours == "One step up is 1/16″.", "zero length: Exact 0, only a step up")
tiny = F.nearest(0.5, 16, IN, "in")
ok(tiny.rows[0].text == "0″" and tiny.rows[1].text == "1/16″", "under one step: lower is 0, upper 1/16")

# ---------------------------------------------------------------------------------------------------------------------------- a bad step, the step kept
try:
    F.nearest(10, 12, IN, "in")
    ok(False, "a step of 12 is refused")
except ValueError:
    ok(True, "a step of 12 is refused")
ok(F.load_step() == 16, "no preference yet: 1/16")
F.save_step(32)
ok(F.load_step() == 32, "the step is kept (32)")
F.save_step(8)
ok(F.load_step() == 8, "... and changed (8)")
with open(os.path.join(tmp, F.PREF), "w") as f:
    f.write('{"fraction_step": 7, "other": 1}')
ok(F.load_step() == 16, "a damaged value (7) is the default again")
with open(os.path.join(tmp, F.PREF), "w") as f:
    f.write("not json")
ok(F.load_step() == 16, "a file that is not JSON is the default again")
F.save_step(32)
ok(F.load_step() == 32, "... and it is written over")

print("\nALL OK" if not FAILS else f"\n{len(FAILS)} FAILED")
sys.exit(1 if FAILS else 0)
