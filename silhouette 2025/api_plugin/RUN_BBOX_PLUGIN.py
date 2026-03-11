"""
Run the Bounding Box Plugin from Silhouette's Script Editor.
Paste this into the Script Editor and press Execute (Alt+Enter).
"""

import sys
import os

PLUGIN_PATH = r"C:\Program Files\SilhouetteFX\Silhouette v5.1\resources\scripts\api_plugin"

if PLUGIN_PATH not in sys.path:
    sys.path.insert(0, PLUGIN_PATH)

try:
    from bbox_plugin import show_bbox_plugin
    show_bbox_plugin()
    print("Bounding Box Plugin opened.")
except Exception as e:
    import traceback
    print("ERROR:", str(e))
    traceback.print_exc()
