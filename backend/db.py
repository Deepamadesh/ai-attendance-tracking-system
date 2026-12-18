"""SQLite database initialization, migration, and data-access helpers for SmartAttend."""

import os
import sqlite3
from datetime import datetime, timedelta
import secrets
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from werkzeug.security import generate_password_hash, check_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
IS_VERCEL = bool(os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV"))
RUNTIME_DIR = os.environ.get("SMARTATTEND_RUNTIME_DIR") or ("/tmp/smartattend" if IS_VERCEL else BASE_DIR)
os.makedirs(RUNTIME_DIR, exist_ok=True)
DB_PATH = os.environ.get("SMARTATTEND_DB_PATH", os.path.join(RUNTIME_DIR, "attendance.db"))


def get_connection(db_path: str | None = None) -> sqlite3.Connection:
    """Return a SQLite connection with foreign keys, busy timeout, and Row factory enabled."""
    target = db_path or DB_PATH
    os.makedirs(os.path.dirname(os.path.abspath(target)), exist_ok=True)
    conn = sqlite3.connect(target, timeout=20.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 15000")
    return conn


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return {row["name"] for row in rows}


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    if column not in _table_columns(conn, table):
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_db(db_path: str | None = None) -> None:
    """Create or migrate all tables while preserving existing student records."""
    target_path = db_path or DB_PATH
    backup_path = os.path.join(BASE_DIR, "attendance_backup.db")
    if not os.path.exists(target_path) and os.path.exists(backup_path):
        import shutil
        shutil.copyfile(backup_path, target_path)

    conn = get_connection(target_path)
    try:
        conn.execute(f"PRAGMA journal_mode = {'DELETE' if IS_VERCEL else 'WAL'}")
        # Preserve original students table if it already exists, or create it.
        conn.execute("""
            CREATE TABLE IF NOT EXISTS students (
                student_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                department TEXT NOT NULL
            )
        """)

        # Extend students table safely with non-destructive ALTER TABLE.
        _ensure_column(conn, "students", "year", "TEXT NOT NULL DEFAULT 'II'")
        _ensure_column(conn, "students", "section", "TEXT NOT NULL DEFAULT 'A'")
        _ensure_column(conn, "students", "email", "TEXT DEFAULT ''")
        _ensure_column(conn, "students", "phone", "TEXT DEFAULT ''")
        _ensure_column(conn, "students", "enrollment_date", "TEXT DEFAULT '2025-08-01'")
        _ensure_column(conn, "students", "status", "TEXT NOT NULL DEFAULT 'Active'")
        _ensure_column(conn, "students", "photo_path", "TEXT DEFAULT ''")
        _ensure_column(conn, "students", "created_at", "TEXT DEFAULT ''")

        conn.execute("""
            CREATE TABLE IF NOT EXISTS faculty (
                faculty_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                department TEXT NOT NULL,
                designation TEXT NOT NULL DEFAULT 'Assistant Professor',
                phone TEXT DEFAULT '',
                created_at TEXT NOT NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS admin (
                admin_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                department TEXT NOT NULL DEFAULT 'Administration',
                created_at TEXT NOT NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('admin', 'faculty', 'student')),
                full_name TEXT NOT NULL,
                email TEXT DEFAULT '',
                department TEXT DEFAULT '',
                student_id TEXT UNIQUE REFERENCES students(student_id) ON DELETE CASCADE,
                faculty_id TEXT UNIQUE REFERENCES faculty(faculty_id) ON DELETE CASCADE,
                admin_id TEXT UNIQUE REFERENCES admin(admin_id) ON DELETE CASCADE,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                role TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS face_encodings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id TEXT NOT NULL REFERENCES students(student_id) ON DELETE CASCADE,
                image_path TEXT NOT NULL,
                embedding_json TEXT NOT NULL,
                upper_embedding_json TEXT NOT NULL DEFAULT '[]',
                quality_score REAL NOT NULL DEFAULT 0.0,
                lighting_score REAL NOT NULL DEFAULT 0.0,
                created_at TEXT NOT NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS subjects (
                subject_id TEXT PRIMARY KEY,
                code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                department TEXT NOT NULL,
                faculty_id TEXT REFERENCES faculty(faculty_id) ON DELETE SET NULL,
                credits INTEGER NOT NULL DEFAULT 3,
                created_at TEXT NOT NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS classrooms (
                classroom_id TEXT PRIMARY KEY,
                code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                building TEXT NOT NULL DEFAULT 'Computer Science Block',
                capacity INTEGER NOT NULL DEFAULT 60,
                camera_source TEXT NOT NULL DEFAULT '0',
                created_at TEXT NOT NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS periods (
                period_id TEXT PRIMARY KEY,
                period_number INTEGER NOT NULL UNIQUE,
                name TEXT NOT NULL,
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                late_threshold_minutes INTEGER NOT NULL DEFAULT 10,
                created_at TEXT NOT NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS faculty_assignments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                faculty_id TEXT NOT NULL REFERENCES faculty(faculty_id) ON DELETE CASCADE,
                subject_id TEXT NOT NULL REFERENCES subjects(subject_id) ON DELETE CASCADE,
                classroom_id TEXT NOT NULL REFERENCES classrooms(classroom_id) ON DELETE CASCADE,
                period_id TEXT NOT NULL REFERENCES periods(period_id) ON DELETE CASCADE,
                section TEXT NOT NULL DEFAULT 'A',
                created_at TEXT NOT NULL,
                UNIQUE(faculty_id, subject_id, classroom_id, period_id, section)
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS attendance (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id TEXT NOT NULL REFERENCES students(student_id) ON DELETE CASCADE,
                date TEXT NOT NULL,
                subject_id TEXT NOT NULL REFERENCES subjects(subject_id) ON DELETE CASCADE,
                classroom_id TEXT NOT NULL REFERENCES classrooms(classroom_id) ON DELETE CASCADE,
                period_id TEXT NOT NULL REFERENCES periods(period_id) ON DELETE CASCADE,
                entry_time TEXT DEFAULT '',
                exit_time TEXT DEFAULT '',
                duration_seconds INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL CHECK(status IN ('Present', 'Absent', 'Late', 'Unknown')),
                confidence REAL NOT NULL DEFAULT 0.0,
                source TEXT NOT NULL DEFAULT 'live_camera',
                marked_by TEXT DEFAULT 'AI Engine',
                correction_reason TEXT DEFAULT '',
                updated_at TEXT NOT NULL,
                UNIQUE(student_id, date, subject_id, period_id)
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS unknown_faces (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date TEXT NOT NULL,
                detected_at TEXT NOT NULL,
                subject_id TEXT REFERENCES subjects(subject_id) ON DELETE SET NULL,
                classroom_id TEXT REFERENCES classrooms(classroom_id) ON DELETE SET NULL,
                period_id TEXT REFERENCES periods(period_id) ON DELETE SET NULL,
                camera_label TEXT NOT NULL DEFAULT 'CAM-01',
                snapshot_path TEXT NOT NULL DEFAULT '',
                confidence REAL NOT NULL DEFAULT 0.0,
                track_id TEXT DEFAULT '',
                source TEXT NOT NULL DEFAULT 'live_camera'
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                alert_type TEXT NOT NULL,
                severity TEXT NOT NULL DEFAULT 'warning' CHECK(severity IN ('info', 'warning', 'error')),
                title TEXT NOT NULL,
                message TEXT NOT NULL,
                student_id TEXT REFERENCES students(student_id) ON DELETE CASCADE,
                classroom_id TEXT REFERENCES classrooms(classroom_id) ON DELETE SET NULL,
                subject_id TEXT REFERENCES subjects(subject_id) ON DELETE SET NULL,
                period_id TEXT REFERENCES periods(period_id) ON DELETE SET NULL,
                snapshot_path TEXT DEFAULT '',
                is_read INTEGER NOT NULL DEFAULT 0,
                target_role TEXT NOT NULL DEFAULT 'all',
                target_user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
                created_at TEXT NOT NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS camera_streams (
                stream_key TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                role_type TEXT NOT NULL CHECK(role_type IN ('ENTRY', 'EXIT')),
                protocol TEXT NOT NULL DEFAULT 'rtsp://',
                host TEXT NOT NULL,
                port INTEGER NOT NULL DEFAULT 554,
                stream_path TEXT NOT NULL DEFAULT '/stream1',
                username TEXT NOT NULL DEFAULT '',
                password TEXT NOT NULL DEFAULT '',
                enabled INTEGER NOT NULL DEFAULT 1,
                updated_at TEXT NOT NULL
            )
        """)

        _seed_defaults(conn)
        conn.commit()
    finally:
        conn.close()


def _seed_defaults(conn: sqlite3.Connection) -> None:
    """Seed initial structural records & accounts without altering student rows or faking attendance."""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # Backfill student emails/created_at for existing 40 students if blank
    conn.execute("""
        UPDATE students
        SET email = CASE WHEN email IS NULL OR email = '' THEN LOWER(student_id) || '@smartattend.edu' ELSE email END,
            created_at = CASE WHEN created_at IS NULL OR created_at = '' THEN ? ELSE created_at END
    """, (now,))

    # Admin account
    if conn.execute("SELECT COUNT(*) FROM admin").fetchone()[0] == 0:
        conn.execute(
            "INSERT INTO admin (admin_id, name, email, department, created_at) VALUES (?, ?, ?, ?, ?)",
            ("ADM001", "Dr. Aravind Kumar", "admin@smartattend.edu", "Administration", now),
        )

    if conn.execute("SELECT COUNT(*) FROM users WHERE role = 'admin'").fetchone()[0] == 0:
        conn.execute(
            """INSERT INTO users (username, password_hash, role, full_name, email, department, admin_id, created_at)
               VALUES (?, ?, 'admin', ?, ?, ?, ?, ?)""",
            ("admin", generate_password_hash("Admin@123"), "Dr. Aravind Kumar", "admin@smartattend.edu", "Administration", "ADM001", now),
        )

    # Faculty accounts
    if conn.execute("SELECT COUNT(*) FROM faculty").fetchone()[0] == 0:
        faculty_rows = [
            ("FAC001", "Prof. Meenakshi Sundaram", "meenakshi@smartattend.edu", "CSE", "Associate Professor", "9876543210", now),
            ("FAC002", "Dr. Karthikeyan Raj", "karthikeyan@smartattend.edu", "CSE", "Professor", "9876543211", now),
            ("FAC003", "Prof. Divya Bharathi", "divya@smartattend.edu", "CSE", "Assistant Professor", "9876543212", now),
        ]
        conn.executemany(
            "INSERT INTO faculty (faculty_id, name, email, department, designation, phone, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            faculty_rows,
        )

    for fac in conn.execute("SELECT faculty_id, name, email, department FROM faculty").fetchall():
        username = fac["faculty_id"].lower()
        exists = conn.execute("SELECT 1 FROM users WHERE username = ? OR faculty_id = ?", (username, fac["faculty_id"])).fetchone()
        if not exists:
            conn.execute(
                """INSERT INTO users (username, password_hash, role, full_name, email, department, faculty_id, created_at)
                   VALUES (?, ?, 'faculty', ?, ?, ?, ?, ?)""",
                (username, generate_password_hash("Faculty@123"), fac["name"], fac["email"], fac["department"], fac["faculty_id"], now),
            )

    # Student portal user accounts for every existing student in DB
    student_password_hash = generate_password_hash("Student@123")
    existing_student_users = {
        r["student_id"] for r in conn.execute("SELECT student_id FROM users WHERE student_id IS NOT NULL").fetchall()
    }
    for stu in conn.execute("SELECT student_id, name, email, department FROM students").fetchall():
        if stu["student_id"] not in existing_student_users:
            conn.execute(
                """INSERT INTO users (username, password_hash, role, full_name, email, department, student_id, created_at)
                   VALUES (?, ?, 'student', ?, ?, ?, ?, ?)""",
                (stu["student_id"], student_password_hash, stu["name"], stu["email"], stu["department"], stu["student_id"], now),
            )

    # Classrooms
    if conn.execute("SELECT COUNT(*) FROM classrooms").fetchone()[0] == 0:
        conn.executemany(
            "INSERT INTO classrooms (classroom_id, code, name, building, capacity, camera_source, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                ("CLS001", "B-201", "Classroom B-201 (Smart Lab)", "Computer Science Block", 60, "0", now),
                ("CLS002", "B-202", "Classroom B-202 (AI Studio)", "Computer Science Block", 60, "1", now),
                ("CLS003", "LH-101", "Lecture Hall LH-101", "Academic Block A", 80, "0", now),
            ],
        )

    # Subjects
    if conn.execute("SELECT COUNT(*) FROM subjects").fetchone()[0] == 0:
        conn.executemany(
            "INSERT INTO subjects (subject_id, code, name, department, faculty_id, credits, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                ("SUB001", "CS3401", "Artificial Intelligence & Machine Learning", "CSE", "FAC001", 4, now),
                ("SUB002", "CS3402", "Computer Vision & Image Processing", "CSE", "FAC002", 4, now),
                ("SUB003", "CS3403", "Database Management Systems", "CSE", "FAC003", 3, now),
                ("SUB004", "CS3404", "Operating Systems", "CSE", "FAC001", 3, now),
            ],
        )

    # Periods (24-hour format, 7 periods ending at 16:25 / 4:25 PM)
    default_periods = [
        ("PER001", 1, "Period 1", "09:00", "09:50", 10, now),
        ("PER002", 2, "Period 2", "09:50", "10:40", 10, now),
        ("PER003", 3, "Period 3", "11:00", "11:50", 10, now),
        ("PER004", 4, "Period 4", "11:50", "12:40", 10, now),
        ("PER005", 5, "Period 5", "13:45", "14:35", 10, now),
        ("PER006", 6, "Period 6", "14:35", "15:25", 10, now),
        ("PER007", 7, "Period 7", "15:35", "16:25", 10, now),
    ]
    if conn.execute("SELECT COUNT(*) FROM periods").fetchone()[0] == 0:
        conn.executemany(
            "INSERT INTO periods (period_id, period_number, name, start_time, end_time, late_threshold_minutes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            default_periods,
        )
    else:
        # Ensure Period 7 (15:35 - 16:25) exists cleanly on existing DBs
        conn.execute(
            "INSERT OR IGNORE INTO periods (period_id, period_number, name, start_time, end_time, late_threshold_minutes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            default_periods[6],
        )
        conn.execute(
            "UPDATE periods SET start_time = '15:35', end_time = '16:25' WHERE period_id = 'PER007' AND (start_time >= end_time OR end_time = '16:20')"
        )

    # Faculty Assignments
    if conn.execute("SELECT COUNT(*) FROM faculty_assignments").fetchone()[0] == 0:
        conn.executemany(
            "INSERT INTO faculty_assignments (faculty_id, subject_id, classroom_id, period_id, section, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            [
                ("FAC001", "SUB001", "CLS001", "PER001", "A", now),
                ("FAC001", "SUB004", "CLS001", "PER003", "A", now),
                ("FAC002", "SUB002", "CLS002", "PER002", "A", now),
                ("FAC003", "SUB003", "CLS003", "PER004", "A", now),
            ],
        )

    # College Dual RTSP Cameras (Entry & Exit)
    if conn.execute("SELECT COUNT(*) FROM camera_streams").fetchone()[0] == 0:
        conn.executemany(
            """INSERT INTO camera_streams
               (stream_key, name, role_type, protocol, host, port, stream_path, username, password, enabled, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, '', '', 1, ?)""",
            [
                ("entry", "Entry Camera", "ENTRY", "rtsp://", "172.33.15.101", 554, "/stream1", now),
                ("exit", "Exit Camera", "EXIT", "rtsp://", "172.33.15.102", 554, "/stream1", now),
            ],
        )
    else:
        conn.execute(
            "UPDATE camera_streams SET host = '172.33.15.101' WHERE stream_key = 'entry' AND host = '172.33.15.181'"
        )
        conn.execute(
            "UPDATE camera_streams SET host = '172.33.15.102' WHERE stream_key = 'exit' AND host = '172.33.15.182'"
        )


_TOKEN_SERIALIZER = URLSafeTimedSerializer(
    os.environ.get("SMARTATTEND_SECRET_KEY", "smartattend-2026-hmac-session-key"),
    salt="smartattend-auth",
)


def create_session(conn: sqlite3.Connection, user_id: int, role: str, hours: int = 12) -> str:
    row = conn.execute("SELECT username FROM users WHERE id = ?", (user_id,)).fetchone()
    username = row["username"] if row else ""
    token = _TOKEN_SERIALIZER.dumps({"uid": user_id, "uname": username, "role": role, "nonce": secrets.token_hex(6)})
    now = datetime.now()
    expires = now + timedelta(hours=hours)
    conn.execute(
        "INSERT INTO sessions (token, user_id, role, expires_at, created_at) VALUES (?, ?, ?, ?, ?)",
        (token, user_id, role, expires.isoformat(), now.isoformat()),
    )
    conn.commit()
    return token


def authenticate_user(conn: sqlite3.Connection, username: str, password: str, expected_role: str | None = None):
    row = conn.execute(
        "SELECT * FROM users WHERE (LOWER(username) = LOWER(?) OR LOWER(email) = LOWER(?)) AND is_active = 1",
        (username.strip(), username.strip()),
    ).fetchone()
    if not row or not check_password_hash(row["password_hash"], password):
        return None
    if expected_role and row["role"] != expected_role:
        return None
    return dict(row)


def get_user_by_token(conn: sqlite3.Connection, token: str):
    if not token:
        return None
    row = conn.execute(
        """SELECT u.id, u.username, u.role, u.full_name, u.email, u.department,
                  u.student_id, u.faculty_id, u.admin_id, s.expires_at
           FROM sessions s
           JOIN users u ON u.id = s.user_id
           WHERE s.token = ? AND u.is_active = 1""",
        (token,),
    ).fetchone()
    if row:
        if datetime.fromisoformat(row["expires_at"]) < datetime.now():
            conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
            conn.commit()
            return None
        return dict(row)

    # Stateless HMAC verification fallback for multi-instance serverless environments (e.g. Vercel)
    try:
        payload = _TOKEN_SERIALIZER.loads(token, max_age=43200)
    except (BadSignature, SignatureExpired):
        return None
    user_row = conn.execute(
        """SELECT id, username, role, full_name, email, department, student_id, faculty_id, admin_id
           FROM users WHERE username = ? AND role = ? AND is_active = 1""",
        (payload.get("uname", ""), payload.get("role", "")),
    ).fetchone()
    return dict(user_row) if user_row else None


def create_notification(
    conn: sqlite3.Connection,
    alert_type: str,
    title: str,
    message: str,
    severity: str = "warning",
    student_id: str | None = None,
    classroom_id: str | None = None,
    subject_id: str | None = None,
    period_id: str | None = None,
    snapshot_path: str = "",
    target_role: str = "all",
    target_user_id: int | None = None,
) -> int:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cur = conn.execute(
        """INSERT INTO notifications
           (alert_type, severity, title, message, student_id, classroom_id, subject_id, period_id, snapshot_path, target_role, target_user_id, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (alert_type, severity, title, message, student_id, classroom_id, subject_id, period_id, snapshot_path, target_role, target_user_id, now),
    )
    return cur.lastrowid
