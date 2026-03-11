# ROTO AI Launcher - adds ROTO AI under Actions menu

import os
import subprocess

from fx import Action, addAction

# Python path for launching the plugin (edit this if "python" is not in PATH on your system)
# Examples: r"C:\Python310\python.exe", r"C:\Users\YourName\AppData\Local\Programs\Python\Python310\python.exe"
PYTHON_PATH = "python"


class RotoAILauncher(Action):
    def __init__(self):
        Action.__init__(self, "ROTO AI")

    def available(self):
        # Always available
        pass

    def execute(self):
        # Find api_plugin folder next to actions/
        script_dir = os.path.dirname(os.path.abspath(__file__))
        plugin_dir = script_dir
        if os.path.basename(script_dir) == "actions":
            plugin_dir = os.path.join(os.path.dirname(script_dir), "api_plugin")

        sam_script = os.path.join(plugin_dir, "sam_plugin.py")

        if not os.path.exists(sam_script):
            print("sam_plugin.py not found at:", sam_script)
            return

        try:
            subprocess.Popen([PYTHON_PATH, sam_script], cwd=plugin_dir)
            print("SAM Plugin launched.")
        except Exception as e:
            print("Error launching ROTO AI Plugin:", e)


# Register action with Silhouette
addAction(RotoAILauncher())