"""
Diagnostic script - Run this from Silhouette's Python console to see what's available.
Copy the output and share it to fix the plugin.
"""

import sys
import os

print("=" * 50)
print("SILHOUETTE ENVIRONMENT CHECK")
print("=" * 50)
print("Python version:", sys.version)
print("Python executable:", sys.executable)
print("")

# Check Qt
print("Qt / PySide check:")
try:
    from PySide2 import QtCore, QtWidgets
    print("  PySide2 (Qt5): AVAILABLE")
except ImportError:
    try:
        from PySide import QtCore, QtGui
        print("  PySide (Qt4): AVAILABLE")
        print("  (QtWidgets not in PySide - use QtGui)")
    except ImportError:
        print("  PySide2: NOT FOUND")
        print("  PySide: NOT FOUND")
        print("  ERROR: No Qt bindings available!")
print("")

# Check urllib
print("HTTP (urllib) check:")
try:
    import urllib.request
    print("  urllib.request: AVAILABLE (Python 3)")
except ImportError:
    try:
        import urllib2
        print("  urllib2: AVAILABLE (Python 2)")
    except ImportError:
        print("  urllib: NOT FOUND")
print("")

# Check script paths
print("Script paths:")
try:
    script_dir = os.path.dirname(os.path.abspath(__file__))
except NameError:
    # When run via exec(open(...).read()), __file__ is not set
    script_dir = r"C:\Program Files\SilhouetteFX\Silhouette v5.1\Resources\scripts\api_plugin"
print("  This script:", __file__)
print("  Script dir:", script_dir)
actions_dir = os.path.join(os.path.dirname(script_dir), "actions")
print("  Expected actions dir:", actions_dir)
print("")

# Check if api_plugin can be imported
print("Plugin import check:")
sys.path.insert(0, script_dir)
try:
    import api_plugin
    print("  api_plugin: IMPORT OK")
except Exception as e:
    print("  api_plugin: IMPORT FAILED")
    print("  Error:", e)
    import traceback
    traceback.print_exc()
print("=" * 50)
