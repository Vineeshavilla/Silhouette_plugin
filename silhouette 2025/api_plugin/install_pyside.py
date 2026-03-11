"""
Run this in Silhouette's Script Editor to install PySide2 for Silhouette's Python.
Paste the entire script and press Execute (Alt+Enter).
"""

from __future__ import print_function
import sys
import subprocess

print("=" * 50)
print("Silhouette Python Info")
print("=" * 50)
print("Python executable:", sys.executable)
print("Python version:", sys.version)
print("")

# Try to install PySide2
print("")
print("Attempting to install PySide2...")
print("(This may take 1-2 minutes)")
print("")

try:
    result = subprocess.call(
        [sys.executable, "-m", "pip", "install", "PySide2"],
        stdout=sys.stdout,
        stderr=sys.stderr
    )
    if result == 0:
        print("")
        print("SUCCESS! PySide2 installed.")
        print("Restart Silhouette and run the Bounding Box plugin again.")
    else:
        print("")
        print("Installation returned code:", result)
        print("Trying PySide (Qt4) instead...")
        result2 = subprocess.call(
            [sys.executable, "-m", "pip", "install", "PySide"],
            stdout=sys.stdout,
            stderr=sys.stderr
        )
        if result2 == 0:
            print("SUCCESS! PySide installed.")
        else:
            print("PySide also failed. Check if pip is available.")
except Exception as e:
    print("Error:", e)
    print("")
    print("If pip is not found, run this in Silhouette's Script Editor first:")
    print("  (to get the Python path - copy it for the next step)")
    print("")
    print("Then open Command Prompt (cmd) and run:")
    print('  "%s" -m ensurepip --default-pip' % sys.executable)
    print('  "%s" -m pip install PySide2' % sys.executable)
    print("")
    print("Or use your system Python if Silhouette's has no pip:")
    print("  pip install PySide2")
    print("  (Then copy the site-packages to Silhouette's Python - advanced)")

print("=" * 50)
