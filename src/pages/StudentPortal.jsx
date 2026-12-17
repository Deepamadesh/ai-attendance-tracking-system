import React, { useEffect, useState } from 'react';
import PortalLayout from '../components/PortalLayout';
import { apiRequest } from '../api/client';
import { BarComparisonChart } from '../components/Charts';

export default function StudentPortal() {
  const [activeTab, setActiveTab] = useState('overview');
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const loadDashboard = async () => {
    setLoading(true);
    try {
      const res = await apiRequest('/api/student/dashboard');
      setData(res);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadDashboard();
  }, []);

  const navItems = [
    { id: 'overview', label: 'My Attendance', icon: 'dashboard' },
    { id: 'history', label: 'Attendance History', icon: 'history' },
    {
      id: 'alerts',
      label: 'Attendance Alerts',
      icon: 'notifications',
      badge: (data?.alerts || []).filter((a) => !a.is_read).length,
    },
  ];

  const stu = data?.student || {};
  const s = data?.summary || {
    present: 0,
    late: 0,
    absent: 0,
    attendance_percentage: 0,
    total_duration_formatted: '—',
  };
  const subjectWise = data?.subject_wise || [];

  return (
    <PortalLayout
      portalTitle="Student Portal"
      portalSubtitle={`${stu.name || 'Student'} · ID: ${stu.student_id || ''}`}
      navItems={navItems}
      activeTab={activeTab}
      onTabChange={setActiveTab}
    >
      {loading ? (
        <div className="bg-white rounded-xl p-10 text-center text-slate-500 border border-slate-200">
          Loading personal attendance dashboard...
        </div>
      ) : error ? (
        <div className="bg-red-50 rounded-xl p-6 text-red-800 border border-red-200">{error}</div>
      ) : (
        <>
          {activeTab === 'overview' && (
            <div className="flex flex-col gap-6">
              {/* Student Profile Banner */}
              <div className="bg-[#0A1E3D] text-white rounded-xl p-6 shadow-card flex flex-wrap items-center justify-between gap-4">
                <div>
                  <div className="text-[12px] text-blue-200 uppercase tracking-wider font-semibold">
                    Registered Student Profile
                  </div>
                  <h2 className="font-headline text-[24px] font-bold mt-1">{stu.name}</h2>
                  <p className="text-[13px] text-blue-100/85 font-mono mt-1">
                    ID: {stu.student_id} · Dept: {stu.department} · Year {stu.year} · Sec{' '}
                    {stu.section}
                  </p>
                </div>
                <div className="flex items-center gap-4">
                  <div className="px-4 py-2.5 rounded-xl bg-[#0F294E] border border-white/15 text-center">
                    <div className="text-[11px] text-blue-200">Overall Attendance</div>
                    <div className="font-display text-[26px] font-bold">
                      {s.attendance_percentage}%
                    </div>
                  </div>
                  <div className="px-4 py-2.5 rounded-xl bg-[#0F294E] border border-white/15 text-center">
                    <div className="text-[11px] text-blue-200">Face Samples</div>
                    <div className="font-display text-[26px] font-bold">{stu.face_count || 0}</div>
                  </div>
                </div>
              </div>

              {/* KPIs */}
              <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
                <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-card">
                  <div className="text-[12px] text-slate-500">Classes Present</div>
                  <div className="font-display text-[28px] font-bold text-emerald-700">
                    {s.present}
                  </div>
                </div>
                <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-card">
                  <div className="text-[12px] text-slate-500">Late Arrivals</div>
                  <div className="font-display text-[28px] font-bold text-amber-600">{s.late}</div>
                </div>
                <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-card">
                  <div className="text-[12px] text-slate-500">Classes Absent</div>
                  <div className="font-display text-[28px] font-bold text-red-700">{s.absent}</div>
                </div>
                <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-card">
                  <div className="text-[12px] text-slate-500">Total Classroom Duration</div>
                  <div className="font-display text-[24px] font-bold text-[#0A1E3D]">
                    {s.total_duration_formatted}
                  </div>
                </div>
              </div>

              {/* Subject-wise Percentage Chart & Table */}
              <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
                <div className="lg:col-span-5 bg-white rounded-xl border border-slate-200 p-5 shadow-card flex flex-col gap-3">
                  <h3 className="font-headline text-[16px] font-bold text-[#0A1E3D]">
                    Subject-Wise Attendance (%)
                  </h3>
                  <div className="h-60">
                    {subjectWise.length > 0 ? (
                      <BarComparisonChart
                        labels={subjectWise.map((x) => x.subject_code)}
                        datasets={[
                          {
                            label: 'Attendance %',
                            data: subjectWise.map((x) => x.attendance_pct),
                            backgroundColor: '#0F294E',
                            borderRadius: 6,
                          },
                        ]}
                      />
                    ) : (
                      <div className="h-full flex items-center justify-center text-[13px] text-slate-500">
                        No subject attendance sessions recorded yet.
                      </div>
                    )}
                  </div>
                </div>

                <div className="lg:col-span-7 bg-white rounded-xl border border-slate-200 p-5 shadow-card overflow-x-auto">
                  <h3 className="font-headline text-[16px] font-bold text-[#0A1E3D] mb-3">
                    Subject-Wise Breakdown
                  </h3>
                  <table className="w-full text-left text-[13px]">
                    <thead className="bg-[#F4F7FB] border-b border-slate-200 text-slate-600">
                      <tr>
                        <th className="px-3 py-2.5">Subject</th>
                        <th className="px-3 py-2.5">Present</th>
                        <th className="px-3 py-2.5">Late</th>
                        <th className="px-3 py-2.5">Absent</th>
                        <th className="px-3 py-2.5">Duration</th>
                        <th className="px-3 py-2.5">Percentage</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {subjectWise.length === 0 ? (
                        <tr>
                          <td colSpan={6} className="py-8 text-center text-slate-500">
                            No records available yet.
                          </td>
                        </tr>
                      ) : (
                        subjectWise.map((sub) => (
                          <tr key={sub.subject_id}>
                            <td className="px-3 py-2.5 font-semibold text-[#0A1E3D]">
                              {sub.subject_code} — {sub.subject_name}
                            </td>
                            <td className="px-3 py-2.5 text-emerald-700 font-semibold">
                              {sub.present}
                            </td>
                            <td className="px-3 py-2.5 text-amber-700 font-semibold">{sub.late}</td>
                            <td className="px-3 py-2.5 text-red-700 font-semibold">{sub.absent}</td>
                            <td className="px-3 py-2.5 font-mono text-[12px]">
                              {sub.duration_formatted}
                            </td>
                            <td className="px-3 py-2.5 font-mono font-bold text-[#0F294E]">
                              {sub.attendance_pct}%
                            </td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}

          {activeTab === 'history' && (
            <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-card overflow-x-auto">
              <h2 className="font-headline text-[18px] font-bold text-[#0A1E3D] mb-4">
                Personal Attendance History
              </h2>
              <table className="w-full text-left text-[13px]">
                <thead className="bg-[#F4F7FB] border-b border-slate-200 text-slate-600">
                  <tr>
                    <th className="px-3 py-3">Date</th>
                    <th className="px-3 py-3">Subject</th>
                    <th className="px-3 py-3">Classroom</th>
                    <th className="px-3 py-3">Period</th>
                    <th className="px-3 py-3">Entry Time</th>
                    <th className="px-3 py-3">Exit Time</th>
                    <th className="px-3 py-3">Duration</th>
                    <th className="px-3 py-3">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {(data?.history || []).length === 0 ? (
                    <tr>
                      <td colSpan={8} className="py-8 text-center text-slate-500">
                        No attendance history recorded yet.
                      </td>
                    </tr>
                  ) : (
                    (data?.history || []).map((r) => (
                      <tr key={r.id}>
                        <td className="px-3 py-2.5 font-mono text-[12px]">{r.date}</td>
                        <td className="px-3 py-2.5 font-semibold">
                          {r.subject_code} — {r.subject_name}
                        </td>
                        <td className="px-3 py-2.5">{r.classroom_code}</td>
                        <td className="px-3 py-2.5">{r.period_name}</td>
                        <td className="px-3 py-2.5 font-mono text-[12px]">
                          {r.entry_time || '—'}
                        </td>
                        <td className="px-3 py-2.5 font-mono text-[12px]">
                          {r.exit_time || '—'}
                        </td>
                        <td className="px-3 py-2.5 font-mono text-[12px]">
                          {r.duration_formatted}
                        </td>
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
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          )}

          {activeTab === 'alerts' && (
            <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-card flex flex-col gap-3">
              <h2 className="font-headline text-[18px] font-bold text-[#0A1E3D]">
                Personal Attendance Alerts
              </h2>
              {(data?.alerts || []).length === 0 ? (
                <p className="text-[13px] text-slate-500 py-8 text-center">
                  No personal attendance alerts at this time.
                </p>
              ) : (
                <ul className="flex flex-col gap-2.5">
                  {(data?.alerts || []).map((a) => (
                    <li
                      key={a.id}
                      className="rounded-lg border border-slate-200 bg-[#F4F7FB] p-3.5 flex items-start justify-between gap-3"
                    >
                      <div>
                        <div className="font-semibold text-[13px] text-[#0A1E3D]">{a.title}</div>
                        <div className="text-[12px] text-slate-600 mt-0.5">{a.message}</div>
                      </div>
                      <span className="font-mono text-[11px] text-slate-500 shrink-0">
                        {a.created_at}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </>
      )}
    </PortalLayout>
  );
}
