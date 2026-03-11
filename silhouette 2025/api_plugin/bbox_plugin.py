"""
Bounding Box Plugin for Silhouette
Simple UI: enter image path, load with OpenCV, draw bounding boxes.
Uses Tkinter (bundled with Python) when PySide is not available.
No json dependency - works with Python 2.5+.
"""

from __future__ import print_function
import os
import sys
import json
import base64
import subprocess

# Qt UI
PYSIDE_AVAILABLE = False
TK_AVAILABLE = False

try:
    from PySide2.QtWidgets import (
        QDialog, QVBoxLayout, QHBoxLayout, QFormLayout,
        QLineEdit, QPushButton, QLabel, QFileDialog, QMessageBox
    )
    from PySide2.QtGui import QPixmap, QImage
    PYSIDE_AVAILABLE = True
except ImportError:
    try:
        from PySide import QtCore, QtGui
        QDialog = QtGui.QDialog
        QVBoxLayout = QtGui.QVBoxLayout
        QHBoxLayout = QtGui.QHBoxLayout
        QFormLayout = QtGui.QFormLayout
        QLineEdit = QtGui.QLineEdit
        QPushButton = QtGui.QPushButton
        QLabel = QtGui.QLabel
        QFileDialog = QtGui.QFileDialog
        QMessageBox = QtGui.QMessageBox
        QPixmap = QtGui.QPixmap
        QImage = QtGui.QImage
        PYSIDE_AVAILABLE = True
    except ImportError:
        pass

# Tkinter fallback (usually bundled with Python)
if not PYSIDE_AVAILABLE:
    try:
        import Tkinter as tk
        import tkFileDialog
        import tkMessageBox
        TK_AVAILABLE = True
    except ImportError:
        try:
            import tkinter as tk
            from tkinter import filedialog as tkFileDialog
            from tkinter import messagebox as tkMessageBox
            TK_AVAILABLE = True
        except ImportError:
            pass

# OpenCV
# Enable OpenEXR support in this process if available in the OpenCV build.
os.environ.setdefault("OPENCV_IO_ENABLE_OPENEXR", "1")
try:
    import cv2
    CV2_AVAILABLE = True
except ImportError:
    CV2_AVAILABLE = False

class BBoxDrawer(object):
    """OpenCV window for drawing bounding boxes and P/N points on an image."""
    
    def __init__(self, image_path):
        self.image_path = image_path
        self.image = None              # original-resolution image (BGR)
        self.display_base = None       # scaled-to-screen image (BGR)
        self.display_image = None      # display_base + drawn rectangles
        self.scale = 1.0               # display = original * scale
        self.boxes = []
        self.points_positive = []      # P points (green) - include in mask
        self.points_negative = []      # N points (red) - exclude from mask
        self.current_box = []
        self.drawing = False
        self.point_mode = None         # 'p' = next click adds positive, 'n' = next click adds negative
        self.window_name = "Draw - BBox: drag | P(positive): green | N(negative): red | q: done | u: undo"

    def _get_screen_size(self):
        # Best effort: Windows metrics; otherwise safe defaults.
        try:
            import ctypes
            user32 = ctypes.windll.user32
            w = int(user32.GetSystemMetrics(0))
            h = int(user32.GetSystemMetrics(1))
            if w > 0 and h > 0:
                return w, h
        except Exception:
            pass
        return 1600, 900

    def _to_orig(self, x, y):
        if self.scale <= 0:
            return int(x), int(y)
        ox = int(round(x / self.scale))
        oy = int(round(y / self.scale))
        h, w = self.image.shape[:2]
        if ox < 0:
            ox = 0
        if oy < 0:
            oy = 0
        if ox >= w:
            ox = w - 1
        if oy >= h:
            oy = h - 1
        return ox, oy

    def _to_disp(self, x, y):
        dx = int(round(x * self.scale))
        dy = int(round(y * self.scale))
        return dx, dy
        
    def _mouse_callback(self, event, x, y, flags, param):
        ox, oy = self._to_orig(x, y)
        if event == cv2.EVENT_LBUTTONDOWN:
            if self.point_mode == 'p':
                self.points_positive.append([ox, oy])
                self.point_mode = None
                self._redraw()
                return
            elif self.point_mode == 'n':
                self.points_negative.append([ox, oy])
                self.point_mode = None
                self._redraw()
                return
            self.drawing = True
            self.current_box = [(ox, oy)]
        elif event == cv2.EVENT_MOUSEMOVE:
            if self.drawing and len(self.current_box) == 1:
                self.display_image = self.display_base.copy()
                self._draw_all()
                x1, y1 = self.current_box[0]
                x2, y2 = ox, oy
                dx1, dy1 = self._to_disp(x1, y1)
                dx2, dy2 = self._to_disp(x2, y2)
                cv2.rectangle(self.display_image, (dx1, dy1), (dx2, dy2), (0, 255, 0), 2)
                cv2.imshow(self.window_name, self.display_image)
        elif event == cv2.EVENT_LBUTTONUP:
            if self.drawing and len(self.current_box) == 1:
                x1, y1 = self.current_box[0]
                x2, y2 = ox, oy
                if x1 > x2:
                    x1, x2 = x2, x1
                if y1 > y2:
                    y1, y2 = y2, y1
                if (x2 - x1) > 5 and (y2 - y1) > 5:
                    self.boxes.append(((x1, y1), (x2, y2)))
                self.current_box = []
            self.drawing = False
            self._redraw()
    
    def _draw_all(self):
        """Draw boxes, P points (green), N points (red) on display_image."""
        for (x1, y1), (x2, y2) in self.boxes:
            dx1, dy1 = self._to_disp(x1, y1)
            dx2, dy2 = self._to_disp(x2, y2)
            cv2.rectangle(self.display_image, (dx1, dy1), (dx2, dy2), (0, 255, 0), 2)
        for pt in self.points_positive:
            dx, dy = self._to_disp(pt[0], pt[1])
            cv2.circle(self.display_image, (dx, dy), 8, (0, 255, 0), 2)
            cv2.circle(self.display_image, (dx, dy), 4, (0, 255, 0), -1)
        for pt in self.points_negative:
            dx, dy = self._to_disp(pt[0], pt[1])
            cv2.circle(self.display_image, (dx, dy), 8, (0, 0, 255), 2)
            cv2.circle(self.display_image, (dx, dy), 4, (0, 0, 255), -1)

    def _redraw(self):
        self.display_image = self.display_base.copy()
        self._draw_all()
        cv2.imshow(self.window_name, self.display_image)

    def _load_exr_via_helper(self, exr_path):
        """
        Load EXR in-memory via an external helper process (system Python),
        so we never rely on OpenCV's disabled EXR codec and we don't create PNG files.
        """
        helper_dir = os.path.dirname(os.path.abspath(__file__))
        helper = os.path.join(helper_dir, "exr_preview_helper.py")
        if not os.path.exists(helper):
            return None
        # Subprocess must not inherit PYTHONHOME/PYTHONPATH (e.g. from Silhouette host), or it will load the wrong stdlib and crash (io.text_encoding).
        env = os.environ.copy()
        env.pop("PYTHONHOME", None)
        env.pop("PYTHONPATH", None)
        try:
            result = subprocess.run(
                [sys.executable, helper, exr_path],
                cwd=helper_dir,
                env=env,
                capture_output=True,
                text=True,
                timeout=60,
            )
            if result.returncode != 0:
                err = (result.stderr or "").strip() or "exr_preview_helper exit code %s" % result.returncode
                raise RuntimeError(err)
            payload = json.loads(result.stdout)
            w = int(payload["width"])
            h = int(payload["height"])
            b64 = payload["bgr_base64"]
            raw = base64.b64decode(b64.encode("ascii"))
            # Use numpy via cv2 dependency
            import numpy as np
            arr = np.frombuffer(raw, dtype=np.uint8).reshape((h, w, 3))
            return arr
        except RuntimeError:
            raise
        except Exception:
            return None
    
    def run(self):
        if not CV2_AVAILABLE:
            return []
        if self.image_path.lower().endswith(".exr"):
            self.image = self._load_exr_via_helper(self.image_path)
        else:
            try:
                self.image = cv2.imread(self.image_path, cv2.IMREAD_UNCHANGED)
            except Exception:
                return None
        if self.image is None:
            return None

        # Fit-to-screen scaling for display
        h, w = self.image.shape[:2]
        sw, sh = self._get_screen_size()
        max_w = int(sw * 0.9)
        max_h = int(sh * 0.85)
        self.scale = min(float(max_w) / float(w), float(max_h) / float(h), 1.0)
        if self.scale < 1.0:
            new_w = max(1, int(round(w * self.scale)))
            new_h = max(1, int(round(h * self.scale)))
            self.display_base = cv2.resize(self.image, (new_w, new_h), interpolation=cv2.INTER_AREA)
        else:
            self.display_base = self.image.copy()
            self.scale = 1.0

        self.display_image = self.display_base.copy()
        cv2.namedWindow(self.window_name, cv2.WINDOW_NORMAL)
        try:
            cv2.resizeWindow(self.window_name, self.display_base.shape[1], self.display_base.shape[0])
        except Exception:
            pass
        # Keep window on top so it is not hidden behind Silhouette
        try:
            cv2.setWindowProperty(self.window_name, cv2.WND_PROP_TOPMOST, 1)
        except Exception:
            pass
        cv2.setMouseCallback(self.window_name, self._mouse_callback)
        cv2.imshow(self.window_name, self.display_image)
        # Give the window time to appear before entering the loop (avoids closing immediately when launched from OFX)
        cv2.waitKey(200)

        while True:
            key = cv2.waitKey(30) & 0xFF
            if key == ord('q') or key == 27:
                break
            # User closed window with X button
            try:
                if cv2.getWindowProperty(self.window_name, cv2.WND_PROP_VISIBLE) < 0:
                    break
            except Exception:
                pass
            if key == ord('u'):
                if self.boxes:
                    self.boxes.pop()
                elif self.points_positive:
                    self.points_positive.pop()
                elif self.points_negative:
                    self.points_negative.pop()
                self._redraw()
            elif key == ord('p'):
                self.point_mode = 'p'
            elif key == ord('n'):
                self.point_mode = 'n'
        
        cv2.destroyAllWindows()
        return (self.boxes, self.points_positive, self.points_negative)


class BBoxPluginDialog(QDialog if PYSIDE_AVAILABLE else object):
    """Simple dialog: image path input and load button."""
    
    def __init__(self, parent=None):
        if PYSIDE_AVAILABLE:
            super(BBoxPluginDialog, self).__init__(parent)
        self.setWindowTitle("Bounding Box Plugin")
        self.setMinimumWidth(450)
        self._setup_ui()
    
    def _setup_ui(self):
        layout = QVBoxLayout(self)
        
        form = QFormLayout()
        
        self.image_path = QLineEdit()
        self.image_path.setPlaceholderText("C:\\path\\to\\image.exr")
        form.addRow("Image Path:", self.image_path)
        
        browse_btn = QPushButton("Browse...")
        browse_btn.clicked.connect(self._browse)
        form.addRow("", browse_btn)
        
        layout.addLayout(form)
        
        self.status_label = QLabel("Enter image path and click Load Image")
        self.status_label.setStyleSheet("color: #666;")
        layout.addWidget(self.status_label)
        
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        
        self.load_btn = QPushButton("Load Image & Draw Bounding Boxes")
        self.load_btn.setDefault(True)
        self.load_btn.clicked.connect(self._load_and_draw)
        btn_layout.addWidget(self.load_btn)
        
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.close)
        btn_layout.addWidget(close_btn)
        
        layout.addLayout(btn_layout)
    
    def _browse(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select EXR Image",
            "",
            "EXR Images (*.exr);;All Files (*)",
        )
        if path:
            self.image_path.setText(path)
    
    def _load_and_draw(self):
        path = self.image_path.text().strip()
        if not path:
            QMessageBox.warning(self, "Error", "Please enter an image path.")
            return
        
        if not os.path.exists(path):
            QMessageBox.warning(self, "Error", "File not found: " + path)
            return
        
        if not CV2_AVAILABLE:
            QMessageBox.critical(
                self, "Error",
                "OpenCV (cv2) is not installed.\n\n"
                "Install with: pip install opencv-python"
            )
            return
        
        self.status_label.setText("Drawing... Close the OpenCV window and press 'q' when done.")
        self.status_label.setStyleSheet("color: green;")
        
        drawer = BBoxDrawer(path)
        result = drawer.run()
        
        if result is None:
            QMessageBox.warning(self, "Error", "Could not load image. Check the file path and format.")
            self.status_label.setText("Failed to load image.")
            self.status_label.setStyleSheet("color: red;")
            return
        
        boxes, pts_p, pts_n = result
        msg = "Drew %d bbox(es), %d P, %d N points." % (len(boxes), len(pts_p), len(pts_n))
        self.status_label.setText("Done! " + msg)
        self.status_label.setStyleSheet("color: green;")
        
        if boxes or pts_p or pts_n:
            coords_str = ""
            for i, ((x1, y1), (x2, y2)) in enumerate(boxes):
                coords_str += "Box %d: (%d,%d) to (%d,%d)\n" % (i + 1, x1, y1, x2, y2)
            if pts_p:
                coords_str += "\nP points: %s\n" % pts_p
            if pts_n:
                coords_str += "N points: %s\n" % pts_n
            QMessageBox.information(
                self, "Bounding Boxes",
                msg + "\n\n%s\nP=positive, N=negative, u=undo" % (coords_str or "(points only)")
            )


class BBoxTkDialog(object):
    """Tkinter-based dialog when PySide is not available."""
    
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("Bounding Box Plugin")
        self.root.geometry("450x150")
        
        tk.Label(self.root, text="Image Path:").grid(row=0, column=0, sticky="w", padx=5, pady=5)
        self.path_var = tk.StringVar()
        self.path_entry = tk.Entry(self.root, textvariable=self.path_var, width=50)
        self.path_entry.grid(row=0, column=1, padx=5, pady=5)
        
        tk.Button(self.root, text="Browse...", command=self._browse).grid(row=1, column=1, sticky="w", padx=5)
        
        self.status_var = tk.StringVar(value="Enter image path and click Load")
        tk.Label(self.root, textvariable=self.status_var, fg="gray").grid(row=2, column=0, columnspan=2, padx=5, pady=5)
        
        btn_frame = tk.Frame(self.root)
        btn_frame.grid(row=3, column=0, columnspan=2, pady=10)
        tk.Button(btn_frame, text="Load Image & Draw Bounding Boxes", command=self._load_and_draw).pack(side="left", padx=5)
        tk.Button(btn_frame, text="Close", command=self.root.destroy).pack(side="left", padx=5)
    
    def _browse(self):
        path = tkFileDialog.askopenfilename(
            title="Select EXR Image",
            filetypes=[("EXR Images", "*.exr"), ("All Files", "*")],
        )
        if path:
            self.path_var.set(path)
    
    def _load_and_draw(self):
        path = self.path_var.get().strip()
        if not path:
            tkMessageBox.showerror("Error", "Please enter an image path.")
            return
        if not os.path.exists(path):
            tkMessageBox.showerror("Error", "File not found: " + path)
            return
        if not CV2_AVAILABLE:
            tkMessageBox.showerror("Error", "OpenCV (cv2) is not installed.\nInstall with: pip install opencv-python")
            return
        
        self.status_var.set("Drawing... P=positive, N=negative, q=done")
        self.root.update()
        
        drawer = BBoxDrawer(path)
        result = drawer.run()
        
        if result is None:
            tkMessageBox.showerror("Error", "Could not load image.")
            self.status_var.set("Failed to load image.")
            return
        
        boxes, pts_p, pts_n = result
        self.status_var.set("Done! %d bbox(es), %d P, %d N" % (len(boxes), len(pts_p), len(pts_n)))
        if boxes or pts_p or pts_n:
            coords_str = ""
            for i, ((x1, y1), (x2, y2)) in enumerate(boxes):
                coords_str += "Box %d: (%d,%d) to (%d,%d)\n" % (i + 1, x1, y1, x2, y2)
            if pts_p or pts_n:
                coords_str += "P: %s N: %s" % (pts_p, pts_n)
            tkMessageBox.showinfo("Bounding Boxes", coords_str or "Points only")
    
    def run(self):
        self.root.mainloop()


def show_bbox_plugin():
    """Entry point - show the bounding box plugin dialog."""
    if PYSIDE_AVAILABLE:
        dialog = BBoxPluginDialog()
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()
        return dialog
    elif TK_AVAILABLE:
        dialog = BBoxTkDialog()
        dialog.run()
        return None
    else:
        print("Error: PySide, PySide2, or Tkinter required. None found.")
        print("Trying console mode - enter image path in Script Editor and run:")
        print('  run_bbox_console(r"C:\\path\\to\\image.jpg")')
        return None


def run_bbox_console(image_path):
    """Run bounding box drawing with no UI - pass path directly. For Script Editor."""
    if not CV2_AVAILABLE:
        print("Error: OpenCV (cv2) not installed.")
        return
    if not os.path.exists(image_path):
        print("Error: File not found:", image_path)
        return
    drawer = BBoxDrawer(image_path)
    result = drawer.run()
    if result is not None:
        boxes, pts_p, pts_n = result
        print("Drew %d bbox(es), %d P, %d N points" % (len(boxes), len(pts_p), len(pts_n)))
        for i, ((x1, y1), (x2, y2)) in enumerate(boxes):
            print("  Box %d: (%d,%d) to (%d,%d)" % (i + 1, x1, y1, x2, y2))


if __name__ == "__main__":
    show_bbox_plugin()
