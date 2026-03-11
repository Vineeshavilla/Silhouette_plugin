"""
Launch Bounding Box Tool from Silhouette
Runs the standalone tool (system Python) - Silhouette's Python lacks OpenCV/PySide.
"""
import os
import sys
import subprocess

# Get path to bbox_standalone.py
script_dir = os.path.dirname(os.path.abspath(__file__))
if os.path.basename(script_dir) == "actions":
    # Running from scripts/actions/ - api_plugin is sibling
    script_dir = os.path.join(os.path.dirname(script_dir), "api_plugin")
bbox_script = os.path.join(script_dir, "bbox_standalone.py")

if not os.path.exists(bbox_script):
    print("Error: bbox_standalone.py not found at:", bbox_script)
else:
    try:
        # Launch with system Python (runs in new process, doesn't block Silhouette)
        subprocess.Popen(["python", bbox_script], cwd=script_dir)
        print("Bounding Box Tool launched.")
    except Exception as e:
        print("Error launching tool:", e)
        print("Make sure Python is in PATH. Run from Command Prompt: python bbox_standalone.py")
