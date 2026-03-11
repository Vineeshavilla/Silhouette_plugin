"""
STANDALONE Bounding Box Tool - Run OUTSIDE of Silhouette
Uses your system Python. Install once: pip install opencv-python PySide2
Then run: python bbox_standalone.py
"""

import os
import sys

# Add current folder to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Check dependencies
missing = []
try:
    import cv2
except ImportError:
    missing.append("opencv-python")
try:
    from PySide2 import QtWidgets
except ImportError:
    try:
        from PySide import QtGui as QtWidgets
    except ImportError:
        missing.append("PySide2")

if missing:
    print("=" * 50)
    print("Missing packages. Run this in Command Prompt:")
    print("  pip install " + " ".join(missing))
    print("=" * 50)
    try:
        raw_input("Press Enter to exit...")
    except NameError:
        input("Press Enter to exit...")
    sys.exit(1)

# Import the plugin (uses same bbox_plugin code)
from bbox_plugin import BBoxDrawer, CV2_AVAILABLE

# Simple UI with Tkinter or PySide
try:
    from PySide2.QtWidgets import (
        QApplication, QDialog, QVBoxLayout, QFormLayout,
        QLineEdit, QPushButton, QLabel, QFileDialog, QMessageBox
    )
except ImportError:
    from PySide.QtGui import (
        QApplication, QDialog, QVBoxLayout, QFormLayout,
        QLineEdit, QPushButton, QLabel, QFileDialog, QMessageBox
    )


class BBoxDialog(QDialog):
    def __init__(self):
        super(BBoxDialog, self).__init__()
        self.setWindowTitle("Bounding Box Tool")
        self.setMinimumWidth(450)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.path_edit = QLineEdit()
        self.path_edit.setPlaceholderText("C:\\path\\to\\image.jpg")
        form.addRow("Image Path:", self.path_edit)
        browse_btn = QPushButton("Browse...")
        browse_btn.clicked.connect(self._browse)
        form.addRow("", browse_btn)
        layout.addLayout(form)
        self.status = QLabel("Enter path and click Load")
        layout.addWidget(self.status)
        load_btn = QPushButton("Load Image & Draw Bounding Boxes")
        load_btn.clicked.connect(self._load)
        layout.addWidget(load_btn)
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.close)
        layout.addWidget(close_btn)

    def _browse(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Image", "",
            "Images (*.png *.jpg *.jpeg *.bmp *.tiff);;All Files (*)"
        )
        if path:
            self.path_edit.setText(path)

    def _load(self):
        path = self.path_edit.text().strip()
        if not path:
            QMessageBox.warning(self, "Error", "Enter image path.")
            return
        if not os.path.exists(path):
            QMessageBox.warning(self, "Error", "File not found.")
            return
        if not CV2_AVAILABLE:
            QMessageBox.critical(self, "Error", "OpenCV not available.")
            return
        self.status.setText("Drawing... P=positive N=negative q=done")
        drawer = BBoxDrawer(path)
        result = drawer.run()
        if result is None:
            QMessageBox.warning(self, "Error", "Could not load image.")
        else:
            boxes, pts_p, pts_n = result
            self.status.setText("Done! %d bbox, %d P, %d N" % (len(boxes), len(pts_p), len(pts_n)))
            if boxes or pts_p or pts_n:
                msg = "\n".join("Box %d: (%d,%d) to (%d,%d)" % (i+1, x1, y1, x2, y2)
                              for i, ((x1, y1), (x2, y2)) in enumerate(boxes))
                if pts_p or pts_n:
                    msg += "\nP: %s N: %s" % (pts_p, pts_n)
                QMessageBox.information(self, "Bounding Boxes", msg or "Points only")


if __name__ == "__main__":
    app = QApplication(sys.argv)
    dialog = BBoxDialog()
    dialog.show()
    sys.exit(app.exec_())
