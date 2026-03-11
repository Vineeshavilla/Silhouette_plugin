"""
Paste this in Silhouette's Script Editor and press Execute (Alt+Enter)
to launch the Bounding Box Tool from within Silhouette.
"""
import os
import subprocess

bbox_script = r"C:\Program Files\SilhouetteFX\Silhouette v5.1\resources\scripts\api_plugin\bbox_standalone.py"
plugin_dir = r"C:\Program Files\SilhouetteFX\Silhouette v5.1\resources\scripts\api_plugin"

if os.path.exists(bbox_script):
    subprocess.Popen(["python", bbox_script], cwd=plugin_dir)
    print("Bounding Box Tool launched.")
else:
    print("Error: bbox_standalone.py not found.")
    print("Copy api_plugin folder to Silhouette's scripts folder first.")
