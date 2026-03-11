import sys
import os

try:
    import imageio.v2 as imageio
    import numpy as np
except Exception:
    # If dependencies are missing, exit with non-zero code so caller can fall back.
    sys.exit(1)

try:
    import OpenEXR
    import Imath
    OPENEXR_AVAILABLE = True
except Exception:
    OPENEXR_AVAILABLE = False


def _tonemap_rgb_to_u8(rgb):
    """
    Convert linear RGB float image to displayable 8-bit RGB.
    Keeps chroma stable by applying a single exposure scale based on luminance,
    then applies a gentle highlight compression + gamma.
    """
    rgb = np.nan_to_num(rgb, nan=0.0, posinf=0.0, neginf=0.0).astype("float32")
    rgb = np.maximum(rgb, 0.0)

    lum = (0.2126 * rgb[:, :, 0]) + (0.7152 * rgb[:, :, 1]) + (0.0722 * rgb[:, :, 2])
    try:
        p95 = float(np.percentile(lum, 95))
    except Exception:
        p95 = 1.0
    if p95 <= 1e-6:
        p95 = max(1e-6, float(np.max(lum))) if lum.size else 1.0

    # Exposure: map 95th percentile to ~0.7 in display range
    exposure = 0.7 / p95
    rgb = rgb * exposure

    # Highlight compression (Reinhard-like)
    rgb = rgb / (1.0 + rgb)

    # sRGB-ish gamma for display
    rgb = np.power(np.clip(rgb, 0.0, 1.0), 1.0 / 2.2)
    return (rgb * 255.0 + 0.5).astype("uint8")


def _find_channel(channels, base):
    """Find channel by exact match or suffix match (e.g. rgba.R)."""
    if base in channels:
        return base
    suffix = "." + base
    for c in channels:
        if c.endswith(suffix):
            return c
    return None


def _read_exr_openexr(path):
    """Read EXR via OpenEXR and return float32 RGB array."""
    exr = OpenEXR.InputFile(path)
    header = exr.header()
    dw = header["dataWindow"]
    width = dw.max.x - dw.min.x + 1
    height = dw.max.y - dw.min.y + 1

    channels = list(header.get("channels", {}).keys())
    pt = Imath.PixelType(Imath.PixelType.FLOAT)

    r_name = _find_channel(channels, "R") or _find_channel(channels, "r")
    g_name = _find_channel(channels, "G") or _find_channel(channels, "g")
    b_name = _find_channel(channels, "B") or _find_channel(channels, "b")

    if r_name and g_name and b_name:
        r = np.frombuffer(exr.channel(r_name, pt), dtype=np.float32).reshape(height, width)
        g = np.frombuffer(exr.channel(g_name, pt), dtype=np.float32).reshape(height, width)
        b = np.frombuffer(exr.channel(b_name, pt), dtype=np.float32).reshape(height, width)
        return np.stack([r, g, b], axis=-1)

    y_name = _find_channel(channels, "Y") or _find_channel(channels, "y")
    if y_name:
        y = np.frombuffer(exr.channel(y_name, pt), dtype=np.float32).reshape(height, width)
        return np.stack([y, y, y], axis=-1)

    # Fallback: read first 3 channels and treat as RGB
    if len(channels) >= 3:
        a = np.frombuffer(exr.channel(channels[0], pt), dtype=np.float32).reshape(height, width)
        b = np.frombuffer(exr.channel(channels[1], pt), dtype=np.float32).reshape(height, width)
        c = np.frombuffer(exr.channel(channels[2], pt), dtype=np.float32).reshape(height, width)
        return np.stack([a, b, c], axis=-1)

    if len(channels) == 1:
        v = np.frombuffer(exr.channel(channels[0], pt), dtype=np.float32).reshape(height, width)
        return np.stack([v, v, v], axis=-1)

    return None


def convert_exr_to_png(src, dst):
    rgb = None
    if OPENEXR_AVAILABLE and src.lower().endswith(".exr"):
        try:
            rgb = _read_exr_openexr(src)
        except Exception:
            rgb = None

    if rgb is None:
        img = imageio.imread(src)
        arr = np.asarray(img).astype("float32")
        if arr.ndim == 2:
            rgb = np.stack([arr, arr, arr], axis=-1)
        else:
            if arr.shape[2] > 3:
                arr = arr[:, :, :3]
            rgb = arr

    u8 = _tonemap_rgb_to_u8(rgb)
    imageio.imwrite(dst, u8)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(1)

    src = sys.argv[1]
    dst = sys.argv[2]

    if not os.path.exists(src):
        sys.exit(1)

    try:
        convert_exr_to_png(src, dst)
    except Exception:
        sys.exit(1)

