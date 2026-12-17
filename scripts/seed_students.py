"""Preserved student seeding script (non-destructive upsert into backend/attendance.db)."""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))

from db import get_connection, init_db  # noqa: E402

students = [
    ("911125104001", "Aara Dhilber . K", "CSE"),
    ("911125104002", "Amirtha Pon Varshini S", "CSE"),
    ("911125104003", "Annunitha Raj A", "CSE"),
    ("911125104006", "Arthi B M", "CSE"),
    ("911125104010", "Bhavana M", "CSE"),
    ("911125104013", "Celsiya Baanu I", "CSE"),
    ("911125104018", "Dharsni K", "CSE"),
    ("911125104019", "Dharun Abisheik S", "CSE"),
    ("911125104020", "Dinesh Karthick S", "CSE"),
    ("911125104028", "Hari Prasath R", "CSE"),
    ("911125104029", "Haripriya P", "CSE"),
    ("911125104033", "Harshini P", "CSE"),
    ("911125104036", "Hemavarna S", "CSE"),
    ("911125104040", "Janani V", "CSE"),
    ("911125104042", "Jasmine Cindla B", "CSE"),
    ("911125104043", "Jeevan Kishore T", "CSE"),
    ("911125104044", "Jeya Sri R", "CSE"),
    ("911125104049", "Kevin Cyrus Rajsingh D", "CSE"),
    ("911125104051", "Kishorre Charan N", "CSE"),
    ("911125104057", "Mukesh Kannan M", "CSE"),
    ("911125104059", "Muthulakshmi S", "CSE"),
    ("911125104062", "Neha M", "CSE"),
    ("911125104063", "Netra J", "CSE"),
    ("911125104065", "Nivedhini. P", "CSE"),
    ("911125104067", "Nivethitha P", "CSE"),
    ("911125104068", "Pavithra Mari P", "CSE"),
    ("911125104071", "Prajosh Pratha M", "CSE"),
    ("911125104072", "Pranaya.K S", "CSE"),
    ("911125104073", "Pranjan V", "CSE"),
    ("911125104075", "Prem Kumar L", "CSE"),
    ("911125104080", "Rithika D", "CSE"),
    ("911125104081", "Rithika M", "CSE"),
    ("911125104088", "Sanjana K", "CSE"),
    ("911125104090", "Santhosh Kumar K", "CSE"),
    ("911125104096", "Sheema R", "CSE"),
    ("911125104097", "Shravan Santhosh Vel B", "CSE"),
    ("911125104102", "Subatha S", "CSE"),
    ("911125104103", "Sudarshana.A", "CSE"),
    ("911125104104", "Swaathi P M", "CSE"),
    ("911125104111", "Vishwashri G", "CSE"),
]

if __name__ == "__main__":
    init_db()
    conn = get_connection()
    conn.executemany(
        """
        INSERT INTO students (student_id, name, department)
        VALUES (?, ?, ?)
        ON CONFLICT(student_id) DO UPDATE SET
            name = excluded.name,
            department = excluded.department
        """,
        students,
    )
    conn.commit()
    count = conn.execute("SELECT COUNT(*) FROM students").fetchone()[0]
    conn.close()
    print("Student database updated successfully! Total students:", count)
