import React, { useEffect, useState } from 'react';
import PortalLayout from '../components/PortalLayout';
import LiveMonitorPanel from '../components/LiveMonitorPanel';
import StudentManagementPanel from '../components/StudentManagementPanel';
import AttendanceTablePanel from '../components/AttendanceTablePanel';
import ReportsPanel from '../components/ReportsPanel';
import { AttendanceDoughnutChart, BarComparisonChart } from '../components/Charts';
import { apiRequest } from '../api/client';

export default function AdminPortal() {
  const [activeTab, setActiveTab] = useState('overview');
  const [summary, setSummary] = useState(null);
  const [students, setStudents] = useState([]);
  const [faculty, setFaculty] = useState([]);
  const [classrooms, setClassrooms] = useState([]);
  const [subjects, setSubjects] = useState([]);
  const [periods, setPeriods] = useState([]);
  const [assignments, setAssignments] = useState([]);
  const [attendance, setAttendance] = useState([]);
  const [notifications, setNotifications] = useState([]);

  // Academic entity creation forms
  const [facForm, setFacForm] = useState({ faculty_id: '', name: '', email: '', department: 'CSE', designation: 'Assistant Professor' });
  const [clsForm, setClsForm] = useState({ code: '', name: '', building: 'Computer Science Block', capacity: 60, camera_source: '0' });
  const [subForm, setSubForm] = useState({ code: '', name: '', department: 'CSE', faculty_id: 'FAC001', credits: 3 });
  const [perForm, setPerForm] = useState({ period_number: 8, name: 'Period 8', start_time: '16:25', end_time: '17:15', late_threshold_minutes: 10 });
  const [assignForm, setAssignForm] = useState({ faculty_id: 'FAC001', subject_id: 'SUB001', classroom_id: 'CLS001', period_id: 'PER001', section: 'A' });
  const [adminMsg, setAdminMsg] = useState('');
  const [adminErr, setAdminErr] = useState('');

  const loadAll = async () => {
    try {
      const [sumRes, stuRes, facRes, clsRes, subRes, perRes, asgRes, attRes, notifRes] = await Promise.all([
        apiRequest('/api/dashboard/summary'),
        apiRequest('/api/students'),
        apiRequest('/api/faculty'),
        apiRequest('/api/classrooms'),
        apiRequest('/api/subjects'),
        apiRequest('/api/periods'),
        apiRequest('/api/assignments'),
        apiRequest('/api/attendance'),
        apiRequest('/api/notifications'),
      ]);
      setSummary(sumRes);
      setStudents(stuRes.students || []);
      setFaculty(facRes.faculty || []);
      setClassrooms(clsRes.classrooms || []);
      setSubjects(subRes.subjects || []);
      setPeriods(perRes.periods || []);
      setAssignments(asgRes.assignments || []);
      setAttendance(attRes.attendance || []);
      setNotifications(notifRes.notifications || []);
    } catch {
      // handled gracefully
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const submitEntity = async (e, url, payload, resetFn, label) => {
    e.preventDefault();
    setAdminMsg('');
    setAdminErr('');
    try {
      await apiRequest(url, { method: 'POST', body: JSON.stringify(payload) });
      setAdminMsg(`${label} saved successfully.`);
      if (resetFn) resetFn();
      await loadAll();
    } catch (err) {
      setAdminErr(err.message);
    }
  };

  const deleteEntity = async (url, label) => {
    setAdminMsg('');
    setAdminErr('');
    try {
      await apiRequest(url, { method: 'DELETE' });
      setAdminMsg(`${label} deleted.`);
      await loadAll();
    } catch (err) {
      setAdminErr(err.message);
    }
  };

  const markAllRead = async () => {
    await apiRequest('/api/notifications/read-all', { method: 'POST' });
    loadAll();
  };

  const clearAllAlerts = async () => {
    await apiRequest('/api/notifications', { method: 'DELETE' });
    loadAll();
  };

  const dismissAlert = async (id) => {
    await apiRequest(`/api/notifications/${id}`, { method: 'DELETE' });
    loadAll();
  };

  const resetSessionFresh = async () => {
    if (!window.confirm('Clear all attendance logs, unknown faces, and smart alerts to start fresh? (All 40 students and enrolled faces are preserved.)')) {
      return;
    }
    await apiRequest('/api/system/reset-session', { method: 'POST' });
    await loadAll();
  };

  const navItems = [
    { id: 'overview', label: 'Dashboard Overview', icon: 'dashboard' },
    { id: 'live', label: 'Live Video & CCTV', icon: 'videocam' },
    { id: 'students', label: 'Students & Faces', icon: 'groups' },
    { id: 'academics', label: 'Faculty & Classes', icon: 'account_tree' },
    { id: 'attendance', label: 'Attendance Records', icon: 'fact_check' },
    { id: 'reports', label: 'Reports & Exports', icon: 'analytics' },
    { id: 'alerts', label: 'Smart Alerts', icon: 'notifications_active', badge: summary?.unread_alerts || 0 },
  ];

  const hourly = summary?.hourly_entries || [];

  return (
    <PortalLayout
      portalTitle="Admin Portal"
      portalSubtitle="Institution Control Center · Real-Time AI Attendance & Analytics"
      navItems={navItems}
      activeTab={activeTab}
      onTabChange={setActiveTab}
    >
      {activeTab === 'overview' && (
        <div className="flex flex-col gap-6">
          <div className="flex flex-wrap items-center justify-between gap-3 bg-white rounded-xl border border-slate-200 px-5 py-3 shadow-card">
            <div className="text-[13px] text-slate-600">
              Showing live institutional telemetry for today&apos;s session.
            </div>
            <button
              type="button"
              onClick={resetSessionFresh}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg border border-red-200 bg-red-50 hover:bg-red-100 text-red-800 text-[12px] font-semibold"
            >
              <span className="material-symbols-outlined text-[16px]">restart_alt</span>
              Start Fresh (Clear Logs &amp; Alerts)
            </button>
          </div>
          {/* KPI Cards */}
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 sm:gap-4">
            <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-card">
              <div className="text-[12px] text-slate-500">Total Students</div>
              <div className="font-display text-[30px] font-bold text-[#0A1E3D]">
                {summary?.total_students ?? 0}
              </div>
              <div className="text-[11px] text-slate-400">Preserved in SQLite DB</div>
            </div>
            <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-card">
              <div className="text-[12px] text-slate-500">Enrolled Faces</div>
              <div className="font-display text-[30px] font-bold text-[#1E4E8C]">
                {summary?.enrolled_students ?? 0}
              </div>
              <div className="text-[11px] text-slate-400">
                {summary?.total_encodings ?? 0} total samples
              </div>
            </div>
            <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-card">
              <div className="text-[12px] text-slate-500">Present Today</div>
              <div className="font-display text-[30px] font-bold text-emerald-700">
                {summary?.present_count ?? 0}
              </div>
              <div className="text-[11px] text-slate-400">
                Late: {summary?.late_count ?? 0}
              </div>
            </div>
            <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-card">
              <div className="text-[12px] text-slate-500">Absent Today</div>
              <div className="font-display text-[30px] font-bold text-amber-700">
                {summary?.absent_count ?? 0}
              </div>
              <div className="text-[11px] text-slate-400">
                Pending: {summary?.not_marked_count ?? 0}
              </div>
            </div>
            <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-card">
              <div className="text-[12px] text-slate-500">Unknown Today</div>
              <div className="font-display text-[30px] font-bold text-red-700">
                {summary?.unknown_today ?? 0}
              </div>
              <div className="text-[11px] text-slate-400">Unregistered detections</div>
            </div>
            <div className="bg-[#0A1E3D] text-white rounded-xl p-4 shadow-card">
              <div className="text-[12px] text-blue-200">Active Setup</div>
              <div className="font-display text-[22px] font-bold mt-1">
                {summary?.total_faculty ?? 0} Faculty · {summary?.total_subjects ?? 0} Subjects
              </div>
              <div className="text-[11px] text-blue-200 mt-1">
                {summary?.total_classrooms ?? 0} Classrooms configured
              </div>
            </div>
          </div>

          {/* Charts + Alerts Row */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            <div className="lg:col-span-4 bg-white rounded-xl border border-slate-200 p-5 shadow-card flex flex-col gap-3">
              <h3 className="font-headline text-[16px] font-bold text-[#0A1E3D]">
                Today&apos;s Attendance Split
              </h3>
              <div className="h-56">
                <AttendanceDoughnutChart
                  present={summary?.present_count || 0}
                  late={summary?.late_count || 0}
                  absent={summary?.absent_count || 0}
                  notMarked={summary?.not_marked_count || 0}
                />
              </div>
            </div>

            <div className="lg:col-span-4 bg-white rounded-xl border border-slate-200 p-5 shadow-card flex flex-col gap-3">
              <h3 className="font-headline text-[16px] font-bold text-[#0A1E3D]">
                Entry Time Distribution
              </h3>
              <div className="h-56">
                {hourly.length > 0 ? (
                  <BarComparisonChart
                    labels={hourly.map((h) => h.hour)}
                    datasets={[
                      {
                        label: 'Entries',
                        data: hourly.map((h) => h.count),
                        backgroundColor: '#0F294E',
                        borderRadius: 6,
                      },
                    ]}
                  />
                ) : (
                  <div className="h-full flex items-center justify-center text-[13px] text-slate-500 text-center px-4">
                    No attendance entries recorded today yet. Start Live Video or upload CCTV footage.
                  </div>
                )}
              </div>
            </div>

            <div className="lg:col-span-4 bg-white rounded-xl border border-slate-200 p-5 shadow-card flex flex-col gap-3">
              <div className="flex items-center justify-between">
                <h3 className="font-headline text-[16px] font-bold text-[#0A1E3D]">
                  Recent Smart Alerts
                </h3>
                <button
                  type="button"
                  onClick={() => setActiveTab('alerts')}
                  className="text-[12px] font-semibold text-[#1E4E8C] hover:underline"
                >
                  View All
                </button>
              </div>
              {notifications.length === 0 ? (
                <div className="flex-1 flex items-center justify-center text-[13px] text-slate-500">
                  No smart alerts triggered yet.
                </div>
              ) : (
                <ul className="flex flex-col gap-2 max-h-56 overflow-y-auto thin-scroll">
                  {notifications.slice(0, 6).map((n) => (
                    <li
                      key={n.id}
                      className="rounded-lg border border-slate-200 bg-[#F4F7FB] px-3 py-2 text-[12px]"
                    >
                      <div className="font-semibold text-[#0A1E3D]">{n.title}</div>
                      <div className="text-[11px] text-slate-500 mt-0.5">{n.created_at}</div>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>

          <AttendanceTablePanel
            records={attendance.slice(0, 15)}
            subjects={subjects}
            classrooms={classrooms}
            periods={periods}
            students={students}
            onRefresh={loadAll}
          />
        </div>
      )}

      {activeTab === 'live' && (
        <LiveMonitorPanel
          subjects={subjects}
          classrooms={classrooms}
          periods={periods}
          onAttendanceUpdated={loadAll}
        />
      )}

      {activeTab === 'students' && <StudentManagementPanel onUpdated={loadAll} />}

      {activeTab === 'academics' && (
        <div className="flex flex-col gap-6">
          {adminMsg && (
            <div className="rounded-lg bg-emerald-50 border border-emerald-200 px-4 py-2.5 text-[13px] text-emerald-900">
              {adminMsg}
            </div>
          )}
          {adminErr && (
            <div className="rounded-lg bg-red-50 border border-red-200 px-4 py-2.5 text-[13px] text-red-800">
              {adminErr}
            </div>
          )}

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            {/* Faculty Management */}
            <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-card flex flex-col gap-4">
              <h3 className="font-headline text-[16px] font-bold text-[#0A1E3D]">
                Faculty Members ({faculty.length})
              </h3>
              <form
                onSubmit={(e) =>
                  submitEntity(
                    e,
                    '/api/faculty',
                    facForm,
                    () => setFacForm({ faculty_id: '', name: '', email: '', department: 'CSE', designation: 'Assistant Professor' }),
                    'Faculty'
                  )
                }
                className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-[12px]"
              >
                <input required placeholder="Faculty ID (e.g. FAC004)" value={facForm.faculty_id} onChange={(e) => setFacForm({ ...facForm, faculty_id: e.target.value })} className="rounded-lg border border-slate-300 px-2.5 py-2" />
                <input required placeholder="Full Name" value={facForm.name} onChange={(e) => setFacForm({ ...facForm, name: e.target.value })} className="rounded-lg border border-slate-300 px-2.5 py-2" />
                <input required type="email" placeholder="Email" value={facForm.email} onChange={(e) => setFacForm({ ...facForm, email: e.target.value })} className="rounded-lg border border-slate-300 px-2.5 py-2" />
                <div className="flex gap-2">
                  <input required placeholder="Dept" value={facForm.department} onChange={(e) => setFacForm({ ...facForm, department: e.target.value })} className="w-full rounded-lg border border-slate-300 px-2.5 py-2" />
                  <button type="submit" className="px-3 py-2 rounded-lg bg-[#0F294E] text-white font-semibold shrink-0">Add</button>
                </div>
              </form>
              <div className="divide-y divide-slate-100 text-[13px] max-h-52 overflow-y-auto">
                {faculty.map((f) => (
                  <div key={f.faculty_id} className="py-2 flex items-center justify-between">
                    <div>
                      <span className="font-mono font-semibold text-[#0A1E3D] mr-2">{f.faculty_id}</span>
                      <span className="font-medium">{f.name}</span>
                      <span className="text-[11px] text-slate-500 ml-2">({f.department})</span>
                    </div>
                    <button type="button" onClick={() => deleteEntity(`/api/faculty/${f.faculty_id}`, 'Faculty')} className="text-red-600 text-[12px] font-semibold">Delete</button>
                  </div>
                ))}
              </div>
            </div>

            {/* Classrooms Management */}
            <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-card flex flex-col gap-4">
              <h3 className="font-headline text-[16px] font-bold text-[#0A1E3D]">
                Classrooms ({classrooms.length})
              </h3>
              <form
                onSubmit={(e) =>
                  submitEntity(
                    e,
                    '/api/classrooms',
                    clsForm,
                    () => setClsForm({ code: '', name: '', building: 'Computer Science Block', capacity: 60, camera_source: '0' }),
                    'Classroom'
                  )
                }
                className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-[12px]"
              >
                <input required placeholder="Room Code (e.g. B-203)" value={clsForm.code} onChange={(e) => setClsForm({ ...clsForm, code: e.target.value })} className="rounded-lg border border-slate-300 px-2.5 py-2" />
                <input required placeholder="Room Name" value={clsForm.name} onChange={(e) => setClsForm({ ...clsForm, name: e.target.value })} className="rounded-lg border border-slate-300 px-2.5 py-2" />
                <input placeholder="Building" value={clsForm.building} onChange={(e) => setClsForm({ ...clsForm, building: e.target.value })} className="rounded-lg border border-slate-300 px-2.5 py-2" />
                <div className="flex gap-2">
                  <input type="number" placeholder="Cap." value={clsForm.capacity} onChange={(e) => setClsForm({ ...clsForm, capacity: e.target.value })} className="w-full rounded-lg border border-slate-300 px-2.5 py-2" />
                  <button type="submit" className="px-3 py-2 rounded-lg bg-[#0F294E] text-white font-semibold shrink-0">Add</button>
                </div>
              </form>
              <div className="divide-y divide-slate-100 text-[13px] max-h-52 overflow-y-auto">
                {classrooms.map((c) => (
                  <div key={c.classroom_id} className="py-2 flex items-center justify-between">
                    <div>
                      <span className="font-mono font-semibold text-[#0A1E3D] mr-2">{c.code}</span>
                      <span>{c.name}</span>
                      <span className="text-[11px] text-slate-500 ml-2">Cap: {c.capacity}</span>
                    </div>
                    <button type="button" onClick={() => deleteEntity(`/api/classrooms/${c.classroom_id}`, 'Classroom')} className="text-red-600 text-[12px] font-semibold">Delete</button>
                  </div>
                ))}
              </div>
            </div>

            {/* Subjects Management */}
            <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-card flex flex-col gap-4">
              <h3 className="font-headline text-[16px] font-bold text-[#0A1E3D]">
                Subjects ({subjects.length})
              </h3>
              <form
                onSubmit={(e) =>
                  submitEntity(
                    e,
                    '/api/subjects',
                    subForm,
                    () => setSubForm({ code: '', name: '', department: 'CSE', faculty_id: faculty[0]?.faculty_id || '', credits: 3 }),
                    'Subject'
                  )
                }
                className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-[12px]"
              >
                <input required placeholder="Code (e.g. CS3405)" value={subForm.code} onChange={(e) => setSubForm({ ...subForm, code: e.target.value })} className="rounded-lg border border-slate-300 px-2.5 py-2" />
                <input required placeholder="Subject Name" value={subForm.name} onChange={(e) => setSubForm({ ...subForm, name: e.target.value })} className="rounded-lg border border-slate-300 px-2.5 py-2" />
                <select value={subForm.faculty_id} onChange={(e) => setSubForm({ ...subForm, faculty_id: e.target.value })} className="rounded-lg border border-slate-300 px-2.5 py-2">
                  {faculty.map((f) => (
                    <option key={f.faculty_id} value={f.faculty_id}>{f.name}</option>
                  ))}
                </select>
                <div className="flex gap-2">
                  <input required placeholder="Dept" value={subForm.department} onChange={(e) => setSubForm({ ...subForm, department: e.target.value })} className="w-full rounded-lg border border-slate-300 px-2.5 py-2" />
                  <button type="submit" className="px-3 py-2 rounded-lg bg-[#0F294E] text-white font-semibold shrink-0">Add</button>
                </div>
              </form>
              <div className="divide-y divide-slate-100 text-[13px] max-h-52 overflow-y-auto">
                {subjects.map((s) => (
                  <div key={s.subject_id} className="py-2 flex items-center justify-between">
                    <div>
                      <span className="font-mono font-semibold text-[#0A1E3D] mr-2">{s.code}</span>
                      <span>{s.name}</span>
                      <span className="text-[11px] text-slate-500 ml-2">({s.faculty_name || 'Unassigned'})</span>
                    </div>
                    <button type="button" onClick={() => deleteEntity(`/api/subjects/${s.subject_id}`, 'Subject')} className="text-red-600 text-[12px] font-semibold">Delete</button>
                  </div>
                ))}
              </div>
            </div>

            {/* Periods & Faculty Assignments */}
            <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-card flex flex-col gap-4">
              <h3 className="font-headline text-[16px] font-bold text-[#0A1E3D]">
                Periods ({periods.length}) &amp; Class Assignments ({assignments.length})
              </h3>
              <form
                onSubmit={(e) =>
                  submitEntity(
                    e,
                    '/api/periods',
                    perForm,
                    () => setPerForm({ period_number: periods.length + 2, name: `Period ${periods.length + 2}`, start_time: '16:25', end_time: '17:15', late_threshold_minutes: 10 }),
                    'Period'
                  )
                }
                className="grid grid-cols-1 sm:grid-cols-5 gap-2 text-[12px]"
              >
                <input type="number" required value={perForm.period_number} onChange={(e) => setPerForm({ ...perForm, period_number: Number(e.target.value) })} className="rounded-lg border border-slate-300 px-2 py-2" placeholder="#" />
                <input required value={perForm.name} onChange={(e) => setPerForm({ ...perForm, name: e.target.value })} className="rounded-lg border border-slate-300 px-2 py-2" placeholder="Name" />
                <input required value={perForm.start_time} onChange={(e) => setPerForm({ ...perForm, start_time: e.target.value })} className="rounded-lg border border-slate-300 px-2 py-2 font-mono" placeholder="15:35" />
                <input required value={perForm.end_time} onChange={(e) => setPerForm({ ...perForm, end_time: e.target.value })} className="rounded-lg border border-slate-300 px-2 py-2 font-mono" placeholder="16:25" />
                <button type="submit" className="px-2 py-2 rounded-lg bg-[#0F294E] text-white font-semibold">Add Period</button>
              </form>

              <div className="flex flex-wrap gap-1.5 text-[11px]">
                {periods.map((p) => (
                  <span key={p.period_id} className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-[#F4F7FB] border border-slate-200 font-mono text-[#0A1E3D]">
                    <strong>{p.name}</strong> {p.start_time}–{p.end_time}
                    <button type="button" onClick={() => deleteEntity(`/api/periods/${p.period_id}`, 'Period')} className="text-red-600 font-bold hover:underline" title="Delete period">×</button>
                  </span>
                ))}
              </div>

              <form
                onSubmit={(e) => submitEntity(e, '/api/assignments', assignForm, null, 'Class Assignment')}
                className="grid grid-cols-1 sm:grid-cols-5 gap-2 text-[12px] pt-2 border-t border-slate-100"
              >
                <select value={assignForm.faculty_id} onChange={(e) => setAssignForm({ ...assignForm, faculty_id: e.target.value })} className="rounded-lg border border-slate-300 px-2 py-1.5">
                  {faculty.map((f) => <option key={f.faculty_id} value={f.faculty_id}>{f.faculty_id}</option>)}
                </select>
                <select value={assignForm.subject_id} onChange={(e) => setAssignForm({ ...assignForm, subject_id: e.target.value })} className="rounded-lg border border-slate-300 px-2 py-1.5">
                  {subjects.map((s) => <option key={s.subject_id} value={s.subject_id}>{s.code}</option>)}
                </select>
                <select value={assignForm.classroom_id} onChange={(e) => setAssignForm({ ...assignForm, classroom_id: e.target.value })} className="rounded-lg border border-slate-300 px-2 py-1.5">
                  {classrooms.map((c) => <option key={c.classroom_id} value={c.classroom_id}>{c.code}</option>)}
                </select>
                <select value={assignForm.period_id} onChange={(e) => setAssignForm({ ...assignForm, period_id: e.target.value })} className="rounded-lg border border-slate-300 px-2 py-1.5">
                  {periods.map((p) => <option key={p.period_id} value={p.period_id}>{p.name}</option>)}
                </select>
                <button type="submit" className="px-2 py-1.5 rounded-lg bg-emerald-700 text-white font-semibold">Assign</button>
              </form>

              <div className="divide-y divide-slate-100 text-[12px] max-h-40 overflow-y-auto">
                {assignments.map((a) => (
                  <div key={a.id} className="py-1.5 flex items-center justify-between">
                    <span>
                      <strong>{a.faculty_name}</strong> · {a.subject_code} · {a.classroom_code} · {a.period_name}
                    </span>
                    <button type="button" onClick={() => deleteEntity(`/api/assignments/${a.id}`, 'Assignment')} className="text-red-600 font-semibold">Remove</button>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}

      {activeTab === 'attendance' && (
        <AttendanceTablePanel
          records={attendance}
          subjects={subjects}
          classrooms={classrooms}
          periods={periods}
          students={students}
          onRefresh={loadAll}
          allowCorrection={true}
        />
      )}

      {activeTab === 'reports' && (
        <ReportsPanel subjects={subjects} classrooms={classrooms} students={students} />
      )}

      {activeTab === 'alerts' && (
        <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-card flex flex-col gap-4">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="font-headline text-[18px] font-bold text-[#0A1E3D]">
                Smart Alert System ({notifications.length})
              </h2>
              <p className="text-[12px] text-slate-500">
                Tracks unknown faces, low-confidence recognition, poor lighting, face obstruction, duplicate attempts, and video errors.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={markAllRead}
                className="px-3.5 py-2 rounded-lg border border-slate-300 hover:bg-slate-50 text-[13px] font-semibold text-[#0A1E3D]"
              >
                Mark All Read
              </button>
              <button
                type="button"
                onClick={clearAllAlerts}
                className="px-3.5 py-2 rounded-lg bg-red-600 hover:bg-red-700 text-white text-[13px] font-semibold inline-flex items-center gap-1.5"
              >
                <span className="material-symbols-outlined text-[16px]">delete_sweep</span>
                Clear All Alerts
              </button>
            </div>
          </div>
          {notifications.length === 0 ? (
            <p className="py-10 text-center text-slate-500 text-[13px]">No alerts recorded.</p>
          ) : (
            <ul className="flex flex-col gap-2.5">
              {notifications.map((n) => (
                <li
                  key={n.id}
                  className={`rounded-lg border p-3.5 flex items-start justify-between gap-3 ${
                    n.severity === 'error'
                      ? 'bg-red-50 border-red-200 text-red-900'
                      : n.severity === 'warning'
                      ? 'bg-amber-50 border-amber-200 text-amber-900'
                      : 'bg-[#F4F7FB] border-slate-200 text-[#0A1E3D]'
                  }`}
                >
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="px-2 py-0.5 rounded bg-white/80 font-mono text-[10px] font-bold uppercase">
                        {n.alert_type}
                      </span>
                      <span className="font-semibold text-[13px]">{n.title}</span>
                    </div>
                    <p className="text-[12px] opacity-90 mt-1">{n.message}</p>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <span className="font-mono text-[11px]">{n.created_at}</span>
                    <button
                      type="button"
                      onClick={() => dismissAlert(n.id)}
                      title="Dismiss alert"
                      className="p-1 rounded hover:bg-black/10"
                    >
                      <span className="material-symbols-outlined text-[16px]">close</span>
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </PortalLayout>
  );
}
