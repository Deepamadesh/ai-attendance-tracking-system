import React, { useEffect, useState } from 'react';
import PortalLayout from '../components/PortalLayout';
import LiveMonitorPanel from '../components/LiveMonitorPanel';
import AttendanceTablePanel from '../components/AttendanceTablePanel';
import ReportsPanel from '../components/ReportsPanel';
import { apiRequest } from '../api/client';
import { useAuth } from '../context/AuthContext';

export default function FacultyPortal() {
  const { user } = useAuth();
  const [activeTab, setActiveTab] = useState('classes');
  const [assignments, setAssignments] = useState([]);
  const [subjects, setSubjects] = useState([]);
  const [classrooms, setClassrooms] = useState([]);
  const [periods, setPeriods] = useState([]);
  const [students, setStudents] = useState([]);
  const [attendance, setAttendance] = useState([]);

  const [selectedClass, setSelectedClass] = useState({
    subject_id: '',
    classroom_id: '',
    period_id: '',
  });

  const loadAll = async () => {
    try {
      const [assignRes, subRes, clsRes, perRes, stuRes, attRes] = await Promise.all([
        apiRequest('/api/assignments'),
        apiRequest('/api/subjects'),
        apiRequest('/api/classrooms'),
        apiRequest('/api/periods'),
        apiRequest('/api/students'),
        apiRequest('/api/attendance'),
      ]);
      setAssignments(assignRes.assignments || []);
      setSubjects(subRes.subjects || []);
      setClassrooms(clsRes.classrooms || []);
      setPeriods(perRes.periods || []);
      setStudents(stuRes.students || []);
      setAttendance(attRes.attendance || []);
    } catch {
      // handled per tab
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const launchClassSession = (a) => {
    setSelectedClass({
      subject_id: a.subject_id,
      classroom_id: a.classroom_id,
      period_id: a.period_id,
    });
    setActiveTab('live');
  };

  const navItems = [
    { id: 'classes', label: 'Assigned Classes', icon: 'class' },
    { id: 'live', label: 'Live & CCTV Attendance', icon: 'videocam' },
    { id: 'attendance', label: 'Attendance History', icon: 'fact_check' },
    { id: 'reports', label: 'Class Reports', icon: 'analytics' },
  ];

  return (
    <PortalLayout
      portalTitle="Faculty Portal"
      portalSubtitle={`${user?.full_name || 'Faculty'} · ${user?.department || 'CSE'} Department`}
      navItems={navItems}
      activeTab={activeTab}
      onTabChange={setActiveTab}
    >
      {activeTab === 'classes' && (
        <div className="flex flex-col gap-6">
          <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-card">
            <h2 className="font-headline text-[18px] font-bold text-[#0A1E3D]">
              My Assigned Classes ({assignments.length})
            </h2>
            <p className="text-[12px] text-slate-500 mt-0.5">
              Launch live camera recognition or upload CCTV recordings for your scheduled periods.
            </p>

            {assignments.length === 0 ? (
              <p className="text-[13px] text-slate-500 py-8 text-center">
                No classes assigned yet. Contact Admin to assign subjects and periods.
              </p>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4 mt-4">
                {assignments.map((a) => (
                  <div
                    key={a.id}
                    className="rounded-xl border border-slate-200 bg-[#F4F7FB] p-4 flex flex-col justify-between gap-4"
                  >
                    <div>
                      <div className="flex items-center justify-between gap-2">
                        <span className="px-2.5 py-0.5 rounded-full bg-[#0F294E] text-white font-mono text-[11px] font-bold">
                          {a.subject_code}
                        </span>
                        <span className="text-[12px] font-mono text-slate-600">
                          {a.start_time} – {a.end_time}
                        </span>
                      </div>
                      <h3 className="font-headline text-[16px] font-bold text-[#0A1E3D] mt-2">
                        {a.subject_name}
                      </h3>
                      <p className="text-[12px] text-slate-600 mt-1">
                        Room: {a.classroom_code} ({a.classroom_name}) · {a.period_name} · Sec{' '}
                        {a.section}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => launchClassSession(a)}
                      className="w-full py-2 rounded-lg bg-[#0F294E] hover:bg-[#163A6B] text-white text-[13px] font-semibold inline-flex items-center justify-center gap-2"
                    >
                      <span className="material-symbols-outlined text-[18px]">videocam</span>
                      Start / Upload Attendance
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {activeTab === 'live' && (
        <LiveMonitorPanel
          subjects={subjects}
          classrooms={classrooms}
          periods={periods}
          initialSubjectId={selectedClass.subject_id}
          initialClassroomId={selectedClass.classroom_id}
          initialPeriodId={selectedClass.period_id}
          onAttendanceUpdated={loadAll}
        />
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
    </PortalLayout>
  );
}
