"""
Silhouette API Plugin
A plugin that accepts parameters via UI, calls an external API, and saves results to the output directory.
Compatible with Python 2.7 (Silhouette v5.1).
"""

from __future__ import print_function
import os
import json
import sys
from datetime import datetime

try:
    from PySide2.QtWidgets import (
        QDialog, QVBoxLayout, QHBoxLayout, QFormLayout,
        QLineEdit, QPushButton, QLabel, QFileDialog,
        QTextEdit, QGroupBox, QSpinBox, QDoubleSpinBox,
        QCheckBox, QComboBox, QProgressBar, QMessageBox
    )
    from PySide2.QtCore import Qt, QThread, Signal
    from PySide2.QtGui import QFont
    PYSIDE_AVAILABLE = True
    USING_PYSIDE2 = True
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
        QTextEdit = QtGui.QTextEdit
        QGroupBox = QtGui.QGroupBox
        QSpinBox = QtGui.QSpinBox
        QDoubleSpinBox = QtGui.QDoubleSpinBox
        QCheckBox = QtGui.QCheckBox
        QComboBox = QtGui.QComboBox
        QProgressBar = QtGui.QProgressBar
        QMessageBox = QtGui.QMessageBox
        QThread = QtCore.QThread
        Signal = QtCore.Signal
        Qt = QtCore.Qt
        PYSIDE_AVAILABLE = True
        USING_PYSIDE2 = False
    except ImportError as e:
        PYSIDE_AVAILABLE = False
        USING_PYSIDE2 = False

# Try to import fx (Silhouette API) - only available when running inside Silhouette
try:
    import fx
    SILHOUETTE_AVAILABLE = True
except ImportError:
    SILHOUETTE_AVAILABLE = False
    fx = None

# HTTP requests (Python 2 vs 3)
try:
    import urllib.request as urllib_request
    import urllib.parse
    HTTP_AVAILABLE = True
    PY3 = True
except ImportError:
    try:
        import urllib2 as urllib_request
        HTTP_AVAILABLE = True
        PY3 = False
    except ImportError:
        HTTP_AVAILABLE = False
        PY3 = False

# For file I/O with encoding (Python 2)
try:
    import io
except ImportError:
    io = None


class APIWorker(QThread if PYSIDE_AVAILABLE else object):
    """Background worker for API calls to keep UI responsive."""
    if PYSIDE_AVAILABLE:
        finished = Signal(bool, str)
        progress = Signal(str)

    def __init__(self, api_url, method, params, headers, output_dir, output_filename):
        if PYSIDE_AVAILABLE:
            super(APIWorker, self).__init__()
        self.api_url = api_url
        self.method = method.upper()
        self.params = params
        self.headers = headers or {}
        self.output_dir = output_dir
        self.output_filename = output_filename

    def run(self):
        if not PYSIDE_AVAILABLE:
            return
        try:
            if self.progress:
                self.progress.emit("Calling API...")
            
            result_data = self._call_api()
            
            if self.progress:
                self.progress.emit("Saving to output directory...")
            
            output_path = self._save_result(result_data)
            
            if self.progress:
                self.progress.emit("Done!")
            
            self.finished.emit(True, output_path)
        except Exception as e:
            self.finished.emit(False, str(e))

    def _call_api(self):
        """Make the API call and return response data."""
        if not HTTP_AVAILABLE:
            raise RuntimeError("urllib not available for API calls")
        
        # Parse params as JSON if it looks like JSON
        data = None
        if self.params:
            try:
                parsed = json.loads(self.params)
                self.headers["Content-Type"] = "application/json"
                data = json.dumps(parsed)
                if PY3:
                    data = data.encode("utf-8")
            except (ValueError, TypeError):
                try:
                    is_string = isinstance(self.params, basestring)
                except NameError:
                    is_string = isinstance(self.params, str)
                data = self.params.encode("utf-8") if is_string else self.params
        
        if PY3:
            req = urllib_request.Request(
                self.api_url,
                data=data if self.method in ("POST", "PUT", "PATCH") else None,
                headers=self.headers,
                method=self.method
            )
            with urllib_request.urlopen(req, timeout=60) as response:
                return response.read().decode("utf-8", errors="replace")
        else:
            req = urllib_request.Request(
                self.api_url,
                data=data if self.method in ("POST", "PUT", "PATCH") else None,
                headers=self.headers
            )
            if self.method != "GET" and self.method != "POST":
                req.get_method = lambda: self.method
            response = urllib_request.urlopen(req, timeout=60)
            result = response.read()
            return result.decode("utf-8", "replace") if isinstance(result, str) else result

    def _save_result(self, result_data):
        """Save result to output directory."""
        if not self.output_dir:
            raise ValueError("Output directory not specified")
        
        if not os.path.exists(self.output_dir):
            os.makedirs(self.output_dir)
        
        # Generate filename if not provided
        if not self.output_filename:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            self.output_filename = "api_result_{}.json".format(timestamp)
        
        output_path = os.path.join(self.output_dir, self.output_filename)
        
        # Try to parse as JSON for pretty save
        try:
            parsed = json.loads(result_data)
            if io:
                with io.open(output_path, "w", encoding="utf-8") as f:
                    json.dump(parsed, f, indent=2, ensure_ascii=False)
            else:
                with open(output_path, "w") as f:
                    json.dump(parsed, f, indent=2, ensure_ascii=False)
        except (ValueError, TypeError):
            if io:
                with io.open(output_path, "w", encoding="utf-8") as f:
                    f.write(result_data)
            else:
                with open(output_path, "w") as f:
                    f.write(result_data)
        
        return output_path


class APIPluginDialog(QDialog if PYSIDE_AVAILABLE else object):
    """Main plugin dialog with parameter inputs and API configuration."""

    def __init__(self, parent=None):
        if PYSIDE_AVAILABLE:
            super(APIPluginDialog, self).__init__(parent)
        if not PYSIDE_AVAILABLE:
            return
        self.setWindowTitle("Silhouette API Plugin")
        self.setMinimumWidth(500)
        self.worker = None
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        
        # API Configuration
        api_group = QGroupBox("API Configuration")
        api_layout = QFormLayout()
        
        self.api_url = QLineEdit()
        self.api_url.setPlaceholderText("https://api.example.com/endpoint")
        api_layout.addRow("API URL:", self.api_url)
        
        self.method_combo = QComboBox()
        self.method_combo.addItems(["GET", "POST", "PUT", "PATCH"])
        api_layout.addRow("Method:", self.method_combo)
        
        self.params_input = QTextEdit()
        self.params_input.setPlaceholderText('{"key": "value"} or form data')
        self.params_input.setMaximumHeight(80)
        api_layout.addRow("Parameters (JSON):", self.params_input)
        
        self.headers_input = QTextEdit()
        self.headers_input.setPlaceholderText('{"Authorization": "Bearer token"}')
        self.headers_input.setMaximumHeight(60)
        api_layout.addRow("Headers (JSON):", self.headers_input)
        
        api_group.setLayout(api_layout)
        layout.addWidget(api_group)
        
        # Output Configuration
        output_group = QGroupBox("Output Configuration")
        output_layout = QFormLayout()
        
        self.output_dir = QLineEdit()
        self.output_dir.setPlaceholderText("Select output directory...")
        output_layout.addRow("Output Directory:", self.output_dir)
        
        dir_btn = QPushButton("Browse...")
        dir_btn.clicked.connect(self._browse_output_dir)
        output_layout.addRow("", dir_btn)
        
        self.output_filename = QLineEdit()
        self.output_filename.setPlaceholderText("result.json (optional - auto-generated if empty)")
        output_layout.addRow("Output Filename:", self.output_filename)
        
        output_group.setLayout(output_layout)
        layout.addWidget(output_group)
        
        # Optional: Silhouette context (if available)
        if SILHOUETTE_AVAILABLE:
            context_group = QGroupBox("Silhouette Context")
            context_layout = QFormLayout()
            self.include_frame = QCheckBox("Include current frame path in API payload")
            self.include_frame.setChecked(False)
            context_layout.addRow(self.include_frame)
            context_group.setLayout(context_layout)
            layout.addWidget(context_group)
        
        # Status
        self.status_label = QLabel("Ready")
        self.status_label.setStyleSheet("color: #666;")
        layout.addWidget(self.status_label)
        
        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        layout.addWidget(self.progress_bar)
        
        # Buttons
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        
        self.run_btn = QPushButton("Run API Call")
        self.run_btn.setDefault(True)
        self.run_btn.clicked.connect(self._run_api_call)
        btn_layout.addWidget(self.run_btn)
        
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.close)
        btn_layout.addWidget(close_btn)
        
        layout.addLayout(btn_layout)

    def _browse_output_dir(self):
        directory = QFileDialog.getExistingDirectory(self, "Select Output Directory")
        if directory:
            self.output_dir.setText(directory)

    def _get_params_with_context(self):
        """Add Silhouette context to params if requested."""
        params_text = self.params_input.toPlainText().strip()
        base_params = {}
        
        if params_text:
            try:
                base_params = json.loads(params_text)
            except (ValueError, TypeError):
                return params_text  # Return as-is if not valid JSON
        
        if SILHOUETTE_AVAILABLE and self.include_frame.isChecked():
            try:
                # Get current session/project info if available
                base_params["silhouette_context"] = {
                    "session": str(getattr(fx, "session", None)),
                    "project": str(getattr(fx, "project", None)),
                }
            except Exception:
                pass
        
        return json.dumps(base_params) if base_params else params_text

    def _run_api_call(self):
        api_url = self.api_url.text().strip()
        if not api_url:
            QMessageBox.warning(self, "Error", "Please enter an API URL.")
            return
        
        output_dir = self.output_dir.text().strip()
        if not output_dir:
            QMessageBox.warning(self, "Error", "Please select an output directory.")
            return
        
        params = self._get_params_with_context()
        headers_text = self.headers_input.toPlainText().strip()
        headers = {}
        if headers_text:
            try:
                headers = json.loads(headers_text)
            except (ValueError, TypeError):
                QMessageBox.warning(self, "Error", "Invalid JSON in Headers.")
                return
        
        self.run_btn.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 0)  # Indeterminate
        self.status_label.setText("Processing...")
        
        self.worker = APIWorker(
            api_url=api_url,
            method=self.method_combo.currentText(),
            params=params if params else None,
            headers=headers,
            output_dir=output_dir,
            output_filename=self.output_filename.text().strip() or None
        )
        self.worker.finished.connect(self._on_finished)
        self.worker.progress.connect(self._on_progress)
        self.worker.start()

    def _on_progress(self, message):
        self.status_label.setText(message)

    def _on_finished(self, success, message):
        self.run_btn.setEnabled(True)
        self.progress_bar.setVisible(False)
        
        if success:
            self.status_label.setText("Saved to: {}".format(message))
            self.status_label.setStyleSheet("color: green;")
            QMessageBox.information(self, "Success", "Result saved to:\n{}".format(message))
        else:
            self.status_label.setText("Error: {}".format(message))
            self.status_label.setStyleSheet("color: red;")
            QMessageBox.critical(self, "Error", str(message))


def show_plugin():
    """Entry point - show the API plugin dialog."""
    if not PYSIDE_AVAILABLE:
        print("Error: PySide2 or PySide required for the plugin UI.")
        return
    
    dialog = APIPluginDialog()
    dialog.show()
    dialog.raise_()
    dialog.activateWindow()
    return dialog


if __name__ == "__main__":
    # Can be run standalone for testing
    if PYSIDE_AVAILABLE:
        app = __import__("PySide2.QtWidgets", fromlist=["QApplication"]).QApplication(sys.argv) if "PySide2" in sys.modules else __import__("PySide", fromlist=["QtGui"]).QtGui.QApplication(sys.argv)
        show_plugin()
        app.exec_()
    else:
        print("PySide2 or PySide required. Run from within Silhouette for full integration.")
