"""
BBox helper for OFX plugin (Silhouette 2025).
Called by the OFX plugin: python bbox_ofx_helper.py <exr_path> <output_json_path>
Opens BBoxDrawer on the EXR, writes result to output_json_path as JSON.
Same behavior as api_plugin Create Selection in sam_plugin.py.
"""
import os
import sys
import json
import traceback

# Run from api_plugin directory so we can import bbox_plugin
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)


def _write_error(output_path, message):
    try:
        with open(output_path, "w") as f:
            json.dump({"error": message}, f)
            f.flush()
    except Exception:
        pass


def main():
    output_path = ""
    if len(sys.argv) < 3:
        print(json.dumps({"error": "Usage: bbox_ofx_helper.py <exr_path> <output_json_path>"}), file=sys.stderr)
        sys.exit(1)
    exr_path = sys.argv[1]
    output_path = os.path.abspath(os.path.normpath(sys.argv[2]))
    py_info = "Python: %s | %s" % (sys.executable, sys.version.replace("\n", " "))
    try:
        if not os.path.exists(exr_path):
            _write_error(output_path, "File not found: %s (%s)" % (exr_path, py_info))
            sys.exit(1)
        try:
            from bbox_plugin import BBoxDrawer, CV2_AVAILABLE
        except ImportError as e:
            _write_error(output_path, "Import failed: %s (%s)" % (str(e), py_info))
            sys.exit(1)
        if not CV2_AVAILABLE:
            _write_error(output_path, "OpenCV (cv2) not installed for this Python. %s. Install: pip install opencv-python" % py_info)
            sys.exit(1)
        drawer = BBoxDrawer(exr_path)
        result = drawer.run()
        if result is None:
            _write_error(
                output_path,
                "Could not load EXR: %s. Ensure exr_preview_helper.py is in api_plugin and install OpenEXR or imageio. (%s)" % (exr_path, py_info),
            )
            sys.exit(1)
        boxes, points_positive, points_negative = result
        out_boxes = [[a[0], a[1], b[0], b[1]] for (a, b) in boxes]
        out_p = [[int(x), int(y)] for x, y in points_positive]
        out_n = [[int(x), int(y)] for x, y in points_negative]
        data = {
            "boxes": out_boxes,
            "points_positive": out_p,
            "points_negative": out_n,
        }
        with open(output_path, "w") as f:
            json.dump(data, f, indent=0)
            f.flush()
            try:
                os.fsync(f.fileno())
            except Exception:
                pass
        sys.exit(0)
    except Exception as e:
        err_msg = "".join(traceback.format_exception(type(e), e, e.__traceback__))
        _write_error(output_path, "Error: %s (%s)\n%s" % (str(e), py_info, err_msg))
        print(err_msg, file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
