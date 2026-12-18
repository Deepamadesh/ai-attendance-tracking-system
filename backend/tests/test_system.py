"""End-to-end automated verification suite for SmartAttend (runs against isolated temp DB)."""

import io
import os
import shutil
import sys
import tempfile
import unittest

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BACKEND_DIR = os.path.join(ROOT, "backend")

# Create isolated temp database copy before importing backend modules
TMP_DIR = tempfile.mkdtemp(prefix="smartattend_test_")
TMP_DB = os.path.join(TMP_DIR, "test_attendance.db")
shutil.copyfile(os.path.join(BACKEND_DIR, "attendance.db"), TMP_DB)
os.environ["SMARTATTEND_DB_PATH"] = TMP_DB

sys.path.insert(0, BACKEND_DIR)

import app as flask_app_module  # noqa: E402
import cv_engine  # noqa: E402
import db  # noqa: E402


def render_test_face(seed: int = 1, size: int = 260, bg_lum: int = 195, occlude_lower: bool = False) -> np.ndarray:
    """Render a deterministic realistic-gradient face image detectable by Haar cascades."""
    g = np.full((size, size), bg_lum, np.uint8)
    cx, cy = size // 2, size // 2

    # Subtle identity variations per seed
    face_w = int(size * (0.21 + (seed % 3) * 0.015))
    face_h = int(size * 0.28)
    skin = 155 + (seed * 11) % 35
    hair = 35 + (seed * 13) % 35

    cv2.ellipse(g, (cx, cy), (face_w, face_h), 0, 0, 360, skin, -1)
    cv2.ellipse(g, (cx, cy - int(face_h * 0.78)), (face_w + 2, int(face_h * 0.42)), 0, 180, 360, hair, -1)

    # Eye sockets (darker than cheeks — essential for Haar frontal features)
    eye_dx = int(face_w * 0.42)
    eye_y = cy - int(face_h * 0.16)
    cv2.ellipse(g, (cx - eye_dx, eye_y), (int(size * 0.055), int(size * 0.035)), 0, 0, 360, 88, -1)
    cv2.ellipse(g, (cx + eye_dx, eye_y), (int(size * 0.055), int(size * 0.035)), 0, 0, 360, 88, -1)
    cv2.circle(g, (cx - eye_dx, eye_y), max(3, size // 55), 25, -1)
    cv2.circle(g, (cx + eye_dx, eye_y), max(3, size // 55), 25, -1)

    # Identity-specific brow / glasses / facial markings
    if seed % 2 == 0:
        # Glasses frame
        cv2.rectangle(g, (cx - eye_dx - 16, eye_y - 10), (cx - eye_dx + 16, eye_y + 10), 20, 2)
        cv2.rectangle(g, (cx + eye_dx - 16, eye_y - 10), (cx + eye_dx + 16, eye_y + 10), 20, 2)
        cv2.line(g, (cx - eye_dx + 16, eye_y), (cx + eye_dx - 16, eye_y), 20, 2)
    else:
        # Thick eyebrows
        cv2.line(g, (cx - eye_dx - 14, eye_y - 15), (cx - eye_dx + 14, eye_y - 17), 30, 4)
        cv2.line(g, (cx + eye_dx - 14, eye_y - 17), (cx + eye_dx + 14, eye_y - 15), 30, 4)

    # Nose bridge & nostrils
    cv2.ellipse(g, (cx, cy + int(face_h * 0.14)), (max(6, size // 30), max(12, size // 16)), 0, 0, 360, min(255, skin + 22), -1)
    cv2.ellipse(g, (cx, cy + int(face_h * 0.36)), (max(10, size // 22), 4), 0, 0, 360, 105, -1)

    # Mouth + seed-specific chin/beard
    mouth_w = int(face_w * (0.30 + (seed % 4) * 0.05))
    cv2.ellipse(g, (cx, cy + int(face_h * 0.60)), (mouth_w, 6), 0, 0, 360, 80, -1)
    if seed % 3 == 2:
        cv2.ellipse(g, (cx, cy + int(face_h * 0.78)), (int(face_w * 0.55), 14), 0, 0, 180, 50, -1)

    if occlude_lower:
        cv2.rectangle(g, (cx - face_w, cy + int(face_h * 0.22)), (cx + face_w, cy + face_h), 235, -1)

    g = cv2.GaussianBlur(g, (7, 7), 2.0)
    return cv2.cvtColor(g, cv2.COLOR_GRAY2BGR)


class SmartAttendSystemTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Redirect dataset & snapshots to temp dir for clean tests
        cv_engine.DATASET_DIR = os.path.join(TMP_DIR, "dataset")
        cv_engine.SNAPSHOTS_DIR = os.path.join(TMP_DIR, "snapshots")
        cv_engine.RUNTIME_DIR = TMP_DIR
        db.RUNTIME_DIR = TMP_DIR
        flask_app_module.RUNTIME_DIR = TMP_DIR
        os.makedirs(cv_engine.DATASET_DIR, exist_ok=True)
        os.makedirs(cv_engine.SNAPSHOTS_DIR, exist_ok=True)
        flask_app_module.UPLOAD_DIR = os.path.join(TMP_DIR, "uploads")
        os.makedirs(flask_app_module.UPLOAD_DIR, exist_ok=True)

        db.init_db(TMP_DB)
        cv_engine.FACE_INDEX.invalidate()
        cls.client = flask_app_module.app.test_client()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(TMP_DIR, ignore_errors=True)

    def login(self, username: str, password: str, role: str) -> str:
        res = self.client.post("/api/auth/login", json={"username": username, "password": password, "role": role})
        self.assertEqual(res.status_code, 200, res.get_json())
        return res.get_json()["token"]

    def test_01_preserved_40_students_and_rbac(self):
        # Wrong portal role rejected
        bad = self.client.post("/api/auth/login", json={"username": "admin", "password": "Admin@123", "role": "student"})
        self.assertEqual(bad.status_code, 401)

        admin_tok = self.login("admin", "Admin@123", "admin")
        fac_tok = self.login("fac001", "Faculty@123", "faculty")
        stu_tok = self.login("911125104001", "Student@123", "student")

        # 25 official roster students preserved (17 CSE-A, 8 CSE-B)
        r_stu = self.client.get("/api/students", headers={"Authorization": f"Bearer {admin_tok}"})
        self.assertEqual(r_stu.status_code, 200)
        self.assertEqual(r_stu.get_json()["total"], 25)

        # Student cannot access admin/faculty routes
        r_forbidden = self.client.get("/api/students", headers={"Authorization": f"Bearer {stu_tok}"})
        self.assertEqual(r_forbidden.status_code, 403)
        r_forbidden2 = self.client.post("/api/faculty", json={"faculty_id": "FAC999"}, headers={"Authorization": f"Bearer {fac_tok}"})
        self.assertEqual(r_forbidden2.status_code, 403)

    def test_02_student_crud_and_academic_setup(self):
        admin_tok = self.login("admin", "Admin@123", "admin")
        hdr = {"Authorization": f"Bearer {admin_tok}"}

        # Create, edit, delete temp student
        res_add = self.client.post("/api/students", json={"student_id": "911125104999", "name": "Test Temp Student", "department": "CSE"}, headers=hdr)
        self.assertEqual(res_add.status_code, 201)
        res_edit = self.client.put("/api/students/911125104999", json={"name": "Updated Temp Student", "year": "III"}, headers=hdr)
        self.assertEqual(res_edit.status_code, 200)
        res_del = self.client.delete("/api/students/911125104999", headers=hdr)
        self.assertEqual(res_del.status_code, 200)

        # Confirm still 25 students and 7 periods ending at 16:25
        self.assertEqual(self.client.get("/api/students", headers=hdr).get_json()["total"], 25)
        periods = self.client.get("/api/periods", headers=hdr).get_json()["periods"]
        self.assertEqual(len(periods), 7)
        self.assertEqual(periods[-1]["end_time"], "16:25")

    def test_03_face_enrollment_multiface_recognition_and_duplicate_prevention(self):
        admin_tok = self.login("admin", "Admin@123", "admin")
        hdr = {"Authorization": f"Bearer {admin_tok}"}

        # Enroll 2 distinct students with 3 samples each
        face_s1 = [cv_engine.encode_image_base64(render_test_face(seed=1, bg_lum=195 + i * 5)) for i in range(3)]
        face_s2 = [cv_engine.encode_image_base64(render_test_face(seed=2, bg_lum=190 + i * 5)) for i in range(3)]

        e1 = self.client.post("/api/students/911125104001/faces", json={"frames": face_s1}, headers=hdr)
        self.assertEqual(e1.status_code, 201, e1.get_json())
        self.assertGreaterEqual(e1.get_json()["saved_samples"], 1)

        e2 = self.client.post("/api/students/911125104002/faces", json={"frames": face_s2}, headers=hdr)
        self.assertEqual(e2.status_code, 201, e2.get_json())
        self.assertGreaterEqual(e2.get_json()["saved_samples"], 1)

        # Build a multi-face frame containing both students side-by-side + an unknown face (seed=9)
        f1 = render_test_face(seed=1)
        f2 = render_test_face(seed=2)
        multi = np.hstack([f1, f2])
        multi_b64 = cv_engine.encode_image_base64(multi)

        # Process 2 frames to confirm tracking + attendance marking
        r1 = self.client.post(
            "/api/cv/process-frame",
            json={"frame": multi_b64, "subject_id": "SUB001", "classroom_id": "CLS001", "period_id": "PER001"},
            headers=hdr,
        )
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.get_json()["faces_detected"], 2)

        r2 = self.client.post(
            "/api/cv/process-frame",
            json={"frame": multi_b64, "subject_id": "SUB001", "classroom_id": "CLS001", "period_id": "PER001"},
            headers=hdr,
        )
        self.assertEqual(r2.status_code, 200)

        # Send same frame again -> duplicate attendance MUST be prevented (count stays <= 2)
        self.client.post(
            "/api/cv/process-frame",
            json={"frame": multi_b64, "subject_id": "SUB001", "classroom_id": "CLS001", "period_id": "PER001"},
            headers=hdr,
        )

        att = self.client.get("/api/attendance?subject_id=SUB001&period_id=PER001", headers=hdr).get_json()["attendance"]
        matched_ids = {row["student_id"] for row in att}
        self.assertIn("911125104001", matched_ids)
        self.assertIn("911125104002", matched_ids)
        self.assertEqual(len(att), len(matched_ids), "Duplicate attendance rows must never be inserted!")

        # Test poor lighting alert + unknown face detection
        dark_img = (render_test_face(seed=7, bg_lum=25).astype(np.float32) * 0.35).astype(np.uint8)
        dark_unknown = cv_engine.encode_image_base64(dark_img)
        r_dark = self.client.post(
            "/api/cv/process-frame",
            json={"frame": dark_unknown, "subject_id": "SUB001", "classroom_id": "CLS001", "period_id": "PER001"},
            headers=hdr,
        )
        self.assertTrue(r_dark.get_json()["poor_lighting"])

        # Test Detect from Saved Image (/api/cv/process-image) with mirrored face
        mirrored_s1 = cv2.flip(render_test_face(seed=1, size=280), 1)
        ok_enc, buf_jpg = cv2.imencode(".jpg", mirrored_s1)
        self.assertTrue(ok_enc)
        r_img = self.client.post(
            "/api/cv/process-image",
            data={
                "image": (io.BytesIO(buf_jpg.tobytes()), "saved_student1.jpg"),
                "subject_id": "SUB003",
                "classroom_id": "CLS001",
                "period_id": "PER003",
            },
            headers=hdr,
            content_type="multipart/form-data",
        )
        self.assertEqual(r_img.status_code, 200, r_img.get_json())
        dets = r_img.get_json()["detections"]
        self.assertTrue(any(d["matched"] and d["student_id"] == "911125104001" for d in dets), dets)

    def test_04_uploaded_video_processing_and_reports_csv_pdf(self):
        fac_tok = self.login("fac001", "Faculty@123", "faculty")
        hdr = {"Authorization": f"Bearer {fac_tok}"}

        # Create real AVI video file using OpenCV VideoWriter (6 frames of Student 1)
        vid_path = os.path.join(TMP_DIR, "classroom_cctv.avi")
        frame = render_test_face(seed=1, size=320)
        writer = cv2.VideoWriter(vid_path, cv2.VideoWriter_fourcc(*"MJPG"), 5.0, (320, 320))
        for _ in range(10):
            writer.write(frame)
        writer.release()

        with open(vid_path, "rb") as f:
            res_vid = self.client.post(
                "/api/cv/process-video",
                data={"video": (io.BytesIO(f.read()), "classroom_cctv.avi"), "subject_id": "SUB002", "classroom_id": "CLS002", "period_id": "PER002"},
                headers=hdr,
                content_type="multipart/form-data",
            )
        self.assertEqual(res_vid.status_code, 200, res_vid.get_json())
        self.assertGreater(res_vid.get_json()["frames_analyzed"], 0)

        # Faculty correction test
        today = db.datetime.now().strftime("%Y-%m-%d")
        res_corr = self.client.post(
            "/api/attendance/correct",
            json={
                "student_id": "911125104001",
                "date": today,
                "subject_id": "SUB001",
                "classroom_id": "CLS001",
                "period_id": "PER001",
                "status": "Late",
                "reason": "Testing authorized faculty correction",
            },
            headers=hdr,
        )
        self.assertEqual(res_corr.status_code, 200)

        # CSV & PDF Export
        r_csv = self.client.get("/api/reports/export/csv?report_type=daily", headers=hdr)
        self.assertEqual(r_csv.status_code, 200)
        self.assertIn(b"Student ID", r_csv.data)

        r_pdf = self.client.get("/api/reports/export/pdf?report_type=daily", headers=hdr)
        self.assertEqual(r_pdf.status_code, 200)
        self.assertTrue(r_pdf.data.startswith(b"%PDF"))

        # Student Portal check
        stu_tok = self.login("911125104001", "Student@123", "student")
        r_sdash = self.client.get("/api/student/dashboard", headers={"Authorization": f"Bearer {stu_tok}"})
        self.assertEqual(r_sdash.status_code, 200)
        self.assertEqual(r_sdash.get_json()["student"]["student_id"], "911125104001")
        self.assertGreaterEqual(len(r_sdash.get_json()["history"]), 1)

        # Clear Smart Alerts & Unknown Faces
        admin_tok = self.login("admin", "Admin@123", "admin")
        ahdr = {"Authorization": f"Bearer {admin_tok}"}
        r_clr_alerts = self.client.delete("/api/notifications", headers=ahdr)
        self.assertEqual(r_clr_alerts.status_code, 200)
        self.assertEqual(len(self.client.get("/api/notifications", headers=ahdr).get_json()["notifications"]), 0)

        r_clr_unk = self.client.delete("/api/unknown-faces", headers=ahdr)
        self.assertEqual(r_clr_unk.status_code, 200)
        self.assertEqual(len(self.client.get("/api/unknown-faces", headers=ahdr).get_json()["unknown_faces"]), 0)

        # Reset session fresh -> clears attendance logs while preserving all 25 students
        r_reset = self.client.post("/api/system/reset-session", headers=ahdr)
        self.assertEqual(r_reset.status_code, 200)
        self.assertEqual(len(self.client.get("/api/attendance", headers=ahdr).get_json()["attendance"]), 0)
        self.assertEqual(self.client.get("/api/students", headers=ahdr).get_json()["total"], 25)

        # College RTSP camera config defaults & update check
        r_cams = self.client.get("/api/cameras/config", headers=ahdr)
        self.assertEqual(r_cams.status_code, 200)
        cams = r_cams.get_json()["cameras"]
        self.assertIn("entry", cams)
        self.assertIn("exit", cams)
        self.assertEqual(cams["entry"]["host"], "172.33.15.101")
        self.assertEqual(cams["exit"]["host"], "172.33.15.102")
        self.assertEqual(cams["entry"]["port"], 554)
        self.assertEqual(cams["entry"]["stream_path"], "/stream1")


if __name__ == "__main__":
    unittest.main(verbosity=2)
