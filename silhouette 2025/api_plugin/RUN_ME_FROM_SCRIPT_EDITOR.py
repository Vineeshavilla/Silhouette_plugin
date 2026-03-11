"""
Run this from Silhouette's Script Editor (View > Script Editor)
Copy the full path below and use Load, or paste this entire file and press Execute.
"""

import sys
import os

# Path to api_plugin - CHANGE THIS if your Silhouette is installed elsewhere
PLUGIN_PATH = r"C:\Program Files\SilhouetteFX\Silhouette v5.1\resources\scripts\api_plugin"

if not os.path.exists(PLUGIN_PATH):
    print("ERROR: Plugin not found at:", PLUGIN_PATH)
    print("Edit PLUGIN_PATH in this script to match your installation.")
else:
    if PLUGIN_PATH not in sys.path:
        sys.path.insert(0, PLUGIN_PATH)
    try:
        from api_plugin import show_plugin
        show_plugin()
        print("API Plugin opened.")
    except Exception as e:
        import traceback
        print("ERROR:", str(e))
        traceback.print_exc()
