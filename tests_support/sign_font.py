"""For the tests that look for the signs of a drawing (the diameter sign of a dimension) as text in a PDF.

Qt's windowless platform, which the tests use, knows only seven font families on Windows and none of them has the diameter sign (U+2300), so the PDF
got an empty character in its place.  The real Windows platform, which the program uses, falls back on Segoe UI Symbol and the sign is text in the PDF
(both measured on Ian's laptop, 2026-12-24).  give() hands the windowless platform that same font, so the test sees what the program does."""
import os


def give():
    """-> the family that was added, or None when the platform already has a font with the sign (Linux, the real Windows platform) or the file is not there."""
    from PyQt6.QtGui import QFont, QFontDatabase, QRawFont
    if any(QRawFont.fromFont(QFont(f)).supportsCharacter(0x2300) for f in QFontDatabase.families()):
        return None
    path = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "seguisym.ttf")
    if not os.path.isfile(path):
        return None
    fid = QFontDatabase.addApplicationFont(path)
    fams = QFontDatabase.applicationFontFamilies(fid) if fid >= 0 else []
    return fams[0] if fams else None
