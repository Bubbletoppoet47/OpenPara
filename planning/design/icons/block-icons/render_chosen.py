"""Draws one contact sheet of the chosen Workbench block icons (drawings/final_*), each at 96, 48, 24 and 16 px.

    python render_chosen.py            (from the OpenPara folder: it imports icon_kit; writes chosen-icons.png next to this file)

The fragments (*.svgfrag) use the kit's classes (a, b, p, k, l, n), so they are drawn through icon_kit with the hue named in the table below; the
raw SVGs (final_*.svg: gradients, fixed colours) are drawn by QtSvg; a block made of two or three layers is drawn layer by layer, in the order listed.
Icon 20 (Chain) is the program's own, unchanged.
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))
sys.path[:0] = [ROOT]
from PyQt6.QtCore import QByteArray, QRect, Qt
from PyQt6.QtGui import QColor, QFont, QImage, QPainter
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import QApplication

app = QApplication([])
import icon_kit

D = os.path.join(HERE, "drawings")
F, S = "frag", "svg"
# (number, name, key in the program, [(kind, file, hue)])
ICONS = [
    (1, "3D Static Structural", "tab_solid", [(F, "final_01_static_structural_3d.svgfrag", "ana")]),
    (2, "3D Thermal", "wb_thermal3d", [(F, "final_02_thermal_3d_beam.svgfrag", "ana"), (F, "final_02_thermal_3d_thermometer.svgfrag", "cut")]),
    (3, "3D Fluid Flow", "wb_fluid3d", [(F, "final_02_thermal_3d_beam.svgfrag", "ana"), (S, "final_03_fluid_3d_waves.svg", None)]),
    (4, "2D Static Structural", "tab_fea", [(S, "final_04_static_structural_2d.svg", None)]),
    (5, "2D Thermal", "wb_thermal2d", [(S, "final_05_thermal_2d_section.svg", None), (F, "final_05_thermal_2d_thermometer.svgfrag", "cut")]),
    (6, "2D Fluid Flow", "tab_cfd", [(S, "final_06_fluid_2d_section.svg", None), (S, "final_06_fluid_2d_waves.svg", None)]),
    (7, "1D Beam / Truss", "tab_beam", [(F, "final_07_beam_1d.svgfrag", "ana")]),
    (8, "Coupled Physics", "wb_coupled", [(F, "final_08_coupled_beam.svgfrag", "ana"), (S, "final_08_coupled_waves.svg", None), (F, "final_08_coupled_thermometer.svgfrag", "cut")]),
    (9, "Part", "tab_part", [(F, "final_09_part.svgfrag", "feat")]),
    (10, "Assembly", "assembly", [(S, "final_10_assembly.svg", None)]),
    (11, "2D Assembly", "wb_assembly2d", [(S, "final_11_assembly_2d.svg", None)]),
    (12, "Sheets", "wb_sheets", [(S, "final_12_sheets.svg", None)]),
    (13, "PDF Editor", "wb_pdf", [(S, "final_13_pdf_editor.svg", None)]),
    (14, "Controls", "wb_controls", [(S, "final_14_controls.svg", None)]),
    (15, "Circuits", "wb_circuits", [(S, "final_15_circuits.svg", None)]),
    (16, "Motor Control", "wb_motor", [(S, "final_16_motor.svg", None)]),
    (17, "Visualize", "wb_visualize", [(S, "final_17_visualize.svg", None)]),
    (18, "Truss Generator", "wb_truss", [(S, "final_18_truss.svg", None)]),
    (19, "Fencing Generator", "wb_fence", [(S, "final_19_fence.svg", None)]),
    (20, "Chain Generator (kept)", "tab_chain", None),
]


def layer_image(kind, fn, hue, px):
    if kind == F:
        key = "x_chosen_" + fn
        icon_kit.register({key: (open(os.path.join(D, fn), encoding="utf-8").read(), hue)}) if not icon_kit.has(key) else None
        return icon_kit.image(key, px // 2, 2) if px % 2 == 0 else icon_kit.image(key, px, 1)
    img = QImage(px, px, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    r = QSvgRenderer(QByteArray(open(os.path.join(D, fn), "rb").read()))
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    r.render(p)
    p.end()
    return img


def icon_image(item, size, ratio=2):
    num, name, key, layers = item
    px = size * ratio
    if layers is None:
        return icon_kit.image(key, size, ratio)
    out = QImage(px, px, QImage.Format.Format_ARGB32)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    for kind, fn, hue in layers:
        p.drawImage(0, 0, layer_image(kind, fn, hue, px))
    p.end()
    return out


def main():
    cols, cw, ch = 5, 250, 196
    rows = (len(ICONS) + cols - 1) // cols
    sheet = QImage(cols * cw, rows * ch, QImage.Format.Format_ARGB32)
    sheet.fill(QColor("#f4f6fa"))
    p = QPainter(sheet)
    p.setFont(QFont("DejaVu Sans", 9))
    for i, item in enumerate(ICONS):
        x, y = (i % cols) * cw, (i // cols) * ch
        for size, dx, dy in ((96, 10, 10), (48, 120, 10), (24, 120, 70), (16, 156, 74)):
            img = icon_image(item, size, 2)
            img.setDevicePixelRatio(2)
            p.drawImage(x + dx, y + dy, img)
        p.setPen(QColor("#10204d"))
        p.drawText(QRect(x + 6, y + 114, cw - 12, 20), Qt.AlignmentFlag.AlignLeft, f"{item[0]}  {item[1]}")
        p.setPen(QColor("#5e6877"))
        p.drawText(QRect(x + 6, y + 134, cw - 12, 20), Qt.AlignmentFlag.AlignLeft, item[2])
    p.end()
    out = os.path.join(HERE, "chosen-icons.png")
    sheet.save(out)
    print("written", out, sheet.width(), sheet.height())


if __name__ == "__main__":
    main()
