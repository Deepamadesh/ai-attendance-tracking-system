"""Attendance analytics, reporting queries, CSV export, and pure-Python vector PDF generation."""

import csv
import io
import zlib
from datetime import datetime
from typing import Any

from db import get_connection


def format_duration(seconds: int) -> str:
    seconds = max(0, int(seconds or 0))
    if seconds == 0:
        return "-"
    hrs, rem = divmod(seconds, 3600)
    mins, secs = divmod(rem, 60)
    if hrs > 0:
        return f"{hrs}h {mins}m {secs}s"
    if mins > 0:
        return f"{mins}m {secs}s"
    return f"{secs}s"


def build_report_data(
    report_type: str = "daily",
    date_str: str | None = None,
    month_str: str | None = None,
    subject_id: str | None = None,
    classroom_id: str | None = None,
    student_id: str | None = None,
    period_id: str | None = None,
) -> dict[str, Any]:
    """Query filtered attendance records and compute comprehensive report metrics."""
    conn = get_connection()
    try:
        where = ["1=1"]
        params: list[Any] = []

        if report_type == "daily" and date_str:
            where.append("a.date = ?")
            params.append(date_str)
        elif report_type == "monthly" and month_str:
            where.append("a.date LIKE ?")
            params.append(f"{month_str}%")
        elif date_str:
            where.append("a.date = ?")
            params.append(date_str)

        if subject_id:
            where.append("a.subject_id = ?")
            params.append(subject_id)
        if classroom_id:
            where.append("a.classroom_id = ?")
            params.append(classroom_id)
        if student_id:
            where.append("a.student_id = ?")
            params.append(student_id)
        if period_id:
            where.append("a.period_id = ?")
            params.append(period_id)

        sql = f"""
            SELECT a.*, s.name AS student_name, s.department, s.year, s.section,
                   sub.code AS subject_code, sub.name AS subject_name,
                   cls.code AS classroom_code, cls.name AS classroom_name,
                   p.name AS period_name, p.start_time AS period_start, p.end_time AS period_end
            FROM attendance a
            JOIN students s ON s.student_id = a.student_id
            LEFT JOIN subjects sub ON sub.subject_id = a.subject_id
            LEFT JOIN classrooms cls ON cls.classroom_id = a.classroom_id
            LEFT JOIN periods p ON p.period_id = a.period_id
            WHERE {' AND '.join(where)}
            ORDER BY a.date DESC, a.entry_time DESC, s.student_id ASC
        """
        rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
        for r in rows:
            r["duration_formatted"] = format_duration(r.get("duration_seconds", 0))

        total_students = conn.execute("SELECT COUNT(*) FROM students WHERE status = 'Active'").fetchone()[0]

        present_count = sum(1 for r in rows if r["status"] == "Present")
        late_count = sum(1 for r in rows if r["status"] == "Late")
        absent_count = sum(1 for r in rows if r["status"] == "Absent")
        unknown_count = sum(1 for r in rows if r["status"] == "Unknown")
        total_duration_sec = sum(int(r.get("duration_seconds") or 0) for r in rows)

        subj_map: dict[str, dict[str, Any]] = {}
        for r in rows:
            sid = r["subject_id"]
            if sid not in subj_map:
                subj_map[sid] = {
                    "subject_id": sid,
                    "subject_code": r.get("subject_code") or sid,
                    "subject_name": r.get("subject_name") or sid,
                    "present": 0,
                    "late": 0,
                    "absent": 0,
                    "total_records": 0,
                    "duration_seconds": 0,
                }
            bucket = subj_map[sid]
            bucket["total_records"] += 1
            bucket["duration_seconds"] += int(r.get("duration_seconds") or 0)
            if r["status"] == "Present":
                bucket["present"] += 1
            elif r["status"] == "Late":
                bucket["late"] += 1
            elif r["status"] == "Absent":
                bucket["absent"] += 1

        subject_summary = []
        for item in subj_map.values():
            attended = item["present"] + item["late"]
            denom = max(1, item["total_records"])
            item["attendance_pct"] = round((attended / denom) * 100.0, 1)
            item["duration_formatted"] = format_duration(item["duration_seconds"])
            subject_summary.append(item)

        stu_map: dict[str, dict[str, Any]] = {}
        for r in rows:
            st_id = r["student_id"]
            if st_id not in stu_map:
                stu_map[st_id] = {
                    "student_id": st_id,
                    "student_name": r["student_name"],
                    "department": r["department"],
                    "present": 0,
                    "late": 0,
                    "absent": 0,
                    "total_sessions": 0,
                    "duration_seconds": 0,
                }
            b = stu_map[st_id]
            b["total_sessions"] += 1
            b["duration_seconds"] += int(r.get("duration_seconds") or 0)
            if r["status"] == "Present":
                b["present"] += 1
            elif r["status"] == "Late":
                b["late"] += 1
            elif r["status"] == "Absent":
                b["absent"] += 1

        student_summary = []
        for item in stu_map.values():
            attended = item["present"] + item["late"]
            item["attendance_pct"] = round((attended / max(1, item["total_sessions"])) * 100.0, 1)
            item["duration_formatted"] = format_duration(item["duration_seconds"])
            student_summary.append(item)

        cls_map: dict[str, dict[str, Any]] = {}
        for r in rows:
            cid = r["classroom_id"]
            if cid not in cls_map:
                cls_map[cid] = {
                    "classroom_id": cid,
                    "classroom_code": r.get("classroom_code") or cid,
                    "classroom_name": r.get("classroom_name") or cid,
                    "present": 0,
                    "late": 0,
                    "absent": 0,
                    "total_records": 0,
                }
            cb = cls_map[cid]
            cb["total_records"] += 1
            if r["status"] == "Present":
                cb["present"] += 1
            elif r["status"] == "Late":
                cb["late"] += 1
            elif r["status"] == "Absent":
                cb["absent"] += 1

        class_summary = []
        for item in cls_map.values():
            attended = item["present"] + item["late"]
            item["attendance_pct"] = round((attended / max(1, item["total_records"])) * 100.0, 1)
            class_summary.append(item)

        attended_total = present_count + late_count
        overall_pct = round((attended_total / max(1, len(rows))) * 100.0, 1) if rows else 0.0

        return {
            "report_type": report_type,
            "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "summary": {
                "total_registered_students": total_students,
                "total_records": len(rows),
                "present": present_count,
                "late": late_count,
                "absent": absent_count,
                "unknown": unknown_count,
                "attendance_percentage": overall_pct,
                "total_duration_seconds": total_duration_sec,
                "total_duration_formatted": format_duration(total_duration_sec),
            },
            "records": rows,
            "subject_summary": subject_summary,
            "student_summary": student_summary,
            "class_summary": class_summary,
        }
    finally:
        conn.close()


def generate_csv_bytes(report: dict[str, Any]) -> bytes:
    """Serialize attendance report records to UTF-8 CSV bytes."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "Date", "Student ID", "Student Name", "Department", "Subject Code", "Subject Name",
        "Classroom", "Period", "Entry Time", "Exit Time", "Duration", "Status", "Confidence (%)", "Source", "Marked By"
    ])
    for r in report["records"]:
        writer.writerow([
            r.get("date", ""),
            r.get("student_id", ""),
            r.get("student_name", ""),
            r.get("department", ""),
            r.get("subject_code", ""),
            r.get("subject_name", ""),
            r.get("classroom_code", ""),
            r.get("period_name", ""),
            r.get("entry_time") or "-",
            r.get("exit_time") or "-",
            r.get("duration_formatted", "-"),
            r.get("status", ""),
            r.get("confidence", 0),
            r.get("source", ""),
            r.get("marked_by", ""),
        ])
    return buf.getvalue().encode("utf-8-sig")


# ---------------------------------------------------------------------------
# Lightweight Pure-Python Vector PDF 1.4 Generator (Zero C-Extension Deps)
# ---------------------------------------------------------------------------
def _pdf_escape(text: str) -> str:
    ascii_text = str(text or "").encode("latin-1", "replace").decode("latin-1")
    return ascii_text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _draw_text(cmds: list[str], x: float, y: float, text: str, font: str = "F1", size: float = 10, rgb: tuple[float, float, float] = (0.04, 0.12, 0.24)) -> None:
    cmds.append(f"BT /{font} {size:.1f} Tf {rgb[0]:.3f} {rgb[1]:.3f} {rgb[2]:.3f} rg 1 0 0 1 {x:.1f} {y:.1f} Tm ({_pdf_escape(text)}) Tj ET")


def _draw_rect(cmds: list[str], x: float, y: float, w: float, h: float, fill_rgb: tuple[float, float, float] | None = None, stroke_rgb: tuple[float, float, float] | None = None) -> None:
    if fill_rgb is not None:
        cmds.append(f"{fill_rgb[0]:.3f} {fill_rgb[1]:.3f} {fill_rgb[2]:.3f} rg")
    if stroke_rgb is not None:
        cmds.append(f"{stroke_rgb[0]:.3f} {stroke_rgb[1]:.3f} {stroke_rgb[2]:.3f} RG 0.6 w")
    op = "B" if (fill_rgb and stroke_rgb) else ("f" if fill_rgb else "S")
    cmds.append(f"{x:.1f} {y:.1f} {w:.1f} {h:.1f} re {op}")


def _assemble_pdf(page_streams: list[str], width: float = 792, height: float = 612) -> bytes:
    objects: list[bytes] = []
    # 1: Catalog, 2: Pages, 3: F1 Helvetica, 4: F2 Helvetica-Bold
    page_count = len(page_streams)
    page_obj_ids = [5 + i * 2 for i in range(page_count)]
    kids_str = " ".join(f"{pid} 0 R" for pid in page_obj_ids)

    objects.append(b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n")
    objects.append(f"2 0 obj << /Type /Pages /Kids [{kids_str}] /Count {page_count} >> endobj\n".encode("ascii"))
    objects.append(b"3 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n")
    objects.append(b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >> endobj\n")

    for i, stream_str in enumerate(page_streams):
        page_id = 5 + i * 2
        content_id = page_id + 1
        compressed = zlib.compress(stream_str.encode("latin-1", "replace"))
        page_obj = (
            f"{page_id} 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 {width} {height}] "
            f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents {content_id} 0 R >> endobj\n"
        ).encode("ascii")
        content_obj = (
            f"{content_id} 0 obj << /Length {len(compressed)} /Filter /FlateDecode >> stream\n".encode("ascii")
            + compressed
            + b"\nendstream endobj\n"
        )
        objects.append(page_obj)
        objects.append(content_obj)

    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(out))
        out.extend(obj)

    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(f"trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii"))
    return bytes(out)


def generate_pdf_bytes(report: dict[str, Any], title: str = "SmartAttend Attendance Report") -> bytes:
    """Render a clean multi-page Navy & White PDF report with KPIs, vector chart, and data table."""
    s = report["summary"]
    navy = (0.059, 0.161, 0.306)
    light_bg = (0.957, 0.969, 0.984)
    border = (0.796, 0.835, 0.882)
    white = (1.0, 1.0, 1.0)
    slate = (0.278, 0.333, 0.412)

    page_streams: list[str] = []

    # Page 1: Header, Summary KPIs & Attendance Bar Chart
    c1: list[str] = []
    _draw_rect(c1, 36, 526, 720, 56, fill_rgb=navy)
    _draw_text(c1, 52, 558, title, font="F2", size=17, rgb=white)
    _draw_text(
        c1, 52, 538,
        f"Scope: {report['report_type'].upper()}   |   Generated: {report['generated_at']}   |   Registered Students: {s['total_registered_students']}",
        font="F1", size=9.5, rgb=(0.82, 0.89, 1.0),
    )

    kpis = [
        ("Total Records", str(s["total_records"]), navy),
        ("Present", str(s["present"]), (0.051, 0.478, 0.373)),
        ("Late", str(s["late"]), (0.706, 0.325, 0.035)),
        ("Absent", str(s["absent"]), (0.729, 0.102, 0.102)),
        ("Attendance %", f"{s['attendance_percentage']}%", navy),
        ("Duration", s["total_duration_formatted"], navy),
    ]
    box_w = 112
    for idx, (lbl, val, col) in enumerate(kpis):
        bx = 36 + idx * (box_w + 9.6)
        _draw_rect(c1, bx, 444, box_w, 62, fill_rgb=light_bg, stroke_rgb=border)
        _draw_text(c1, bx + 10, 486, lbl, font="F1", size=9, rgb=slate)
        _draw_text(c1, bx + 10, 458, val, font="F2", size=16, rgb=col)

    # Bar Chart Section
    _draw_rect(c1, 36, 86, 720, 336, fill_rgb=white, stroke_rgb=border)
    _draw_text(c1, 54, 396, "Attendance Status Distribution", font="F2", size=13, rgb=navy)

    bar_items = [
        ("Present", s["present"], (0.051, 0.478, 0.373)),
        ("Late", s["late"], (0.706, 0.325, 0.035)),
        ("Absent", s["absent"], (0.729, 0.102, 0.102)),
        ("Unknown", s["unknown"], (0.392, 0.455, 0.545)),
    ]
    max_val = max(1, max(v for _, v, _ in bar_items))
    chart_base_y = 135
    chart_max_h = 220
    for idx, (lbl, val, col) in enumerate(bar_items):
        bar_x = 120 + idx * 155
        bar_h = (val / max_val) * chart_max_h
        if bar_h > 0:
            _draw_rect(c1, bar_x, chart_base_y, 70, bar_h, fill_rgb=col)
        _draw_text(c1, bar_x + 26, chart_base_y + bar_h + 8, str(val), font="F2", size=11, rgb=navy)
        _draw_text(c1, bar_x + 14, chart_base_y - 18, lbl, font="F2", size=10, rgb=slate)
    _draw_rect(c1, 80, chart_base_y, 630, 0.8, fill_rgb=border)
    page_streams.append("\n".join(c1))

    # Page 2+: Attendance Records Tables (20 rows per page)
    records = report["records"]
    chunk_size = 20
    if not records:
        c2: list[str] = []
        _draw_rect(c2, 36, 526, 720, 44, fill_rgb=navy)
        _draw_text(c2, 52, 542, "Detailed Attendance Records", font="F2", size=14, rgb=white)
        _draw_text(c2, 230, 320, "No attendance records matched the selected filters.", font="F1", size=12, rgb=slate)
        page_streams.append("\n".join(c2))
    else:
        col_specs = [
            ("Date", 40, 62),
            ("Student ID", 104, 78),
            ("Name", 184, 128),
            ("Subject", 314, 56),
            ("Period", 372, 54),
            ("Entry", 428, 54),
            ("Exit", 484, 54),
            ("Duration", 540, 62),
            ("Status", 604, 58),
            ("Conf.", 664, 50),
        ]
        for start in range(0, len(records), chunk_size):
            chunk = records[start:start + chunk_size]
            ct: list[str] = []
            _draw_text(
                ct, 36, 570,
                f"Detailed Attendance Records (Rows {start + 1}-{start + len(chunk)} of {len(records)})",
                font="F2", size=13, rgb=navy,
            )
            # Table Header
            _draw_rect(ct, 36, 534, 720, 24, fill_rgb=navy)
            for hdr, cx, _cw in col_specs:
                _draw_text(ct, cx + 2, 542, hdr, font="F2", size=8.5, rgb=white)

            for idx, r in enumerate(chunk):
                ry = 510 - idx * 22
                bg = white if idx % 2 == 0 else light_bg
                _draw_rect(ct, 36, ry, 720, 22, fill_rgb=bg, stroke_rgb=border)
                vals = [
                    r.get("date", ""),
                    r.get("student_id", ""),
                    (r.get("student_name", "") or "")[:22],
                    r.get("subject_code") or r.get("subject_id", ""),
                    r.get("period_name") or r.get("period_id", ""),
                    r.get("entry_time") or "-",
                    r.get("exit_time") or "-",
                    r.get("duration_formatted", "-"),
                    r.get("status", ""),
                    f"{r.get('confidence', 0):.0f}%",
                ]
                for (_hdr, cx, _cw), v in zip(col_specs, vals):
                    _draw_text(ct, cx + 2, ry + 7, str(v), font="F1", size=8, rgb=(0.06, 0.09, 0.16))

            page_streams.append("\n".join(ct))

    return _assemble_pdf(page_streams)
