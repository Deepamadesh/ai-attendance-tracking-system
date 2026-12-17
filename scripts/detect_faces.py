"""Standalone OpenCV webcam detection & recognition test utility."""

import os
import sys
import cv2

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))

from cv_engine import FACE_INDEX, assess_face_quality, detect_faces, extract_face_embeddings  # noqa: E402
from db import init_db  # noqa: E402


def main():
    init_db()
    camera = cv2.VideoCapture(0)
    if not camera.isOpened():
        print("ERROR: Camera not detected!")
        return

    print("Camera connected! Press Q to exit.")
    while True:
        ok, frame = camera.read()
        if not ok:
            break
        boxes, enhanced, _ = detect_faces(frame, min_size=44)
        for (x, y, w, h) in boxes:
            crop = enhanced[y:y + h, x:x + w]
            qual = assess_face_quality(crop)
            full_e, up_e = extract_face_embeddings(crop)
            rec = FACE_INDEX.recognize(full_e, up_e, is_obstructed=qual["is_obstructed"])
            color = (0, 200, 100) if rec["matched"] else (0, 0, 220)
            label = f"{rec['name']} ({rec['confidence']}%)"
            cv2.rectangle(frame, (x, y), (x + w, y + h), color, 2)
            cv2.putText(frame, label, (x, max(20, y - 8)), cv2.FONT_HERSHEY_SIMPLEX, 0.65, color, 2)

        cv2.putText(frame, f"Faces: {len(boxes)}", (20, 35), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2)
        cv2.imshow("SmartAttend - Face Recognition Preview", frame)
        if cv2.waitKey(1) & 0xFF == ord("q"):
            break

    camera.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
