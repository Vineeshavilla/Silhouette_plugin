"""
Simplified launcher - writes errors to a file for debugging.
Copy this to actions/ as run_api_plugin.py if the main one fails.
"""

import sys
import os

# Log file in user's Documents
log_path = os.path.join(os.path.expanduser("~"), "Documents", "api_plugin_error.log")

def log(msg):
    try:
        import io
        with io.open(log_path, "a", encoding="utf-8") as f:
            f.write(msg + "\n")
    except Exception:
        with open(log_path, "a") as f:
            f.write(msg + "\n")
    print(msg)

try:
    log("=" * 40)
    log("API Plugin starting...")
    
    script_dir = os.path.dirname(os.path.abspath(__file__))
    plugin_dir = script_dir
    if os.path.basename(script_dir) == "actions":
        plugin_dir = os.path.join(os.path.dirname(script_dir), "api_plugin")
    
    log("Plugin dir: " + plugin_dir)
    log("Plugin exists: " + str(os.path.exists(plugin_dir)))
    
    if plugin_dir not in sys.path:
        sys.path.insert(0, plugin_dir)
    
    from api_plugin import show_plugin
    show_plugin()
    log("Plugin opened successfully")
    
except Exception as e:
    import traceback
    err = traceback.format_exc()
    log("ERROR: " + str(e))
    log(err)
    raise
