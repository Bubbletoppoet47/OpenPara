"""dr_fraction.py - the "Nearest" calculator of a selected dimension (DRW-11): the fraction of an inch just below and just above what the dimension measures.

    nearest(mm, step, to_disp, unit)   a length of the model (mm) and the step (8, 16 or 32: eighths, sixteenths, thirty-seconds of an inch) -> Nearest
    load_step() / save_step(step)      the step the person chose last, kept between dimensions (and runs)
    clean_est(est) / estimate_text(mm, est, prefix)    a dimension whose value is REPLACED by an estimate keeps {"step": 8|16|32, "side": "lower"|"upper"}; the sheet then says
                                       "~" + the fraction of an inch on that side of the length ("~3 5/16″"), worked out again from the model whenever it is drawn
    clean_frac(frac) / fraction_text(mm, frac, prefix)   a dimension that is CONVERTED (DRW-15) keeps {"step": 8|16|32}; when its length is exactly on a step the sheet says that fraction
                                       with no "~" ("9/16″": nothing is estimated); when it is not (the model changed) the dimension says what it measures

No Qt in here.  Fractions are always fractions of an inch.  The numbers next to them (the value, the gap, the measured length) are written in ONE unit only: the length unit of the program
(File > Units), turned into a number by `to_disp(mm)`; the unit is named once, in the heading of the gap column and next to the measured length.  An exact fraction is one row ("Exact"),
with the neighbours one step down and up named in a line of their own.
"""
import json
import math
import os
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

MM_PER_IN = 25.4
STEPS = (8, 16, 32)
DEFAULT_STEP = 16
STEP_NAME = {8: "eighth", 16: "sixteenth", 32: "thirty-second"}
TOL_IN = 1e-9                                                       # a length this close (inches) to a step is ON it (88.9 / 25.4 = 3.5000000000000004)
INCH = "″"                                                      # shown: 3 5/16 followed by the double prime
INCH_PLAIN = '"'                                                     # copied: 3 5/16"
MINUS = "−"
DECIMALS = {"in": 4, "mm": 2, "cm": 3, "m": 5, "ft": 5}             # decimals of the value and of the gap, by the unit of the program
PREF = "drawings_prefs.json"
SIDES = ("lower", "upper")                                          # which of the two fractions around a length a replaced dimension says
TILDE = "~"                                                         # what marks an estimate on the sheet


def decimals_of(unit):
    return DECIMALS.get(unit, 4)


def fixed(x, dec):
    """x with `dec` decimals, half up on the written number (85.725 reads 85.73), the zeros kept; never '-0.00'."""
    q = Decimal(1).scaleb(-int(dec))
    t = Decimal(repr(round(float(x), 9))).quantize(q, rounding=ROUND_HALF_UP)
    s = f"{t:f}"
    return s[1:] if s.startswith("-") and not any(c in "123456789" for c in s) else s


def signed(x, dec):
    """The gap: '+0.0325', '-0.0300' (a real minus sign), '0.0000' when there is none."""
    s = fixed(x, dec)
    if not any(c in "123456789" for c in s):
        return s
    return (MINUS + s.lstrip("-")) if x < 0 else ("+" + s)


def trimmed(x, dec):
    """The measured length: the zeros left off (84.9, 3.3425)."""
    s = fixed(x, dec)
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s or "0"


def parts(n, step):
    """n steps of 1/step of an inch -> (whole inches, reduced numerator, reduced denominator, unreduced numerator); the numerator is 0 on a whole inch."""
    whole, rem = divmod(int(n), int(step))
    if rem == 0:
        return whole, 0, 1, 0
    g = math.gcd(rem, step)
    return whole, rem // g, step // g, rem


def frac_text(n, step, mark=INCH):
    """3 5/16 + mark; 11/16 + mark under an inch (no whole number); 3 + mark on a whole inch."""
    whole, rn, rd, _raw = parts(n, step)
    if rn == 0:
        return f"{whole}{mark}"
    f = f"{rn}/{rd}"
    return f"{f}{mark}" if whole == 0 else f"{whole} {f}{mark}"


def raw_text(n, step):
    """The same over the step itself, only when that is not already the reduced one: 3 6/16 for 3 3/8 ('' when there is nothing to add)."""
    whole, rn, rd, raw = parts(n, step)
    if rn == 0 or rd == step:
        return ""
    return f"{raw}/{step}" if whole == 0 else f"{whole} {raw}/{step}"


@dataclass
class Row:
    label: str                                                      # Lower / Upper / Exact
    n: int                                                          # how many steps of 1/step of an inch
    text: str                                                       # 3 5/16"  (as shown)
    plain: str                                                      # 3 5/16"  (as copied)
    raw: str                                                        # 3 6/16 when it differs from the reduced fraction, else ''
    value: str                                                      # that length in the unit of the program, with its decimals
    gap: str                                                        # signed distance to the dimension, in the unit of the program
    inches: float = 0.0
    pos: float = 0.0                                                # 0..1 along the ruler


@dataclass
class Nearest:
    step: int
    unit: str                                                       # the length unit of the program
    measured: str                                                   # '84.9 mm'  (the unit once)
    gap_head: str                                                   # 'gap (mm)'
    exact: bool
    rows: list = field(default_factory=list)                        # [Lower, Upper] or [Exact]
    marker: float = 0.5                                             # where the dimension is on the ruler, 0..1
    labels: list = field(default_factory=list)                      # [(position 0..1, text)] under the ruler
    neighbours: str = ""                                            # exact only: 'One step down is 3 7/16", one step up is 3 9/16".'
    inches: float = 0.0


def nearest(mm, step=DEFAULT_STEP, to_disp=None, unit="mm"):
    """The fractions of an inch just below and just above `mm` (a length of the model, mm).  `to_disp(mm)` writes a length in the unit of the program (without it: millimetres)."""
    step = int(step)
    if step not in STEPS:
        raise ValueError(f"the step is 8, 16 or 32, not {step}")
    conv = to_disp or (lambda v: v)
    dec = decimals_of(unit)
    x = max(0.0, float(mm)) / MM_PER_IN                              # inches
    k = x * step
    on = abs(k - round(k)) <= TOL_IN * step
    lo = int(round(k)) if on else int(math.floor(k))
    res = Nearest(step, unit, f"{trimmed(conv(mm), dec)} {unit}", f"gap ({unit})", on, inches=x)

    def row(label, n):
        inch = n / step
        gap_mm = (inch - x) * MM_PER_IN
        return Row(label, n, frac_text(n, step), frac_text(n, step, INCH_PLAIN), raw_text(n, step), fixed(conv(inch * MM_PER_IN), dec),
                   signed(0.0 if on else conv(gap_mm), dec), inch, 0.5 if on else (0.0 if label == "Lower" else 1.0))

    if on:
        res.rows = [row("Exact", lo)]
        res.marker = 0.5
        down, up = lo - 1, lo + 1
        res.labels = ([(0.0, frac_text(down, step))] if down >= 0 else []) + [(0.5, frac_text(lo, step)), (1.0, frac_text(up, step))]
        res.neighbours = (f"One step down is {frac_text(down, step)}, one step up is {frac_text(up, step)}." if down >= 0
                          else f"One step up is {frac_text(up, step)}.")
        return res
    res.rows = [row("Lower", lo), row("Upper", lo + 1)]
    res.marker = min(1.0, max(0.0, k - lo))
    res.labels = [(0.0, frac_text(lo, step)), (1.0, frac_text(lo + 1, step))]
    return res


# ---------------------------------------------------------------------------------------------------------------------------- a replaced dimension
def clean_est(est):
    """The estimate a dimension keeps as it should be: {"step": 8 | 16 | 32, "side": "lower" | "upper"}; None when `est` is not one (damaged, or nothing)."""
    if not isinstance(est, dict):
        return None
    try:
        step = int(est.get("step"))
    except (TypeError, ValueError):
        return None
    side = est.get("side")
    if step not in STEPS or side not in SIDES:
        return None
    return {"step": step, "side": side}


def estimate_text(mm, est, prefix=""):
    """What a dimension of the length `mm` (model mm) says when it is replaced by the estimate `est`: '~' + `prefix` (the diameter or radius sign) + the fraction of an inch on that
    side of it, e.g. '~3 5/16″'.  None when `est` is not an estimate, or when the length is exactly on a step (then it is true as measured and nothing is replaced)."""
    e = clean_est(est)
    if e is None:
        return None
    res = nearest(mm, e["step"])
    if res.exact:
        return None
    return TILDE + prefix + res.rows[0 if e["side"] == "lower" else 1].text


# ---------------------------------------------------------------------------------------------------------------------------- a converted dimension
CONVERT_STEP = 16                                                   # the Convert button of the Annotation ribbon: lengths that are exactly on a sixteenth of an inch (eighths, quarters ... too)


def clean_frac(frac):
    """The conversion a dimension keeps as it should be: {"step": 8 | 16 | 32}; None when `frac` is not one (damaged, or nothing)."""
    if not isinstance(frac, dict):
        return None
    try:
        step = int(frac.get("step"))
    except (TypeError, ValueError):
        return None
    return {"step": step} if step in STEPS else None


def fraction_text(mm, frac, prefix=""):
    """What a dimension of the length `mm` (model mm) says when it is converted to a fraction: `prefix` (the diameter or radius sign) + the fraction of an inch, with no "~" in front, e.g.
    '9/16″'.  None when `frac` is not a conversion, or when the length is NOT exactly on that step (it is not converted then: it says what it measures)."""
    f = clean_frac(frac)
    if f is None:
        return None
    res = nearest(mm, f["step"])
    if not res.exact:
        return None
    return prefix + res.rows[0].text


def is_exact(mm, step=CONVERT_STEP):
    """True when the length `mm` (model mm) is exactly on a step of an inch: the same test as the "Exact" row of Nearest."""
    return nearest(mm, step).exact


# ---------------------------------------------------------------------------------------------------------------------------- the step, kept
def load_step(default=DEFAULT_STEP):
    """The step chosen last (8, 16 or 32), from the preferences of the program; the default when there are none."""
    try:
        import paths
        with open(os.path.join(paths.user_dir(), PREF), encoding="utf-8") as f:
            v = int(json.load(f).get("fraction_step"))
        return v if v in STEPS else default
    except (OSError, ValueError, TypeError, AttributeError, ImportError):
        return default


def save_step(step):
    try:
        import paths
        p = os.path.join(paths.user_dir(), PREF)
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            if not isinstance(d, dict):
                d = {}
        except (OSError, ValueError):
            d = {}
        d["fraction_step"] = int(step)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(d, f)
    except (OSError, ImportError):
        pass
