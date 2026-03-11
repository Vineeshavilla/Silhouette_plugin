"""
SAM-Style Plugin for Silhouette
Full UI with API, Input, Model, Prompts, Output sections.
Run: python sam_plugin.py
"""

import os
import sys
import json
import re
import subprocess
import tempfile
import zipfile
import urllib.request
import urllib.error

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    from silhouette_api_client import SilhouetteSamuraiClient
except ImportError:
    SilhouetteSamuraiClient = None

# Check dependencies
missing = []
try:
    import cv2
except ImportError:
    missing.append("opencv-python")
try:
    from PySide2 import QtWidgets, QtCore, QtGui
except ImportError:
    try:
        from PySide import QtCore, QtGui
        QtWidgets = QtGui
    except ImportError:
        missing.append("PySide2")

if missing:
    print("Missing:", ", ".join(missing))
    print("Run: pip install opencv-python PySide2 \"numpy<2\"")
    try:
        input("Press Enter to exit...")
    except NameError:
        raw_input("Press Enter to exit...")
    sys.exit(1)

from bbox_plugin import BBoxDrawer, CV2_AVAILABLE


class GenerateWorker(QtCore.QThread):
    """Background worker: process_sequence -> poll status -> download ZIP -> extract."""
    progress = QtCore.Signal(str)
    finished_signal = QtCore.Signal(bool, str)

    def __init__(self, client, sequence_path, frame_range, prompts, use_matanyone,
                 bits, matanyone_r_erode, matanyone_r_dilate, matanyone_max_size,
                 reverse, output_dir, input_name=None):
        super(GenerateWorker, self).__init__()
        self.client = client
        self.sequence_path = sequence_path
        self.frame_range = frame_range
        self.prompts = prompts
        self.use_matanyone = use_matanyone
        self.bits = bits
        self.matanyone_r_erode = matanyone_r_erode
        self.matanyone_r_dilate = matanyone_r_dilate
        self.matanyone_max_size = matanyone_max_size
        self.reverse = reverse
        self.output_dir = output_dir
        self.input_name = input_name or "output"
        self._cancelled = False
        self._task_id = None

    def get_task_id(self):
        return self._task_id

    def cancel(self):
        self._cancelled = True

    def run(self):
        try:
            self.progress.emit("Sending sequence to API...")
            result = self.client.process_sequence(
                sequence_path=self.sequence_path,
                frame_range=self.frame_range,
                prompts=self.prompts,
                bits=self.bits,
                original_fps=24,
                target_fps=24,
                use_matanyone=self.use_matanyone,
                as_file=True,
                reverse=self.reverse,
                matanyone_r_erode=self.matanyone_r_erode,
                matanyone_r_dilate=self.matanyone_r_dilate,
                matanyone_max_size=self.matanyone_max_size,
            )
            task_id = result.get("task_id")
            if not task_id:
                self.finished_signal.emit(False, "API did not return a task_id.")
                return
            self._task_id = task_id
            self.progress.emit("Task {} started. Polling status...".format(task_id))

            # Poll status
            max_attempts = 1000
            interval = 5
            status = "unknown"
            for attempt in range(max_attempts):
                if self._cancelled:
                    try:
                        self.client.cancel_task(task_id)
                    except Exception:
                        pass
                    self.finished_signal.emit(False, "Cancelled by user.")
                    return
                try:
                    status_data = self.client.get_task_status(task_id)
                except Exception as e:
                    self.progress.emit("Status check error: {}".format(str(e)))
                    QtCore.QThread.msleep(interval * 1000)
                    continue
                status = status_data.get("status", "unknown")
                state = status_data.get("state", status_data.get("task_state", ""))
                progress = status_data.get("progress", 0)
                message = status_data.get("message", "")
                error = status_data.get("error", status_data.get("exception", ""))
                retries = status_data.get("retries", status_data.get("retry_count", ""))
                traceback_info = status_data.get("traceback", "")

                parts = ["Progress: {}%".format(int(progress))]
                if state:
                    parts.append("State: {}".format(state))
                if message:
                    parts.append(message)
                if error:
                    parts.append("Error: {}".format(error[:200] + "..." if len(str(error)) > 200 else error))
                if retries != "" and retries is not None:
                    parts.append("Retries: {}".format(retries))
                if traceback_info:
                    tb_short = str(traceback_info)[:150] + "..." if len(str(traceback_info)) > 150 else str(traceback_info)
                    parts.append("Traceback: {}".format(tb_short))
                msg = " | ".join(parts)
                self.progress.emit(msg)

                if status == "completed":
                    break
                if status == "failed":
                    err = status_data.get("error", "Unknown error")
                    self.finished_signal.emit(False, "Task failed: {}".format(err))
                    return
                if status == "cancelled":
                    self.finished_signal.emit(False, "Task was cancelled.")
                    return
                QtCore.QThread.msleep(interval * 1000)

            if status != "completed":
                self.finished_signal.emit(False, "Timeout waiting for task completion.")
                return

            self.progress.emit("Downloading output ZIP...")
            extract_dir = os.path.join(self.output_dir, "{}_outputs".format(self.input_name))
            try:
                os.makedirs(extract_dir, exist_ok=True)
            except OSError as e:
                self.finished_signal.emit(False, "Cannot create output folder: {}".format(str(e)))
                return
            zip_path = os.path.join(extract_dir, "{}_masks.zip".format(task_id))
            try:
                self.client.download_all(task_id, zip_path)
            except Exception as e:
                self.finished_signal.emit(False, "Download failed: {}".format(str(e)))
                return

            self.progress.emit("Extracting ZIP...")
            try:
                with zipfile.ZipFile(zip_path, "r") as zf:
                    zf.extractall(extract_dir)
                os.remove(zip_path)
            except Exception as e:
                self.finished_signal.emit(False, "Extract failed: {}".format(str(e)))
                return

            self.progress.emit("Done.")
            self.finished_signal.emit(True, extract_dir)
        except Exception as e:
            import traceback
            _log(traceback.format_exc())
            self.finished_signal.emit(False, str(e))


def _log(msg):
    try:
        if getattr(sys, "_sam_debug_log", None):
            with open(sys._sam_debug_log, "a") as f:
                f.write(msg.rstrip() + "\n")
    except Exception:
        pass


def normalize_path(path):
    """Normalize path separators to forward slashes (same as Nuke frontend)."""
    if not path or not isinstance(path, str):
        return path
    normalized = path.replace("\\", "/")
    while "//" in normalized:
        normalized = normalized.replace("//", "/")
    return normalized


def convert_windows_to_linux_path(windows_path, server_prefix="/data/shared", keep_share_name=False):
    """
    Convert Windows network path to Linux path format.
    EXACT COPY of NukeSAM2.convert_windows_to_linux_path() - lines 1701-1730.
    keep_share_name: if True, use parts[1:] (drop server only, keep share e.g. SharedData).
                    if False (Nuke default), use parts[2:] (drop server+share).
    """
    if not windows_path:
        return windows_path
    path = windows_path.lstrip("@").strip().replace("\\", "/")
    prefix = (server_prefix or "/data/shared").rstrip("/")
    if path.startswith("//"):
        parts = path[2:].split("/")
        if len(parts) >= 2:
            # NukeSAM2: return f"/data/shared/{'/'.join(parts[2:])}"
            use_parts = parts[1:] if keep_share_name else parts[2:]
            return prefix + "/" + "/".join(use_parts)
    if ":" in path:
        drive, rest = path.split(":", 1)
        rest = rest.lstrip("/")
        return prefix + "/" + rest
    return path


def make_sequence_template(path):
    """
    Ensure path is a TEMPLATE with %0Nd (matches api/sam_plugin.py).
    - If already contains %0Nd, keep as is.
    - If contains ####, normalize to %04d.
    - If concrete frame (shot_1001.exr), replace trailing digits with %0Nd.
    """
    if "%0" in path and "d" in path:
        return path
    if "####" in path:
        return path.replace("####", "%04d")
    dirname = os.path.dirname(path)
    basename = os.path.basename(path)
    name, ext = os.path.splitext(basename)
    i = len(name) - 1
    while i >= 0 and name[i].isdigit():
        i -= 1
    if i == len(name) - 1:
        return path
    digits = name[i + 1:]
    pad = len(digits)
    template_digits = "%%0%dd" % pad
    templated_name = name[:i + 1] + template_digits + ext
    return os.path.join(dirname, templated_name)


def _sequence_info_from_directory(directory):
    """
    Return (template_path, start_frame, end_frame) for an EXR sequence in the directory.
    Matches api/sam_plugin.py _sequence_info_from_directory().
    """
    try:
        entries = sorted(
            f for f in os.listdir(directory)
            if f.lower().endswith(".exr")
        )
    except Exception:
        return None, None, None
    if not entries:
        return None, None, None
    frames = []
    for fname in entries:
        name, _ = os.path.splitext(fname)
        i = len(name) - 1
        while i >= 0 and name[i].isdigit():
            i -= 1
        if i == len(name) - 1:
            continue
        digits = name[i + 1:]
        try:
            frames.append(int(digits))
        except ValueError:
            continue
    if not frames:
        return None, None, None
    template = _template_from_directory(directory)
    return template, min(frames), max(frames)


def _template_from_directory(directory):
    """Build %0Nd EXR template from directory contents (matches api folder)."""
    try:
        entries = sorted(
            f for f in os.listdir(directory)
            if f.lower().endswith(".exr")
        )
    except Exception:
        return None
    if not entries:
        return None
    sample = entries[0]
    name, ext = os.path.splitext(sample)
    i = len(name) - 1
    while i >= 0 and name[i].isdigit():
        i -= 1
    if i == len(name) - 1:
        return None
    digits = name[i + 1:]
    pad = len(digits)
    template_digits = "%%0%dd" % pad
    templated_name = name[:i + 1] + template_digits + ext
    return os.path.join(directory, templated_name)


# Dark theme stylesheet
DARK_STYLE = """
QMainWindow, QDialog, QWidget {
    background-color: #2b2b2b;
    color: #e0e0e0;
}
QGroupBox {
    font-weight: bold;
    border: 1px solid #404040;
    border-radius: 4px;
    margin-top: 10px;
    padding-top: 10px;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 5px;
    color: #b0b0b0;
}
QLineEdit, QSpinBox, QComboBox, QTextEdit, QPlainTextEdit {
    background-color: #3c3c3c;
    color: #e0e0e0;
    border: 1px solid #505050;
    border-radius: 3px;
    padding: 4px;
    selection-background-color: #505050;
}
QPushButton {
    background-color: #404040;
    color: #e0e0e0;
    border: 1px solid #505050;
    border-radius: 3px;
    padding: 6px 12px;
}
QPushButton:hover {
    background-color: #505050;
}
QPushButton:pressed {
    background-color: #606060;
}
QTabWidget::pane {
    border: 1px solid #404040;
    background-color: #2b2b2b;
}
QTabBar::tab {
    background-color: #353535;
    color: #b0b0b0;
    padding: 8px 16px;
    margin-right: 2px;
}
QTabBar::tab:selected {
    background-color: #2b2b2b;
    color: #e0e0e0;
    border-bottom: 2px solid #6a9fb5;
}
QCheckBox {
    color: #e0e0e0;
}
QLabel {
    color: #e0e0e0;
}
QScrollArea {
    border: none;
}
"""


class SAMPlugin(QtWidgets.QDialog):
    def __init__(self):
        super(SAMPlugin, self).__init__()
        self.setWindowTitle("SAM")
        self.setMinimumSize(800, 950)
        self.resize(850, 980)
        self.setStyleSheet(DARK_STYLE)
        
        self.api_base_url = "http://172.17.6.14:8000"
        self.prompts_list = []
        self.frame_index = 1001
        self.object_id = 1
        self._generate_worker = None
        self._current_task_id = None

        self._build_ui()

    def _convert_exr_to_proxy(self, exr_path):
        """
        Try to convert an EXR frame to a PNG proxy using an external Python.
        This lets us keep EXR as the processing input while using a JPG/PNG
        for the OpenCV bounding box UI.
        """
        helper_script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "exr_to_png_helper.py")
        if not os.path.exists(helper_script):
            return None
        # Use the exact python executable running this UI.
        python_cmd = sys.executable
        try:
            tmp_dir = tempfile.gettempdir()
            base = os.path.splitext(os.path.basename(exr_path))[0]
            out_path = os.path.join(tmp_dir, base + "_sam_proxy.png")
            cmd = [python_cmd, helper_script, exr_path, out_path]
            _log("proxy cmd: %s" % " ".join(cmd))
            subprocess.check_call(cmd)
            if os.path.exists(out_path):
                return out_path
        except Exception:
            _log("proxy conversion failed")
            return None
        return None
    
    def _build_ui(self):
        layout = QtWidgets.QVBoxLayout(self)
        layout.setSpacing(8)
        layout.setContentsMargins(12, 12, 12, 12)
        
        # Header with tabs
        tab_widget = QtWidgets.QTabWidget()
        tab_widget.addTab(self._build_user_tab(), "User")
        tab_widget.addTab(QtWidgets.QWidget(), "Merge")
        tab_widget.addTab(QtWidgets.QWidget(), "Node")
        layout.addWidget(tab_widget)
    
    def _build_user_tab(self):
        # Scroll area so all sections are visible
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        
        widget = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(widget)
        
        # API Connection
        api_group = QtWidgets.QGroupBox("API Connection")
        api_layout = QtWidgets.QVBoxLayout()
        row1 = QtWidgets.QHBoxLayout()
        row1.addWidget(QtWidgets.QLabel("API Base URL:"))
        self.api_url_edit = QtWidgets.QLineEdit()
        self.api_url_edit.setText("http://172.17.6.14:8000")
        self.api_url_edit.setMinimumWidth(250)
        row1.addWidget(self.api_url_edit)
        set_btn = QtWidgets.QPushButton("Set")
        set_btn.clicked.connect(lambda: setattr(self, 'api_base_url', self.api_url_edit.text()))
        row1.addWidget(set_btn)
        check_btn = QtWidgets.QPushButton("Check Server")
        check_btn.clicked.connect(self._check_server)
        row1.addWidget(check_btn)
        row1.addStretch()
        api_layout.addLayout(row1)
        api_group.setLayout(api_layout)
        layout.addWidget(api_group)
        
        # Input File and Frame Range
        input_group = QtWidgets.QGroupBox("Input EXR and Frame Range")
        input_layout = QtWidgets.QVBoxLayout()
        path_layout = QtWidgets.QHBoxLayout()
        path_layout.addWidget(QtWidgets.QLabel("Folder (Input A):"))
        self.file_path_edit = QtWidgets.QLineEdit()
        self.file_path_edit.setPlaceholderText("Select folder containing EXR sequence")
        path_layout.addWidget(self.file_path_edit)
        folder_btn = QtWidgets.QPushButton("Browse...")
        folder_btn.setFixedWidth(80)
        folder_btn.clicked.connect(self._browse_input_folder)
        path_layout.addWidget(folder_btn)
        input_layout.addLayout(path_layout)
        self.update_path_btn = QtWidgets.QPushButton("Update Path")
        self.update_path_btn.clicked.connect(self._auto_update_path_and_frames)
        input_layout.addWidget(self.update_path_btn)
        frame_layout = QtWidgets.QHBoxLayout()
        frame_layout.addWidget(QtWidgets.QLabel("Frame Range:"))
        self.frame_start = QtWidgets.QSpinBox()
        self.frame_start.setRange(1, 99999)
        self.frame_start.setValue(1001)
        self.frame_end = QtWidgets.QSpinBox()
        self.frame_end.setRange(1, 99999)
        self.frame_end.setValue(1028)
        frame_layout.addWidget(self.frame_start)
        frame_layout.addWidget(self.frame_end)
        self.auto_frame_check = QtWidgets.QCheckBox("Auto Update Frame Range")
        frame_layout.addWidget(self.auto_frame_check)
        frame_layout.addStretch()
        input_layout.addLayout(frame_layout)
        input_group.setLayout(input_layout)
        layout.addWidget(input_group)
        
        # Model Configuration
        model_group = QtWidgets.QGroupBox("Model Configuration")
        model_layout = QtWidgets.QFormLayout()
        model_layout.addRow("Model Type:", QtWidgets.QLabel("Matanyone"))
        params_layout = QtWidgets.QHBoxLayout()
        params_layout.addWidget(QtWidgets.QLabel("Erode:"))
        self.erode_spin = QtWidgets.QSpinBox()
        self.erode_spin.setRange(0, 100)
        self.erode_spin.setValue(0)
        params_layout.addWidget(self.erode_spin)
        params_layout.addWidget(QtWidgets.QLabel("Dilate:"))
        self.dilate_spin = QtWidgets.QSpinBox()
        self.dilate_spin.setRange(0, 100)
        self.dilate_spin.setValue(10)
        params_layout.addWidget(self.dilate_spin)
        params_layout.addWidget(QtWidgets.QLabel("Max Size:"))
        self.max_size_combo = QtWidgets.QComboBox()
        self.max_size_combo.addItems(["1080", "2160", "4096"])
        self.max_size_combo.setCurrentText("1080")
        params_layout.addWidget(self.max_size_combo)
        params_layout.addStretch()
        model_layout.addRow("MatAnyOne Parameters:", params_layout)
        model_group.setLayout(model_layout)
        layout.addWidget(model_group)
        
        # Segmentation Method
        seg_group = QtWidgets.QGroupBox("Segmentation Method")
        seg_layout = QtWidgets.QFormLayout()
        self.alpha_mask_combo = QtWidgets.QComboBox()
        self.alpha_mask_combo.addItems(["Auto Segmentation", "Manual"])
        seg_layout.addRow("Alpha Mask Method:", self.alpha_mask_combo)
        rev_layout = QtWidgets.QHBoxLayout()
        self.reverse_tracking_check = QtWidgets.QCheckBox("Reverse Tracking")
        self.reverse_tracking_check.setChecked(False)
        rev_layout.addWidget(self.reverse_tracking_check)
        rev_layout.addStretch()
        seg_layout.addRow("", rev_layout)
        self.text_prompt_edit = QtWidgets.QLineEdit()
        self.text_prompt_edit.setPlaceholderText("Enter text prompt (optional)")
        seg_layout.addRow("SAM3 Text Prompt:", self.text_prompt_edit)
        seg_group.setLayout(seg_layout)
        layout.addWidget(seg_group)
        
        # Prompts List
        prompts_group = QtWidgets.QGroupBox("Prompts List")
        prompts_layout = QtWidgets.QVBoxLayout()
        btn_layout = QtWidgets.QHBoxLayout()
        self.create_selection_btn = QtWidgets.QPushButton("Create Selection")
        self.create_selection_btn.clicked.connect(self._create_selection)
        btn_layout.addWidget(self.create_selection_btn)
        text_btn = QtWidgets.QPushButton("Create Text Prompt")
        text_btn.clicked.connect(self._create_text_prompt)
        btn_layout.addWidget(text_btn)
        clear_btn = QtWidgets.QPushButton("Clear All Selections")
        clear_btn.clicked.connect(self._clear_prompts)
        btn_layout.addWidget(clear_btn)
        btn_layout.addStretch()
        prompts_layout.addLayout(btn_layout)
        self.prompts_text = QtWidgets.QPlainTextEdit()
        self.prompts_text.setMinimumHeight(120)
        self.prompts_text.setPlaceholderText('{"reverse_tracking": true, "prompts": []}')
        self._update_prompts_display()
        prompts_layout.addWidget(self.prompts_text)
        prompts_group.setLayout(prompts_layout)
        layout.addWidget(prompts_group)
        
        # Output and Status
        output_group = QtWidgets.QGroupBox("Output")
        output_layout = QtWidgets.QVBoxLayout()
        out_row = QtWidgets.QHBoxLayout()
        out_row.addWidget(QtWidgets.QLabel("Output Directory:"))
        self.output_dir_edit = QtWidgets.QLineEdit()
        out_row.addWidget(self.output_dir_edit)
        out_browse = QtWidgets.QPushButton("...")
        out_browse.setFixedWidth(36)
        out_browse.clicked.connect(self._browse_output)
        out_row.addWidget(out_browse)
        output_layout.addLayout(out_row)
        action_layout = QtWidgets.QHBoxLayout()
        self.generate_btn = QtWidgets.QPushButton("Generate")
        self.generate_btn.clicked.connect(self._generate)
        action_layout.addWidget(self.generate_btn)
        self.cancel_btn = QtWidgets.QPushButton("Cancel Task")
        self.cancel_btn.clicked.connect(self._cancel_task)
        self.cancel_btn.setEnabled(False)
        action_layout.addWidget(self.cancel_btn)
        action_layout.addStretch()
        output_layout.addLayout(action_layout)
        self.status_text = QtWidgets.QPlainTextEdit()
        self.status_text.setMinimumHeight(60)
        self.status_text.setMaximumHeight(120)
        self.status_text.setPlainText("Idle - Ready to process")
        self.status_text.setReadOnly(True)
        output_layout.addWidget(self.status_text)
        clear_status_btn = QtWidgets.QPushButton("Clear Status")
        clear_status_btn.clicked.connect(lambda: self.status_text.setPlainText(""))
        output_layout.addWidget(clear_status_btn)
        output_group.setLayout(output_layout)
        layout.addWidget(output_group)
        
        scroll.setWidget(widget)
        return scroll
    
    def _browse_input_folder(self):
        """Select a folder; derive template + frame range (matches api/sam_plugin)."""
        folder = QtWidgets.QFileDialog.getExistingDirectory(
            self, "Select EXR Sequence Folder", ""
        )
        if not folder:
            return
        template, start, end = _sequence_info_from_directory(folder)
        if not template:
            QtWidgets.QMessageBox.warning(
                self, "Error",
                "Selected folder does not contain any EXR sequence I can detect."
            )
            return
        if start is not None and end is not None:
            self.frame_start.setValue(start)
            self.frame_end.setValue(end)
        self.file_path_edit.setText(template)
    
    def _browse_output(self):
        path = QtWidgets.QFileDialog.getExistingDirectory(self, "Select Output Directory")
        if path:
            self.output_dir_edit.setText(path)
    
    def _resolve_frame_path(self, template, frame):
        """Convert sequence_%04d.exr to sequence_1001.exr"""
        try:
            return template % frame
        except (TypeError, ValueError):
            return template

    def _auto_update_path_and_frames(self):
        """
        Inspect the current path (file or folder), detect an EXR sequence,
        and automatically set:
        - file_path_edit to a %0Nd-style template (path/to/name_%0Nd.exr)
        - frame_start / frame_end to the min / max frame numbers.
        """
        raw = self.file_path_edit.text().strip()
        if not raw:
            return

        # Determine folder and sample filename(s)
        if os.path.isdir(raw):
            folder = raw
            try:
                exr_files = [
                    f for f in os.listdir(folder)
                    if f.lower().endswith(".exr")
                ]
            except OSError:
                exr_files = []
            if not exr_files:
                QtWidgets.QMessageBox.warning(
                    self,
                    "Error",
                    "No .exr files found in the selected folder.",
                )
                return
            exr_files.sort()
        else:
            folder = os.path.dirname(raw) or "."
            name = os.path.basename(raw)
            if not name.lower().endswith(".exr"):
                QtWidgets.QMessageBox.warning(
                    self,
                    "Error",
                    "Selected file is not an EXR frame.",
                )
                return
            exr_files = [f for f in os.listdir(folder) if f.lower().endswith(".exr")]
            exr_files.sort()

        # Extract frame numbers from filenames.
        # Strategy: take the LAST run of digits in the basename (before extension)
        # and treat that as the frame number. This is more tolerant of naming
        # like shot_v001_0100.exr, shot.0100.left.exr, etc.
        frame_nums = []
        sample = None
        for fname in exr_files:
            base, ext = os.path.splitext(fname)
            matches = list(re.finditer(r"(\d+)", base))
            if not matches:
                continue
            m = matches[-1]  # use last numeric run
            try:
                frame = int(m.group(1))
            except ValueError:
                continue
            frame_nums.append(frame)
            if sample is None:
                sample = (fname, m.start(1), m.end(1))

        if not frame_nums or sample is None:
            QtWidgets.QMessageBox.warning(
                self,
                "Error",
                "Could not detect frame numbers in EXR filenames.",
            )
            return

        frame_start = min(frame_nums)
        frame_end = max(frame_nums)
        self.frame_start.setValue(frame_start)
        self.frame_end.setValue(frame_end)

        # Build template path with %0Nd where N is the digit count in the sample
        sample_name, s, e = sample
        base, ext = os.path.splitext(sample_name)
        digits_len = e - s
        prefix = base[:s]
        suffix = base[e:]
        template_name = f"{prefix}%0{digits_len}d{suffix}{ext}"
        template_path = os.path.join(folder, template_name)
        self.file_path_edit.setText(template_path)
    
    def _create_selection(self):
        """Draw bbox on EXR (no PNG proxies), keep EXR as processing input."""
        source_path = self.file_path_edit.text().strip()

        # Decide which frame index the bbox belongs to,
        # based on reverse tracking toggle.
        reverse = self.reverse_tracking_check.isChecked()
        frame_idx = self.frame_end.value() if reverse else self.frame_start.value()

        # Resolve actual EXR frame path for processing:
        # - if template with %, use chosen frame index
        # - if folder, pick first/last EXR
        # - otherwise treat as direct EXR path
        exr_path = None
        if source_path:
            if os.path.isdir(source_path):
                try:
                    exr_files = [
                        f
                        for f in os.listdir(source_path)
                        if f.lower().endswith(".exr")
                    ]
                    exr_files.sort()
                except OSError:
                    exr_files = []
                if not exr_files:
                    QtWidgets.QMessageBox.warning(
                        self,
                        "Error",
                        "No .exr files found in the selected folder.",
                    )
                    return
                chosen = exr_files[-1] if reverse else exr_files[0]
                exr_path = os.path.join(source_path, chosen)
            elif "%" in source_path:
                exr_path = self._resolve_frame_path(source_path, frame_idx)
            else:
                exr_path = source_path

        if not exr_path or not os.path.exists(exr_path):
            QtWidgets.QMessageBox.warning(
                self,
                "Error",
                "Could not resolve EXR frame from input path.",
            )
            return

        if not CV2_AVAILABLE:
            QtWidgets.QMessageBox.critical(self, "Error", "OpenCV not installed.")
            return

        self.status_text.setPlainText("Drawing: drag=bbox | P=positive(green) | N=negative(red) | q=done | u=undo")
        QtWidgets.QApplication.processEvents()
        drawer = BBoxDrawer(exr_path)
        result = drawer.run()
        if result is None:
            QtWidgets.QMessageBox.warning(
                self,
                "Error",
                "Could not display EXR for bounding box.\n\n"
                "Make sure `exr_preview_helper.py` exists next to the plugin and that your system Python "
                "can import OpenEXR/Imath or imageio to read EXR.",
            )
            self.status_text.setPlainText("Failed to load EXR for bounding box.")
            return
        boxes, points_positive, points_negative = result
        if boxes or points_positive or points_negative:
            if boxes:
                for (x1, y1), (x2, y2) in boxes:
                    prompt = {
                        "frame_index": frame_idx,
                        "object_id": self.object_id,
                        "bbox": [x1, y1, x2, y2],
                        "points_positive": list(points_positive),
                        "points_negative": list(points_negative),
                        "text_prompt": self.text_prompt_edit.text().strip() or "",
                        "input_path": exr_path,
                        "matanyone_r_erode": self.erode_spin.value(),
                        "matanyone_r_dilate": self.dilate_spin.value(),
                        "matanyone_max_size": int(self.max_size_combo.currentText())
                    }
                    self.prompts_list.append(prompt)
                    self.object_id += 1
            else:
                prompt = {
                    "frame_index": frame_idx,
                    "object_id": self.object_id,
                    "bbox": None,
                    "points_positive": list(points_positive),
                    "points_negative": list(points_negative),
                    "text_prompt": self.text_prompt_edit.text().strip() or "",
                    "input_path": exr_path,
                    "matanyone_r_erode": self.erode_spin.value(),
                    "matanyone_r_dilate": self.dilate_spin.value(),
                    "matanyone_max_size": int(self.max_size_combo.currentText())
                }
                self.prompts_list.append(prompt)
                self.object_id += 1
            self._update_prompts_display()
            pts_msg = ""
            if points_positive:
                pts_msg += " %d P(positive)" % len(points_positive)
            if points_negative:
                pts_msg += " %d N(negative)" % len(points_negative)
            self.status_text.setPlainText("Added %d bbox(es)%s to prompts." % (len(boxes), pts_msg))
        else:
            self.status_text.setPlainText("No bounding boxes or points drawn.")
    
    def _create_text_prompt(self):
        """Add a text-only prompt (no bbox)."""
        frame_idx = self.frame_start.value()
        text = self.text_prompt_edit.text().strip()
        prompt = {
            "frame_index": frame_idx,
            "object_id": self.object_id,
            "bbox": None,
            "points_positive": [],
            "points_negative": [],
            "text_prompt": text,
            "input_path": self.file_path_edit.text().strip() or "",
            "matanyone_r_erode": self.erode_spin.value(),
            "matanyone_r_dilate": self.dilate_spin.value(),
            "matanyone_max_size": int(self.max_size_combo.currentText())
        }
        self.prompts_list.append(prompt)
        self.object_id += 1
        self._update_prompts_display()
        self.status_text.setPlainText("Added text prompt: '%s'" % text)
    
    def _clear_prompts(self):
        self.prompts_list = []
        self.object_id = 1
        self._update_prompts_display()
        self.status_text.setPlainText("Cleared all prompts.")
    
    def _update_prompts_display(self):
        data = {
            "reverse_tracking": self.reverse_tracking_check.isChecked(),
            "prompts": self.prompts_list
        }
        self.prompts_text.setPlainText(json.dumps(data, indent=2))
    
    def _check_server(self):
        base = self.api_url_edit.text().strip().rstrip("/")
        if SilhouetteSamuraiClient is None:
            self.status_text.setPlainText("Error: silhouette_api_client not found. Install requests: pip install requests")
            return
        try:
            client = SilhouetteSamuraiClient(base)
            data = client.health()
            msg = "Server OK - %s" % base
            if isinstance(data, dict):
                msg += "\n" + json.dumps(data, indent=2)[:200]
            self.status_text.setPlainText(msg)
        except Exception as e:
            self.status_text.setPlainText("Server error: %s" % str(e))

    def _on_generate_progress(self, msg):
        self.status_text.setPlainText(msg)
        QtWidgets.QApplication.processEvents()

    def _on_generate_finished(self, success, message):
        self.generate_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self._generate_worker = None
        self._current_task_id = None
        if success:
            self.status_text.setPlainText("Done. Output: %s" % message)
            QtWidgets.QMessageBox.information(self, "Success", "Masks saved to:\n%s" % message)
        else:
            self.status_text.setPlainText("Error: %s" % message)
            QtWidgets.QMessageBox.warning(self, "Error", message)

    def _generate(self):
        """Send prompts to API and process sequence; poll status and download ZIP."""
        output_dir = self.output_dir_edit.text().strip()
        if not output_dir:
            QtWidgets.QMessageBox.warning(self, "Error", "Select output directory.")
            return
        if not self.prompts_list:
            QtWidgets.QMessageBox.warning(self, "Error", "Add at least one prompt (Create Selection or Create Text Prompt).")
            return
        raw_path = self.file_path_edit.text().strip()
        if not raw_path:
            QtWidgets.QMessageBox.warning(self, "Error", "Enter input file path or folder (EXR sequence).")
            return
        if SilhouetteSamuraiClient is None:
            QtWidgets.QMessageBox.warning(self, "Error", "silhouette_api_client not found. pip install requests")
            return

        # Match api/sam_plugin.py: if directory, build template + frame range; then make_sequence_template; then convert.
        if os.path.isdir(raw_path):
            template, start, end = _sequence_info_from_directory(raw_path)
            if not template:
                QtWidgets.QMessageBox.warning(
                    self, "Error",
                    "Selected folder does not contain a valid EXR sequence."
                )
                return
            raw_path = template
            self.file_path_edit.setText(raw_path)
            if start is not None and end is not None:
                self.frame_start.setValue(start)
                self.frame_end.setValue(end)

        # Ensure we have a %0Nd template (handles #### or concrete frame names)
        raw_path = make_sequence_template(raw_path)

        # Convert Windows/UNC to Linux path format (NukeSAM2.convert_windows_to_linux_path)
        sequence_path = convert_windows_to_linux_path(raw_path)

        # Input name for output subfolder (e.g. MIRAI_RL_04_SH_001 -> MIRAI_RL_04_SH_001_outputs)
        input_name = os.path.basename(os.path.dirname(raw_path)) if "%" in raw_path else os.path.basename(raw_path.rstrip("/\\"))
        if not input_name or input_name in (".", ".."):
            input_name = "output"
        input_name = re.sub(r'[<>:"/\\|?*]', "_", input_name)

        _log("Silhouette final Linux path: %s" % sequence_path)

        api_url = self.api_url_edit.text().strip().rstrip("/")
        client = SilhouetteSamuraiClient(api_url)

        frame_range = [self.frame_start.value(), self.frame_end.value()]
        use_matanyone = True
        reverse = self.reverse_tracking_check.isChecked()

        self.generate_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self._generate_worker = GenerateWorker(
            client=client,
            sequence_path=sequence_path,
            frame_range=frame_range,
            prompts=self.prompts_list,
            use_matanyone=use_matanyone,
            bits="32-bit float",
            matanyone_r_erode=self.erode_spin.value(),
            matanyone_r_dilate=self.dilate_spin.value(),
            matanyone_max_size=int(self.max_size_combo.currentText()),
            reverse=reverse,
            output_dir=output_dir,
            input_name=input_name,
        )
        self._generate_worker.progress.connect(self._on_generate_progress)
        self._generate_worker.finished_signal.connect(self._on_generate_finished)
        self._generate_worker.start()
        self.status_text.setPlainText("Starting...")

    def _cancel_task(self):
        """Cancel the running task via API and stop the worker."""
        if self._generate_worker and self._generate_worker.isRunning():
            task_id = self._generate_worker.get_task_id()
            if task_id:
                try:
                    client = SilhouetteSamuraiClient(self.api_url_edit.text().strip().rstrip("/"))
                    client.cancel_task(task_id)
                except Exception:
                    pass
            self._generate_worker.cancel()
            self.status_text.setPlainText("Cancelling...")
        self.cancel_btn.setEnabled(False)


def main():
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
    plugin = SAMPlugin()
    plugin.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    # Optional debug log path
    try:
        if "--debug-log" in sys.argv:
            i = sys.argv.index("--debug-log")
            if i + 1 < len(sys.argv):
                sys._sam_debug_log = sys.argv[i + 1]
    except Exception:
        pass

    _log("sam_plugin starting")
    _log("sys.executable: %s" % sys.executable)
    _log("sys.version: %s" % sys.version.replace("\n", " "))
    try:
        main()
    except Exception as e:
        import traceback
        _log("FATAL: %s" % str(e))
        _log(traceback.format_exc())
        raise
