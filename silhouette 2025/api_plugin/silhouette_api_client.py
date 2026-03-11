"""
Nuke Samurai API client for Silhouette UI plugin.
Uses the same API base URL and endpoint patterns as Nuke_Rotoscopy_Frontend.
Compatible with Python 2.7 and 3.x; uses requests if available, else urllib.
"""

from __future__ import print_function
import os
import sys
import json
import time

# Prefer requests for session/cookies and cleaner API
try:
    import requests
    REQUESTS_AVAILABLE = True
except ImportError:
    REQUESTS_AVAILABLE = False

if not REQUESTS_AVAILABLE:
    try:
        import urllib.request as urllib_request
        import urllib.error as urllib_error
        import urllib.parse as urllib_parse
        PY3 = True
    except ImportError:
        import urllib2 as urllib_request
        import urllib2 as urllib_error
        import urllib as urllib_parse
        PY3 = False


API_VERSION = "v1"


def _get_user_headers():
    """Headers for session identification (no Nuke dependency)."""
    try:
        import uuid
        import platform
        mac = ':'.join(['{:02x}'.format((uuid.getnode() >> ele) & 0xff)
                         for ele in range(0, 8*6, 8)][::-1])
        machine_id = "silhouette_{}".format(mac)
    except Exception:
        machine_id = "silhouette_{}".format(os.getenv('COMPUTERNAME', os.getenv('HOSTNAME', 'unknown')))
    try:
        username = os.getenv('USER', os.getenv('USERNAME', 'unknown'))
        hostname = os.getenv('COMPUTERNAME', os.getenv('HOSTNAME', 'unknown')).lower()
        if any(d in hostname for d in ['comp', 'compositing', 'vfx']):
            department = 'compositing'
        elif any(d in hostname for d in ['roto', 'rotoscoping']):
            department = 'rotoscoping'
        else:
            department = 'general'
    except Exception:
        department = 'general'
    import platform as plat
    return {
        'X-Machine-ID': machine_id,
        'X-Department': department,
        'X-Client-Version': '1.0.0',
        'X-Platform': plat.system() if hasattr(plat, 'system') else 'unknown',
        'Content-Type': 'application/json',
    }


class SilhouetteSamuraiClient(object):
    """Client for Nuke Samurai API - all endpoints used by Silhouette."""

    def __init__(self, api_base_url):
        self.api_base_url = (api_base_url or "http://localhost:8000").rstrip("/")
        self._session = None
        self._current_task_id = None

    def _url(self, path):
        if path.startswith("/"):
            return self.api_base_url + path
        return self.api_base_url + "/" + path

    def _get_session(self):
        if REQUESTS_AVAILABLE:
            if self._session is None:
                self._session = requests.Session()
                self._session.headers.update(_get_user_headers())
            return self._session
        return None

    def _request_urllib(self, method, path, json_body=None, timeout=60, stream=False):
        """Fallback when requests is not available."""
        url = self._url(path)
        headers = _get_user_headers()
        data = None
        if json_body is not None and method in ("POST", "PUT", "PATCH"):
            data = json.dumps(json_body)
            if PY3:
                data = data.encode("utf-8")
        req = urllib_request.Request(url, data=data, headers=headers)
        if method != "GET":
            req.get_method = lambda: method
        try:
            resp = urllib_request.urlopen(req, timeout=timeout)
            body = resp.read()
            if stream:
                return body, resp.headers
            if isinstance(body, bytes):
                body = body.decode("utf-8", errors="replace")
            try:
                return json.loads(body)
            except ValueError:
                return body
        except urllib_error.HTTPError as e:
            err_body = e.read()
            if isinstance(err_body, bytes):
                err_body = err_body.decode("utf-8", errors="replace")
            raise RuntimeError("HTTP {}: {}".format(e.code, err_body))
        except Exception as e:
            raise RuntimeError(str(e))

    # ---------- Health ----------
    def health(self, timeout=5):
        """GET /api/v1/health"""
        path = "/api/{}/health".format(API_VERSION)
        if REQUESTS_AVAILABLE:
            r = self._get_session().get(self._url(path), timeout=timeout)
            r.raise_for_status()
            return r.json()
        return self._request_urllib("GET", path, timeout=timeout)

    # ---------- Processing ----------
    def process_exr(self, image_path, bbox=None, points_positive=None, points_negative=None,
                    bits="32-bit float", dimensions=None, as_file=True):
        """POST /api/v1/process_exr"""
        path = "/api/{}/process_exr?as_file={}".format(API_VERSION, str(as_file).lower())
        body = {"image_path": image_path, "bits": bits}
        if bbox is not None:
            body["bbox"] = [float(x) for x in bbox]
        if points_positive:
            body["points_positive"] = [[float(x), float(y)] for x, y in points_positive]
        if points_negative:
            body["points_negative"] = [[float(x), float(y)] for x, y in points_negative]
        if dimensions is not None:
            body["dimensions"] = list(dimensions)
        if REQUESTS_AVAILABLE:
            r = self._get_session().post(self._url(path), json=body, timeout=120)
            r.raise_for_status()
            if as_file:
                return r.content  # binary
            return r.json()
        return self._request_urllib("POST", path, json_body=body, timeout=120)

    def process_sequence(self, sequence_path, frame_range, prompts, bits="32-bit float",
                         original_fps=24, target_fps=24, use_matanyone=True, as_file=True,
                         reverse=False, dimensions=None,
                         matanyone_r_erode=0, matanyone_r_dilate=10, matanyone_max_size=2160,
                         custom_mask=None, **extra):
        """POST /api/v1/process_sequence"""
        path = "/api/{}/process_sequence?as_file={}&use_matanyone={}".format(
            API_VERSION, str(as_file).lower(), str(use_matanyone).lower())
        # Normalize prompts: only fields the API expects
        validated = []
        for p in prompts:
            entry = {
                "frame_index": int(p.get("frame_index", 0)),
                "object_id": int(p.get("object_id", 1)),
            }
            if p.get("bbox") is not None:
                entry["bbox"] = [float(x) for x in p["bbox"]]
            if p.get("points_positive"):
                entry["points_positive"] = [[float(x), float(y)] for x, y in p["points_positive"]]
            if p.get("points_negative"):
                entry["points_negative"] = [[float(x), float(y)] for x, y in p["points_negative"]]
            if p.get("text_prompt"):
                entry["text_prompt"] = p["text_prompt"]
            validated.append(entry)
        body = {
            "sequence_path": sequence_path,
            "frame_range": [int(frame_range[0]), int(frame_range[1])],
            "prompts": validated,
            "bits": bits,
            "original_fps": float(original_fps),
            "target_fps": float(target_fps),
        }
        if reverse is not None:
            body["reverse"] = bool(reverse)
        if dimensions is not None:
            body["dimensions"] = list(dimensions)
        if use_matanyone:
            body["matanyone_r_erode"] = int(matanyone_r_erode)
            body["matanyone_r_dilate"] = int(matanyone_r_dilate)
            body["matanyone_max_size"] = int(matanyone_max_size)
        if custom_mask is not None:
            body["custom_mask"] = custom_mask
        body.update(extra)
        if REQUESTS_AVAILABLE:
            r = self._get_session().post(self._url(path), json=body, timeout=300)
            r.raise_for_status()
            return r.json()
        return self._request_urllib("POST", path, json_body=body, timeout=300)

    def process_cropping_sequence(self, sequence_path, frame_range, as_file=True,
                                  cropping_initial_bbox=None, text_prompt=None, **extra):
        """POST /api/v1/process_cropping_sequence"""
        path = "/api/{}/process_cropping_sequence?as_file={}".format(
            API_VERSION, str(as_file).lower())
        body = {
            "sequence_path": sequence_path,
            "frame_range": [int(frame_range[0]), int(frame_range[1])],
        }
        if cropping_initial_bbox is not None:
            body["cropping_initial_bbox"] = [float(x) for x in cropping_initial_bbox]
        if text_prompt:
            body["text_prompt"] = text_prompt
        body.update(extra)
        if REQUESTS_AVAILABLE:
            r = self._get_session().post(self._url(path), json=body, timeout=300)
            r.raise_for_status()
            return r.json()
        return self._request_urllib("POST", path, json_body=body, timeout=300)

    def process_sam3_video(self, sequence_path, prompts, frame_range=None,
                           propagation_direction="both", max_frame_num_to_track=None,
                           as_file=True, **extra):
        """POST /api/v1/process_sam3_video"""
        path = "/api/{}/process_sam3_video?as_file={}".format(
            API_VERSION, str(as_file).lower())
        validated = []
        for p in prompts:
            entry = {
                "frame_index": int(p.get("frame_index", 0)),
                "object_id": int(p.get("object_id", 1)),
            }
            if p.get("bbox") is not None:
                entry["bbox"] = [float(x) for x in p["bbox"]]
            if p.get("points_positive"):
                entry["points_positive"] = [[float(x), float(y)] for x, y in p["points_positive"]]
            if p.get("points_negative"):
                entry["points_negative"] = [[float(x), float(y)] for x, y in p["points_negative"]]
            if p.get("text_prompt"):
                entry["text_prompt"] = p["text_prompt"]
            validated.append(entry)
        body = {"sequence_path": sequence_path, "prompts": validated}
        if frame_range is not None:
            body["frame_range"] = [int(frame_range[0]), int(frame_range[1])]
        if propagation_direction:
            body["propagation_direction"] = propagation_direction
        if max_frame_num_to_track is not None:
            body["max_frame_num_to_track"] = int(max_frame_num_to_track)
        body.update(extra)
        if REQUESTS_AVAILABLE:
            r = self._get_session().post(self._url(path), json=body, timeout=300)
            r.raise_for_status()
            return r.json()
        return self._request_urllib("POST", path, json_body=body, timeout=300)

    def composite_alpha_sequence(self, roi_data_path, alpha_matte_dir, original_frames_path,
                                  frame_range=None, timeout=300):
        """POST /api/v1/composite_alpha_sequence"""
        path = "/api/{}/composite_alpha_sequence".format(API_VERSION)
        body = {
            "roi_data_path": roi_data_path,
            "alpha_matte_dir": alpha_matte_dir,
            "original_frames_path": original_frames_path,
        }
        if frame_range is not None:
            body["frame_range"] = [int(frame_range[0]), int(frame_range[1])]
        if REQUESTS_AVAILABLE:
            r = self._get_session().post(self._url(path), json=body, timeout=timeout)
            r.raise_for_status()
            return r.json()
        return self._request_urllib("POST", path, json_body=body, timeout=timeout)

    # ---------- Tasks ----------
    def get_task_status(self, task_id, timeout=5):
        """GET /api/v1/status/{task_id}"""
        path = "/api/{}/status/{}".format(API_VERSION, task_id)
        if REQUESTS_AVAILABLE:
            r = self._get_session().get(self._url(path), timeout=timeout)
            r.raise_for_status()
            return r.json()
        return self._request_urllib("GET", path, timeout=timeout)

    def get_task_output(self, task_id, timeout=5):
        """GET /api/v1/output/{task_id}"""
        path = "/api/{}/output/{}".format(API_VERSION, task_id)
        if REQUESTS_AVAILABLE:
            r = self._get_session().get(self._url(path), timeout=timeout)
            r.raise_for_status()
            return r.json()
        return self._request_urllib("GET", path, timeout=timeout)

    def cancel_task(self, task_id, timeout=10):
        """DELETE /api/v1/tasks/{task_id}"""
        path = "/api/{}/tasks/{}".format(API_VERSION, task_id)
        if REQUESTS_AVAILABLE:
            r = self._get_session().delete(self._url(path), timeout=timeout)
            r.raise_for_status()
            return r.json()
        # urllib: Request with method DELETE
        url = self._url(path)
        req = urllib_request.Request(url, headers=_get_user_headers())
        req.get_method = lambda: "DELETE"
        try:
            resp = urllib_request.urlopen(req, timeout=timeout)
            body = resp.read().decode("utf-8", errors="replace")
            return json.loads(body) if body else {}
        except urllib_error.HTTPError as e:
            raise RuntimeError("HTTP {}: {}".format(e.code, e.read()))

    def download_all(self, task_id, save_path, timeout=300):
        """GET /api/v1/download_all/{task_id} -> save ZIP to save_path."""
        path = "/api/{}/download_all/{}".format(API_VERSION, task_id)
        if REQUESTS_AVAILABLE:
            r = self._get_session().get(self._url(path), stream=True, timeout=timeout)
            r.raise_for_status()
            with open(save_path, 'wb') as f:
                for chunk in r.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
            return save_path
        url = self._url(path)
        req = urllib_request.Request(url, headers=_get_user_headers())
        resp = urllib_request.urlopen(req, timeout=timeout)
        with open(save_path, 'wb') as f:
            f.write(resp.read())
        return save_path

    # ---------- Session (optional) ----------
    def session_info(self, timeout=5):
        """GET /api/v1/session/info"""
        path = "/api/{}/session/info".format(API_VERSION)
        if REQUESTS_AVAILABLE:
            r = self._get_session().get(self._url(path), timeout=timeout)
            r.raise_for_status()
            return r.json()
        return self._request_urllib("GET", path, timeout=timeout)

    def session_tasks(self, timeout=5):
        """GET /api/v1/session/tasks"""
        path = "/api/{}/session/tasks".format(API_VERSION)
        if REQUESTS_AVAILABLE:
            r = self._get_session().get(self._url(path), timeout=timeout)
            r.raise_for_status()
            return r.json()
        return self._request_urllib("GET", path, timeout=timeout)

    # ---------- Downloads ----------
    def download_file(self, filename, save_path, timeout=60):
        """GET /api/v1/download/{filename}"""
        path = "/api/{}/download/{}".format(API_VERSION, filename)
        if REQUESTS_AVAILABLE:
            r = self._get_session().get(self._url(path), stream=True, timeout=timeout)
            r.raise_for_status()
            with open(save_path, 'wb') as f:
                for chunk in r.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
            return save_path
        req = urllib_request.Request(self._url(path), headers=_get_user_headers())
        resp = urllib_request.urlopen(req, timeout=timeout)
        with open(save_path, 'wb') as f:
            f.write(resp.read())
        return save_path
