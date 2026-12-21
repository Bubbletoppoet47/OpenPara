import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
R = "/home/claude/openpara"
sys.path[:0] = [R, os.path.join(R, "dev_addons/workbench")]
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QImage, QPainter, QColor, QFont
from PyQt6.QtCore import Qt, QRect
app = QApplication([])
import icon_kit, icon_set, wb_kit
print("ready", wb_kit.ready())
ITEMS = [("Sheets", "wb_sheets"), ("PDF Editor", "wb_pdf"), ("Controls", "wb_controls"), ("Circuits", "wb_circuits"), ("Motor Control", "wb_motor"), ("Visualize", "wb_visualize"),
         ("Truss Generator", "wb_truss"), ("Fencing Generator", "wb_fence"), ("Chain Generator", "wb_chain"), ("Annotator", "wb_annotator"), ("Trainer", "wb_trainer"), ("Trained models", "wb_trained_models"),
         ("Model testing", "wb_model_test"), ("Scan map", "wb_scan_map"), ("Mesh", "wb_mesh"), ("Drawing", "wb_drawing"), ("Document", "wb_document"), ("Slicer", "wb_slicer"), ("Parametric Study", "wb_params")]
cols = 5; cw, ch = 150, 150
rows = (len(ITEMS) + cols - 1) // cols
img = QImage(cw * cols, ch * rows + 10, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
p = QPainter(img); p.setFont(QFont("DejaVu Sans", 9))
for i, (nm, key) in enumerate(ITEMS):
    x, y = (i % cols) * cw, (i // cols) * ch
    p.drawPixmap(x + 27, y + 8, 96, 96, icon_kit.pixmap(key, 96, 2))
    p.drawPixmap(x + 12, y + 84, 24, 24, icon_kit.pixmap(key, 24, 2)) if False else None
    p.setPen(QColor("#10204d")); p.drawText(QRect(x, y + 108, cw, 36), Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap, "%d  %s" % (i + 12, nm))
p.end(); img.save("/tmp/wear_rec/icons/b12_remaining_now.png"); print("ok", len(ITEMS))
