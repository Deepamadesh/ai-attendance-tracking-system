import React, { useState } from 'react';
import { apiRequest } from '../api/client';

export default function AttendanceTablePanel({
  records = [],
  subjects = [],
  classrooms = [],
  periods = [],
  students = [],
  onRefresh,
  allowCorrection = true,
}) {
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('ALL');
  const [subjectFilter, setSubjectFilter] = useState('');

  const [corrOpen, setCorrOpen] = useState(false);
  const [corrForm, setCorrForm] = useState({
    student_id: '',
    date: new Date().toISOString().slice(0, 10),
    subject_id: '',
    classroom_id: '',
    period_id: '',
    status: 'Present',
    entry_time: '',
    exit_time: '',
    reason: '',
  });
  const [corrError, setCorrError] = useState('');

  const filtered = records.filter((r) => {
    const q = search.toLowerCase();
    const matchQ =
      !q ||
      r.student_id.toLowerCase().includes(q) ||
      (r.student_name || '').toLowerCase().includes(q);
    const matchStatus = statusFilter === 'ALL' || r.status === statusFilter;
    const matchSubj = !subjectFilter || r.subject_id === subjectFilter;
    return matchQ && matchStatus && matchSubj;
  });

  const openCorrection = (rec = null) => {
    setCorrError('');
    if (rec) {
      setCorrForm({
        student_id: rec.student_id,
        date: rec.date,
        subject_id: rec.subject_id,
        classroom_id: rec.classroom_id,
        period_id: rec.period_id,
        status: rec.status,
        entry_time: rec.entry_time || '',
        exit_time: rec.exit_time || '',
        reason: '',
      });
    } else {
      setCorrForm({
        student_id: students[0]?.student_id || '',
        date: new Date().toISOString().slice(0, 10),
        subject_id: subjects[0]?.subject_id || '',
        classroom_id: classrooms[0]?.classroom_id || '',
        period_id: periods[0]?.period_id || '',
        status: 'Present',
        entry_time: new Date().toTimeString().slice(0, 8),
        exit_time: '',
        reason: '',
      });
    }
    setCorrOpen(true);
  };

  const submitCorrection = async (e) => {
    e.preventDefault();
    setCorrError('');
    try {
      await apiRequest('/api/attendance/correct', {
        method: 'POST',
        body: JSON.stringify(corrForm),
      });
      setCorrOpen(false);
      if (onRefresh) onRefresh();
    } catch (err) {
      setCorrError(err.message);
    }
  };

  const handleDeleteRecord = async (id) => {
    if (!window.confirm('Delete this attendance record?')) return;
    try {
      await apiRequest(`/api/attendance/${id}`, { method: 'DELETE' });
      if (onRefresh) onRefresh();
    } catch (err) {
      setCorrError(err.message);
    }
  };

  const handleClearLog = async () => {
    if (!window.confirm('Clear all attendance records from the log to start fresh?')) return;
    try {
      await apiRequest('/api/attendance', { method: 'DELETE' });
      if (onRefresh) onRefresh();
    } catch (err) {
      setCorrError(err.message);
    }
  };

  return (
    <div className="bg-white rounded-xl border border-slate-200 shadow-card p-5 flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-headline text-[18px] font-bold text-[#0A1E3D]">
            Attendance Log ({filtered.length})
          </h2>
          <p className="text-[12px] text-slate-500">
            Real-time entry/exit timestamps, classroom duration, and recognition confidence.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 w-full sm:w-auto">
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search student ID or name..."
            className="rounded-lg border border-slate-300 text-[13px] px-3 py-2 w-full sm:w-48"
          />
          <select
            value={subjectFilter}
            onChange={(e) => setSubjectFilter(e.target.value)}
            className="w-full sm:w-auto rounded-lg border border-slate-300 text-[13px] px-3 py-2"
          >
            <option value="">All Subjects</option>
            {subjects.map((s) => (
              <option key={s.subject_id} value={s.subject_id}>
                {s.code}
              </option>
            ))}
          </select>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="w-full sm:w-auto rounded-lg border border-slate-300 text-[13px] px-3 py-2"
          >
            <option value="ALL">All Status</option>
            <option value="Present">Present</option>
            <option value="Late">Late</option>
            <option value="Absent">Absent</option>
            <option value="Unknown">Unknown</option>
          </select>
          {allowCorrection && (
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => openCorrection(null)}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-[#0F294E] text-white text-[13px] font-semibold"
              >
                <span className="material-symbols-outlined text-[18px]">edit_calendar</span>
                Manual / Correct
              </button>
              {records.length > 0 && (
                <button
                  type="button"
                  onClick={handleClearLog}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-red-600 hover:bg-red-700 text-white text-[13px] font-semibold"
                >
                  <span className="material-symbols-outlined text-[18px]">delete_sweep</span>
                  Clear Log
                </button>
              )}
            </div>
          )}
        </div>
      </div>

      <div className="overflow-x-auto rounded-lg border border-slate-200">
        <table className="w-full text-left text-[13px]">
          <thead className="bg-[#F4F7FB] border-b border-slate-200 text-slate-600">
            <tr>
              <th className="px-3 py-3">Date</th>
              <th className="px-3 py-3">Student</th>
              <th className="px-3 py-3">Subject</th>
              <th className="px-3 py-3">Room / Period</th>
              <th className="px-3 py-3">Entry</th>
              <th className="px-3 py-3">Exit</th>
              <th className="px-3 py-3">Duration</th>
              <th className="px-3 py-3">Status</th>
              <th className="px-3 py-3">Confidence</th>
              <th className="px-3 py-3">Source</th>
              {allowCorrection && <th className="px-3 py-3 text-right">Action</th>}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {filtered.length === 0 ? (
              <tr>
                <td colSpan={allowCorrection ? 11 : 10} className="py-8 text-center text-slate-500">
                  No attendance records yet. Use Live Camera or Upload CCTV Video to begin tracking.
                </td>
              </tr>
            ) : (
              filtered.map((r) => (
                <tr key={r.id} className="hover:bg-slate-50">
                  <td className="px-3 py-2.5 font-mono text-[12px]">{r.date}</td>
                  <td className="px-3 py-2.5">
                    <div className="font-semibold text-[#0A1E3D]">{r.student_name}</div>
                    <div className="font-mono text-[11px] text-slate-500">{r.student_id}</div>
                  </td>
                  <td className="px-3 py-2.5">{r.subject_code}</td>
                  <td className="px-3 py-2.5 text-[12px]">
                    {r.classroom_code} · {r.period_name}
                  </td>
                  <td className="px-3 py-2.5 font-mono text-[12px]">{r.entry_time || '—'}</td>
                  <td className="px-3 py-2.5 font-mono text-[12px]">{r.exit_time || '—'}</td>
                  <td className="px-3 py-2.5 font-mono text-[12px]">{r.duration_formatted}</td>
                  <td className="px-3 py-2.5">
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
                  <td className="px-3 py-2.5 font-mono text-[12px]">
                    {r.confidence > 0 ? `${r.confidence}%` : '—'}
                  </td>
                  <td className="px-3 py-2.5 text-[11px] text-slate-500">{r.source}</td>
                  {allowCorrection && (
                    <td className="px-3 py-2.5 text-right">
                      <div className="inline-flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => openCorrection(r)}
                          className="px-2.5 py-1 rounded border border-slate-300 hover:bg-slate-100 text-[12px] font-semibold text-[#0A1E3D]"
                        >
                          Correct
                        </button>
                        <button
                          type="button"
                          onClick={() => handleDeleteRecord(r.id)}
                          className="px-2.5 py-1 rounded border border-red-200 hover:bg-red-50 text-[12px] font-semibold text-red-700"
                        >
                          Delete
                        </button>
                      </div>
                    </td>
                  )}
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {/* Correction Modal */}
      {corrOpen && (
        <div className="fixed inset-0 z-50 bg-slate-950/50 flex items-center justify-center p-4">
          <form
            onSubmit={submitCorrection}
            className="bg-white rounded-xl border border-slate-200 max-w-md w-full p-6 shadow-2xl flex flex-col gap-3.5 text-[13px]"
          >
            <h3 className="font-headline text-[18px] font-bold text-[#0A1E3D]">
              Authorized Attendance Correction
            </h3>
            {corrError && (
              <div className="rounded-lg bg-red-50 border border-red-200 px-3 py-2 text-red-800">
                {corrError}
              </div>
            )}

            <div>
              <label className="block font-semibold mb-1">Student</label>
              <select
                value={corrForm.student_id}
                onChange={(e) => setCorrForm({ ...corrForm, student_id: e.target.value })}
                className="w-full rounded-lg border border-slate-300 px-3 py-2"
              >
                {students.map((st) => (
                  <option key={st.student_id} value={st.student_id}>
                    {st.student_id} — {st.name}
                  </option>
                ))}
              </select>
            </div>

            <div className="grid grid-cols-2 gap-2.5">
              <div>
                <label className="block font-semibold mb-1">Date</label>
                <input
                  type="date"
                  required
                  value={corrForm.date}
                  onChange={(e) => setCorrForm({ ...corrForm, date: e.target.value })}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2"
                />
              </div>
              <div>
                <label className="block font-semibold mb-1">Status</label>
                <select
                  value={corrForm.status}
                  onChange={(e) => setCorrForm({ ...corrForm, status: e.target.value })}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2"
                >
                  <option value="Present">Present</option>
                  <option value="Late">Late</option>
                  <option value="Absent">Absent</option>
                </select>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
              <select
                value={corrForm.subject_id}
                onChange={(e) => setCorrForm({ ...corrForm, subject_id: e.target.value })}
                className="rounded-lg border border-slate-300 px-2 py-2"
              >
                {subjects.map((s) => (
                  <option key={s.subject_id} value={s.subject_id}>
                    {s.code}
                  </option>
                ))}
              </select>
              <select
                value={corrForm.classroom_id}
                onChange={(e) => setCorrForm({ ...corrForm, classroom_id: e.target.value })}
                className="rounded-lg border border-slate-300 px-2 py-2"
              >
                {classrooms.map((c) => (
                  <option key={c.classroom_id} value={c.classroom_id}>
                    {c.code}
                  </option>
                ))}
              </select>
              <select
                value={corrForm.period_id}
                onChange={(e) => setCorrForm({ ...corrForm, period_id: e.target.value })}
                className="rounded-lg border border-slate-300 px-2 py-2"
              >
                {periods.map((p) => (
                  <option key={p.period_id} value={p.period_id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block font-semibold mb-1">Reason for Correction *</label>
              <input
                required
                placeholder="e.g., Verified physical presence during power flicker"
                value={corrForm.reason}
                onChange={(e) => setCorrForm({ ...corrForm, reason: e.target.value })}
                className="w-full rounded-lg border border-slate-300 px-3 py-2"
              />
            </div>

            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setCorrOpen(false)}
                className="px-4 py-2 rounded-lg border border-slate-300 font-semibold"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="px-4 py-2 rounded-lg bg-[#0F294E] text-white font-semibold"
              >
                Save Correction
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
