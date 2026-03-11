"""
Paste in Silhouette's Script Editor and Execute to launch SAM Plugin.
"""
import os
import subprocess
import tempfile
import datetime

plugin_dir = r"C:\Program Files\SilhouetteFX\Silhouette v5.1\resources\scripts\api_plugin"
sam_script = os.path.join(plugin_dir, "sam_plugin.py")

if os.path.exists(sam_script):
    # Try to resolve a real python.exe on this machine (not Silhouette.exe)
    python_exe = "python"
    try:
        out = subprocess.check_output(["where", "python"])
        first = out.decode("utf-8", "ignore").splitlines()[0].strip()
        if first:
            python_exe = first
    except Exception:
        pass

    log_path = os.path.join(
        tempfile.gettempdir(),
        "silhouette_sam_plugin_%s.log" % datetime.datetime.now().strftime("%Y%m%d_%H%M%S"),
    )

    with open(log_path, "w") as f:
        f.write("Launching SAM plugin\n")
        f.write("python_exe: %s\n" % python_exe)
        f.write("sam_script: %s\n" % sam_script)

    subprocess.Popen(
        [python_exe, sam_script, "--debug-log", log_path],
        cwd=plugin_dir,
        stdout=open(log_path, "a"),
        stderr=open(log_path, "a"),
    )
    print("SAM Plugin launched. Log:", log_path)
else:
    print("Error: sam_plugin.py not found. Copy api_plugin folder to Silhouette scripts first.")
