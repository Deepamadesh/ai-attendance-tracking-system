"""Real OpenCV Face Detection, Multi-Descriptor Recognition, Tracking & Smart Alerts."""

import base64
import json
import math
import os
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

import cv2
import numpy as np

from db import RUNTIME_DIR, create_notification, get_connection

DATASET_DIR = os.path.join(RUNTIME_DIR, "dataset")
SNAPSHOTS_DIR = os.path.join(RUNTIME_DIR, "snapshots")
os.makedirs(DATASET_DIR, exist_ok=True)
os.makedirs(SNAPSHOTS_DIR, exist_ok=True)


def _load_cascade(filename: str) -> cv2.CascadeClassifier:
    path = os.path.join(cv2.data.haarcascades, filename)
    cascade = cv2.CascadeClassifier(path)
    if cascade.empty():
        raise RuntimeError(f"Failed to load OpenCV cascade: {path}")
    return cascade


FACE_CASCADE_DEFAULT = _load_cascade("haarcascade_frontalface_default.xml")
FACE_CASCADE_ALT2 = _load_cascade("haarcascade_frontalface_alt2.xml")
EYE_CASCADE = _load_cascade("haarcascade_eye.xml")

HOG_FULL = cv2.HOGDescriptor((128, 128), (32, 32), (16, 16), (16, 16), 9)
HOG_UPPER = cv2.HOGDescriptor((128, 64), (32, 32), (16, 16), (16, 16), 9)


def _l2_normalize(vec: np.ndarray) -> np.ndarray:
    norm = float(np.linalg.norm(vec))
    if norm < 1e-8:
        return vec.astype(np.float32)
    return (vec / norm).astype(np.float32)


def _compute_lbp_histogram(gray_img: np.ndarray, grid_x: int = 8, grid_y: int = 8) -> np.ndarray:
    """Compute vectorized spatial LBP histogram (16 bins per grid cell)."""
    h, w = gray_img.shape
    padded = np.pad(gray_img, 1, mode="edge").astype(np.int16)
    center = padded[1:-1, 1:-1]

    neighbors = [
        padded[0:-2, 0:-2],
        padded[0:-2, 1:-1],
        padded[0:-2, 2:],
        padded[1:-1, 2:],
        padded[2:, 2:],
        padded[2:, 1:-1],
        padded[2:, 0:-2],
        padded[1:-1, 0:-2],
    ]
    lbp = np.zeros((h, w), dtype=np.uint8)
    for idx, nb in enumerate(neighbors):
        lbp |= ((nb >= center).astype(np.uint8) << idx)

    # Quantize 256 -> 16 bins for compact & noise-tolerant spatial histograms
    quantized = (lbp >> 4).astype(np.uint8)
    cell_h = max(1, h // grid_y)
    cell_w = max(1, w // grid_x)
    hist_parts = []
    for gy in range(grid_y):
        y0 = gy * cell_h
        y1 = h if gy == grid_y - 1 else (gy + 1) * cell_h
        for gx in range(grid_x):
            x0 = gx * cell_w
            x1 = w if gx == grid_x - 1 else (gx + 1) * cell_w
            patch = quantized[y0:y1, x0:x1]
            hist = np.bincount(patch.ravel(), minlength=16).astype(np.float32)
            hist_parts.append(_l2_normalize(hist))
    return _l2_normalize(np.concatenate(hist_parts))


def normalize_lighting(gray: np.ndarray) -> tuple[np.ndarray, float]:
    """Assess frame luminance and apply gamma + CLAHE normalization."""
    mean_lum = float(np.mean(gray))
    work = gray
    if mean_lum < 65.0:
        gamma = 0.65
        lut = np.array([((i / 255.0) ** gamma) * 255 for i in range(256)], dtype=np.uint8)
        work = cv2.LUT(work, lut)
    elif mean_lum > 205.0:
        gamma = 1.45
        lut = np.array([((i / 255.0) ** gamma) * 255 for i in range(256)], dtype=np.uint8)
        work = cv2.LUT(work, lut)

    clahe = cv2.createCLAHE(clipLimit=2.4, tileGridSize=(8, 8))
    enhanced = clahe.apply(work)
    return enhanced, mean_lum


def _iou(box_a: tuple[int, int, int, int], box_b: tuple[int, int, int, int]) -> float:
    ax, ay, aw, ah = box_a
    bx, by, bw, bh = box_b
    x1 = max(ax, bx)
    y1 = max(ay, by)
    x2 = min(ax + aw, bx + bw)
    y2 = min(ay + ah, by + bh)
    inter = max(0, x2 - x1) * max(0, y2 - y1)
    if inter == 0:
        return 0.0
    union = aw * ah + bw * bh - inter
    return inter / max(1, union)


def detect_faces(frame_bgr: np.ndarray, min_size: int = 48) -> tuple[list[tuple[int, int, int, int]], np.ndarray, float]:
    """Detect multiple faces using combined Haar cascades + NMS deduplication."""
    gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
    enhanced, mean_lum = normalize_lighting(gray)

    boxes_a = FACE_CASCADE_DEFAULT.detectMultiScale(
        enhanced, scaleFactor=1.1, minNeighbors=5, minSize=(min_size, min_size)
    )
    boxes_b = FACE_CASCADE_ALT2.detectMultiScale(
        enhanced, scaleFactor=1.12, minNeighbors=5, minSize=(min_size, min_size)
    )

    raw_boxes: list[tuple[int, int, int, int]] = []
    for arr in (boxes_a, boxes_b):
        if len(arr) > 0:
            for (x, y, w, h) in arr:
                raw_boxes.append((int(x), int(y), int(w), int(h)))

    # Non-maximum suppression preferring larger/more central detections
    raw_boxes.sort(key=lambda b: b[2] * b[3], reverse=True)
    kept: list[tuple[int, int, int, int]] = []
    for box in raw_boxes:
        if all(_iou(box, k) < 0.35 for k in kept):
            kept.append(box)

    return kept, enhanced, mean_lum


def assess_face_quality(face_gray: np.ndarray) -> dict[str, Any]:
    """Measure blur, brightness, and partial occlusion indicators on a cropped face."""
    resized = cv2.resize(face_gray, (128, 128), interpolation=cv2.INTER_AREA)
    blur_var = float(cv2.Laplacian(resized, cv2.CV_64F).var())

    upper = resized[:68, :]
    lower = resized[68:, :]
    upper_std = float(np.std(upper))
    lower_std = float(np.std(lower))

    eyes = EYE_CASCADE.detectMultiScale(upper, scaleFactor=1.1, minNeighbors=3, minSize=(14, 14))
    eye_count = int(len(eyes))

    # Obstruction heuristic: lower half unnaturally uniform vs upper half, or extreme contrast gap
    obstructed = False
    if upper_std > 12.0 and lower_std < upper_std * 0.42:
        obstructed = True
    elif eye_count == 0 and blur_var > 40.0 and upper_std < 18.0:
        obstructed = True

    quality_score = min(100.0, max(0.0, (blur_var / 140.0) * 60.0 + (20.0 if eye_count >= 1 else 0.0) + (20.0 if not obstructed else 0.0)))
    return {
        "blur_variance": round(blur_var, 2),
        "is_low_quality": blur_var < 28.0,
        "is_obstructed": obstructed,
        "eye_count": eye_count,
        "quality_score": round(quality_score, 1),
    }


def _unsharp_enhance(gray: np.ndarray) -> np.ndarray:
    """Apply subtle sharpening to improve clarity on soft webcam/CCTV frames."""
    blur = cv2.GaussianBlur(gray, (0, 0), 1.2)
    return cv2.addWeighted(gray, 1.35, blur, -0.35, 0)


def extract_face_embeddings(face_gray: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Extract normalized full-face and upper-face HOG + Spatial LBP + intensity structure embeddings."""
    aligned = cv2.resize(face_gray, (128, 128), interpolation=cv2.INTER_CUBIC)
    aligned, _ = normalize_lighting(aligned)
    aligned = cv2.bilateralFilter(aligned, d=5, sigmaColor=25, sigmaSpace=25)
    aligned = _unsharp_enhance(aligned)

    hog_full = _l2_normalize(HOG_FULL.compute(aligned).ravel())
    lbp_full = _compute_lbp_histogram(aligned, grid_x=8, grid_y=8)
    struct_full = cv2.resize(aligned, (24, 24), interpolation=cv2.INTER_AREA).astype(np.float32).ravel()
    struct_full = _l2_normalize(struct_full - np.mean(struct_full))
    full_emb = _l2_normalize(np.concatenate([0.45 * hog_full, 0.35 * lbp_full, 0.20 * struct_full]))

    upper_crop = aligned[:64, :]
    hog_upper = _l2_normalize(HOG_UPPER.compute(upper_crop).ravel())
    lbp_upper = _compute_lbp_histogram(upper_crop, grid_x=8, grid_y=4)
    struct_up = cv2.resize(upper_crop, (24, 12), interpolation=cv2.INTER_AREA).astype(np.float32).ravel()
    struct_up = _l2_normalize(struct_up - np.mean(struct_up))
    upper_emb = _l2_normalize(np.concatenate([0.45 * hog_upper, 0.35 * lbp_upper, 0.20 * struct_up]))
    return full_emb, upper_emb


def detect_face_with_padding(frame_bgr: np.ndarray, min_size: int = 44) -> tuple[list[tuple[int, int, int, int]], np.ndarray, float]:
    """Detect faces, retrying with border padding so tight portrait crops are never missed."""
    boxes, enhanced, mean_lum = detect_faces(frame_bgr, min_size=min_size)
    if boxes:
        return boxes, enhanced, mean_lum

    h, w = frame_bgr.shape[:2]
    pad_y, pad_x = max(24, int(h * 0.25)), max(24, int(w * 0.25))
    padded = cv2.copyMakeBorder(frame_bgr, pad_y, pad_y, pad_x, pad_x, cv2.BORDER_REPLICATE)
    p_boxes, _, _ = detect_faces(padded, min_size=min_size)
    if p_boxes:
        mapped = []
        for (x, y, bw, bh) in p_boxes:
            nx = max(0, x - pad_x)
            ny = max(0, y - pad_y)
            nw = min(w - nx, bw)
            nh = min(h - ny, bh)
            if nw >= 30 and nh >= 30:
                mapped.append((nx, ny, nw, nh))
        if mapped:
            return mapped, enhanced, mean_lum

    # Fallback for already pre-cropped square face thumbnails (e.g. 200x200 dataset images)
    if min(h, w) >= 60 and 0.7 <= (w / max(1, h)) <= 1.4:
        return [(0, 0, w, h)], enhanced, mean_lum
    return [], enhanced, mean_lum


def decode_base64_image(data_url: str) -> np.ndarray | None:
    """Decode a base64 image or data URL into a BGR OpenCV image."""
    if not data_url:
        return None
    payload = data_url.split(",", 1)[1] if "," in data_url else data_url
    try:
        raw = base64.b64decode(payload)
        arr = np.frombuffer(raw, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        return img
    except Exception:
        return None


def encode_image_base64(frame_bgr: np.ndarray, quality: int = 80) -> str:
    ok, buf = cv2.imencode(".jpg", frame_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if not ok:
        return ""
    return "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode("ascii")


class FaceRecognitionIndex:
    """In-memory cosine-similarity gallery backed by SQLite face_encodings."""

    def __init__(self) -> None:
        self._loaded = False
        self.student_names: dict[str, str] = {}
        self.student_depts: dict[str, str] = {}
        self.full_by_student: dict[str, np.ndarray] = {}
        self.upper_by_student: dict[str, np.ndarray] = {}
        self.mean_full: np.ndarray | None = None
        self.mean_upper: np.ndarray | None = None
        self.weight_full: np.ndarray | None = None
        self.weight_upper: np.ndarray | None = None
        self.centered_full_by_student: dict[str, np.ndarray] = {}
        self.centered_upper_by_student: dict[str, np.ndarray] = {}

    def invalidate(self) -> None:
        self._loaded = False

    def sync_dataset_folder(self) -> int:
        """Index any saved image files placed inside dataset/<student_id>/ not yet in face_encodings."""
        conn = get_connection()
        added = 0
        try:
            valid_students = {r["student_id"] for r in conn.execute("SELECT student_id FROM students").fetchall()}
            indexed_paths = {r["image_path"] for r in conn.execute("SELECT image_path FROM face_encodings").fetchall()}

            if not os.path.isdir(DATASET_DIR):
                return 0
            for sid in os.listdir(DATASET_DIR):
                if sid not in valid_students:
                    continue
                sdir = os.path.join(DATASET_DIR, sid)
                if not os.path.isdir(sdir):
                    continue
                for fname in os.listdir(sdir):
                    if not fname.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
                        continue
                    rel_path = os.path.join("dataset", sid, fname).replace("\\", "/")
                    if rel_path in indexed_paths:
                        continue
                    img = cv2.imread(os.path.join(sdir, fname))
                    if img is None:
                        continue
                    boxes, enhanced, mean_lum = detect_face_with_padding(img, min_size=40)
                    if not boxes:
                        continue
                    x, y, w, h = max(boxes, key=lambda b: b[2] * b[3])
                    crop = enhanced[max(0, y):y + h, max(0, x):x + w]
                    if crop.size == 0:
                        continue
                    qual = assess_face_quality(crop)
                    full_emb, upper_emb = extract_face_embeddings(crop)
                    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    conn.execute(
                        """INSERT INTO face_encodings
                           (student_id, image_path, embedding_json, upper_embedding_json, quality_score, lighting_score, created_at)
                           VALUES (?, ?, ?, ?, ?, ?, ?)""",
                        (
                            sid, rel_path,
                            json.dumps([round(float(v), 5) for v in full_emb]),
                            json.dumps([round(float(v), 5) for v in upper_emb]),
                            qual["quality_score"], round(mean_lum, 1), now,
                        ),
                    )
                    added += 1
            if added > 0:
                conn.commit()
            return added
        finally:
            conn.close()

    def ensure_loaded(self) -> None:
        if self._loaded:
            return
        self.sync_dataset_folder()
        conn = get_connection()
        try:
            self.student_names.clear()
            self.student_depts.clear()
            grouped_full: dict[str, list[np.ndarray]] = {}
            grouped_upper: dict[str, list[np.ndarray]] = {}

            for row in conn.execute("SELECT student_id, name, department FROM students").fetchall():
                self.student_names[row["student_id"]] = row["name"]
                self.student_depts[row["student_id"]] = row["department"]

            for row in conn.execute("SELECT student_id, embedding_json, upper_embedding_json FROM face_encodings").fetchall():
                sid = row["student_id"]
                try:
                    full_vec = np.array(json.loads(row["embedding_json"]), dtype=np.float32)
                    if full_vec.size > 0:
                        grouped_full.setdefault(sid, []).append(_l2_normalize(full_vec))
                    upper_vec = np.array(json.loads(row["upper_embedding_json"] or "[]"), dtype=np.float32)
                    if upper_vec.size > 0:
                        grouped_upper.setdefault(sid, []).append(_l2_normalize(upper_vec))
                except Exception:
                    continue

            self.full_by_student = {sid: np.vstack(vecs) for sid, vecs in grouped_full.items() if vecs}
            self.upper_by_student = {sid: np.vstack(vecs) for sid, vecs in grouped_upper.items() if vecs}

            # Mean-center and inverse-sqrt-variance whiten embeddings when >= 5 distinct
            # students are enrolled so the shared average-face structure cancels out.
            if len(self.full_by_student) >= 5:
                all_full = np.vstack(list(self.full_by_student.values()))
                self.mean_full = _l2_normalize(np.mean(all_full, axis=0))
                std_full = np.maximum(np.std(all_full - self.mean_full, axis=0), 1e-4)
                self.weight_full = (1.0 / np.sqrt(std_full)).astype(np.float32)
                self.centered_full_by_student = {}
                for sid, mat in self.full_by_student.items():
                    c = (mat - self.mean_full) * self.weight_full
                    norms = np.linalg.norm(c, axis=1, keepdims=True)
                    self.centered_full_by_student[sid] = c / np.maximum(norms, 1e-8)

                if self.upper_by_student:
                    all_up = np.vstack(list(self.upper_by_student.values()))
                    self.mean_upper = _l2_normalize(np.mean(all_up, axis=0))
                    std_up = np.maximum(np.std(all_up - self.mean_upper, axis=0), 1e-4)
                    self.weight_upper = (1.0 / np.sqrt(std_up)).astype(np.float32)
                    self.centered_upper_by_student = {}
                    for sid, mat in self.upper_by_student.items():
                        c = (mat - self.mean_upper) * self.weight_upper
                        norms = np.linalg.norm(c, axis=1, keepdims=True)
                        self.centered_upper_by_student[sid] = c / np.maximum(norms, 1e-8)
                else:
                    self.mean_upper = None
                    self.weight_upper = None
                    self.centered_upper_by_student = {}
            else:
                self.mean_full = None
                self.mean_upper = None
                self.weight_full = None
                self.weight_upper = None
                self.centered_full_by_student = {}
                self.centered_upper_by_student = {}

            self._loaded = True
        finally:
            conn.close()

    def recognize(
        self,
        full_emb: np.ndarray,
        upper_emb: np.ndarray,
        is_obstructed: bool = False,
        threshold: float = 0.62,
        extra_variants: list[tuple[np.ndarray, np.ndarray]] | None = None,
    ) -> dict[str, Any]:
        """Match a face embedding (and optional flipped/scaled variants) against all enrolled students."""
        self.ensure_loaded()
        if not self.full_by_student:
            return {
                "matched": False,
                "student_id": None,
                "name": "Unknown",
                "department": "",
                "confidence": 0.0,
                "raw_score": 0.0,
                "low_confidence": False,
            }

        use_centered = self.mean_full is not None and self.weight_full is not None and len(self.centered_full_by_student) >= 5
        full_gallery = self.centered_full_by_student if use_centered else self.full_by_student
        upper_gallery = self.centered_upper_by_student if (use_centered and self.mean_upper is not None) else self.upper_by_student

        raw_variants = [(full_emb, upper_emb)]
        if extra_variants:
            raw_variants.extend(extra_variants)

        if use_centered:
            variants = [
                (
                    _l2_normalize((vf - self.mean_full) * self.weight_full),
                    _l2_normalize((vu - self.mean_upper) * self.weight_upper)
                    if (self.mean_upper is not None and self.weight_upper is not None)
                    else vu,
                )
                for vf, vu in raw_variants
            ]
        else:
            variants = raw_variants

        scores: list[tuple[str, float]] = []
        for sid, mat in full_gallery.items():
            best_var_score = -1.0
            for v_full, v_upper in variants:
                full_sims = mat @ v_full
                top_k = min(2, len(full_sims))
                top_sorted = np.sort(full_sims)[-top_k:]
                full_score = float(0.90 * top_sorted[-1] + 0.10 * np.mean(top_sorted))

                if is_obstructed and sid in upper_gallery:
                    up_sims = upper_gallery[sid] @ v_upper
                    up_k = min(2, len(up_sims))
                    up_sorted = np.sort(up_sims)[-up_k:]
                    upper_score = float(0.90 * up_sorted[-1] + 0.10 * np.mean(up_sorted))
                    combined = 0.35 * full_score + 0.65 * upper_score
                else:
                    combined = full_score

                if combined > best_var_score:
                    best_var_score = combined

            scores.append((sid, best_var_score))

        scores.sort(key=lambda item: item[1], reverse=True)
        best_sid, best_score = scores[0]
        second_score = scores[1][1] if len(scores) > 1 else 0.0
        margin = best_score - second_score

        if use_centered:
            eff_threshold = 0.49 if is_obstructed else 0.53
            is_ambiguous = len(scores) > 1 and margin < 0.06 and best_score < 0.66
            matched = best_score >= eff_threshold and not is_ambiguous
            confidence_pct = round(max(0.0, min(99.9, (0.28 + max(0.0, best_score) * 0.72) * 100.0)), 1)
            low_confidence = (0.45 <= best_score < eff_threshold) or (matched and best_score < 0.58)
        else:
            eff_threshold = 0.60 if is_obstructed else threshold
            is_ambiguous = len(scores) > 1 and margin < 0.012 and best_score < 0.78
            matched = best_score >= eff_threshold and not is_ambiguous
            confidence_pct = round(max(0.0, min(99.9, best_score * 100.0)), 1)
            low_confidence = (0.52 <= best_score < eff_threshold) or (matched and best_score < 0.68)

        if matched:
            return {
                "matched": True,
                "student_id": best_sid,
                "name": self.student_names.get(best_sid, best_sid),
                "department": self.student_depts.get(best_sid, ""),
                "confidence": confidence_pct,
                "raw_score": round(best_score, 4),
                "low_confidence": low_confidence,
            }

        return {
            "matched": False,
            "student_id": None,
            "name": "Unknown",
            "department": "",
            "confidence": confidence_pct,
            "raw_score": round(best_score, 4),
            "low_confidence": low_confidence,
        }


FACE_INDEX = FaceRecognitionIndex()


def enroll_student_face_frames(student_id: str, frames_bgr: list[np.ndarray]) -> dict[str, Any]:
    """Extract & save face samples and embeddings for a registered student."""
    conn = get_connection()
    try:
        student = conn.execute("SELECT student_id, name FROM students WHERE student_id = ?", (student_id,)).fetchone()
        if not student:
            return {"ok": False, "error": f"Student {student_id} not found"}

        save_dir = os.path.join(DATASET_DIR, student_id)
        os.makedirs(save_dir, exist_ok=True)
        existing_count = len([f for f in os.listdir(save_dir) if f.lower().endswith((".jpg", ".jpeg", ".png"))])

        saved = 0
        rejected_no_face = 0
        rejected_multi_face = 0
        quality_scores = []

        for frame in frames_bgr:
            if frame is None or frame.size == 0:
                continue
            boxes, enhanced, mean_lum = detect_face_with_padding(frame, min_size=44)
            if len(boxes) == 0:
                rejected_no_face += 1
                continue
            if len(boxes) > 1:
                # Pick largest face when enrolling single student from snapshot if slightly noisy,
                # or count multi-face warning while using dominant face
                rejected_multi_face += 1
                boxes = [max(boxes, key=lambda b: b[2] * b[3])]

            x, y, w, h = boxes[0]
            face_crop = enhanced[max(0, y):y + h, max(0, x):x + w]
            if face_crop.size == 0:
                continue

            qual = assess_face_quality(face_crop)
            full_emb, upper_emb = extract_face_embeddings(face_crop)

            existing_count += 1
            saved += 1
            filename = f"{student_id}_{existing_count}_{uuid.uuid4().hex[:6]}.jpg"
            rel_path = os.path.join("dataset", student_id, filename).replace("\\", "/")
            abs_path = os.path.join(RUNTIME_DIR, rel_path)
            resized_save = cv2.resize(face_crop, (200, 200), interpolation=cv2.INTER_AREA)
            cv2.imwrite(abs_path, resized_save)

            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            conn.execute(
                """INSERT INTO face_encodings
                   (student_id, image_path, embedding_json, upper_embedding_json, quality_score, lighting_score, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    student_id,
                    rel_path,
                    json.dumps([round(float(v), 5) for v in full_emb]),
                    json.dumps([round(float(v), 5) for v in upper_emb]),
                    qual["quality_score"],
                    round(mean_lum, 1),
                    now,
                ),
            )
            quality_scores.append(qual["quality_score"])

            if existing_count == 1 or not conn.execute("SELECT photo_path FROM students WHERE student_id = ?", (student_id,)).fetchone()["photo_path"]:
                conn.execute("UPDATE students SET photo_path = ? WHERE student_id = ?", (rel_path, student_id))

        conn.commit()
        FACE_INDEX.invalidate()
        total_samples = conn.execute("SELECT COUNT(*) FROM face_encodings WHERE student_id = ?", (student_id,)).fetchone()[0]
        return {
            "ok": saved > 0,
            "student_id": student_id,
            "saved_samples": saved,
            "total_samples": total_samples,
            "rejected_no_face": rejected_no_face,
            "multi_face_adjusted": rejected_multi_face,
            "avg_quality": round(sum(quality_scores) / len(quality_scores), 1) if quality_scores else 0.0,
        }
    finally:
        conn.close()


@dataclass
class FaceTrack:
    track_id: str
    box: tuple[int, int, int, int]
    last_seen_ts: float
    votes: dict[str, list[float]] = field(default_factory=dict)
    unknown_frames: int = 0
    confirmed_student_id: str | None = None
    last_confidence: float = 0.0
    duplicate_alerted: bool = False
    unknown_logged: bool = False


class AttendanceSessionTracker:
    """Tracks faces across frames, marks entry/exit, prevents duplicates, and emits smart alerts."""

    def __init__(self) -> None:
        self.sessions: dict[str, dict[str, Any]] = {}

    def _session_key(self, date_str: str, subject_id: str, classroom_id: str, period_id: str) -> str:
        return f"{date_str}|{subject_id}|{classroom_id}|{period_id}"

    def _get_session(self, key: str) -> dict[str, Any]:
        if key not in self.sessions:
            self.sessions[key] = {
                "tracks": {},
                "next_track_num": 1,
                "consecutive_failures": 0,
                "last_light_alert_ts": 0.0,
                "last_obstruction_alert_ts": 0.0,
                "last_unknown_alert_ts": 0.0,
                "last_dup_alert_by_student": {},
            }
        return self.sessions[key]

    def reset_session(self, date_str: str, subject_id: str, classroom_id: str, period_id: str) -> None:
        key = self._session_key(date_str, subject_id, classroom_id, period_id)
        self.sessions.pop(key, None)

    def _match_track(self, session: dict[str, Any], box: tuple[int, int, int, int], now_ts: float) -> FaceTrack:
        tracks: dict[str, FaceTrack] = session["tracks"]
        # Prune stale tracks older than 8 seconds
        stale = [tid for tid, tr in tracks.items() if (now_ts - tr.last_seen_ts) > 8.0]
        for tid in stale:
            del tracks[tid]

        cx, cy = box[0] + box[2] / 2.0, box[1] + box[3] / 2.0
        best_tid = None
        best_score = -1.0

        for tid, tr in tracks.items():
            iou = _iou(box, tr.box)
            tcx, tcy = tr.box[0] + tr.box[2] / 2.0, tr.box[1] + tr.box[3] / 2.0
            dist = math.hypot(cx - tcx, cy - tcy)
            max_dim = max(box[2], box[3], tr.box[2], tr.box[3], 40)
            if iou > 0.25 or dist < max_dim * 0.85:
                score = iou + max(0.0, 1.0 - dist / (max_dim * 1.5))
                if score > best_score:
                    best_score = score
                    best_tid = tid

        if best_tid is not None:
            tr = tracks[best_tid]
            tr.box = box
            tr.last_seen_ts = now_ts
            return tr

        tid = f"TRK-{session['next_track_num']:03d}"
        session["next_track_num"] += 1
        tr = FaceTrack(track_id=tid, box=box, last_seen_ts=now_ts)
        tracks[tid] = tr
        return tr

    def process_frame(
        self,
        frame_bgr: np.ndarray,
        subject_id: str,
        classroom_id: str,
        period_id: str,
        source: str = "live_camera",
        camera_label: str = "CAM-01",
        timestamp_dt: datetime | None = None,
        draw_annotations: bool = True,
        marked_by: str = "AI Engine",
        confirm_single_frame: bool = False,
    ) -> dict[str, Any]:
        now_dt = timestamp_dt or datetime.now()
        now_ts = now_dt.timestamp()
        date_str = now_dt.strftime("%Y-%m-%d")
        time_str = now_dt.strftime("%H:%M:%S")
        key = self._session_key(date_str, subject_id, classroom_id, period_id)
        session = self._get_session(key)

        if confirm_single_frame:
            boxes, enhanced, mean_lum = detect_face_with_padding(frame_bgr, min_size=40)
        else:
            boxes, enhanced, mean_lum = detect_faces(frame_bgr, min_size=44)
        annotated = frame_bgr.copy() if draw_annotations else None
        alerts_emitted: list[dict[str, Any]] = []
        detections: list[dict[str, Any]] = []

        conn = get_connection()
        try:
            # Lighting smart alert (throttled every 60 seconds)
            if (mean_lum < 50.0 or mean_lum > 228.0) and (now_ts - session["last_light_alert_ts"] > 60.0):
                session["last_light_alert_ts"] = now_ts
                condition = "Low illumination" if mean_lum < 50.0 else "Overexposed glare"
                title = f"Poor lighting in {camera_label} ({condition})"
                msg = f"Frame brightness {mean_lum:.1f}/255 may reduce recognition accuracy."
                create_notification(
                    conn, "poor_lighting", title, msg, severity="warning",
                    classroom_id=classroom_id, subject_id=subject_id, period_id=period_id,
                )
                alerts_emitted.append({"type": "poor_lighting", "severity": "warning", "title": title, "time": time_str})

            period_row = conn.execute("SELECT start_time, late_threshold_minutes FROM periods WHERE period_id = ?", (period_id,)).fetchone()
            late_cutoff_str = None
            if period_row and period_row["start_time"]:
                try:
                    start_dt = datetime.strptime(f"{date_str} {period_row['start_time']}", "%Y-%m-%d %H:%M")
                    late_cutoff_str = (start_dt + timedelta(minutes=int(period_row["late_threshold_minutes"] or 10))).strftime("%H:%M:%S")
                except Exception:
                    late_cutoff_str = None

            for (x, y, w, h) in boxes:
                track = self._match_track(session, (x, y, w, h), now_ts)
                face_crop = enhanced[max(0, y):y + h, max(0, x):x + w]
                if face_crop.size == 0:
                    continue

                qual = assess_face_quality(face_crop)
                full_emb, upper_emb = extract_face_embeddings(face_crop)

                # Generate mirrored & slightly tighter scale variants for webcam/saved-photo robustness
                flipped_crop = cv2.flip(face_crop, 1)
                flip_full, flip_upper = extract_face_embeddings(flipped_crop)
                fh, fw = face_crop.shape[:2]
                m_y, m_x = max(1, int(fh * 0.06)), max(1, int(fw * 0.06))
                inner_crop = face_crop[m_y:max(m_y + 10, fh - m_y), m_x:max(m_x + 10, fw - m_x)]
                in_full, in_upper = extract_face_embeddings(inner_crop)

                rec = FACE_INDEX.recognize(
                    full_emb,
                    upper_emb,
                    is_obstructed=qual["is_obstructed"],
                    extra_variants=[(flip_full, flip_upper), (in_full, in_upper)],
                )

                if qual["is_obstructed"] and (now_ts - session["last_obstruction_alert_ts"] > 45.0):
                    session["last_obstruction_alert_ts"] = now_ts
                    title = f"Partial face obstruction detected ({track.track_id})"
                    msg = f"Face in {camera_label} appears partially covered; upper-face alignment active."
                    create_notification(
                        conn, "face_obstruction", title, msg, severity="warning",
                        classroom_id=classroom_id, subject_id=subject_id, period_id=period_id,
                    )
                    alerts_emitted.append({"type": "face_obstruction", "severity": "warning", "title": title, "time": time_str})

                if rec["matched"]:
                    sid = rec["student_id"]
                    track.votes.setdefault(sid, []).append(rec["confidence"])
                    track.unknown_frames = 0
                    session["consecutive_failures"] = 0
                    track.last_confidence = rec["confidence"]

                    # Confirm identity after 2 consistent votes (or immediate on >= 74% or single-image mode)
                    vote_count = len(track.votes[sid])
                    if confirm_single_frame or vote_count >= 2 or rec["confidence"] >= 74.0:
                        track.confirmed_student_id = sid
                        avg_conf = round(sum(track.votes[sid][-5:]) / min(5, len(track.votes[sid])), 1)

                        existing = conn.execute(
                            """SELECT id, entry_time, exit_time, status FROM attendance
                               WHERE student_id = ? AND date = ? AND subject_id = ? AND period_id = ?""",
                            (sid, date_str, subject_id, period_id),
                        ).fetchone()

                        if existing is None:
                            status_val = "Late" if (late_cutoff_str and time_str > late_cutoff_str and source == "live_camera") else "Present"
                            conn.execute(
                                """INSERT INTO attendance
                                   (student_id, date, subject_id, classroom_id, period_id, entry_time, exit_time,
                                    duration_seconds, status, confidence, source, marked_by, updated_at)
                                   VALUES (?, ?, ?, ?, ?, ?, '', 0, ?, ?, ?, ?, ?)""",
                                (sid, date_str, subject_id, classroom_id, period_id, time_str, status_val, avg_conf, source, marked_by, now_dt.strftime("%Y-%m-%d %H:%M:%S")),
                            )
                            action_label = f"Entry Marked ({status_val})"
                            if rec["low_confidence"]:
                                title = f"Low-confidence match ({avg_conf}% — {rec['name']})"
                                create_notification(
                                    conn, "low_confidence", title,
                                    f"Student {sid} ({rec['name']}) matched at {avg_conf}% confidence.",
                                    severity="warning", student_id=sid, classroom_id=classroom_id, subject_id=subject_id, period_id=period_id,
                                )
                                alerts_emitted.append({"type": "low_confidence", "severity": "warning", "title": title, "time": time_str})
                        else:
                            # Duplicate prevention + entry/exit duration tracking
                            entry_time_str = existing["entry_time"] or time_str
                            try:
                                t_entry = datetime.strptime(f"{date_str} {entry_time_str}", "%Y-%m-%d %H:%M:%S")
                                dur_sec = max(0, int((now_dt - t_entry).total_seconds()))
                            except Exception:
                                dur_sec = 0

                            if dur_sec >= 5:
                                conn.execute(
                                    """UPDATE attendance
                                       SET exit_time = ?, duration_seconds = ?, confidence = MAX(confidence, ?), updated_at = ?
                                       WHERE id = ?""",
                                    (time_str, dur_sec, avg_conf, now_dt.strftime("%Y-%m-%d %H:%M:%S"), existing["id"]),
                                )
                                action_label = "Exit Updated"
                            else:
                                action_label = "Tracked (Duplicate Prevented)"

                            last_dup_ts = session["last_dup_alert_by_student"].get(sid, 0.0)
                            if not track.duplicate_alerted and (now_ts - last_dup_ts > 90.0):
                                track.duplicate_alerted = True
                                session["last_dup_alert_by_student"][sid] = now_ts
                                title = f"Duplicate attendance prevented ({rec['name']})"
                                create_notification(
                                    conn, "duplicate_attempt", title,
                                    f"{rec['name']} ({sid}) already recorded for this session; updated tracking instead.",
                                    severity="info", student_id=sid, classroom_id=classroom_id, subject_id=subject_id, period_id=period_id,
                                )
                                alerts_emitted.append({"type": "duplicate_attempt", "severity": "info", "title": title, "time": time_str})

                        detections.append({
                            "track_id": track.track_id,
                            "bbox": [x, y, w, h],
                            "matched": True,
                            "student_id": sid,
                            "name": rec["name"],
                            "department": rec["department"],
                            "confidence": avg_conf,
                            "quality": qual,
                            "action": action_label,
                        })
                        if annotated is not None:
                            color = (16, 185, 129) if not qual["is_obstructed"] else (245, 158, 11)
                            cv2.rectangle(annotated, (x, y), (x + w, y + h), color, 2)
                            label = f"{rec['name']} ({avg_conf:.0f}%)"
                            cv2.rectangle(annotated, (x, max(0, y - 24)), (x + max(w, len(label) * 9), y), color, -1)
                            cv2.putText(annotated, label, (x + 4, max(16, y - 7)), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (255, 255, 255), 1, cv2.LINE_AA)
                    else:
                        detections.append({
                            "track_id": track.track_id,
                            "bbox": [x, y, w, h],
                            "matched": True,
                            "student_id": sid,
                            "name": f"{rec['name']} (Verifying)",
                            "department": rec["department"],
                            "confidence": rec["confidence"],
                            "quality": qual,
                            "action": "Verifying",
                        })
                        if annotated is not None:
                            cv2.rectangle(annotated, (x, y), (x + w, y + h), (30, 78, 140), 2)
                            cv2.putText(annotated, f"Verifying {rec['name']}...", (x, max(18, y - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (30, 78, 140), 1, cv2.LINE_AA)
                else:
                    track.unknown_frames += 1
                    session["consecutive_failures"] += 1
                    track.last_confidence = rec["confidence"]

                    if (track.unknown_frames >= 3 or source == "uploaded_video") and not track.unknown_logged:
                        track.unknown_logged = True
                        if (now_ts - session["last_unknown_alert_ts"] > 30.0) or source == "uploaded_video":
                            session["last_unknown_alert_ts"] = now_ts
                            snap_name = f"unk_{date_str}_{uuid.uuid4().hex[:8]}.jpg"
                            rel_snap = os.path.join("snapshots", snap_name).replace("\\", "/")
                            face_bgr = frame_bgr[max(0, y):y + h, max(0, x):x + w]
                            if face_bgr.size > 0:
                                cv2.imwrite(os.path.join(RUNTIME_DIR, rel_snap), cv2.resize(face_bgr, (180, 180)))
                            conn.execute(
                                """INSERT INTO unknown_faces
                                   (date, detected_at, subject_id, classroom_id, period_id, camera_label, snapshot_path, confidence, track_id, source)
                                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                                (date_str, time_str, subject_id, classroom_id, period_id, camera_label, rel_snap, rec["confidence"], track.track_id, source),
                            )
                            title = f"Unknown person detected at {camera_label}"
                            create_notification(
                                conn, "unknown_face", title,
                                f"Unrecognized face ({track.track_id}, best score {rec['confidence']}%) logged.",
                                severity="error", classroom_id=classroom_id, subject_id=subject_id, period_id=period_id, snapshot_path=rel_snap,
                            )
                            alerts_emitted.append({"type": "unknown_face", "severity": "error", "title": title, "time": time_str, "snapshot": rel_snap})

                    if session["consecutive_failures"] in (10, 30, 60):
                        title = f"Multiple recognition failures ({session['consecutive_failures']} frames)"
                        create_notification(
                            conn, "recognition_failure", title,
                            f"Repeated unrecognized/low-quality detections in {camera_label}. Check lighting or enrollment.",
                            severity="warning", classroom_id=classroom_id, subject_id=subject_id, period_id=period_id,
                        )
                        alerts_emitted.append({"type": "recognition_failure", "severity": "warning", "title": title, "time": time_str})

                    detections.append({
                        "track_id": track.track_id,
                        "bbox": [x, y, w, h],
                        "matched": False,
                        "student_id": None,
                        "name": "Unknown",
                        "department": "",
                        "confidence": rec["confidence"],
                        "quality": qual,
                        "action": "Unknown Logged" if track.unknown_logged else "Unrecognized",
                    })
                    if annotated is not None:
                        cv2.rectangle(annotated, (x, y), (x + w, y + h), (186, 26, 26), 2)
                        label = f"Unknown ({rec['confidence']:.0f}%)"
                        cv2.rectangle(annotated, (x, max(0, y - 24)), (x + max(w, len(label) * 9), y), (186, 26, 26), -1)
                        cv2.putText(annotated, label, (x + 4, max(16, y - 7)), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (255, 255, 255), 1, cv2.LINE_AA)

            conn.commit()
        finally:
            conn.close()

        return {
            "faces_detected": len(boxes),
            "detections": detections,
            "alerts": alerts_emitted,
            "frame_luminance": round(mean_lum, 1),
            "poor_lighting": mean_lum < 50.0 or mean_lum > 228.0,
            "annotated_image": encode_image_base64(annotated) if annotated is not None else "",
        }


SESSION_TRACKER = AttendanceSessionTracker()


def process_video_file(
    video_path: str,
    subject_id: str,
    classroom_id: str,
    period_id: str,
    marked_by: str = "Faculty Upload",
    sample_fps: float = 2.5,
    max_frames: int = 180,
) -> dict[str, Any]:
    """Process an uploaded classroom CCTV/video file with OpenCV and record real attendance."""
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        conn = get_connection()
        try:
            create_notification(
                conn, "video_error", "Video processing failed",
                f"Unable to open uploaded video file: {os.path.basename(video_path)}",
                severity="error", classroom_id=classroom_id, subject_id=subject_id, period_id=period_id,
            )
            conn.commit()
        finally:
            conn.close()
        return {"ok": False, "error": "Unable to decode video file. Please upload a valid MP4/AVI/MOV/WEBM file."}

    try:
        fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        step = max(1, int(round(fps / max(0.5, sample_fps))))

        base_dt = datetime.now()
        date_str = base_dt.strftime("%Y-%m-%d")
        SESSION_TRACKER.reset_session(date_str, subject_id, classroom_id, period_id)

        processed = 0
        frame_idx = 0
        all_alerts: list[dict[str, Any]] = []
        preview_frames: list[str] = []
        recognized_students: dict[str, dict[str, Any]] = {}
        unknown_count = 0
        total_faces_seen = 0

        while processed < max_frames:
            ok, frame = cap.read()
            if not ok:
                break
            if frame_idx % step == 0:
                offset_sec = frame_idx / max(1.0, fps)
                frame_dt = base_dt + timedelta(seconds=offset_sec)
                res = SESSION_TRACKER.process_frame(
                    frame,
                    subject_id=subject_id,
                    classroom_id=classroom_id,
                    period_id=period_id,
                    source="uploaded_video",
                    camera_label=f"CCTV-{classroom_id}",
                    timestamp_dt=frame_dt,
                    draw_annotations=(len(preview_frames) < 6),
                    marked_by=marked_by,
                )
                processed += 1
                total_faces_seen += res["faces_detected"]
                all_alerts.extend(res["alerts"])

                if res["annotated_image"] and (res["faces_detected"] > 0 or len(preview_frames) == 0) and len(preview_frames) < 6:
                    preview_frames.append(res["annotated_image"])

                for det in res["detections"]:
                    if det["matched"] and det["student_id"]:
                        sid = det["student_id"]
                        recognized_students[sid] = {
                            "student_id": sid,
                            "name": det["name"],
                            "department": det["department"],
                            "confidence": det["confidence"],
                        }
                    elif not det["matched"] and det["action"] == "Unknown Logged":
                        unknown_count += 1

            frame_idx += 1

        return {
            "ok": True,
            "frames_analyzed": processed,
            "total_video_frames": total_frames,
            "video_fps": round(fps, 1),
            "total_faces_seen": total_faces_seen,
            "recognized_count": len(recognized_students),
            "recognized_students": list(recognized_students.values()),
            "unknown_count": unknown_count,
            "alerts": all_alerts,
            "preview_frames": preview_frames,
        }
    finally:
        cap.release()
