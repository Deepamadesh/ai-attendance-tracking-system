import React, { useEffect, useState } from 'react';
import { apiRequest, downloadAuthenticatedFile } from '../api/client';
import { AttendanceDoughnutChart, BarComparisonChart } from './Charts';

export default function ReportsPanel({ subjects = [], classrooms = [], students = [] }) {
  const [reportType, setReportType] = useState('daily');
  const [dateStr, setDateStr] = useState(() => new Date().toISOString().slice(0, 10));
  const [monthStr, setMonthStr] = useState(() => new Date().toISOString().slice(0, 7));
  const [subjectId, setSubjectId] = useState('');
  const [classroomId, setClassroomId] = useState('');
  const [studentId, setStudentId] = useState('');

  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const buildQuery = () => {
    const params = new URLSearchParams();
    params.set('report_type', reportType);
    if (reportType === 'daily' && dateStr) params.set('date', dateStr);
    if (reportType === 'monthly' && monthStr) params.set('month', monthStr);
    if (subjectId) params.set('subject_id', subjectId);
    if (classroomId) params.set('classroom_id', classroomId);
    if (studentId) params.set('student_id', studentId);
    return params.toString();
  };

  const fetchReport = async () => {
    setLoading(true);
    setError('');
    try {
      const res = await apiRequest(`/api/reports/data?${buildQuery()}`);
      setReport(res);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchReport();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [reportType, dateStr, monthStr, subjectId, classroomId, studentId]);

  const handleExport = async (fmt) => {
    setError('');
    try {
      await downloadAuthenticatedFile(
        `/api/reports/export/${fmt}?${buildQuery()}`,
        `smartattend_${reportType}_report.${fmt}`
      );
    } catch (err) {
      setError(err.message);
    }
  };

  const s = report?.summary || {
    present: 0,
    late: 0,
    absent: 0,
    attendance_percentage: 0,
    total_duration_formatted: '—',
    total_records: 0,
  };

  const subjLabels = (report?.subject_summary || []).map((x) => x.subject_code);
  const subjDatasets = [
    {
      label: 'Present',
      data: (report?.subject_summary || []).map((x) => x.present + x.late),
      backgroundColor: '#0D7A5F',
      borderRadius: 6,
    },
    {
      label: 'Absent',
      data: (report?.subject_summary || []).map((x) => x.absent),
      backgroundColor: '#BA1A1A',
      borderRadius: 6,
    },
  ];

  return (
    <div className="flex flex-col gap-6">
      {/* Filter & Export Bar */}
      <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-card flex flex-col gap-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="font-headline text-[18px] font-bold text-[#0A1E3D]">
              Attendance Reports &amp; Analytics
            </h2>
            <p className="text-[12px] text-slate-500">
              Generate daily, monthly, subject-wise, student-wise, and class-wise reports with CSV &amp; PDF exports.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => handleExport('csv')}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg border border-[#0F294E] text-[#0F294E] hover:bg-blue-50 text-[13px] font-semibold"
            >
              <span className="material-symbols-outlined text-[18px]">table_view</span>
              Export CSV
            </button>
            <button
              type="button"
              onClick={() => handleExport('pdf')}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-[#0F294E] hover:bg-[#163A6B] text-white text-[13px] font-semibold"
            >
              <span className="material-symbols-outlined text-[18px]">picture_as_pdf</span>
              Export PDF
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3 text-[13px]">
          <div>
            <label className="block text-[11px] font-semibold uppercase text-slate-500 mb-1">
              Report Scope
            </label>
            <select
              value={reportType}
              onChange={(e) => setReportType(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2"
            >
              <option value="daily">Daily Report</option>
              <option value="monthly">Monthly Report</option>
              <option value="subject">Subject-Wise</option>
              <option value="student">Student-Wise</option>
              <option value="class">Class-Wise</option>
            </select>
          </div>

          {reportType === 'monthly' ? (
            <div>
              <label className="block text-[11px] font-semibold uppercase text-slate-500 mb-1">
                Month
              </label>
              <input
                type="month"
                value={monthStr}
                onChange={(e) => setMonthStr(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2"
              />
            </div>
          ) : (
            <div>
              <label className="block text-[11px] font-semibold uppercase text-slate-500 mb-1">
                Date
              </label>
              <input
                type="date"
                value={dateStr}
                onChange={(e) => setDateStr(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2"
              />
            </div>
          )}

          <div>
            <label className="block text-[11px] font-semibold uppercase text-slate-500 mb-1">
              Subject
            </label>
            <select
              value={subjectId}
              onChange={(e) => setSubjectId(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2"
            >
              <option value="">All Subjects</option>
              {subjects.map((sub) => (
                <option key={sub.subject_id} value={sub.subject_id}>
                  {sub.code} — {sub.name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-[11px] font-semibold uppercase text-slate-500 mb-1">
              Classroom
            </label>
            <select
              value={classroomId}
              onChange={(e) => setClassroomId(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2"
            >
              <option value="">All Classrooms</option>
              {classrooms.map((c) => (
                <option key={c.classroom_id} value={c.classroom_id}>
                  {c.code}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-[11px] font-semibold uppercase text-slate-500 mb-1">
              Student
            </label>
            <select
              value={studentId}
              onChange={(e) => setStudentId(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2"
            >
              <option value="">All Students</option>
              {students.map((st) => (
                <option key={st.student_id} value={st.student_id}>
                  {st.student_id} — {st.name}
                </option>
              ))}
            </select>
          </div>
        </div>

        {error && (
          <div className="rounded-lg bg-red-50 border border-red-200 px-4 py-2 text-[13px] text-red-800">
            {error}
          </div>
        )}
      </div>

      {/* Summary KPI Row */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3 sm:gap-4">
        <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-card">
          <div className="text-[12px] text-slate-500">Records Found</div>
          <div className="font-display text-[26px] font-bold text-[#0A1E3D]">{s.total_records}</div>
        </div>
        <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-card">
          <div className="text-[12px] text-slate-500">Present / Late</div>
          <div className="font-display text-[26px] font-bold text-emerald-700">
            {s.present} / <span className="text-amber-600">{s.late}</span>
          </div>
        </div>
        <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-card">
          <div className="text-[12px] text-slate-500">Absent</div>
          <div className="font-display text-[26px] font-bold text-red-700">{s.absent}</div>
        </div>
        <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-card">
          <div className="text-[12px] text-slate-500">Attendance Rate</div>
          <div className="font-display text-[26px] font-bold text-[#0F294E]">
            {s.attendance_percentage}%
          </div>
        </div>
        <div className="col-span-2 sm:col-span-1 bg-white rounded-xl border border-slate-200 p-4 shadow-card">
          <div className="text-[12px] text-slate-500">Total Duration</div>
          <div className="font-display text-[22px] font-bold text-[#0A1E3D]">
            {s.total_duration_formatted}
          </div>
        </div>
      </div>

      {/* Charts */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div className="lg:col-span-4 bg-white rounded-xl border border-slate-200 p-5 shadow-card flex flex-col gap-3">
          <h3 className="font-headline text-[16px] font-bold text-[#0A1E3D]">
            Present vs Absent Comparison
          </h3>
          <div className="h-56">
            <AttendanceDoughnutChart present={s.present} late={s.late} absent={s.absent} />
          </div>
        </div>
        <div className="lg:col-span-8 bg-white rounded-xl border border-slate-200 p-5 shadow-card flex flex-col gap-3">
          <h3 className="font-headline text-[16px] font-bold text-[#0A1E3D]">
            Subject-Wise Present vs Absent
          </h3>
          <div className="h-56">
            {subjLabels.length > 0 ? (
              <BarComparisonChart labels={subjLabels} datasets={subjDatasets} />
            ) : (
              <div className="h-full flex items-center justify-center text-[13px] text-slate-500">
                No subject-wise attendance data for selected filters yet.
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Breakdown Table */}
      <div className="bg-white rounded-xl border border-slate-200 shadow-card overflow-hidden">
        <div className="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between">
          <h3 className="font-headline text-[16px] font-bold text-[#0A1E3D]">
            {reportType === 'student'
              ? 'Student-Wise Summary'
              : reportType === 'subject'
              ? 'Subject-Wise Summary'
              : reportType === 'class'
              ? 'Class-Wise Summary'
              : 'Detailed Attendance Records'}
          </h3>
          {loading && <span className="text-[12px] text-slate-500">Updating...</span>}
        </div>
        <div className="overflow-x-auto">
          {reportType === 'student' ? (
            <table className="w-full text-left text-[13px]">
              <thead className="bg-[#F4F7FB] text-slate-600 border-b border-slate-200">
                <tr>
                  <th className="px-4 py-3">Student ID</th>
                  <th className="px-4 py-3">Name</th>
                  <th className="px-4 py-3">Present</th>
                  <th className="px-4 py-3">Late</th>
                  <th className="px-4 py-3">Absent</th>
                  <th className="px-4 py-3">Total Duration</th>
                  <th className="px-4 py-3">Percentage</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {(report?.student_summary || []).map((row) => (
                  <tr key={row.student_id}>
                    <td className="px-4 py-3 font-mono font-semibold">{row.student_id}</td>
                    <td className="px-4 py-3">{row.student_name}</td>
                    <td className="px-4 py-3 text-emerald-700 font-semibold">{row.present}</td>
                    <td className="px-4 py-3 text-amber-700 font-semibold">{row.late}</td>
                    <td className="px-4 py-3 text-red-700 font-semibold">{row.absent}</td>
                    <td className="px-4 py-3 font-mono">{row.duration_formatted}</td>
                    <td className="px-4 py-3 font-mono font-bold text-[#0F294E]">
                      {row.attendance_pct}%
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <table className="w-full text-left text-[13px]">
              <thead className="bg-[#F4F7FB] text-slate-600 border-b border-slate-200">
                <tr>
                  <th className="px-4 py-3">Date</th>
                  <th className="px-4 py-3">Student</th>
                  <th className="px-4 py-3">Subject</th>
                  <th className="px-4 py-3">Classroom / Period</th>
                  <th className="px-4 py-3">Entry</th>
                  <th className="px-4 py-3">Exit</th>
                  <th className="px-4 py-3">Duration</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Conf.</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {(report?.records || []).length === 0 ? (
                  <tr>
                    <td colSpan={9} className="py-8 text-center text-slate-500">
                      No records found for this filter. Start Live Camera or upload CCTV footage to record attendance.
                    </td>
                  </tr>
                ) : (
                  (report?.records || []).map((r) => (
                    <tr key={r.id}>
                      <td className="px-4 py-2.5 font-mono text-[12px]">{r.date}</td>
                      <td className="px-4 py-2.5">
                        <div className="font-semibold text-[#0A1E3D]">{r.student_name}</div>
                        <div className="font-mono text-[11px] text-slate-500">{r.student_id}</div>
                      </td>
                      <td className="px-4 py-2.5">{r.subject_code}</td>
                      <td className="px-4 py-2.5">
                        {r.classroom_code} · {r.period_name}
                      </td>
                      <td className="px-4 py-2.5 font-mono text-[12px]">{r.entry_time || '—'}</td>
                      <td className="px-4 py-2.5 font-mono text-[12px]">{r.exit_time || '—'}</td>
                      <td className="px-4 py-2.5 font-mono text-[12px]">
                        {r.duration_formatted}
                      </td>
                      <td className="px-4 py-2.5">
                        <span
                          className={`px-2.5 py-0.5 rounded-full text-[11px] font-semibold ${
                            r.status === 'Present'
                              ? 'bg-emerald-50 text-emerald-800'
                              : r.status === 'Late'
                              ? 'bg-amber-50 text-amber-800'
                              : 'bg-red-50 text-red-800'
                          }`}
                        >
                          {r.status}
                        </span>
                      </td>
                      <td className="px-4 py-2.5 font-mono text-[12px]">
                        {r.confidence > 0 ? `${r.confidence}%` : '—'}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </div>
  );
}
