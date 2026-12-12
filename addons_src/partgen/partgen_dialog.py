"""The Gear systems window of the Part Generator: a gear train or a planetary set, worked out together (gearsys_page.py), opened as ordinary Part
Generator parts, one tab each.  The Part Generator itself is a panel of the Part window (partgen_panel.py); this one stays a window because it is a
calculator with its own 3D preview that makes several parts at once."""
from PyQt6.QtWidgets import QDialog, QVBoxLayout


class GearSystemsDialog(QDialog):
    """doc: the part document of the window it was opened from (the tooltips and the formulas use its Globals); parent: that Part window."""

    def __init__(self, doc, parent=None):
        super().__init__(parent)
        self.doc = doc
        self.systems_done = False                      # True once "Open the parts" made the parts (the caller then closes its own empty one)
        self.setWindowTitle("Gear systems")
        self.resize(1080, 640)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        import gearsys_page
        self.systems = gearsys_page.GearSystemsPage(self)
        lay.addWidget(self.systems)

    def done(self, code):
        pl = getattr(self.systems, "plotter", None)
        if pl is not None:
            try:
                pl.close()
            except Exception:
                pass
        super().done(code)
