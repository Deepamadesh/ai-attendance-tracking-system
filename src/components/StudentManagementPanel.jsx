import React, { useEffect, useRef, useState } from 'react';
import { apiRequest, mediaUrl } from '../api/client';

const EMPTY_FORM = {
  student_id: '',
  name: '',
  department: 'CSE',
  year: 'II',
  section: 'A',
  email: '',
  phone: '',
  enrollment_date: new Date().toISOString().slice(0, 10),
  status: 'Active',
};

export default function StudentManagementPanel({ onUpdated }) {
  const [students, setStudents] = useState([]);
  const [search, setSearch] = useState('');
  const [deptFilter, setDeptFilter] = useState('');
  const [loading, setLoading] = useState(true);
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');

  const [modalOpen, setModalOpen] = useState(false);
  const [editingId, setEditingId] = useState(null);
  const [form, setForm] = useState(EMPTY_FORM);

  // Face registration modal state
  const [faceStudent, setFaceStudent] = useState(null);
  const [faceSamples, setFaceSamples] = useState([]);
  const [camOpen, setCamOpen] = useState(false);
  const [capturing, setCapturing] = useState(false);
  const [faceNotice, setFaceNotice] = useState('');
  const videoRef = useRef(null);
  const streamRef = useRef(null);
  const canvasRef = useRef(null);

  const loadStudents = async () => {
    setLoading(true);
    try {
      const params = new URLSearchParams();
      if (search) params.set('search', search);
      if (deptFilter) params.set('department', deptFilter);
      const res = await apiRequest(`/api/students?${params.toString()}`);
      setStudents(res.students || []);
    } catch (e) {
      setErr(e.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadStudents();
    return () => stopEnrollCam();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [deptFilter]);

  const openAdd = () => {
    setEditingId(null);
    setForm(EMPTY_FORM);
    setModalOpen(true);
  };

  const openEdit = (stu) => {
    setEditingId(stu.student_id);
    setForm({
      student_id: stu.student_id,
      name: stu.name,
      department: stu.department,
      year: stu.year || 'II',
      section: stu.section || 'A',
      email: stu.email || '',
      phone: stu.phone || '',
      enrollment_date: stu.enrollment_date || '',
      status: stu.status || 'Active',
    });
    setModalOpen(true);
  };

  const saveStudent = async (e) => {
    e.preventDefault();
    setErr('');
    setMsg('');
    try {
      if (editingId) {
        await apiRequest(`/api/students/${editingId}`, {
          method: 'PUT',
          body: JSON.stringify(form),
        });
        setMsg(`Updated student ${editingId}`);
      } else {
        await apiRequest('/api/students', {
          method: 'POST',
          body: JSON.stringify(form),
        });
        setMsg(`Added student ${form.student_id}`);
      }
      setModalOpen(false);
      await loadStudents();
      if (onUpdated) onUpdated();
    } catch (error) {
      setErr(error.message);
    }
  };

  const handleDelete = async (sid) => {
    if (!window.confirm(`Delete student ${sid} and their attendance/face records?`)) return;
    setErr('');
    try {
      await apiRequest(`/api/students/${sid}`, { method: 'DELETE' });
      setMsg(`Deleted student ${sid}`);
      await loadStudents();
      if (onUpdated) onUpdated();
    } catch (error) {
      setErr(error.message);
    }
  };

  const handleCsvImport = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const fd = new FormData();
    fd.append('file', file);
    try {
      const res = await apiRequest('/api/students/import-csv', { method: 'POST', body: fd });
      setMsg(`CSV imported: ${res.inserted} added, ${res.updated} updated.`);
      await loadStudents();
      if (onUpdated) onUpdated();
    } catch (error) {
      setErr(error.message);
    } finally {
      e.target.value = '';
    }
  };

  // Face Registration Modal
  const openFaceModal = async (stu) => {
    setFaceStudent(stu);
    setFaceNotice('');
    try {
      const res = await apiRequest(`/api/students/${stu.student_id}/faces`);
      setFaceSamples(res.faces || []);
    } catch {
      setFaceSamples([]);
    }
  };

  const closeFaceModal = () => {
    stopEnrollCam();
    setFaceStudent(null);
    setFaceSamples([]);
  };

  const startEnrollCam = async () => {
    setFaceNotice('');
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { width: { ideal: 1280 }, height: { ideal: 720 }, frameRate: { ideal: 30 } },
      });
      streamRef.current = stream;
      setCamOpen(true);
      setTimeout(() => {
        if (videoRef.current) {
          videoRef.current.srcObject = stream;
          videoRef.current.play();
        }
      }, 60);
    } catch (error) {
      setFaceNotice(`Webcam unavailable: ${error.message}. You can upload face photos instead.`);
    }
  };

  const stopEnrollCam = () => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    setCamOpen(false);
  };

  const captureFromWebcam = async () => {
    if (!videoRef.current || !canvasRef.current || !faceStudent) return;
    setCapturing(true);
    setFaceNotice('Capturing 5 face samples...');
    const frames = [];
    const canvas = canvasRef.current;
    const video = videoRef.current;
    canvas.width = video.videoWidth || 640;
    canvas.height = video.videoHeight || 480;
    const ctx = canvas.getContext('2d');

    for (let i = 0; i < 5; i++) {
      ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
      frames.push(canvas.toDataURL('image/jpeg', 0.94));
      await new Promise((r) => setTimeout(r, 180));
    }

    try {
      const res = await apiRequest(`/api/students/${faceStudent.student_id}/faces`, {
        method: 'POST',
        body: JSON.stringify({ frames }),
      });
      setFaceNotice(`Enrolled ${res.saved_samples} face sample(s)! Total: ${res.total_samples} (Avg Quality: ${res.avg_quality}%)`);
      const updated = await apiRequest(`/api/students/${faceStudent.student_id}/faces`);
      setFaceSamples(updated.faces || []);
      await loadStudents();
      if (onUpdated) onUpdated();
    } catch (error) {
      setFaceNotice(error.message);
    } finally {
      setCapturing(false);
    }
  };

  const handlePhotoUpload = async (e) => {
    const files = Array.from(e.target.files || []);
    if (!files.length || !faceStudent) return;
    setCapturing(true);
    setFaceNotice('Extracting OpenCV face embeddings...');
    const fd = new FormData();
    files.forEach((f) => fd.append('images', f));
    try {
      const res = await apiRequest(`/api/students/${faceStudent.student_id}/faces`, {
        method: 'POST',
        body: fd,
      });
      setFaceNotice(`Saved ${res.saved_samples} face sample(s)! Total: ${res.total_samples}`);
      const updated = await apiRequest(`/api/students/${faceStudent.student_id}/faces`);
      setFaceSamples(updated.faces || []);
      await loadStudents();
      if (onUpdated) onUpdated();
    } catch (error) {
      setFaceNotice(error.message);
    } finally {
      setCapturing(false);
      e.target.value = '';
    }
  };

  const deleteFaceSample = async (faceId) => {
    if (!faceStudent) return;
    try {
      await apiRequest(`/api/students/${faceStudent.student_id}/faces/${faceId}`, { method: 'DELETE' });
      const updated = await apiRequest(`/api/students/${faceStudent.student_id}/faces`);
      setFaceSamples(updated.faces || []);
      await loadStudents();
      if (onUpdated) onUpdated();
    } catch (error) {
      setFaceNotice(error.message);
    }
  };

  const deleteAllFaceSamples = async () => {
    if (!faceStudent || !window.confirm(`Remove all enrolled face samples for ${faceStudent.name}?`)) return;
    try {
      await apiRequest(`/api/students/${faceStudent.student_id}/faces`, { method: 'DELETE' });
      setFaceSamples([]);
      setFaceNotice('All face samples removed and active tracker reset.');
      await loadStudents();
      if (onUpdated) onUpdated();
    } catch (error) {
      setFaceNotice(error.message);
    }
  };

  const filtered = students.filter((s) => {
    if (!search) return true;
    const q = search.toLowerCase();
    return (
      s.student_id.toLowerCase().includes(q) ||
      s.name.toLowerCase().includes(q) ||
      s.department.toLowerCase().includes(q)
    );
  });

  return (
    <div className="flex flex-col gap-5">
      {/* Header Toolbar */}
      <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-card flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="font-headline text-[18px] font-bold text-[#0A1E3D]">
            Student Directory &amp; Face Enrollment ({filtered.length})
          </h2>
          <p className="text-[12px] text-slate-500">
            Manage registered students, enrollment metadata, and OpenCV face embeddings.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5 w-full sm:w-auto">
          <div className="relative w-full sm:w-auto">
            <span className="material-symbols-outlined text-[18px] text-slate-400 absolute left-3 top-1/2 -translate-y-1/2">
              search
            </span>
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search ID or name..."
              className="pl-9 pr-3 py-2 rounded-lg border border-slate-300 text-[13px] w-full sm:w-52"
            />
          </div>

          <select
            value={deptFilter}
            onChange={(e) => setDeptFilter(e.target.value)}
            className="w-full sm:w-auto rounded-lg border border-slate-300 text-[13px] px-3 py-2 bg-white"
          >
            <option value="">All Departments</option>
            <option value="CSE">CSE</option>
            <option value="AI & DS">AI &amp; DS</option>
            <option value="ECE">ECE</option>
            <option value="IT">IT</option>
          </select>

          <label className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg border border-slate-300 hover:bg-slate-50 text-[#0A1E3D] text-[13px] font-semibold cursor-pointer">
            <span className="material-symbols-outlined text-[18px]">upload_file</span>
            Import CSV
            <input type="file" accept=".csv" onChange={handleCsvImport} className="hidden" />
          </label>

          <button
            type="button"
            onClick={openAdd}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-[#0F294E] hover:bg-[#163A6B] text-white text-[13px] font-semibold"
          >
            <span className="material-symbols-outlined text-[18px]">person_add</span>
            Add Student
          </button>
        </div>
      </div>

      {msg && (
        <div className="rounded-lg bg-emerald-50 border border-emerald-200 px-4 py-2.5 text-[13px] text-emerald-900">
          {msg}
        </div>
      )}
      {err && (
        <div className="rounded-lg bg-red-50 border border-red-200 px-4 py-2.5 text-[13px] text-red-800">
          {err}
        </div>
      )}

      {/* Students Table */}
      <div className="bg-white rounded-xl border border-slate-200 shadow-card overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="bg-[#F4F7FB] border-b border-slate-200 text-[12px] font-semibold text-slate-600">
                <th className="px-4 py-3">Student ID</th>
                <th className="px-4 py-3">Name</th>
                <th className="px-4 py-3">Dept / Year / Sec</th>
                <th className="px-4 py-3">Enrollment</th>
                <th className="px-4 py-3">Face Samples</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-[13px]">
              {loading ? (
                <tr>
                  <td colSpan={7} className="py-10 text-center text-slate-500">
                    Loading student records...
                  </td>
                </tr>
              ) : filtered.length === 0 ? (
                <tr>
                  <td colSpan={7} className="py-10 text-center text-slate-500">
                    No students matched your search.
                  </td>
                </tr>
              ) : (
                filtered.map((stu) => (
                  <tr key={stu.student_id} className="hover:bg-slate-50/80">
                    <td className="px-4 py-3 font-mono font-semibold text-[#0A1E3D]">
                      {stu.student_id}
                    </td>
                    <td className="px-4 py-3">
                      <div className="font-semibold text-slate-900">{stu.name}</div>
                      <div className="text-[11px] text-slate-500">{stu.email}</div>
                    </td>
                    <td className="px-4 py-3 text-slate-700">
                      {stu.department} · Year {stu.year || 'II'} · Sec {stu.section || 'A'}
                    </td>
                    <td className="px-4 py-3 font-mono text-[12px] text-slate-600">
                      {stu.enrollment_date || '2025-08-01'}
                    </td>
                    <td className="px-4 py-3">
                      <span
                        className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-semibold ${
                          stu.face_count > 0
                            ? 'bg-emerald-50 text-emerald-800 border border-emerald-200'
                            : 'bg-amber-50 text-amber-800 border border-amber-200'
                        }`}
                      >
                        <span className="material-symbols-outlined text-[14px]">face</span>
                        {stu.face_count} sample{stu.face_count === 1 ? '' : 's'}
                      </span>
                    </td>
                    <td className="px-4 py-3">
                      <span className="px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-blue-50 text-[#0F294E]">
                        {stu.status}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-right whitespace-nowrap">
                      <div className="inline-flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => openFaceModal(stu)}
                          className="px-2.5 py-1.5 rounded-lg bg-[#0F294E] hover:bg-[#163A6B] text-white text-[12px] font-semibold"
                        >
                          Faces
                        </button>
                        <button
                          type="button"
                          onClick={() => openEdit(stu)}
                          className="px-2.5 py-1.5 rounded-lg border border-slate-300 hover:bg-slate-100 text-slate-700 text-[12px] font-semibold"
                        >
                          Edit
                        </button>
                        <button
                          type="button"
                          onClick={() => handleDelete(stu.student_id)}
                          className="px-2.5 py-1.5 rounded-lg border border-red-200 hover:bg-red-50 text-red-700 text-[12px] font-semibold"
                        >
                          Delete
                        </button>
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Add / Edit Student Modal */}
      {modalOpen && (
        <div className="fixed inset-0 z-50 bg-slate-950/50 flex items-center justify-center p-4">
          <form
            onSubmit={saveStudent}
            className="bg-white rounded-xl border border-slate-200 max-w-lg w-full p-6 shadow-2xl flex flex-col gap-4"
          >
            <div className="flex items-center justify-between">
              <h3 className="font-headline text-[18px] font-bold text-[#0A1E3D]">
                {editingId ? `Edit Student (${editingId})` : 'Add New Student'}
              </h3>
              <button
                type="button"
                onClick={() => setModalOpen(false)}
                className="p-1 rounded hover:bg-slate-100"
              >
                <span className="material-symbols-outlined">close</span>
              </button>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-[13px]">
              <div>
                <label className="block font-semibold text-slate-700 mb-1">Student ID *</label>
                <input
                  required
                  disabled={Boolean(editingId)}
                  value={form.student_id}
                  onChange={(e) => setForm({ ...form, student_id: e.target.value })}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 disabled:bg-slate-100"
                />
              </div>
              <div>
                <label className="block font-semibold text-slate-700 mb-1">Full Name *</label>
                <input
                  required
                  value={form.name}
                  onChange={(e) => setForm({ ...form, name: e.target.value })}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2"
                />
              </div>
              <div>
                <label className="block font-semibold text-slate-700 mb-1">Department *</label>
                <input
                  required
                  value={form.department}
                  onChange={(e) => setForm({ ...form, department: e.target.value })}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2"
                />
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block font-semibold text-slate-700 mb-1">Year</label>
                  <select
                    value={form.year}
                    onChange={(e) => setForm({ ...form, year: e.target.value })}
                    className="w-full rounded-lg border border-slate-300 px-2 py-2"
                  >
                    <option value="I">I</option>
                    <option value="II">II</option>
                    <option value="III">III</option>
                    <option value="IV">IV</option>
                  </select>
                </div>
                <div>
                  <label className="block font-semibold text-slate-700 mb-1">Section</label>
                  <input
                    value={form.section}
                    onChange={(e) => setForm({ ...form, section: e.target.value })}
                    className="w-full rounded-lg border border-slate-300 px-2 py-2"
                  />
                </div>
              </div>
              <div>
                <label className="block font-semibold text-slate-700 mb-1">Email</label>
                <input
                  type="email"
                  value={form.email}
                  onChange={(e) => setForm({ ...form, email: e.target.value })}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2"
                />
              </div>
              <div>
                <label className="block font-semibold text-slate-700 mb-1">Enrollment Date</label>
                <input
                  type="date"
                  value={form.enrollment_date}
                  onChange={(e) => setForm({ ...form, enrollment_date: e.target.value })}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2"
                />
              </div>
            </div>

            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setModalOpen(false)}
                className="px-4 py-2 rounded-lg border border-slate-300 text-[13px] font-semibold"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="px-4 py-2 rounded-lg bg-[#0F294E] text-white text-[13px] font-semibold"
              >
                {editingId ? 'Save Changes' : 'Create Student'}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Face Registration Studio Modal */}
      {faceStudent && (
        <div className="fixed inset-0 z-50 bg-slate-950/60 flex items-center justify-center p-4">
          <div className="bg-white rounded-xl border border-slate-200 max-w-2xl w-full p-6 shadow-2xl flex flex-col gap-4 max-h-[90vh] overflow-y-auto">
            <div className="flex items-center justify-between">
              <div>
                <h3 className="font-headline text-[18px] font-bold text-[#0A1E3D]">
                  Face Registration — {faceStudent.name}
                </h3>
                <p className="text-[12px] text-slate-500 font-mono">
                  ID: {faceStudent.student_id} · Enrolled Samples: {faceSamples.length}
                </p>
              </div>
              <button
                type="button"
                onClick={closeFaceModal}
                className="p-1.5 rounded-lg hover:bg-slate-100"
              >
                <span className="material-symbols-outlined">close</span>
              </button>
            </div>

            <div className="flex flex-wrap gap-2.5">
              {!camOpen ? (
                <button
                  type="button"
                  onClick={startEnrollCam}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-[#0F294E] text-white text-[13px] font-semibold"
                >
                  <span className="material-symbols-outlined text-[18px]">photo_camera</span>
                  Start Webcam Capture
                </button>
              ) : (
                <>
                  <button
                    type="button"
                    disabled={capturing}
                    onClick={captureFromWebcam}
                    className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-emerald-700 text-white text-[13px] font-semibold disabled:opacity-60"
                  >
                    <span className="material-symbols-outlined text-[18px]">camera</span>
                    {capturing ? 'Capturing...' : 'Capture 5 Face Samples'}
                  </button>
                  <button
                    type="button"
                    onClick={stopEnrollCam}
                    className="px-3.5 py-2 rounded-lg border border-slate-300 text-[13px] font-semibold"
                  >
                    Stop Camera
                  </button>
                </>
              )}

              <label className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg border border-[#0F294E] text-[#0F294E] hover:bg-blue-50 text-[13px] font-semibold cursor-pointer">
                <span className="material-symbols-outlined text-[18px]">add_photo_alternate</span>
                Upload Face Photos
                <input
                  type="file"
                  multiple
                  accept="image/*"
                  onChange={handlePhotoUpload}
                  disabled={capturing}
                  className="hidden"
                />
              </label>
            </div>

            {camOpen && (
              <div className="rounded-lg overflow-hidden bg-slate-950 aspect-video max-h-60">
                <video ref={videoRef} muted playsInline className="w-full h-full object-contain" />
              </div>
            )}
            <canvas ref={canvasRef} className="hidden" />

            {faceNotice && (
              <div className="rounded-lg bg-blue-50 border border-blue-200 px-3.5 py-2 text-[13px] text-[#0A1E3D]">
                {faceNotice}
              </div>
            )}

            <div>
              <div className="flex items-center justify-between mb-2">
                <h4 className="text-[13px] font-bold text-slate-700">
                  Registered Face Samples ({faceSamples.length})
                </h4>
                {faceSamples.length > 0 && (
                  <button
                    type="button"
                    onClick={deleteAllFaceSamples}
                    className="text-[12px] font-semibold text-red-700 hover:underline"
                  >
                    Delete All Samples
                  </button>
                )}
              </div>
              {faceSamples.length === 0 ? (
                <p className="text-[12px] text-slate-500 py-4 text-center border border-dashed border-slate-300 rounded-lg">
                  No face samples enrolled yet. Capture from webcam or upload clear front-facing photos.
                </p>
              ) : (
                <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5">
                  {faceSamples.map((fs) => (
                    <div
                      key={fs.id}
                      className="relative rounded-lg border border-slate-200 overflow-hidden bg-slate-50 group"
                    >
                      <img
                        src={mediaUrl(fs.image_path)}
                        alt="Enrolled face"
                        className="w-full h-24 object-cover"
                      />
                      <div className="px-1.5 py-1 text-[10px] font-mono text-slate-600 text-center">
                        Q: {fs.quality_score}%
                      </div>
                      <button
                        type="button"
                        onClick={() => deleteFaceSample(fs.id)}
                        title="Remove sample"
                        className="absolute top-1 right-1 w-6 h-6 rounded-full bg-red-600 text-white flex items-center justify-center opacity-90 hover:opacity-100"
                      >
                        <span className="material-symbols-outlined text-[14px]">delete</span>
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
