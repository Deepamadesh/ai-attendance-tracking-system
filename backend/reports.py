"""Attendance analytics, reporting queries, CSV export, and vector PDF generation."""

import csv
import io
import os
from datetime import datetime
from typing import Any

import matplotlib
matplotlib.use("Agg")
from matplotlib.backends.backend_pdf import FigureCanvasPdf, PdfPages
from matplotlib.figure import Figure

from db import get_connection


def format_duration(seconds: int) -> str:
    seconds = max(0, int(seconds or 0))
    if seconds == 0:
        return "—"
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

        # Subject-wise summary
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

        # Student-wise summary across matching records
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

        # Class-wise summary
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
            r.get("entry_time") or "—",
            r.get("exit_time") or "—",
            r.get("duration_formatted", "—"),
            r.get("status", ""),
            r.get("confidence", 0),
            r.get("source", ""),
            r.get("marked_by", ""),
        ])
    return buf.getvalue().encode("utf-8-sig")


def generate_pdf_bytes(report: dict[str, Any], title: str = "SmartAttend Attendance Report") -> bytes:
    """Render a clean multi-page Navy & White PDF report with KPIs, chart, and data table."""
    buf = io.BytesIO()
    s = report["summary"]

    with PdfPages(buf) as pdf:
        # Page 1: Header, Summary KPIs & Present/Absent Bar Chart
        fig = Figure(figsize=(11, 8.5), facecolor="white")
        FigureCanvasPdf(fig)
        fig.suptitle(title, fontsize=18, fontweight="bold", color="#0A1E3D", y=0.95)
        fig.text(
            0.5, 0.905,
            f"Report Type: {report['report_type'].upper()}   |   Generated: {report['generated_at']}   |   Registered Students: {s['total_registered_students']}",
            ha="center", fontsize=10, color="#475569",
        )

        # KPI Summary Table
        ax_kpi = fig.add_axes([0.07, 0.70, 0.86, 0.16])
        ax_kpi.axis("off")
        kpi_headers = ["Total Records", "Present", "Late", "Absent", "Attendance %", "Total Duration"]
        kpi_vals = [[
            str(s["total_records"]),
            str(s["present"]),
            str(s["late"]),
            str(s["absent"]),
            f"{s['attendance_percentage']}%",
            s["total_duration_formatted"],
        ]]
        kpi_table = ax_kpi.table(cellText=kpi_vals, colLabels=kpi_headers, loc="center", cellLoc="center")
        kpi_table.auto_set_font_size(False)
        kpi_table.set_fontsize(11)
        kpi_table.scale(1, 2.1)
        for (row_idx, col_idx), cell in kpi_table.get_celld().items():
            if row_idx == 0:
                cell.set_facecolor("#0F294E")
                cell.set_text_props(color="white", fontweight="bold")
            else:
                cell.set_facecolor("#F4F7FB")
                cell.set_text_props(color="#0A1E3D", fontweight="bold")
            cell.set_edgecolor("#CBD5E1")

        # Comparison Bar Chart
        ax_chart = fig.add_axes([0.10, 0.16, 0.80, 0.45])
        labels = ["Present", "Late", "Absent", "Unknown"]
        values = [s["present"], s["late"], s["absent"], s["unknown"]]
        colors = ["#0D7A5F", "#B45309", "#BA1A1A", "#64748B"]
        bars = ax_chart.bar(labels, values, color=colors, width=0.5)
        ax_chart.set_title("Attendance Status Distribution", fontsize=13, fontweight="bold", color="#0A1E3D", pad=12)
        ax_chart.set_ylabel("Count", fontsize=10, color="#334155")
        ax_chart.grid(axis="y", linestyle="--", alpha=0.35)
        ax_chart.spines["top"].set_visible(False)
        ax_chart.spines["right"].set_visible(False)
        for bar in bars:
            h = bar.get_height()
            ax_chart.text(bar.get_x() + bar.get_width() / 2.0, h + 0.1, f"{int(h)}", ha="center", va="bottom", fontsize=10, fontweight="bold", color="#0A1E3D")

        pdf.savefig(fig)

        # Page 2+: Attendance Records Tables (22 rows per page)
        records = report["records"]
        chunk_size = 22
        if not records:
            fig2 = Figure(figsize=(11, 8.5), facecolor="white")
            FigureCanvasPdf(fig2)
            fig2.text(0.5, 0.5, "No attendance records matched the selected filters.", ha="center", va="center", fontsize=13, color="#475569")
            pdf.savefig(fig2)
        else:
            for start in range(0, len(records), chunk_size):
                chunk = records[start:start + chunk_size]
                fig_tbl = Figure(figsize=(11, 8.5), facecolor="white")
                FigureCanvasPdf(fig_tbl)
                fig_tbl.text(0.05, 0.94, f"Detailed Attendance Records (Rows {start + 1}–{start + len(chunk)} of {len(records)})", fontsize=13, fontweight="bold", color="#0A1E3D")
                ax_t = fig_tbl.add_axes([0.04, 0.06, 0.92, 0.84])
                ax_t.axis("off")

                col_labels = ["Date", "Student ID", "Name", "Subject", "Period", "Entry", "Exit", "Duration", "Status", "Conf."]
                cell_rows = []
                for r in chunk:
                    cell_rows.append([
                        r.get("date", ""),
                        r.get("student_id", ""),
                        (r.get("student_name", "") or "")[:20],
                        r.get("subject_code") or r.get("subject_id", ""),
                        r.get("period_name") or r.get("period_id", ""),
                        r.get("entry_time") or "—",
                        r.get("exit_time") or "—",
                        r.get("duration_formatted", "—"),
                        r.get("status", ""),
                        f"{r.get('confidence', 0):.0f}%",
                    ])
                tbl = ax_t.table(cellText=cell_rows, colLabels=col_labels, loc="upper center", cellLoc="center")
                tbl.auto_set_font_size(False)
                tbl.set_fontsize(8.5)
                tbl.scale(1, 1.55)
                for (r_idx, _c_idx), cell in tbl.get_celld().items():
                    if r_idx == 0:
                        cell.set_facecolor("#0F294E")
                        cell.set_text_props(color="white", fontweight="bold")
                    else:
                        cell.set_facecolor("#FFFFFF" if r_idx % 2 == 1 else "#F4F7FB")
                        cell.set_text_props(color="#0F172A")
                    cell.set_edgecolor("#CBD5E1")

                pdf.savefig(fig_tbl)

    return buf.getvalue()
