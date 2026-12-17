"""CLI webcam face enrollment script integrated with backend face_encodings DB."""

import os
import sys
import cv2

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))

from cv_engine import detect_faces, enroll_student_face_frames  # noqa: E402
from db import init_db  # noqa: E402


def main():
    init_db()
    student_id = input("Enter Student ID: ").strip()
    if not student_id:
        print("Student ID is required!")
        return

    camera = cv2.VideoCapture(0)
    if not camera.isOpened():
        print("Camera not detected!")
        return

    captured = []
    total_samples = 15
    print("Face enrollment started! Keep one face visible. Press Q to cancel.")

    while len(captured) < total_samples:
        ok, frame = camera.read()
        if not ok:
            break
        boxes, _, _ = detect_faces(frame, min_size=70)
        vis = frame.copy()
        for (x, y, w, h) in boxes:
            cv2.rectangle(vis, (x, y), (x + w, y + h), (0, 255, 0), 2)
        if len(boxes) == 1:
            captured.append(frame.copy())
        cv2.putText(vis, f"Samples: {len(captured)}/{total_samples}", (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
        cv2.imshow("SmartAttend CLI Enrollment", vis)
        if cv2.waitKey(150) & 0xFF == ord("q"):
            break

    camera.release()
    cv2.destroyAllWindows()

    if captured:
        res = enroll_student_face_frames(student_id, captured)
        print("Enrollment result:", res)
    else:
        print("No samples captured.")


if __name__ == "__main__":
    main()
