# SmartAttend — AI-Based Video Attendance Tracking System

SmartAttend is a full-stack, AI-powered classroom attendance tracking platform built with **React**, **Tailwind CSS**, **Chart.js**, **Flask**, **SQLite**, and **OpenCV**. It supports live webcam recognition, uploaded classroom CCTV video analysis, multi-face tracking, automatic entry/exit duration tracking, smart anomaly alerts, role-based portals (Admin, Faculty, Student), and CSV/PDF reporting.

---

## Architecture Overview

- **Backend (`backend/`)**:
  - `db.py`: SQLite schema, safe non-destructive migrations (preserving the 40 existing CSE student records), PBKDF2 password hashing, and session management.
  - `cv_engine.py`: OpenCV multi-cascade face detection + NMS, CLAHE & gamma lighting normalization, quality/blur/partial-obstruction assessment, HOG + spatial LBP + upper-face embeddings, cosine-similarity gallery matching, unknown-face capture, multi-frame centroid/IoU face tracking, entry/exit timestamping, and duplicate prevention.
  - `reports.py`: Daily, monthly, subject-wise, student-wise, and class-wise analytics plus UTF-8 CSV and multi-page Matplotlib PDF report generation.
  - `app.py`: Role-protected Flask REST API serving authentication, CRUD, live frame & video processing, media access, reports, and built frontend assets.
- **Frontend (`src/`)**:
  - White & navy-blue responsive dashboard UI with three isolated portals:
    - **Admin Portal** (`/admin`): KPI overview, Student Management & Face Registration Studio, Faculty/Classrooms/Subjects/Periods management, Live Video & CCTV Monitor, Attendance Log, Reports & Exports, and Smart Alerts Center.
    - **Faculty Portal** (`/faculty`): Assigned classes, Live & CCTV Attendance runner, Attendance History with authorized correction, and Class Reports.
    - **Student Portal** (`/student`): Personal attendance overview, subject-wise percentage breakdown, entry/exit/duration history, and personal alerts.
- **CLI Utilities (`scripts/`)**:
  - `seed_students.py`, `enroll_faces.py`, `detect_faces.py`.

---

## Prerequisites

- **Python** 3.10+ (tested on Python 3.12.0)
- **Node.js** 18+ and **npm** (tested on Node v24.22.1)

---

## Installation & Setup

### 1. Python Backend Setup

```powershell
cd C:\Users\deepa\.gemini\antigravity\scratch\Ai-attendance-main
pip install -r requirements.txt
```

### 2. Frontend Setup

```powershell
npm install
```

---

## Running the Application

Open two terminals in the project directory:

**Terminal 1 — Start Flask AI Backend (Port 5000):**
```powershell
python backend/app.py
```

**Terminal 2 — Start React Vite Frontend (Port 5174):**
```powershell
npm run dev
```

Then open `http://localhost:5174/` in your browser.

*(Optional production single-server mode: run `npm run build` and then `python backend/app.py`, and visit `http://localhost:5000/`.)*

---

## Default Portal Credentials

> All 40 existing CSE students (`911125104001` – `911125104111`) are preserved in `backend/attendance.db` and automatically provisioned with Student Portal logins.

| Portal | Username | Default Password |
|---|---|---|
| **Admin** | `admin` | `Admin@123` |
| **Faculty** | `fac001` / `fac002` / `fac003` | `Faculty@123` |
| **Student** | Any Student ID (e.g., `911125104001`) | `Student@123` |

---

## Running Automated Tests

```powershell
python backend/tests/test_system.py
```

The test suite runs against an isolated temporary copy of `attendance.db` and verifies:
- Preservation of all 40 existing student records
- Role-based authentication & route isolation (Admin / Faculty / Student)
- Student CRUD, Faculty/Subject/Classroom/Period CRUD
- Real OpenCV face enrollment, multi-face detection, recognition, unknown-face rejection, poor-lighting/obstruction smart alerts, and duplicate attendance prevention
- Uploaded video processing via `cv2.VideoCapture`
- Entry/exit timestamp & duration calculation
- CSV and PDF report export generation

---

## Known Limitations

- **Face Recognition Model**: Uses OpenCV multi-cascade detection (`haarcascade_frontalface_default` + `alt2`) paired with HOG + spatial LBP + upper-face embeddings so it works 100% offline with `opencv-python` and zero external model downloads. Extreme side-profiles (>45°) or tiny distant faces (<44×44 px) in low-resolution CCTV may require closer camera placement or enrolling multiple angled samples per student.
- **Browser Webcam Access**: Live webcam capture requires `https://` or `http://localhost` (standard browser security restriction). Over plain LAN HTTP (`http://10.x.x.x:5174`), use **Server OpenCV Camera** mode or **Upload CCTV Video**.
