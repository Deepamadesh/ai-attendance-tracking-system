"""Flask REST API & Computer Vision server for SmartAttend."""

import csv
import io
import os
import re
import socket
import threading
import time
import uuid
from datetime import datetime
from functools import wraps
from typing import Any

import cv2
import numpy as np
from flask import Flask, Response, g, jsonify, make_response, request, send_from_directory
from flask_cors import CORS
from werkzeug.security import generate_password_hash
from werkzeug.utils import secure_filename

from blob_store import blob_enabled, download_media, pull_db, push_db, upload_runtime_media
from cv_engine import (
    DATASET_DIR,
    FACE_INDEX,
    SESSION_TRACKER,
    SNAPSHOTS_DIR,
    decode_base64_image,
    encode_image_base64,
    enroll_student_face_frames,
    process_video_file,
)
from db import (
    BASE_DIR,
    DB_PATH,
    IS_VERCEL,
    RUNTIME_DIR,
    authenticate_user,
    create_notification,
    create_session,
    get_connection,
    get_user_by_token,
    init_db,
)
from reports import build_report_data, format_duration, generate_csv_bytes, generate_pdf_bytes

PROJECT_ROOT = os.path.dirname(BASE_DIR)
DIST_DIR = os.path.join(PROJECT_ROOT, "dist")
UPLOAD_DIR = os.path.join(RUNTIME_DIR, "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

ALLOWED_VIDEO_EXTS = {".mp4", ".avi", ".mov", ".mkv", ".webm"}
ALLOWED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}

app = Flask(__name__, static_folder=DIST_DIR if os.path.isdir(DIST_DIR) else None, static_url_path="/")
app.config["MAX_CONTENT_LENGTH"] = 250 * 1024 * 1024  # 250 MB max video upload
CORS(
    app,
    resources={r"/api/*": {"origins": "*"}},
    allow_headers=["Content-Type", "Authorization", "Access-Control-Request-Private-Network"],
    supports_credentials=True,
)

# Initialize/migrate DB on startup & index any saved dataset images
if blob_enabled():
    _synced, _ = pull_db(DB_PATH, force=True)
    if not _synced:
        init_db()
        push_db(DB_PATH, force=True)
else:
    init_db()
FACE_INDEX.sync_dataset_folder()


@app.before_request
def ensure_runtime_db():
    if request.method == "OPTIONS":
        return make_response("", 204)
    if not request.path.startswith("/api/") or request.path.startswith("/api/media/"):
        return
    if blob_enabled():
        is_write = request.method in ("POST", "PUT", "DELETE", "PATCH")
        synced, updated = pull_db(DB_PATH, force=is_write)
        if not synced:
            init_db()
            push_db(DB_PATH, force=True)
            FACE_INDEX.invalidate()
        elif updated:
            FACE_INDEX.invalidate()
    elif not os.path.exists(DB_PATH):
        init_db()
        FACE_INDEX.invalidate()


@app.after_request
def sync_runtime_db(response):
    origin = request.headers.get("Origin")
    if origin:
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Vary"] = "Origin"
        response.headers["Access-Control-Allow-Credentials"] = "true"
        response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization, Access-Control-Request-Private-Network"
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, DELETE, OPTIONS"
        response.headers["Access-Control-Allow-Private-Network"] = "true"

    if (
        blob_enabled()
        and request.path.startswith("/api/")
        and request.method in ("POST", "PUT", "DELETE", "PATCH")
        and response.status_code < 400
        and request.path not in (
            "/api/auth/login",
            "/api/auth/logout",
            "/api/cv/rtsp/test",
            "/api/cv/rtsp/grab",
            "/api/cv/server-camera/start",
            "/api/cv/server-camera/stop",
        )
    ):
        try:
            push_db(DB_PATH)
            upload_runtime_media(RUNTIME_DIR)
        except Exception as exc:
            app.logger.warning("Vercel Blob sync failed: %s", exc)
    return response


os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = "rtsp_transport;tcp"

# ---------------------------------------------------------------------------
# Server-side OpenCV VideoCapture manager (USB & Dual College RTSP Cameras)
# ---------------------------------------------------------------------------
def _safe_port(raw: Any, default: int = 554) -> int:
    try:
        val = int(raw)
        return val if 1 <= val <= 65535 else default
    except (TypeError, ValueError):
        return default


def build_stream_url(cfg: dict[str, Any]) -> str:
    proto = str(cfg.get("protocol") or "rtsp://").strip()
    if proto not in ("rtsp://", "rtsps://", "http://", "https://"):
        proto = "rtsp://"
    host = str(cfg.get("host") or "").strip()
    port = _safe_port(cfg.get("port"), 554)
    path = str(cfg.get("stream_path") or "/stream1").strip()
    if path and not path.startswith("/"):
        path = "/" + path
    user = str(cfg.get("username") or "").strip()
    pw = str(cfg.get("password") or "")
    auth = f"{user}:{pw}@" if user else ""
    return f"{proto}{auth}{host}:{port}{path}"


def _check_tcp_reachable(host: str, port: int, timeout: float = 3.0) -> tuple[bool, str]:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True, ""
    except OSError as exc:
        return False, str(exc)


def _open_capture(source: int | str) -> cv2.VideoCapture:
    if isinstance(source, int):
        return cv2.VideoCapture(source)
    for opts in ("rtsp_transport;tcp", "rtsp_transport;udp", ""):
        if opts:
            os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = opts
        else:
            os.environ.pop("OPENCV_FFMPEG_CAPTURE_OPTIONS", None)
        cap = cv2.VideoCapture(source, cv2.CAP_FFMPEG)
        if cap.isOpened():
            try:
                cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            except Exception:
                pass
            return cap
        cap.release()
    return cv2.VideoCapture(source)


def _read_first_frame(cap: cv2.VideoCapture, attempts: int = 20) -> tuple[bool, np.ndarray | None]:
    """Read until the first complete keyframe arrives (important for H.265/HEVC RTSP streams)."""
    for _ in range(attempts):
        ok, frame = cap.read()
        if ok and frame is not None and frame.size > 0:
            return True, frame
        time.sleep(0.05)
    return False, None


def _downscale_frame(frame: np.ndarray, max_width: int = 1280) -> np.ndarray:
    h, w = frame.shape[:2]
    if w <= max_width:
        return frame
    new_h = max(1, int(round(h * (max_width / float(w)))))
    return cv2.resize(frame, (max_width, new_h), interpolation=cv2.INTER_AREA)


class ServerCameraManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._running = False
        self._mode = "usb"
        self._channels: dict[str, dict[str, Any]] = {}
        self._caps: dict[str, cv2.VideoCapture] = {}
        self._threads: list[threading.Thread] = []

    def start_streams(
        self,
        sources: list[dict[str, Any]],
        subject_id: str,
        classroom_id: str,
        period_id: str,
        marked_by: str,
        mode: str = "usb",
    ) -> dict[str, Any]:
        self.stop()
        with self._lock:
            opened: dict[str, cv2.VideoCapture] = {}
            errors: list[str] = []
            self._channels = {}

            for item in sources:
                key = item["key"]
                label = item["label"]
                src = item["source"]
                if isinstance(src, str) and item.get("host") and item.get("port"):
                    reachable, sock_err = _check_tcp_reachable(item["host"], _safe_port(item["port"], 554), timeout=2.5)
                    if not reachable:
                        errors.append(f"{label} ({item.get('display_url', src)}) unreachable: {sock_err}")
                        self._channels[key] = {
                            "key": key,
                            "label": label,
                            "connected": False,
                            "error": f"Cannot reach {item['host']}:{item['port']} ({sock_err})",
                            "annotated_image": "",
                            "detections": [],
                            "alerts": [],
                            "faces_detected": 0,
                            "frame_luminance": None,
                            "poor_lighting": False,
                        }
                        continue
                cap = _open_capture(src)
                if not cap.isOpened():
                    cap.release()
                    errors.append(f"{label} ({item.get('display_url', src)}) unreachable")
                    self._channels[key] = {
                        "key": key,
                        "label": label,
                        "connected": False,
                        "error": f"Unable to connect to {item.get('display_url', src)}",
                        "annotated_image": "",
                        "detections": [],
                        "alerts": [],
                        "faces_detected": 0,
                        "frame_luminance": None,
                        "poor_lighting": False,
                    }
                else:
                    opened[key] = cap
                    self._channels[key] = {
                        "key": key,
                        "label": label,
                        "connected": True,
                        "error": "",
                        "annotated_image": "",
                        "detections": [],
                        "alerts": [],
                        "faces_detected": 0,
                        "frame_luminance": None,
                        "poor_lighting": False,
                    }

            if not opened:
                conn = get_connection()
                try:
                    create_notification(
                        conn, "video_error", "Camera stream connection failed",
                        "; ".join(errors) or "Unable to connect to configured camera stream(s).",
                        severity="error", classroom_id=classroom_id, subject_id=subject_id, period_id=period_id,
                    )
                    conn.commit()
                finally:
                    conn.close()
                return {"ok": False, "error": "; ".join(errors) or "Camera stream unreachable"}

            self._caps = opened
            self._mode = mode
            self._running = True
            self._threads = []
            for item in sources:
                key = item["key"]
                if key in opened:
                    t = threading.Thread(
                        target=self._loop,
                        args=(key, item["label"], subject_id, classroom_id, period_id, marked_by),
                        daemon=True,
                    )
                    t.start()
                    self._threads.append(t)

            return {"ok": True, "message": "Camera stream(s) started", "warnings": errors}

    def _loop(self, key: str, label: str, subject_id: str, classroom_id: str, period_id: str, marked_by: str) -> None:
        while self._running:
            cap = self._caps.get(key)
            if cap is None:
                break
            ok, frame = cap.read()
            if not ok or frame is None:
                time.sleep(0.25)
                continue
            frame = _downscale_frame(frame, max_width=1280)
            res = SESSION_TRACKER.process_frame(
                frame,
                subject_id=subject_id,
                classroom_id=classroom_id,
                period_id=period_id,
                source="live_camera",
                camera_label=label,
                draw_annotations=True,
                marked_by=marked_by,
            )
            with self._lock:
                ch = self._channels.get(key, {})
                ch.update({
                    "connected": True,
                    "error": "",
                    "annotated_image": res["annotated_image"],
                    "detections": res["detections"],
                    "alerts": res["alerts"],
                    "faces_detected": res["faces_detected"],
                    "frame_luminance": res["frame_luminance"],
                    "poor_lighting": res["poor_lighting"],
                })
                self._channels[key] = ch
            time.sleep(0.25)

    def stop(self) -> dict[str, Any]:
        with self._lock:
            self._running = False
            for cap in self._caps.values():
                try:
                    cap.release()
                except Exception:
                    pass
            self._caps.clear()
            for ch in self._channels.values():
                ch["connected"] = False
            return {"ok": True}

    def status(self) -> dict[str, Any]:
        with self._lock:
            primary = next(iter(self._channels.values()), {})
            return {
                "running": self._running,
                "mode": self._mode,
                "channels": {k: dict(v) for k, v in self._channels.items()},
                "annotated_image": primary.get("annotated_image", ""),
                "detections": primary.get("detections", []),
                "alerts": primary.get("alerts", []),
                "faces_detected": primary.get("faces_detected", 0),
                "frame_luminance": primary.get("frame_luminance"),
                "poor_lighting": primary.get("poor_lighting", False),
            }


SERVER_CAMERA = ServerCameraManager()


# ---------------------------------------------------------------------------
# Security & Auth Helpers
# ---------------------------------------------------------------------------
def _extract_token() -> str:
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        return auth_header[7:].strip()
    cookie_tok = request.cookies.get("smartattend_token", "").strip()
    if cookie_tok:
        return cookie_tok
    if request.path.startswith("/api/media/"):
        return request.args.get("token", "").strip()
    return ""


def require_auth(roles: tuple[str, ...] | None = None):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            token = _extract_token()
            conn = get_connection()
            try:
                user = get_user_by_token(conn, token)
            finally:
                conn.close()

            if not user:
                return jsonify({"error": "Authentication required"}), 401
            if roles and user["role"] not in roles:
                return jsonify({"error": "Forbidden: insufficient role permissions"}), 403
            g.user = user
            g.token = token
            return fn(*args, **kwargs)
        return wrapper
    return decorator


def _validate_required(data: dict[str, Any], fields: list[str]) -> str | None:
    for f in fields:
        val = str(data.get(f, "")).strip()
        if not val:
            return f"Field '{f}' is required"
    return None


def _safe_id(raw: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "_", raw.strip())


# ---------------------------------------------------------------------------
# Health & Auth Routes
# ---------------------------------------------------------------------------
@app.route("/api/health", methods=["GET"])
def health():
    conn = get_connection()
    try:
        students_count = conn.execute("SELECT COUNT(*) FROM students").fetchone()[0]
        faces_count = conn.execute("SELECT COUNT(*) FROM face_encodings").fetchone()[0]
    finally:
        conn.close()
    return jsonify({
        "status": "online",
        "students_count": students_count,
        "face_encodings_count": faces_count,
        "timestamp": datetime.now().isoformat(),
    })


@app.route("/api/auth/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))
    portal_role = data.get("role")

    if not username or not password:
        return jsonify({"error": "Username and password are required"}), 400
    if portal_role and portal_role not in ("admin", "faculty", "student"):
        return jsonify({"error": "Invalid portal role"}), 400

    conn = get_connection()
    try:
        user = authenticate_user(conn, username, password, expected_role=portal_role)
        if not user:
            return jsonify({"error": "Invalid credentials for the selected portal"}), 401
        token = create_session(conn, user["id"], user["role"])
        safe_user = {
            "id": user["id"],
            "username": user["username"],
            "role": user["role"],
            "full_name": user["full_name"],
            "email": user["email"],
            "department": user["department"],
            "student_id": user["student_id"],
            "faculty_id": user["faculty_id"],
            "admin_id": user["admin_id"],
        }
        resp = make_response(jsonify({"token": token, "user": safe_user}))
        resp.set_cookie("smartattend_token", token, httponly=True, samesite="Lax", max_age=43200)
        return resp
    finally:
        conn.close()


@app.route("/api/auth/logout", methods=["POST"])
@require_auth()
def logout():
    conn = get_connection()
    try:
        conn.execute("DELETE FROM sessions WHERE token = ?", (g.token,))
        conn.commit()
    finally:
        conn.close()
    resp = make_response(jsonify({"ok": True}))
    resp.delete_cookie("smartattend_token")
    return resp


@app.route("/api/auth/me", methods=["GET"])
@require_auth()
def auth_me():
    return jsonify({"user": g.user})


# ---------------------------------------------------------------------------
# Authenticated Media Access (face samples & unknown snapshots)
# ---------------------------------------------------------------------------
@app.route("/api/media/<path:rel_path>", methods=["GET"])
@require_auth()
def serve_media(rel_path: str):
    clean = os.path.normpath(rel_path).replace("\\", "/")
    if clean.startswith("..") or os.path.isabs(clean):
        return jsonify({"error": "Invalid path"}), 400

    if not (clean.startswith("dataset/") or clean.startswith("snapshots/")):
        return jsonify({"error": "Access denied"}), 403

    # Students may only access their own registered face images
    if g.user["role"] == "student":
        own_prefix = f"dataset/{g.user['student_id']}/"
        if not clean.startswith(own_prefix):
            return jsonify({"error": "Forbidden"}), 403

    abs_file = os.path.join(RUNTIME_DIR, clean)
    if not os.path.isfile(abs_file):
        fallback_file = os.path.join(BASE_DIR, clean)
        if os.path.isfile(fallback_file):
            abs_file = fallback_file
        elif blob_enabled() and download_media(clean, abs_file):
            pass
        else:
            return jsonify({"error": "File not found"}), 404
    directory = os.path.dirname(abs_file)
    filename = os.path.basename(abs_file)
    return send_from_directory(directory, filename)


# ---------------------------------------------------------------------------
# Dashboard Summary
# ---------------------------------------------------------------------------
@app.route("/api/dashboard/summary", methods=["GET"])
@require_auth(roles=("admin", "faculty"))
def dashboard_summary():
    date_str = request.args.get("date") or datetime.now().strftime("%Y-%m-%d")
    subject_id = request.args.get("subject_id") or ""
    classroom_id = request.args.get("classroom_id") or ""
    period_id = request.args.get("period_id") or ""

    conn = get_connection()
    try:
        total_students = conn.execute("SELECT COUNT(*) FROM students WHERE status = 'Active'").fetchone()[0]
        enrolled_students = conn.execute("SELECT COUNT(DISTINCT student_id) FROM face_encodings").fetchone()[0]
        total_encodings = conn.execute("SELECT COUNT(*) FROM face_encodings").fetchone()[0]
        total_faculty = conn.execute("SELECT COUNT(*) FROM faculty").fetchone()[0]
        total_subjects = conn.execute("SELECT COUNT(*) FROM subjects").fetchone()[0]
        total_classrooms = conn.execute("SELECT COUNT(*) FROM classrooms").fetchone()[0]

        where = ["date = ?"]
        params: list[Any] = [date_str]
        if subject_id:
            where.append("subject_id = ?")
            params.append(subject_id)
        if classroom_id:
            where.append("classroom_id = ?")
            params.append(classroom_id)
        if period_id:
            where.append("period_id = ?")
            params.append(period_id)

        rows = conn.execute(
            f"SELECT student_id, status, entry_time, exit_time, duration_seconds FROM attendance WHERE {' AND '.join(where)}",
            params,
        ).fetchall()

        present_ids = {r["student_id"] for r in rows if r["status"] == "Present"}
        late_ids = {r["student_id"] for r in rows if r["status"] == "Late"}
        absent_ids = {r["student_id"] for r in rows if r["status"] == "Absent"}
        exited_count = sum(1 for r in rows if r["exit_time"])

        unk_where = ["date = ?"]
        unk_params: list[Any] = [date_str]
        if subject_id:
            unk_where.append("subject_id = ?")
            unk_params.append(subject_id)
        if classroom_id:
            unk_where.append("classroom_id = ?")
            unk_params.append(classroom_id)
        unknown_today = conn.execute(
            f"SELECT COUNT(*) FROM unknown_faces WHERE {' AND '.join(unk_where)}", unk_params
        ).fetchone()[0]

        unread_alerts = conn.execute("SELECT COUNT(*) FROM notifications WHERE is_read = 0").fetchone()[0]

        # Hourly entry distribution from actual DB records
        hour_buckets: dict[str, int] = {}
        for r in rows:
            et = r["entry_time"] or ""
            if len(et) >= 2 and et[:2].isdigit():
                hr = f"{et[:2]}:00"
                hour_buckets[hr] = hour_buckets.get(hr, 0) + 1
        hourly_entries = [{"hour": h, "count": hour_buckets[h]} for h in sorted(hour_buckets.keys())]

        # Present vs absent calculation: if no explicit absent rows yet, remaining active students are not marked yet
        attended_count = len(present_ids | late_ids)
        not_marked = max(0, total_students - attended_count - len(absent_ids))

        return jsonify({
            "date": date_str,
            "total_students": total_students,
            "enrolled_students": enrolled_students,
            "total_encodings": total_encodings,
            "total_faculty": total_faculty,
            "total_subjects": total_subjects,
            "total_classrooms": total_classrooms,
            "present_count": len(present_ids),
            "late_count": len(late_ids),
            "absent_count": len(absent_ids),
            "not_marked_count": not_marked,
            "exited_count": exited_count,
            "unknown_today": unknown_today,
            "unread_alerts": unread_alerts,
            "hourly_entries": hourly_entries,
        })
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Student Management (Admin & Faculty read; Admin full CRUD)
# ---------------------------------------------------------------------------
@app.route("/api/students", methods=["GET"])
@require_auth(roles=("admin", "faculty"))
def list_students():
    q = (request.args.get("search") or "").strip().lower()
    dept = (request.args.get("department") or "").strip()

    conn = get_connection()
    try:
        rows = conn.execute("""
            SELECT s.*,
                   (SELECT COUNT(*) FROM face_encodings fe WHERE fe.student_id = s.student_id) AS face_count
            FROM students s
            ORDER BY s.student_id ASC
        """).fetchall()
        result = []
        for r in rows:
            item = dict(r)
            if dept and item["department"] != dept:
                continue
            if q and q not in item["student_id"].lower() and q not in item["name"].lower() and q not in item["department"].lower():
                continue
            result.append(item)
        return jsonify({"students": result, "total": len(result)})
    finally:
        conn.close()


@app.route("/api/students", methods=["POST"])
@require_auth(roles=("admin",))
def create_student():
    data = request.get_json(silent=True) or {}
    err = _validate_required(data, ["student_id", "name", "department"])
    if err:
        return jsonify({"error": err}), 400

    student_id = _safe_id(data["student_id"])
    name = data["name"].strip()
    department = data["department"].strip()
    year = str(data.get("year") or "II").strip()
    section = str(data.get("section") or "A").strip()
    email = str(data.get("email") or f"{student_id.lower()}@smartattend.edu").strip()
    phone = str(data.get("phone") or "").strip()
    enrollment_date = str(data.get("enrollment_date") or datetime.now().strftime("%Y-%m-%d")).strip()
    password = str(data.get("password") or "Student@123")
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    conn = get_connection()
    try:
        if conn.execute("SELECT 1 FROM students WHERE student_id = ?", (student_id,)).fetchone():
            return jsonify({"error": f"Student ID '{student_id}' already exists"}), 409

        conn.execute(
            """INSERT INTO students (student_id, name, department, year, section, email, phone, enrollment_date, status, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'Active', ?)""",
            (student_id, name, department, year, section, email, phone, enrollment_date, now),
        )
        conn.execute(
            """INSERT INTO users (username, password_hash, role, full_name, email, department, student_id, created_at)
               VALUES (?, ?, 'student', ?, ?, ?, ?, ?)""",
            (student_id, generate_password_hash(password), name, email, department, student_id, now),
        )
        conn.commit()
        FACE_INDEX.invalidate()
        return jsonify({"ok": True, "student_id": student_id}), 201
    finally:
        conn.close()


@app.route("/api/students/<student_id>", methods=["PUT"])
@require_auth(roles=("admin",))
def update_student(student_id: str):
    data = request.get_json(silent=True) or {}
    conn = get_connection()
    try:
        existing = conn.execute("SELECT * FROM students WHERE student_id = ?", (student_id,)).fetchone()
        if not existing:
            return jsonify({"error": "Student not found"}), 404

        name = str(data.get("name", existing["name"])).strip()
        department = str(data.get("department", existing["department"])).strip()
        year = str(data.get("year", existing["year"])).strip()
        section = str(data.get("section", existing["section"])).strip()
        email = str(data.get("email", existing["email"])).strip()
        phone = str(data.get("phone", existing["phone"])).strip()
        enrollment_date = str(data.get("enrollment_date", existing["enrollment_date"])).strip()
        status = str(data.get("status", existing["status"])).strip()

        conn.execute(
            """UPDATE students
               SET name = ?, department = ?, year = ?, section = ?, email = ?, phone = ?, enrollment_date = ?, status = ?
               WHERE student_id = ?""",
            (name, department, year, section, email, phone, enrollment_date, status, student_id),
        )
        conn.execute(
            "UPDATE users SET full_name = ?, email = ?, department = ? WHERE student_id = ?",
            (name, email, department, student_id),
        )
        conn.commit()
        FACE_INDEX.invalidate()
        return jsonify({"ok": True})
    finally:
        conn.close()


@app.route("/api/students/<student_id>", methods=["DELETE"])
@require_auth(roles=("admin",))
def delete_student(student_id: str):
    conn = get_connection()
    try:
        existing = conn.execute("SELECT 1 FROM students WHERE student_id = ?", (student_id,)).fetchone()
        if not existing:
            return jsonify({"error": "Student not found"}), 404
        conn.execute("DELETE FROM students WHERE student_id = ?", (student_id,))
        conn.commit()
        FACE_INDEX.invalidate()
        return jsonify({"ok": True})
    finally:
        conn.close()


@app.route("/api/students/import-csv", methods=["POST"])
@require_auth(roles=("admin",))
def import_students_csv():
    if "file" not in request.files:
        return jsonify({"error": "CSV file is required"}), 400
    f = request.files["file"]
    text = f.read().decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    default_pw_hash = generate_password_hash("Student@123")
    inserted = 0
    updated = 0

    conn = get_connection()
    try:
        for row in reader:
            sid = _safe_id(row.get("student_id") or row.get("Student ID") or row.get("id") or "")
            name = (row.get("name") or row.get("Name") or "").strip()
            dept = (row.get("department") or row.get("Department") or "CSE").strip()
            year = (row.get("year") or row.get("Year") or "II").strip()
            section = (row.get("section") or row.get("Section") or "A").strip()
            email = (row.get("email") or row.get("Email") or f"{sid.lower()}@smartattend.edu").strip()
            if not sid or not name:
                continue

            exists = conn.execute("SELECT 1 FROM students WHERE student_id = ?", (sid,)).fetchone()
            if exists:
                conn.execute(
                    "UPDATE students SET name = ?, department = ?, year = ?, section = ?, email = ? WHERE student_id = ?",
                    (name, dept, year, section, email, sid),
                )
                updated += 1
            else:
                conn.execute(
                    """INSERT INTO students (student_id, name, department, year, section, email, enrollment_date, status, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, 'Active', ?)""",
                    (sid, name, dept, year, section, email, datetime.now().strftime("%Y-%m-%d"), now),
                )
                conn.execute(
                    """INSERT OR IGNORE INTO users (username, password_hash, role, full_name, email, department, student_id, created_at)
                       VALUES (?, ?, 'student', ?, ?, ?, ?, ?)""",
                    (sid, default_pw_hash, name, email, dept, sid, now),
                )
                inserted += 1
        conn.commit()
        FACE_INDEX.invalidate()
        return jsonify({"ok": True, "inserted": inserted, "updated": updated})
    finally:
        conn.close()


@app.route("/api/students/<student_id>/faces", methods=["GET"])
@require_auth(roles=("admin", "faculty"))
def get_student_faces(student_id: str):
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT id, student_id, image_path, quality_score, lighting_score, created_at FROM face_encodings WHERE student_id = ? ORDER BY id DESC",
            (student_id,),
        ).fetchall()
        return jsonify({"faces": [dict(r) for r in rows]})
    finally:
        conn.close()


@app.route("/api/students/<student_id>/faces", methods=["POST"])
@require_auth(roles=("admin",))
def register_student_faces(student_id: str):
    """Accept multipart image files or JSON array of base64 webcam frames."""
    frames_bgr = []

    if request.files:
        for file_obj in request.files.getlist("images"):
            raw = file_obj.read()
            if not raw:
                continue
            arr = np.frombuffer(raw, dtype=np.uint8)
            img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if img is not None:
                frames_bgr.append(img)
    else:
        data = request.get_json(silent=True) or {}
        for b64 in data.get("frames", []):
            img = decode_base64_image(b64)
            if img is not None:
                frames_bgr.append(img)

    if not frames_bgr:
        return jsonify({"error": "No valid images or camera frames provided"}), 400

    res = enroll_student_face_frames(student_id, frames_bgr)
    if not res.get("ok"):
        return jsonify({"error": res.get("error") or "No clear face detected in provided images", "details": res}), 422
    return jsonify(res), 201


@app.route("/api/students/<student_id>/faces/<int:face_id>", methods=["DELETE"])
@require_auth(roles=("admin",))
def delete_student_face(student_id: str, face_id: int):
    conn = get_connection()
    try:
        row = conn.execute("SELECT image_path FROM face_encodings WHERE id = ? AND student_id = ?", (face_id, student_id)).fetchone()
        if not row:
            return jsonify({"error": "Face sample not found"}), 404
        conn.execute("DELETE FROM face_encodings WHERE id = ?", (face_id,))
        conn.commit()
        FACE_INDEX.invalidate()
        SESSION_TRACKER.sessions.clear()
        abs_img = os.path.join(RUNTIME_DIR, row["image_path"])
        if os.path.isfile(abs_img):
            os.remove(abs_img)
        return jsonify({"ok": True})
    finally:
        conn.close()


@app.route("/api/students/<student_id>/faces", methods=["DELETE"])
@require_auth(roles=("admin",))
def delete_all_student_faces(student_id: str):
    conn = get_connection()
    try:
        rows = conn.execute("SELECT image_path FROM face_encodings WHERE student_id = ?", (student_id,)).fetchall()
        cur = conn.execute("DELETE FROM face_encodings WHERE student_id = ?", (student_id,))
        conn.execute("UPDATE students SET photo_path = '' WHERE student_id = ?", (student_id,))
        conn.commit()
        FACE_INDEX.invalidate()
        SESSION_TRACKER.sessions.clear()
        for r in rows:
            abs_img = os.path.join(RUNTIME_DIR, r["image_path"])
            if os.path.isfile(abs_img):
                try:
                    os.remove(abs_img)
                except OSError:
                    pass
        return jsonify({"ok": True, "deleted": cur.rowcount})
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Faculty, Classrooms, Subjects, Periods & Assignments CRUD (Admin)
# ---------------------------------------------------------------------------
@app.route("/api/faculty", methods=["GET"])
@require_auth(roles=("admin", "faculty"))
def list_faculty():
    conn = get_connection()
    try:
        rows = conn.execute("SELECT * FROM faculty ORDER BY faculty_id ASC").fetchall()
        return jsonify({"faculty": [dict(r) for r in rows]})
    finally:
        conn.close()


@app.route("/api/faculty", methods=["POST"])
@require_auth(roles=("admin",))
def create_faculty():
    data = request.get_json(silent=True) or {}
    err = _validate_required(data, ["faculty_id", "name", "email", "department"])
    if err:
        return jsonify({"error": err}), 400
    fid = _safe_id(data["faculty_id"])
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    pw = str(data.get("password") or "Faculty@123")
    conn = get_connection()
    try:
        if conn.execute("SELECT 1 FROM faculty WHERE faculty_id = ? OR email = ?", (fid, data["email"].strip())).fetchone():
            return jsonify({"error": "Faculty ID or email already exists"}), 409
        conn.execute(
            "INSERT INTO faculty (faculty_id, name, email, department, designation, phone, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (fid, data["name"].strip(), data["email"].strip(), data["department"].strip(), str(data.get("designation") or "Assistant Professor").strip(), str(data.get("phone") or "").strip(), now),
        )
        conn.execute(
            """INSERT INTO users (username, password_hash, role, full_name, email, department, faculty_id, created_at)
               VALUES (?, ?, 'faculty', ?, ?, ?, ?, ?)""",
            (fid.lower(), generate_password_hash(pw), data["name"].strip(), data["email"].strip(), data["department"].strip(), fid, now),
        )
        conn.commit()
        return jsonify({"ok": True, "faculty_id": fid}), 201
    finally:
        conn.close()


@app.route("/api/faculty/<faculty_id>", methods=["DELETE"])
@require_auth(roles=("admin",))
def delete_faculty(faculty_id: str):
    conn = get_connection()
    try:
        conn.execute("DELETE FROM faculty WHERE faculty_id = ?", (faculty_id,))
        conn.commit()
        return jsonify({"ok": True})
    finally:
        conn.close()


@app.route("/api/classrooms", methods=["GET"])
@require_auth(roles=("admin", "faculty"))
def list_classrooms():
    conn = get_connection()
    try:
        rows = conn.execute("SELECT * FROM classrooms ORDER BY code ASC").fetchall()
        return jsonify({"classrooms": [dict(r) for r in rows]})
    finally:
        conn.close()


@app.route("/api/classrooms", methods=["POST"])
@require_auth(roles=("admin",))
def create_classroom():
    data = request.get_json(silent=True) or {}
    err = _validate_required(data, ["code", "name"])
    if err:
        return jsonify({"error": err}), 400
    cid = _safe_id(data.get("classroom_id") or f"CLS-{data['code']}")
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = get_connection()
    try:
        conn.execute(
            "INSERT INTO classrooms (classroom_id, code, name, building, capacity, camera_source, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (cid, data["code"].strip(), data["name"].strip(), str(data.get("building") or "Main Block").strip(), int(data.get("capacity") or 60), str(data.get("camera_source") or "0").strip(), now),
        )
        conn.commit()
        return jsonify({"ok": True, "classroom_id": cid}), 201
    except Exception as exc:
        return jsonify({"error": str(exc)}), 409
    finally:
        conn.close()


@app.route("/api/classrooms/<classroom_id>", methods=["DELETE"])
@require_auth(roles=("admin",))
def delete_classroom(classroom_id: str):
    conn = get_connection()
    try:
        conn.execute("DELETE FROM classrooms WHERE classroom_id = ?", (classroom_id,))
        conn.commit()
        return jsonify({"ok": True})
    finally:
        conn.close()


@app.route("/api/subjects", methods=["GET"])
@require_auth(roles=("admin", "faculty"))
def list_subjects():
    conn = get_connection()
    try:
        rows = conn.execute("""
            SELECT sub.*, f.name AS faculty_name
            FROM subjects sub
            LEFT JOIN faculty f ON f.faculty_id = sub.faculty_id
            ORDER BY sub.code ASC
        """).fetchall()
        return jsonify({"subjects": [dict(r) for r in rows]})
    finally:
        conn.close()


@app.route("/api/subjects", methods=["POST"])
@require_auth(roles=("admin",))
def create_subject():
    data = request.get_json(silent=True) or {}
    err = _validate_required(data, ["code", "name", "department"])
    if err:
        return jsonify({"error": err}), 400
    sid = _safe_id(data.get("subject_id") or data["code"])
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = get_connection()
    try:
        conn.execute(
            "INSERT INTO subjects (subject_id, code, name, department, faculty_id, credits, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (sid, data["code"].strip(), data["name"].strip(), data["department"].strip(), data.get("faculty_id") or None, int(data.get("credits") or 3), now),
        )
        conn.commit()
        return jsonify({"ok": True, "subject_id": sid}), 201
    except Exception as exc:
        return jsonify({"error": str(exc)}), 409
    finally:
        conn.close()


@app.route("/api/subjects/<subject_id>", methods=["DELETE"])
@require_auth(roles=("admin",))
def delete_subject(subject_id: str):
    conn = get_connection()
    try:
        conn.execute("DELETE FROM subjects WHERE subject_id = ?", (subject_id,))
        conn.commit()
        return jsonify({"ok": True})
    finally:
        conn.close()


@app.route("/api/periods", methods=["GET"])
@require_auth(roles=("admin", "faculty"))
def list_periods():
    conn = get_connection()
    try:
        rows = conn.execute("SELECT * FROM periods ORDER BY period_number ASC").fetchall()
        return jsonify({"periods": [dict(r) for r in rows]})
    finally:
        conn.close()


@app.route("/api/periods", methods=["POST"])
@require_auth(roles=("admin",))
def create_period():
    data = request.get_json(silent=True) or {}
    err = _validate_required(data, ["name", "start_time", "end_time"])
    if err:
        return jsonify({"error": err}), 400
    num = int(data.get("period_number") or 1)
    pid = _safe_id(data.get("period_id") or f"PER{num:03d}")
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = get_connection()
    try:
        conn.execute(
            "INSERT INTO periods (period_id, period_number, name, start_time, end_time, late_threshold_minutes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (pid, num, data["name"].strip(), data["start_time"].strip(), data["end_time"].strip(), int(data.get("late_threshold_minutes") or 10), now),
        )
        conn.commit()
        return jsonify({"ok": True, "period_id": pid}), 201
    except Exception as exc:
        return jsonify({"error": str(exc)}), 409
    finally:
        conn.close()


@app.route("/api/periods/<period_id>", methods=["DELETE"])
@require_auth(roles=("admin",))
def delete_period(period_id: str):
    conn = get_connection()
    try:
        conn.execute("DELETE FROM periods WHERE period_id = ?", (period_id,))
        conn.commit()
        return jsonify({"ok": True})
    finally:
        conn.close()


@app.route("/api/assignments", methods=["GET"])
@require_auth(roles=("admin", "faculty"))
def list_assignments():
    conn = get_connection()
    try:
        where = ["1=1"]
        params: list[Any] = []
        if g.user["role"] == "faculty":
            where.append("fa.faculty_id = ?")
            params.append(g.user["faculty_id"])
        rows = conn.execute(f"""
            SELECT fa.*, f.name AS faculty_name, sub.code AS subject_code, sub.name AS subject_name,
                   cls.code AS classroom_code, cls.name AS classroom_name,
                   p.name AS period_name, p.start_time, p.end_time
            FROM faculty_assignments fa
            JOIN faculty f ON f.faculty_id = fa.faculty_id
            JOIN subjects sub ON sub.subject_id = fa.subject_id
            JOIN classrooms cls ON cls.classroom_id = fa.classroom_id
            JOIN periods p ON p.period_id = fa.period_id
            WHERE {' AND '.join(where)}
            ORDER BY p.period_number ASC
        """, params).fetchall()
        return jsonify({"assignments": [dict(r) for r in rows]})
    finally:
        conn.close()


@app.route("/api/assignments", methods=["POST"])
@require_auth(roles=("admin",))
def create_assignment():
    data = request.get_json(silent=True) or {}
    err = _validate_required(data, ["faculty_id", "subject_id", "classroom_id", "period_id"])
    if err:
        return jsonify({"error": err}), 400
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = get_connection()
    try:
        conn.execute(
            "INSERT INTO faculty_assignments (faculty_id, subject_id, classroom_id, period_id, section, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (data["faculty_id"], data["subject_id"], data["classroom_id"], data["period_id"], str(data.get("section") or "A"), now),
        )
        conn.commit()
        return jsonify({"ok": True}), 201
    except Exception as exc:
        return jsonify({"error": str(exc)}), 409
    finally:
        conn.close()


@app.route("/api/assignments/<int:assign_id>", methods=["DELETE"])
@require_auth(roles=("admin",))
def delete_assignment(assign_id: int):
    conn = get_connection()
    try:
        conn.execute("DELETE FROM faculty_assignments WHERE id = ?", (assign_id,))
        conn.commit()
        return jsonify({"ok": True})
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Computer Vision: Live Camera, Uploaded Video & Face Tracking
# ---------------------------------------------------------------------------
@app.route("/api/cv/process-frame", methods=["POST"])
@require_auth(roles=("admin", "faculty"))
def cv_process_frame():
    data = request.get_json(silent=True) or {}
    err = _validate_required(data, ["frame", "subject_id", "classroom_id", "period_id"])
    if err:
        return jsonify({"error": err}), 400

    frame = decode_base64_image(data["frame"])
    if frame is None:
        return jsonify({"error": "Invalid image frame"}), 400

    result = SESSION_TRACKER.process_frame(
        frame,
        subject_id=data["subject_id"],
        classroom_id=data["classroom_id"],
        period_id=data["period_id"],
        source="live_camera",
        camera_label=str(data.get("camera_label") or f"CAM-{data['classroom_id']}"),
        draw_annotations=bool(data.get("draw_annotations", True)),
        marked_by=g.user["full_name"],
    )
    return jsonify(result)


@app.route("/api/cv/process-image", methods=["POST"])
@require_auth(roles=("admin", "faculty"))
def cv_process_image():
    """Detect & recognize faces directly from an uploaded saved image."""
    if "image" not in request.files:
        return jsonify({"error": "Image file is required"}), 400
    img_file = request.files["image"]
    subject_id = request.form.get("subject_id", "").strip()
    classroom_id = request.form.get("classroom_id", "").strip()
    period_id = request.form.get("period_id", "").strip()
    if not subject_id or not classroom_id or not period_id:
        return jsonify({"error": "subject_id, classroom_id, and period_id are required"}), 400

    import numpy as np
    arr = np.frombuffer(img_file.read(), dtype=np.uint8)
    frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if frame is None:
        return jsonify({"error": "Could not decode uploaded image"}), 400

    result = SESSION_TRACKER.process_frame(
        frame,
        subject_id=subject_id,
        classroom_id=classroom_id,
        period_id=period_id,
        source="saved_image",
        camera_label="SAVED-IMAGE",
        draw_annotations=True,
        marked_by=g.user["full_name"],
        confirm_single_frame=True,
    )
    return jsonify(result)


@app.route("/api/cv/reset-session", methods=["POST"])
@require_auth(roles=("admin", "faculty"))
def cv_reset_session():
    data = request.get_json(silent=True) or {}
    date_str = data.get("date") or datetime.now().strftime("%Y-%m-%d")
    SESSION_TRACKER.reset_session(
        date_str,
        data.get("subject_id", "SUB001"),
        data.get("classroom_id", "CLS001"),
        data.get("period_id", "PER001"),
    )
    return jsonify({"ok": True})


@app.route("/api/cameras/config", methods=["GET"])
@require_auth(roles=("admin", "faculty"))
def get_camera_configs():
    conn = get_connection()
    try:
        rows = conn.execute("SELECT * FROM camera_streams ORDER BY stream_key ASC").fetchall()
        cameras = {}
        for r in rows:
            item = dict(r)
            item["has_password"] = bool(item.get("password"))
            item["password"] = ""  # Do not expose saved RTSP password in GET payload
            item["url"] = build_stream_url({**dict(r), "username": "", "password": ""})
            cameras[item["stream_key"]] = item
        return jsonify({"cameras": cameras})
    finally:
        conn.close()


@app.route("/api/cameras/config", methods=["PUT"])
@require_auth(roles=("admin", "faculty"))
def save_camera_configs():
    data = request.get_json(silent=True) or {}
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = get_connection()
    try:
        for key in ("entry", "exit"):
            if key not in data:
                continue
            cfg = data[key] or {}
            existing = conn.execute("SELECT * FROM camera_streams WHERE stream_key = ?", (key,)).fetchone()
            host = str(cfg.get("host") or (existing["host"] if existing else "")).strip()
            if not host:
                continue
            proto = str(cfg.get("protocol") or "rtsp://").strip()
            if proto not in ("rtsp://", "rtsps://", "http://", "https://"):
                return jsonify({"error": f"Unsupported protocol '{proto}'"}), 400
            port = _safe_port(cfg.get("port"), 554)
            path = str(cfg.get("stream_path") or "/stream1").strip()
            if path and not path.startswith("/"):
                path = "/" + path
            username = str(cfg.get("username") if cfg.get("username") is not None else (existing["username"] if existing else "")).strip()
            password = str(cfg.get("password")) if cfg.get("password") else (existing["password"] if existing else "")
            enabled = 1 if cfg.get("enabled", True) else 0
            name = str(cfg.get("name") or ("Entry Camera" if key == "entry" else "Exit Camera")).strip()
            role_type = "ENTRY" if key == "entry" else "EXIT"

            conn.execute(
                """INSERT INTO camera_streams (stream_key, name, role_type, protocol, host, port, stream_path, username, password, enabled, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(stream_key) DO UPDATE SET
                     name=excluded.name, protocol=excluded.protocol, host=excluded.host,
                     port=excluded.port, stream_path=excluded.stream_path,
                     username=excluded.username, password=excluded.password,
                     enabled=excluded.enabled, updated_at=excluded.updated_at""",
                (key, name, role_type, proto, host, port, path, username, password, enabled, now),
            )
        conn.commit()
        return jsonify({"ok": True})
    finally:
        conn.close()


@app.route("/api/cv/rtsp/test", methods=["POST"])
@require_auth(roles=("admin", "faculty"))
def test_rtsp_connection():
    data = request.get_json(silent=True) or {}
    key = data.get("stream_key")
    conn = get_connection()
    try:
        saved = conn.execute("SELECT * FROM camera_streams WHERE stream_key = ?", (key,)).fetchone() if key else None
    finally:
        conn.close()

    merged = dict(saved) if saved else {}
    for field in ("protocol", "host", "port", "stream_path", "username"):
        if data.get(field) not in (None, ""):
            merged[field] = data[field]
    if data.get("password"):
        merged["password"] = data["password"]

    if not merged.get("host"):
        return jsonify({"ok": False, "error": "Camera IP/hostname is required"}), 400

    url = build_stream_url(merged)
    display_url = build_stream_url({**merged, "username": "", "password": ""})
    host = str(merged.get("host")).strip()
    port = _safe_port(merged.get("port"), 554)

    reachable, sock_err = _check_tcp_reachable(host, port, timeout=3.0)
    if not reachable:
        if IS_VERCEL:
            return jsonify({
                "ok": False,
                "reachable": False,
                "error": (
                    f"Cannot reach campus camera {host}:{port} from Vercel cloud server ({sock_err}). "
                    "College CCTV cameras on 172.33.15.x are internal to campus LAN/VPN — "
                    "run 'python backend/app.py' locally on your college network to connect RTSP cameras, "
                    "or use Browser Webcam / Upload Video here on Vercel."
                ),
            }), 200
        return jsonify({
            "ok": False,
            "reachable": False,
            "error": (
                f"Cannot reach {host}:{port} from this PC ({sock_err}). "
                "Your Wi-Fi/laptop may be on a different VLAN from the 172.33.15.x CCTV network — "
                "connect to the college CCTV LAN/VPN, or test in VLC Media Player."
            ),
        }), 200

    cap = _open_capture(url)
    try:
        if not cap.isOpened():
            return jsonify({"ok": False, "reachable": True, "error": f"TCP port {port} on {host} is open, but RTSP stream {display_url} failed to initialize. Verify stream path (e.g. /stream1) or camera auth."}), 200
        ok, frame = _read_first_frame(cap, attempts=20)
        if not ok or frame is None:
            return jsonify({"ok": False, "reachable": True, "error": f"Stream opened ({display_url}) but returned no video frame. Verify stream path or codec."}), 200
        h, w = frame.shape[:2]
        preview = _downscale_frame(frame, max_width=1280)
        return jsonify({
            "ok": True,
            "url": display_url,
            "resolution": f"{w}x{h}",
            "preview_image": encode_image_base64(preview, quality=78),
        })
    finally:
        cap.release()


_BRIDGE_CAPS: dict[str, tuple[str, cv2.VideoCapture]] = {}
_BRIDGE_LOCK = threading.Lock()


@app.route("/api/cv/rtsp/grab", methods=["POST"])
@require_auth(roles=("admin", "faculty"))
def grab_rtsp_frame():
    """Grab a single live frame from an RTSP stream (used by Vercel Campus Bridge)."""
    data = request.get_json(silent=True) or {}
    key = str(data.get("stream_key") or "entry")
    host = str(data.get("host") or "").strip()
    if not host:
        return jsonify({"ok": False, "error": "Camera IP/hostname is required"}), 400
    url = build_stream_url({
        "protocol": data.get("protocol") or "rtsp://",
        "host": host,
        "port": _safe_port(data.get("port"), 554),
        "stream_path": data.get("stream_path") or "/stream1",
        "username": data.get("username") or "",
        "password": data.get("password") or "",
    })
    with _BRIDGE_LOCK:
        cached = _BRIDGE_CAPS.get(key)
        if cached and cached[0] != url:
            try:
                cached[1].release()
            except Exception:
                pass
            _BRIDGE_CAPS.pop(key, None)
            cached = None
        if cached is None:
            cap = _open_capture(url)
            if not cap.isOpened():
                cap.release()
                return jsonify({"ok": False, "error": f"Unable to open RTSP stream {url}"}), 200
            _BRIDGE_CAPS[key] = (url, cap)
        else:
            cap = cached[1]
        ok, frame = _read_first_frame(cap, attempts=6)
        if not ok or frame is None:
            try:
                cap.release()
            except Exception:
                pass
            _BRIDGE_CAPS.pop(key, None)
            return jsonify({"ok": False, "error": f"No frame received from {url}"}), 200
    scaled = _downscale_frame(frame, max_width=1280)
    return jsonify({"ok": True, "frame": encode_image_base64(scaled, quality=85)})


@app.route("/api/cv/server-camera/start", methods=["POST"])
@require_auth(roles=("admin", "faculty"))
def cv_server_cam_start():
    data = request.get_json(silent=True) or {}
    err = _validate_required(data, ["subject_id", "classroom_id", "period_id"])
    if err:
        return jsonify({"error": err}), 400

    mode = str(data.get("mode") or "usb").strip()
    if IS_VERCEL:
        return jsonify({
            "ok": False,
            "error": (
                "Server-side USB/RTSP background streams cannot run on cloud serverless hosting. "
                "Use Browser Webcam or Upload Video/Image on Vercel, or run 'python backend/app.py' locally on the campus LAN."
            ),
        }), 200

    sources = []

    if mode == "rtsp":
        conn = get_connection()
        try:
            rows = conn.execute("SELECT * FROM camera_streams WHERE enabled = 1 ORDER BY stream_key ASC").fetchall()
        finally:
            conn.close()

        for r in rows:
            cfg = dict(r)
            override = (data.get("cameras") or {}).get(cfg["stream_key"]) or {}
            for f in ("protocol", "host", "port", "stream_path", "username"):
                if override.get(f) not in (None, ""):
                    cfg[f] = override[f]
            if override.get("password"):
                cfg["password"] = override["password"]
            sources.append({
                "key": cfg["stream_key"],
                "label": f"{cfg['role_type']}-{cfg['host']}",
                "host": str(cfg.get("host") or "").strip(),
                "port": _safe_port(cfg.get("port"), 554),
                "source": build_stream_url(cfg),
                "display_url": build_stream_url({**cfg, "username": "", "password": ""}),
            })
        if not sources:
            return jsonify({"ok": False, "error": "No RTSP cameras enabled"}), 200
    else:
        try:
            cam_index = int(data.get("camera_index") or 0)
        except (TypeError, ValueError):
            cam_index = 0
        sources.append({
            "key": "usb",
            "label": f"CAM-{data['classroom_id']}",
            "source": cam_index,
            "display_url": f"USB Camera #{cam_index}",
        })

    res = SERVER_CAMERA.start_streams(sources, data["subject_id"], data["classroom_id"], data["period_id"], g.user["full_name"], mode=mode)
    return jsonify(res), 200


@app.route("/api/cv/server-camera/stop", methods=["POST"])
@require_auth(roles=("admin", "faculty"))
def cv_server_cam_stop():
    return jsonify(SERVER_CAMERA.stop())


@app.route("/api/cv/server-camera/status", methods=["GET"])
@require_auth(roles=("admin", "faculty"))
def cv_server_cam_status():
    return jsonify(SERVER_CAMERA.status())


@app.route("/api/cv/process-video", methods=["POST"])
@require_auth(roles=("admin", "faculty"))
def cv_process_video():
    if "video" not in request.files:
        return jsonify({"error": "Video file is required"}), 400
    video_file = request.files["video"]
    ext = os.path.splitext(video_file.filename or "")[1].lower()
    if ext not in ALLOWED_VIDEO_EXTS:
        return jsonify({"error": f"Unsupported video format '{ext}'. Allowed: MP4, AVI, MOV, MKV, WEBM"}), 400

    subject_id = request.form.get("subject_id", "").strip()
    classroom_id = request.form.get("classroom_id", "").strip()
    period_id = request.form.get("period_id", "").strip()
    if not subject_id or not classroom_id or not period_id:
        return jsonify({"error": "subject_id, classroom_id, and period_id are required"}), 400

    filename = f"{uuid.uuid4().hex[:8]}_{secure_filename(video_file.filename or 'upload.mp4')}"
    save_path = os.path.join(UPLOAD_DIR, filename)
    video_file.save(save_path)

    res = process_video_file(
        save_path,
        subject_id=subject_id,
        classroom_id=classroom_id,
        period_id=period_id,
        marked_by=g.user["full_name"],
    )
    if not res.get("ok"):
        return jsonify(res), 422
    return jsonify(res)


# ---------------------------------------------------------------------------
# Attendance Records, Correction & Finalization
# ---------------------------------------------------------------------------
@app.route("/api/attendance", methods=["GET"])
@require_auth(roles=("admin", "faculty"))
def list_attendance():
    date_str = request.args.get("date") or ""
    subject_id = request.args.get("subject_id") or ""
    classroom_id = request.args.get("classroom_id") or ""
    period_id = request.args.get("period_id") or ""
    status = request.args.get("status") or ""
    search = (request.args.get("search") or "").strip().lower()

    conn = get_connection()
    try:
        where = ["1=1"]
        params: list[Any] = []
        if date_str:
            where.append("a.date = ?")
            params.append(date_str)
        if subject_id:
            where.append("a.subject_id = ?")
            params.append(subject_id)
        if classroom_id:
            where.append("a.classroom_id = ?")
            params.append(classroom_id)
        if period_id:
            where.append("a.period_id = ?")
            params.append(period_id)
        if status and status != "ALL":
            where.append("a.status = ?")
            params.append(status)

        rows = conn.execute(f"""
            SELECT a.*, s.name AS student_name, s.department, s.year, s.section, s.photo_path,
                   sub.code AS subject_code, sub.name AS subject_name,
                   cls.code AS classroom_code, cls.name AS classroom_name,
                   p.name AS period_name
            FROM attendance a
            JOIN students s ON s.student_id = a.student_id
            LEFT JOIN subjects sub ON sub.subject_id = a.subject_id
            LEFT JOIN classrooms cls ON cls.classroom_id = a.classroom_id
            LEFT JOIN periods p ON p.period_id = a.period_id
            WHERE {' AND '.join(where)}
            ORDER BY a.date DESC, a.updated_at DESC
        """, params).fetchall()

        records = []
        for r in rows:
            item = dict(r)
            item["duration_formatted"] = format_duration(item["duration_seconds"])
            if search and search not in item["student_id"].lower() and search not in item["student_name"].lower():
                continue
            records.append(item)
        return jsonify({"attendance": records, "total": len(records)})
    finally:
        conn.close()


@app.route("/api/attendance/<int:att_id>", methods=["DELETE"])
@require_auth(roles=("admin", "faculty"))
def delete_attendance_record(att_id: int):
    conn = get_connection()
    try:
        cur = conn.execute("DELETE FROM attendance WHERE id = ?", (att_id,))
        conn.commit()
        SESSION_TRACKER.sessions.clear()
        if cur.rowcount == 0:
            return jsonify({"error": "Attendance record not found"}), 404
        return jsonify({"ok": True})
    finally:
        conn.close()


@app.route("/api/attendance", methods=["DELETE"])
@require_auth(roles=("admin", "faculty"))
def clear_attendance_records():
    date_str = request.args.get("date") or ""
    subject_id = request.args.get("subject_id") or ""
    period_id = request.args.get("period_id") or ""
    conn = get_connection()
    try:
        where = ["1=1"]
        params: list[Any] = []
        if date_str:
            where.append("date = ?")
            params.append(date_str)
        if subject_id:
            where.append("subject_id = ?")
            params.append(subject_id)
        if period_id:
            where.append("period_id = ?")
            params.append(period_id)
        cur = conn.execute(f"DELETE FROM attendance WHERE {' AND '.join(where)}", params)
        conn.commit()
        SESSION_TRACKER.sessions.clear()
        return jsonify({"ok": True, "deleted": cur.rowcount})
    finally:
        conn.close()


@app.route("/api/system/reset-session", methods=["POST"])
@require_auth(roles=("admin",))
def reset_session_data():
    """Clear attendance logs, unknown faces, and smart alerts while preserving students and setup."""
    conn = get_connection()
    try:
        unk_rows = conn.execute("SELECT snapshot_path FROM unknown_faces").fetchall()
        att_del = conn.execute("DELETE FROM attendance").rowcount
        unk_del = conn.execute("DELETE FROM unknown_faces").rowcount
        notif_del = conn.execute("DELETE FROM notifications").rowcount
        conn.commit()
        SESSION_TRACKER.sessions.clear()
        for r in unk_rows:
            rel = r["snapshot_path"] or ""
            if rel:
                abs_p = os.path.join(RUNTIME_DIR, rel)
                if os.path.isfile(abs_p):
                    try:
                        os.remove(abs_p)
                    except OSError:
                        pass
        return jsonify({
            "ok": True,
            "deleted_attendance": att_del,
            "deleted_unknowns": unk_del,
            "deleted_notifications": notif_del,
        })
    finally:
        conn.close()


@app.route("/api/attendance/correct", methods=["POST"])
@require_auth(roles=("admin", "faculty"))
def correct_attendance():
    data = request.get_json(silent=True) or {}
    err = _validate_required(data, ["student_id", "date", "subject_id", "classroom_id", "period_id", "status", "reason"])
    if err:
        return jsonify({"error": err}), 400
    status = data["status"]
    if status not in ("Present", "Absent", "Late", "Unknown"):
        return jsonify({"error": "Invalid attendance status"}), 400

    conn = get_connection()
    try:
        # If faculty, verify they are assigned or own the subject
        if g.user["role"] == "faculty":
            fid = g.user["faculty_id"]
            allowed = conn.execute(
                """SELECT 1 FROM faculty_assignments WHERE faculty_id = ? AND subject_id = ?
                   UNION SELECT 1 FROM subjects WHERE faculty_id = ? AND subject_id = ?""",
                (fid, data["subject_id"], fid, data["subject_id"]),
            ).fetchone()
            if not allowed:
                return jsonify({"error": "Not authorized to modify attendance for an unassigned subject"}), 403

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        entry_time = str(data.get("entry_time") or (datetime.now().strftime("%H:%M:%S") if status in ("Present", "Late") else ""))
        exit_time = str(data.get("exit_time") or "")
        dur = 0
        if entry_time and exit_time:
            try:
                t1 = datetime.strptime(f"{data['date']} {entry_time}", "%Y-%m-%d %H:%M:%S")
                t2 = datetime.strptime(f"{data['date']} {exit_time}", "%Y-%m-%d %H:%M:%S")
                dur = max(0, int((t2 - t1).total_seconds()))
            except Exception:
                dur = 0

        existing = conn.execute(
            "SELECT id FROM attendance WHERE student_id = ? AND date = ? AND subject_id = ? AND period_id = ?",
            (data["student_id"], data["date"], data["subject_id"], data["period_id"]),
        ).fetchone()

        if existing:
            conn.execute(
                """UPDATE attendance
                   SET status = ?, entry_time = ?, exit_time = ?, duration_seconds = ?,
                       marked_by = ?, correction_reason = ?, source = 'manual', updated_at = ?
                   WHERE id = ?""",
                (status, entry_time, exit_time, dur, g.user["full_name"], data["reason"].strip(), now_str, existing["id"]),
            )
        else:
            conn.execute(
                """INSERT INTO attendance
                   (student_id, date, subject_id, classroom_id, period_id, entry_time, exit_time,
                    duration_seconds, status, confidence, source, marked_by, correction_reason, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 100.0, 'manual', ?, ?, ?)""",
                (data["student_id"], data["date"], data["subject_id"], data["classroom_id"], data["period_id"],
                 entry_time, exit_time, dur, status, g.user["full_name"], data["reason"].strip(), now_str),
            )

        create_notification(
            conn, "attendance_corrected",
            f"Attendance updated for {data['student_id']}",
            f"{g.user['full_name']} set status to {status}. Reason: {data['reason'].strip()}",
            severity="info", student_id=data["student_id"], classroom_id=data["classroom_id"],
            subject_id=data["subject_id"], period_id=data["period_id"], target_role="student",
        )
        conn.commit()
        return jsonify({"ok": True})
    finally:
        conn.close()


@app.route("/api/attendance/mark-absent-remaining", methods=["POST"])
@require_auth(roles=("admin", "faculty"))
def mark_absent_remaining():
    data = request.get_json(silent=True) or {}
    err = _validate_required(data, ["date", "subject_id", "classroom_id", "period_id"])
    if err:
        return jsonify({"error": err}), 400

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = get_connection()
    try:
        active_students = conn.execute("SELECT student_id FROM students WHERE status = 'Active'").fetchall()
        marked = 0
        for s in active_students:
            sid = s["student_id"]
            exists = conn.execute(
                "SELECT 1 FROM attendance WHERE student_id = ? AND date = ? AND subject_id = ? AND period_id = ?",
                (sid, data["date"], data["subject_id"], data["period_id"]),
            ).fetchone()
            if not exists:
                conn.execute(
                    """INSERT INTO attendance
                       (student_id, date, subject_id, classroom_id, period_id, entry_time, exit_time,
                        duration_seconds, status, confidence, source, marked_by, updated_at)
                       VALUES (?, ?, ?, ?, ?, '', '', 0, 'Absent', 0.0, 'system_finalize', ?, ?)""",
                    (sid, data["date"], data["subject_id"], data["classroom_id"], data["period_id"], g.user["full_name"], now_str),
                )
                marked += 1
        conn.commit()
        return jsonify({"ok": True, "marked_absent": marked})
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Student Portal Scoped Endpoint
# ---------------------------------------------------------------------------
@app.route("/api/student/dashboard", methods=["GET"])
@require_auth(roles=("student",))
def student_portal_dashboard():
    sid = g.user["student_id"]
    if not sid:
        return jsonify({"error": "Student profile not linked"}), 400

    conn = get_connection()
    try:
        student = conn.execute(
            "SELECT s.*, (SELECT COUNT(*) FROM face_encodings fe WHERE fe.student_id = s.student_id) AS face_count FROM students s WHERE s.student_id = ?",
            (sid,),
        ).fetchone()
        if not student:
            return jsonify({"error": "Student record not found"}), 404

        report = build_report_data(report_type="student", student_id=sid)
        alerts = conn.execute(
            """SELECT * FROM notifications
               WHERE student_id = ? OR target_role = 'all'
               ORDER BY id DESC LIMIT 25""",
            (sid,),
        ).fetchall()

        return jsonify({
            "student": dict(student),
            "summary": report["summary"],
            "subject_wise": report["subject_summary"],
            "history": report["records"],
            "alerts": [dict(a) for a in alerts],
        })
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Unknown Faces & Smart Alerts / Notifications
# ---------------------------------------------------------------------------
@app.route("/api/unknown-faces", methods=["GET"])
@require_auth(roles=("admin", "faculty"))
def list_unknown_faces():
    date_str = request.args.get("date") or ""
    conn = get_connection()
    try:
        if date_str:
            rows = conn.execute(
                "SELECT * FROM unknown_faces WHERE date = ? ORDER BY id DESC LIMIT 50", (date_str,)
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM unknown_faces ORDER BY id DESC LIMIT 50").fetchall()
        return jsonify({"unknown_faces": [dict(r) for r in rows]})
    finally:
        conn.close()


@app.route("/api/notifications", methods=["GET"])
@require_auth()
def list_notifications():
    conn = get_connection()
    try:
        if g.user["role"] == "student":
            rows = conn.execute(
                "SELECT * FROM notifications WHERE student_id = ? ORDER BY id DESC LIMIT 50",
                (g.user["student_id"],),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM notifications ORDER BY id DESC LIMIT 80").fetchall()
        return jsonify({"notifications": [dict(r) for r in rows]})
    finally:
        conn.close()


@app.route("/api/notifications/read-all", methods=["POST"])
@require_auth()
def read_all_notifications():
    conn = get_connection()
    try:
        if g.user["role"] == "student":
            conn.execute("UPDATE notifications SET is_read = 1 WHERE student_id = ?", (g.user["student_id"],))
        else:
            conn.execute("UPDATE notifications SET is_read = 1")
        conn.commit()
        return jsonify({"ok": True})
    finally:
        conn.close()


@app.route("/api/notifications", methods=["DELETE"])
@require_auth()
def clear_notifications():
    alert_type = (request.args.get("alert_type") or "").strip()
    conn = get_connection()
    try:
        if g.user["role"] == "student":
            if alert_type:
                cur = conn.execute(
                    "DELETE FROM notifications WHERE student_id = ? AND alert_type = ?",
                    (g.user["student_id"], alert_type),
                )
            else:
                cur = conn.execute("DELETE FROM notifications WHERE student_id = ?", (g.user["student_id"],))
        else:
            if alert_type:
                cur = conn.execute("DELETE FROM notifications WHERE alert_type = ?", (alert_type,))
            else:
                cur = conn.execute("DELETE FROM notifications")
        conn.commit()
        return jsonify({"ok": True, "deleted": cur.rowcount})
    finally:
        conn.close()


@app.route("/api/notifications/<int:notif_id>", methods=["DELETE"])
@require_auth()
def delete_notification(notif_id: int):
    conn = get_connection()
    try:
        if g.user["role"] == "student":
            conn.execute(
                "DELETE FROM notifications WHERE id = ? AND student_id = ?",
                (notif_id, g.user["student_id"]),
            )
        else:
            conn.execute("DELETE FROM notifications WHERE id = ?", (notif_id,))
        conn.commit()
        return jsonify({"ok": True})
    finally:
        conn.close()


@app.route("/api/unknown-faces", methods=["DELETE"])
@require_auth(roles=("admin", "faculty"))
def clear_unknown_faces():
    conn = get_connection()
    try:
        rows = conn.execute("SELECT snapshot_path FROM unknown_faces").fetchall()
        cur = conn.execute("DELETE FROM unknown_faces")
        conn.commit()
        for r in rows:
            rel = r["snapshot_path"] or ""
            if rel:
                abs_p = os.path.join(RUNTIME_DIR, rel)
                if os.path.isfile(abs_p):
                    try:
                        os.remove(abs_p)
                    except OSError:
                        pass
        return jsonify({"ok": True, "deleted": cur.rowcount})
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Reports & Exports (CSV & PDF)
# ---------------------------------------------------------------------------
@app.route("/api/reports/data", methods=["GET"])
@require_auth(roles=("admin", "faculty"))
def report_data():
    report = build_report_data(
        report_type=request.args.get("report_type", "daily"),
        date_str=request.args.get("date") or None,
        month_str=request.args.get("month") or None,
        subject_id=request.args.get("subject_id") or None,
        classroom_id=request.args.get("classroom_id") or None,
        student_id=request.args.get("student_id") or None,
        period_id=request.args.get("period_id") or None,
    )
    return jsonify(report)


@app.route("/api/reports/export/csv", methods=["GET"])
@require_auth(roles=("admin", "faculty"))
def export_csv():
    report = build_report_data(
        report_type=request.args.get("report_type", "daily"),
        date_str=request.args.get("date") or None,
        month_str=request.args.get("month") or None,
        subject_id=request.args.get("subject_id") or None,
        classroom_id=request.args.get("classroom_id") or None,
        student_id=request.args.get("student_id") or None,
        period_id=request.args.get("period_id") or None,
    )
    csv_bytes = generate_csv_bytes(report)
    fname = f"smartattend_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    return Response(
        csv_bytes,
        mimetype="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@app.route("/api/reports/export/pdf", methods=["GET"])
@require_auth(roles=("admin", "faculty"))
def export_pdf():
    report = build_report_data(
        report_type=request.args.get("report_type", "daily"),
        date_str=request.args.get("date") or None,
        month_str=request.args.get("month") or None,
        subject_id=request.args.get("subject_id") or None,
        classroom_id=request.args.get("classroom_id") or None,
        student_id=request.args.get("student_id") or None,
        period_id=request.args.get("period_id") or None,
    )
    pdf_bytes = generate_pdf_bytes(report, title="SmartAttend — Attendance Analytics Report")
    fname = f"smartattend_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
    return Response(
        pdf_bytes,
        mimetype="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


# ---------------------------------------------------------------------------
# SPA Static Fallback (when built)
# ---------------------------------------------------------------------------
@app.route("/", defaults={"path": ""})
@app.route("/<path:path>")
def serve_frontend(path: str):
    if path.startswith("api/"):
        return jsonify({"error": "Endpoint not found"}), 404
    if os.path.isdir(DIST_DIR):
        candidate = os.path.join(DIST_DIR, path)
        if path and os.path.isfile(candidate):
            return send_from_directory(DIST_DIR, path)
        index_file = os.path.join(DIST_DIR, "index.html")
        if os.path.isfile(index_file):
            return send_from_directory(DIST_DIR, "index.html")
    return jsonify({"message": "SmartAttend API running. Start Vite dev server or build frontend into dist/."})


@app.errorhandler(413)
def payload_too_large(_err):
    return jsonify({"error": "Uploaded file exceeds 250 MB limit."}), 413


@app.errorhandler(Exception)
def handle_unexpected_error(err):
    from werkzeug.exceptions import HTTPException
    if isinstance(err, HTTPException):
        return jsonify({"error": err.description}), err.code
    app.logger.exception("Unhandled backend error: %s", err)
    return jsonify({"error": f"Server error: {err}"}), 500


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False, threaded=True)
