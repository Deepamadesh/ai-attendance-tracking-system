import React, { useEffect, useRef, useState } from 'react';
import { apiRequest, getStoredToken, mediaUrl } from '../api/client';

export default function LiveMonitorPanel({
  subjects = [],
  classrooms = [],
  periods = [],
  initialSubjectId = '',
  initialClassroomId = '',
  initialPeriodId = '',
  onAttendanceUpdated,
}) {
  const [subjectId, setSubjectId] = useState(initialSubjectId || subjects[0]?.subject_id || 'SUB001');
  const [classroomId, setClassroomId] = useState(initialClassroomId || classrooms[0]?.classroom_id || 'CLS001');
  const [periodId, setPeriodId] = useState(initialPeriodId || periods[0]?.period_id || 'PER001');

  const [camActive, setCamActive] = useState(false);
  const [camMode, setCamMode] = useState('browser'); // 'browser' | 'server' | 'rtsp'
  const [camError, setCamError] = useState('');
  const [processingFrame, setProcessingFrame] = useState(false);
  const [detections, setDetections] = useState([]);
  const [luminance, setLuminance] = useState(null);
  const [poorLighting, setPoorLighting] = useState(false);
  const [serverImage, setServerImage] = useState('');
  const [rtspChannels, setRtspChannels] = useState({});
  const [rtspConfigOpen, setRtspConfigOpen] = useState(false);
  const [rtspTesting, setRtspTesting] = useState('');
  const [localBridgeUrl, setLocalBridgeUrl] = useState('');
  const [rtspCameras, setRtspCameras] = useState({
    entry: { name: 'Entry Camera', protocol: 'rtsp://', host: '172.33.15.101', port: 554, stream_path: '/stream1', username: '', password: '', enabled: true },
    exit: { name: 'Exit Camera', protocol: 'rtsp://', host: '172.33.15.102', port: 554, stream_path: '/stream1', username: '', password: '', enabled: true },
  });

  const [videoUploading, setVideoUploading] = useState(false);
  const [videoResult, setVideoResult] = useState(null);
  const [videoError, setVideoError] = useState('');
  const [imagePreview, setImagePreview] = useState('');
  const [unknownFaces, setUnknownFaces] = useState([]);
  const [recentAlerts, setRecentAlerts] = useState([]);
  const [statusMessage, setStatusMessage] = useState('');

  const videoRef = useRef(null);
  const overlayCanvasRef = useRef(null);
  const captureCanvasRef = useRef(null);
  const streamRef = useRef(null);
  const loopTimerRef = useRef(null);
  const bridgeBusyRef = useRef(false);

  useEffect(() => {
    if (initialSubjectId) setSubjectId(initialSubjectId);
  }, [initialSubjectId]);

  useEffect(() => {
    if (initialClassroomId) setClassroomId(initialClassroomId);
  }, [initialClassroomId]);

  useEffect(() => {
    if (initialPeriodId) setPeriodId(initialPeriodId);
  }, [initialPeriodId]);

  useEffect(() => {
    if (!subjectId && subjects.length > 0) setSubjectId(subjects[0].subject_id);
    if (!classroomId && classrooms.length > 0) setClassroomId(classrooms[0].classroom_id);
    if (!periodId && periods.length > 0) setPeriodId(periods[0].period_id);
  }, [subjects, classrooms, periods, subjectId, classroomId, periodId]);

  const loadAuxData = async () => {
    try {
      const today = new Date().toISOString().slice(0, 10);
      const [unkRes, alertRes] = await Promise.all([
        apiRequest(`/api/unknown-faces?date=${today}`),
        apiRequest('/api/notifications'),
      ]);
      setUnknownFaces(unkRes.unknown_faces || []);
      setRecentAlerts((alertRes.notifications || []).slice(0, 12));
    } catch {
      // ignore transient fetch errors
    }
  };

  const clearAlerts = async () => {
    try {
      await apiRequest('/api/notifications', { method: 'DELETE' });
      await loadAuxData();
      if (onAttendanceUpdated) onAttendanceUpdated();
    } catch {
      // ignore
    }
  };

  const clearUnknowns = async () => {
    try {
      await apiRequest('/api/unknown-faces', { method: 'DELETE' });
      await loadAuxData();
      if (onAttendanceUpdated) onAttendanceUpdated();
    } catch {
      // ignore
    }
  };

  const detectLocalBridge = async () => {
    if (window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1') {
      setLocalBridgeUrl('');
      return '';
    }
    try {
      const ctrl = new AbortController();
      const timer = setTimeout(() => ctrl.abort(), 1400);
      const r = await fetch('http://127.0.0.1:5000/api/health', { signal: ctrl.signal });
      clearTimeout(timer);
      if (r.ok) {
        setLocalBridgeUrl('http://127.0.0.1:5000');
        return 'http://127.0.0.1:5000';
      }
    } catch {
      // local bridge not running
    }
    setLocalBridgeUrl('');
    return '';
  };

  useEffect(() => {
    loadAuxData();
    detectLocalBridge();
    apiRequest('/api/cameras/config')
      .then((res) => {
        if (res?.cameras?.entry || res?.cameras?.exit) {
          setRtspCameras((prev) => ({
            entry: { ...prev.entry, ...(res.cameras.entry || {}), enabled: Boolean(res.cameras.entry?.enabled ?? 1) },
            exit: { ...prev.exit, ...(res.cameras.exit || {}), enabled: Boolean(res.cameras.exit?.enabled ?? 1) },
          }));
        }
      })
      .catch(() => {});
    return () => {
      stopCamera();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const drawOverlayBoxes = (dets) => {
    const canvas = overlayCanvasRef.current;
    const video = videoRef.current;
    if (!canvas || !video || !video.videoWidth) return;
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    const ctx = canvas.getContext('2d');
    ctx.clearRect(0, 0, canvas.width, canvas.height);

    dets.forEach((d) => {
      const [x, y, w, h] = d.bbox;
      const isMatch = d.matched;
      const color = !isMatch
        ? '#BA1A1A'
        : d.quality?.is_obstructed
        ? '#D97706'
        : '#0D7A5F';

      ctx.strokeStyle = color;
      ctx.lineWidth = 3;
      ctx.strokeRect(x, y, w, h);

      const label = isMatch
        ? `${d.name} (${Math.round(d.confidence)}%)`
        : `Unknown (${Math.round(d.confidence)}%)`;
      ctx.font = 'bold 14px "Instrument Sans", sans-serif';
      const tw = ctx.measureText(label).width + 14;
      const ly = Math.max(24, y);
      ctx.fillStyle = color;
      ctx.fillRect(x, ly - 24, tw, 24);
      ctx.fillStyle = '#FFFFFF';
      ctx.fillText(label, x + 7, ly - 7);
    });
  };

  const sendBrowserFrame = async () => {
    const video = videoRef.current;
    const cap = captureCanvasRef.current;
    if (!video || !cap || video.readyState < 2 || processingFrame) return;

    setProcessingFrame(true);
    try {
      cap.width = video.videoWidth || 1280;
      cap.height = video.videoHeight || 720;
      const ctx = cap.getContext('2d');
      ctx.drawImage(video, 0, 0, cap.width, cap.height);
      const dataUrl = cap.toDataURL('image/jpeg', 0.92);

      const res = await apiRequest('/api/cv/process-frame', {
        method: 'POST',
        body: JSON.stringify({
          frame: dataUrl,
          subject_id: subjectId,
          classroom_id: classroomId,
          period_id: periodId,
          camera_label: `CAM-${classroomId}`,
          draw_annotations: false,
        }),
      });
      setDetections(res.detections || []);
      setLuminance(res.frame_luminance);
      setPoorLighting(Boolean(res.poor_lighting));
      drawOverlayBoxes(res.detections || []);

      if ((res.detections || []).some((d) => d.action?.includes('Entry') || d.action?.includes('Exit') || d.action === 'Unknown Logged') || (res.alerts || []).length > 0) {
        loadAuxData();
        if (onAttendanceUpdated) onAttendanceUpdated();
      }
    } catch (err) {
      setCamError(err.message);
    } finally {
      setProcessingFrame(false);
    }
  };

  const saveRtspConfig = async () => {
    setCamError('');
    setStatusMessage('');
    try {
      await apiRequest('/api/cameras/config', {
        method: 'PUT',
        body: JSON.stringify(rtspCameras),
      });
      setStatusMessage('College Entry & Exit RTSP camera configuration saved.');
    } catch (err) {
      setCamError(err.message);
    }
  };

  const bridgePost = async (baseUrl, path, payload) => {
    const token = getStoredToken();
    const res = await fetch(`${baseUrl}${path}`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify(payload),
    });
    return res.json();
  };

  const testRtspCamera = async (key) => {
    setCamError('');
    setStatusMessage('');
    setRtspTesting(key);
    try {
      const bridge = localBridgeUrl || (await detectLocalBridge());
      const res = bridge
        ? await bridgePost(bridge, '/api/cv/rtsp/test', { stream_key: key, ...rtspCameras[key] })
        : await apiRequest('/api/cv/rtsp/test', {
            method: 'POST',
            body: JSON.stringify({ stream_key: key, ...rtspCameras[key] }),
          });
      if (!res.ok) {
        setCamError(res.error || `Could not connect to ${rtspCameras[key].host}`);
        return;
      }
      setStatusMessage(`${rtspCameras[key].name} connected${bridge ? ' via Campus Bridge' : ''} (${res.url} · ${res.resolution}).`);
      setRtspChannels((prev) => ({
        ...prev,
        [key]: { key, label: rtspCameras[key].name, connected: true, annotated_image: res.preview_image },
      }));
    } catch (err) {
      setCamError(err.message);
    } finally {
      setRtspTesting('');
    }
  };

  const startCamera = async () => {
    setCamError('');
    setStatusMessage('');
    if (camMode === 'server' || camMode === 'rtsp') {
      const bridge = camMode === 'rtsp' ? (localBridgeUrl || (await detectLocalBridge())) : '';
      if (camMode === 'rtsp' && bridge) {
        const enabledKeys = ['entry', 'exit'].filter((k) => rtspCameras[k]?.enabled);
        if (!enabledKeys.length) {
          setCamError('Enable at least one RTSP camera first.');
          return;
        }
        setCamActive(true);
        setStatusMessage(`Streaming live RTSP via Campus Bridge (${bridge}) → saving attendance to cloud database.`);
        const tickBridge = async () => {
          if (bridgeBusyRef.current) return;
          bridgeBusyRef.current = true;
          try {
            const combinedDets = [];
            for (const key of enabledKeys) {
              const cam = rtspCameras[key];
              const grab = await bridgePost(bridge, '/api/cv/rtsp/grab', { stream_key: key, ...cam });
              if (!grab.ok || !grab.frame) {
                setRtspChannels((prev) => ({
                  ...prev,
                  [key]: { key, label: cam.name, connected: false, error: grab.error || `No frame from ${cam.host}` },
                }));
                continue;
              }
              const processed = await apiRequest('/api/cv/process-frame', {
                method: 'POST',
                body: JSON.stringify({
                  frame: grab.frame,
                  subject_id: subjectId,
                  classroom_id: classroomId,
                  period_id: periodId,
                  camera_label: `${key.toUpperCase()}-${cam.host}`,
                  draw_annotations: true,
                }),
              });
              combinedDets.push(...(processed.detections || []));
              setRtspChannels((prev) => ({
                ...prev,
                [key]: {
                  key,
                  label: cam.name,
                  connected: true,
                  error: '',
                  annotated_image: processed.annotated_image,
                  detections: processed.detections || [],
                },
              }));
              setLuminance(processed.frame_luminance ?? null);
              setPoorLighting(Boolean(processed.poor_lighting));
            }
            setDetections(combinedDets);
            loadAuxData();
            if (onAttendanceUpdated) onAttendanceUpdated();
          } catch (err) {
            setCamError(err.message);
          } finally {
            bridgeBusyRef.current = false;
          }
        };
        tickBridge();
        loopTimerRef.current = setInterval(tickBridge, 900);
        return;
      }

      try {
        const res = await apiRequest('/api/cv/server-camera/start', {
          method: 'POST',
          body: JSON.stringify({
            mode: camMode === 'rtsp' ? 'rtsp' : 'usb',
            camera_index: 0,
            cameras: camMode === 'rtsp' ? rtspCameras : undefined,
            subject_id: subjectId,
            classroom_id: classroomId,
            period_id: periodId,
          }),
        });
        if (!res.ok) {
          setCamError(res.error || 'Unable to start camera stream.');
          return;
        }
        setCamActive(true);
        loopTimerRef.current = setInterval(async () => {
          try {
            const st = await apiRequest('/api/cv/server-camera/status');
            setServerImage(st.annotated_image || '');
            setRtspChannels(st.channels || {});
            const allDets = Object.values(st.channels || {}).flatMap((c) => c.detections || []);
            setDetections(allDets.length ? allDets : st.detections || []);
            setLuminance(st.frame_luminance ?? null);
            setPoorLighting(Boolean(st.poor_lighting));
            loadAuxData();
            if (onAttendanceUpdated) onAttendanceUpdated();
          } catch {
            // ignore poll error
          }
        }, 700);
      } catch (err) {
        setCamError(err.message);
      }
      return;
    }

    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      setCamError('Browser webcam API unavailable. Try Server Camera mode or upload a CCTV video.');
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: {
          width: { ideal: 1280 },
          height: { ideal: 720 },
          frameRate: { ideal: 30 },
          facingMode: 'user',
        },
        audio: false,
      });
      streamRef.current = stream;
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await videoRef.current.play();
      }
      setImagePreview('');
      setCamActive(true);
      loopTimerRef.current = setInterval(sendBrowserFrame, 500);
    } catch (err) {
      setCamError(`Camera access failed: ${err.message}`);
    }
  };

  const stopCamera = async () => {
    if (loopTimerRef.current) {
      clearInterval(loopTimerRef.current);
      loopTimerRef.current = null;
    }
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    if (videoRef.current) {
      videoRef.current.srcObject = null;
    }
    if (overlayCanvasRef.current) {
      const ctx = overlayCanvasRef.current.getContext('2d');
      ctx?.clearRect(0, 0, overlayCanvasRef.current.width, overlayCanvasRef.current.height);
    }
    if ((camMode === 'server' || camMode === 'rtsp') && camActive) {
      try {
        await apiRequest('/api/cv/server-camera/stop', { method: 'POST' });
      } catch {
        // ignore
      }
    }
    setCamActive(false);
    setDetections([]);
    setServerImage('');
    setRtspChannels({});
  };

  const handleSavedImageDetect = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setCamError('');
    setVideoError('');
    setStatusMessage('');
    try {
      const form = new FormData();
      form.append('image', file);
      form.append('subject_id', subjectId);
      form.append('classroom_id', classroomId);
      form.append('period_id', periodId);
      const res = await apiRequest('/api/cv/process-image', {
        method: 'POST',
        body: form,
      });
      setImagePreview(res.annotated_image || '');
      setDetections(res.detections || []);
      setLuminance(res.frame_luminance ?? null);
      setPoorLighting(Boolean(res.poor_lighting));
      const matchedNames = (res.detections || []).filter((d) => d.matched).map((d) => `${d.name} (${d.confidence}%)`);
      setStatusMessage(
        matchedNames.length > 0
          ? `Detected from saved image: ${matchedNames.join(', ')}`
          : `Found ${res.faces_detected} face(s) in saved image, no enrolled match above threshold.`
      );
      await loadAuxData();
      if (onAttendanceUpdated) onAttendanceUpdated();
    } catch (err) {
      setCamError(err.message);
    } finally {
      e.target.value = '';
    }
  };

  const handleVideoUpload = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setVideoError('');
    setVideoResult(null);
    setVideoUploading(true);
    try {
      const form = new FormData();
      form.append('video', file);
      form.append('subject_id', subjectId);
      form.append('classroom_id', classroomId);
      form.append('period_id', periodId);
      const res = await apiRequest('/api/cv/process-video', {
        method: 'POST',
        body: form,
      });
      setVideoResult(res);
      setStatusMessage(
        `Processed ${res.frames_analyzed} frames: ${res.recognized_count} student(s) recognized, ${res.unknown_count} unknown logged.`
      );
      await loadAuxData();
      if (onAttendanceUpdated) onAttendanceUpdated();
    } catch (err) {
      setVideoError(err.message);
    } finally {
      setVideoUploading(false);
      e.target.value = '';
    }
  };

  const handleFinalizeAbsent = async () => {
    const today = new Date().toISOString().slice(0, 10);
    try {
      const res = await apiRequest('/api/attendance/mark-absent-remaining', {
        method: 'POST',
        body: JSON.stringify({
          date: today,
          subject_id: subjectId,
          classroom_id: classroomId,
          period_id: periodId,
        }),
      });
      setStatusMessage(`Finalized period: ${res.marked_absent} unrecorded student(s) marked Absent.`);
      if (onAttendanceUpdated) onAttendanceUpdated();
    } catch (err) {
      setCamError(err.message);
    }
  };

  return (
    <div className="flex flex-col gap-6">
      {/* Session Selector & Camera Controls */}
      <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-card flex flex-col gap-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="font-headline text-[18px] font-bold text-[#0A1E3D]">
              Live Video &amp; CCTV Attendance Monitor
            </h2>
            <p className="text-[12px] text-slate-500">
              Select Subject, Classroom, and Period before starting live recognition or uploading CCTV footage.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2 w-full sm:w-auto">
            <select
              value={camMode}
              onChange={(e) => {
                if (!camActive) {
                  const next = e.target.value;
                  setCamMode(next);
                  if (next === 'rtsp') setRtspConfigOpen(true);
                }
              }}
              disabled={camActive}
              className="w-full sm:w-auto rounded-lg border border-slate-300 text-[13px] px-3 py-2 bg-[#F4F7FB] text-[#0A1E3D] font-medium"
            >
              <option value="browser">Browser Webcam</option>
              <option value="rtsp">College RTSP Cameras (Entry &amp; Exit)</option>
              <option value="server">Server USB Camera</option>
            </select>

            <button
              type="button"
              onClick={() => setRtspConfigOpen((v) => !v)}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-slate-300 hover:bg-slate-100 text-[#0A1E3D] text-[13px] font-semibold"
            >
              <span className="material-symbols-outlined text-[18px]">settings_input_antenna</span>
              RTSP Config
            </button>

            {!camActive ? (
              <button
                type="button"
                onClick={startCamera}
                className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-[#0F294E] hover:bg-[#163A6B] text-white text-[13px] font-semibold transition-colors"
              >
                <span className="material-symbols-outlined text-[18px]">play_circle</span>
                Start Camera
              </button>
            ) : (
              <button
                type="button"
                onClick={stopCamera}
                className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-red-600 hover:bg-red-700 text-white text-[13px] font-semibold transition-colors"
              >
                <span className="material-symbols-outlined text-[18px]">stop_circle</span>
                Stop Camera
              </button>
            )}

            <label className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-[#1E4E8C] hover:bg-[#163A6B] text-white text-[13px] font-semibold cursor-pointer transition-colors">
              <span className="material-symbols-outlined text-[18px]">image_search</span>
              Detect Saved Image
              <input
                type="file"
                accept="image/*"
                onChange={handleSavedImageDetect}
                className="hidden"
              />
            </label>

            <label className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-emerald-700 hover:bg-emerald-800 text-white text-[13px] font-semibold cursor-pointer transition-colors">
              <span className="material-symbols-outlined text-[18px]">upload_file</span>
              {videoUploading ? 'Processing Video...' : 'Upload CCTV Video'}
              <input
                type="file"
                accept=".mp4,.avi,.mov,.mkv,.webm"
                onChange={handleVideoUpload}
                disabled={videoUploading}
                className="hidden"
              />
            </label>

            <button
              type="button"
              onClick={handleFinalizeAbsent}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg border border-slate-300 hover:bg-slate-100 text-[#0A1E3D] text-[13px] font-semibold"
            >
              <span className="material-symbols-outlined text-[18px]">rule</span>
              Finalize Absent
            </button>
          </div>
        </div>

        {/* Selectors Row */}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          <div>
            <label className="block text-[11px] font-semibold uppercase tracking-wider text-slate-500 mb-1">
              Subject
            </label>
            <select
              value={subjectId}
              onChange={(e) => setSubjectId(e.target.value)}
              className="w-full rounded-lg border border-slate-300 text-[13px] px-3 py-2 bg-white"
            >
              {subjects.map((s) => (
                <option key={s.subject_id} value={s.subject_id}>
                  {s.code} — {s.name}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-[11px] font-semibold uppercase tracking-wider text-slate-500 mb-1">
              Classroom
            </label>
            <select
              value={classroomId}
              onChange={(e) => setClassroomId(e.target.value)}
              className="w-full rounded-lg border border-slate-300 text-[13px] px-3 py-2 bg-white"
            >
              {classrooms.map((c) => (
                <option key={c.classroom_id} value={c.classroom_id}>
                  {c.code} — {c.name}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-[11px] font-semibold uppercase tracking-wider text-slate-500 mb-1">
              Period
            </label>
            <select
              value={periodId}
              onChange={(e) => setPeriodId(e.target.value)}
              className="w-full rounded-lg border border-slate-300 text-[13px] px-3 py-2 bg-white"
            >
              {periods.map((p) => (
                <option key={p.period_id} value={p.period_id}>
                  {p.name} ({p.start_time} – {p.end_time})
                </option>
              ))}
            </select>
          </div>
        </div>

        {rtspConfigOpen && (
          <div className="rounded-xl border border-blue-200 bg-[#F4F7FB] p-4 flex flex-col gap-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="text-[14px] font-bold text-[#0A1E3D]">
                  College RTSP Camera Endpoints
                </h3>
                <p className="text-[11px] text-slate-500">
                  Configured for Entry (172.33.15.101:554/stream1) &amp; Exit (172.33.15.102:554/stream1).
                </p>
                {window.location.hostname !== 'localhost' && window.location.hostname !== '127.0.0.1' && (
                  <div className="mt-1 flex flex-wrap items-center gap-2">
                    <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold ${localBridgeUrl ? 'bg-emerald-50 text-emerald-700 border border-emerald-200' : 'bg-amber-50 text-amber-800 border border-amber-200'}`}>
                      {localBridgeUrl ? 'Campus Bridge Active (127.0.0.1:5000)' : 'Campus Bridge Offline — start local python backend/app.py to stream RTSP here'}
                    </span>
                    <button
                      type="button"
                      onClick={detectLocalBridge}
                      className="text-[11px] font-semibold text-[#0F294E] underline"
                    >
                      Re-check Bridge
                    </button>
                  </div>
                )}
              </div>
              <button
                type="button"
                onClick={saveRtspConfig}
                className="px-3.5 py-1.5 rounded-lg bg-[#0F294E] text-white text-[12px] font-semibold"
              >
                Save Config
              </button>
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-2 gap-3 text-[12px]">
              {(['entry', 'exit']).map((key) => {
                const cam = rtspCameras[key];
                return (
                  <div key={key} className="bg-white rounded-lg border border-slate-200 p-3 flex flex-col gap-2">
                    <div className="flex items-center justify-between">
                      <label className="inline-flex items-center gap-2 font-bold text-[#0A1E3D]">
                        <input
                          type="checkbox"
                          checked={Boolean(cam.enabled)}
                          onChange={(e) => setRtspCameras((p) => ({ ...p, [key]: { ...cam, enabled: e.target.checked } }))}
                          className="rounded border-slate-300"
                        />
                        {key === 'entry' ? 'Entry Camera (ENTRY)' : 'Exit Camera (EXIT)'}
                      </label>
                      <button
                        type="button"
                        disabled={rtspTesting === key}
                        onClick={() => testRtspCamera(key)}
                        className="px-2.5 py-1 rounded border border-[#0F294E] text-[#0F294E] hover:bg-blue-50 font-semibold text-[11px]"
                      >
                        {rtspTesting === key ? 'Testing...' : 'Test Connection'}
                      </button>
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-4 gap-2">
                      <input
                        placeholder="IP / Host"
                        value={cam.host}
                        onChange={(e) => setRtspCameras((p) => ({ ...p, [key]: { ...cam, host: e.target.value } }))}
                        className="sm:col-span-2 rounded border border-slate-300 px-2.5 py-1.5 font-mono"
                      />
                      <input
                        type="number"
                        placeholder="Port"
                        value={cam.port}
                        onChange={(e) => setRtspCameras((p) => ({ ...p, [key]: { ...cam, port: Number(e.target.value) } }))}
                        className="rounded border border-slate-300 px-2.5 py-1.5 font-mono"
                      />
                      <input
                        placeholder="/stream1"
                        value={cam.stream_path}
                        onChange={(e) => setRtspCameras((p) => ({ ...p, [key]: { ...cam, stream_path: e.target.value } }))}
                        className="rounded border border-slate-300 px-2.5 py-1.5 font-mono"
                      />
                    </div>
                    <div className="text-[11px] font-mono text-slate-500">
                      URL: {cam.protocol}{cam.host}:{cam.port}{cam.stream_path}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {camError && (
          <div className="rounded-lg bg-red-50 border border-red-200 px-3.5 py-2.5 text-[13px] text-red-800 flex items-start gap-2.5">
            <span className="material-symbols-outlined text-[18px] shrink-0 mt-0.5">error</span>
            <span className="min-w-0 break-words">{camError}</span>
          </div>
        )}
        {videoError && (
          <div className="rounded-lg bg-red-50 border border-red-200 px-3.5 py-2.5 text-[13px] text-red-800 flex items-start gap-2.5">
            <span className="material-symbols-outlined text-[18px] shrink-0 mt-0.5">error</span>
            <span className="min-w-0 break-words">{videoError}</span>
          </div>
        )}
        {statusMessage && (
          <div className="rounded-lg bg-emerald-50 border border-emerald-200 px-4 py-2.5 text-[13px] text-emerald-900 flex items-center gap-2">
            <span className="material-symbols-outlined text-[18px]">check_circle</span>
            {statusMessage}
          </div>
        )}
      </div>

      {/* Live Video + Live Detections + Smart Alerts */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
        {/* Video Viewport */}
        <div className="xl:col-span-7 bg-white rounded-xl border border-slate-200 p-4 shadow-card flex flex-col gap-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <span className="material-symbols-outlined text-[20px] text-[#0F294E]">sensors</span>
              <h3 className="font-headline text-[16px] font-bold text-[#0A1E3D]">
                {camActive ? 'Live Recognition Stream' : 'Camera Viewport'}
              </h3>
            </div>
            <div className="flex items-center gap-2">
              {luminance !== null && (
                <span
                  className={`px-2.5 py-0.5 rounded-full text-[11px] font-mono font-semibold ${
                    poorLighting ? 'bg-amber-100 text-amber-800' : 'bg-slate-100 text-slate-700'
                  }`}
                >
                  Brightness: {luminance}
                </span>
              )}
              <span
                className={`px-2.5 py-0.5 rounded-full text-[11px] font-bold ${
                  camActive ? 'bg-red-600 text-white' : 'bg-slate-200 text-slate-700'
                }`}
              >
                {camActive ? 'LIVE' : 'IDLE'}
              </span>
            </div>
          </div>

          <div className="relative w-full aspect-video rounded-lg overflow-hidden bg-[#061327] flex items-center justify-center">
            {camMode === 'browser' && !imagePreview ? (
              <>
                <video
                  ref={videoRef}
                  muted
                  playsInline
                  className={`w-full h-full object-contain ${camActive ? 'block' : 'hidden'}`}
                />
                <canvas
                  ref={overlayCanvasRef}
                  className={`absolute inset-0 w-full h-full object-contain pointer-events-none ${
                    camActive ? 'block' : 'hidden'
                  }`}
                />
              </>
            ) : imagePreview ? (
              <img
                src={imagePreview}
                alt="Saved image detection result"
                className="w-full h-full object-contain"
              />
            ) : camMode === 'rtsp' && (camActive || Object.keys(rtspChannels).length > 0) ? (
              <div className="w-full h-full grid grid-cols-1 sm:grid-cols-2 gap-1 p-1 bg-slate-950">
                {(['entry', 'exit']).map((k) => {
                  const ch = rtspChannels[k];
                  return (
                    <div key={k} className="relative w-full h-full bg-[#0A1E3D] rounded overflow-hidden flex items-center justify-center">
                      {ch?.annotated_image ? (
                        <img src={ch.annotated_image} alt={`${k} RTSP stream`} className="w-full h-full object-contain" />
                      ) : (
                        <span className="text-[11px] text-blue-200 px-2 text-center">
                          {ch?.error || `Waiting for ${k.toUpperCase()} stream (${rtspCameras[k].host})...`}
                        </span>
                      )}
                      <span className="absolute bottom-1.5 left-1.5 px-2 py-0.5 rounded bg-black/70 text-white font-mono text-[10px]">
                        {k.toUpperCase()} · {rtspCameras[k].host}
                      </span>
                    </div>
                  );
                })}
              </div>
            ) : (
              serverImage && (
                <img
                  src={serverImage}
                  alt="Server OpenCV live stream"
                  className="w-full h-full object-contain"
                />
              )
            )}
            <canvas ref={captureCanvasRef} className="hidden" />

            {!camActive && !imagePreview && !(camMode === 'rtsp' && Object.keys(rtspChannels).length > 0) && (
              <div className="text-center px-6 text-blue-100/80 flex flex-col items-center gap-2">
                <span className="material-symbols-outlined text-[42px] text-blue-300">
                  videocam_off
                </span>
                <p className="text-[14px] font-medium">
                  Click <strong>Start Camera</strong> for live multi-face recognition or{' '}
                  <strong>Upload CCTV Video</strong> to analyze recorded classroom footage.
                </p>
              </div>
            )}
          </div>

          {/* Live Detected Faces Strip */}
          {detections.length > 0 && (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 pt-1">
              {detections.map((d) => (
                <div
                  key={d.track_id}
                  className={`rounded-lg border px-3 py-2 flex items-center justify-between text-[12px] ${
                    d.matched
                      ? 'bg-emerald-50 border-emerald-200 text-emerald-900'
                      : 'bg-red-50 border-red-200 text-red-900'
                  }`}
                >
                  <div>
                    <div className="font-semibold">
                      {d.name} {d.student_id ? `(${d.student_id})` : ''}
                    </div>
                    <div className="text-[11px] opacity-80">
                      {d.track_id} · {d.action}
                    </div>
                  </div>
                  <span className="font-mono font-bold">{d.confidence}%</span>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Right Column: Unknown Faces + Smart Alerts */}
        <div className="xl:col-span-5 flex flex-col gap-6">
          {/* Unknown Faces */}
          <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-card flex flex-col gap-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <span className="material-symbols-outlined text-[20px] text-red-600">
                  person_alert
                </span>
                <h3 className="font-headline text-[16px] font-bold text-[#0A1E3D]">
                  Unknown Faces Detected
                </h3>
              </div>
              <div className="flex items-center gap-2">
                <span className="px-2.5 py-0.5 rounded-full bg-red-100 text-red-800 font-mono text-[11px] font-bold">
                  {unknownFaces.length}
                </span>
                {unknownFaces.length > 0 && (
                  <button
                    type="button"
                    onClick={clearUnknowns}
                    className="text-[11px] font-semibold text-red-700 hover:underline"
                  >
                    Clear
                  </button>
                )}
              </div>
            </div>
            {unknownFaces.length === 0 ? (
              <p className="text-[13px] text-slate-500 py-4 text-center">
                No unknown faces captured today.
              </p>
            ) : (
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5 max-h-52 overflow-y-auto thin-scroll">
                {unknownFaces.slice(0, 9).map((u) => (
                  <div
                    key={u.id}
                    className="rounded-lg border border-red-200 overflow-hidden bg-slate-50"
                  >
                    {u.snapshot_path ? (
                      <img
                        src={mediaUrl(u.snapshot_path)}
                        alt={`Unknown ${u.track_id}`}
                        className="w-full h-20 object-cover"
                      />
                    ) : (
                      <div className="w-full h-20 flex items-center justify-center bg-red-50 text-red-400">
                        <span className="material-symbols-outlined">person</span>
                      </div>
                    )}
                    <div className="p-1.5 text-center">
                      <div className="font-mono text-[10px] font-semibold text-red-800">
                        {u.detected_at}
                      </div>
                      <div className="text-[10px] text-slate-500 truncate">
                        {u.camera_label} · {u.confidence}%
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Smart Alerts Panel */}
          <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-card flex flex-col gap-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <span className="material-symbols-outlined text-[20px] text-amber-600">
                  notifications_active
                </span>
                <h3 className="font-headline text-[16px] font-bold text-[#0A1E3D]">
                  Smart Alerts Feed
                </h3>
              </div>
              <div className="flex items-center gap-2.5">
                <span className="text-[11px] font-medium text-slate-500">Live Engine Events</span>
                {recentAlerts.length > 0 && (
                  <button
                    type="button"
                    onClick={clearAlerts}
                    className="text-[11px] font-semibold text-red-700 hover:underline"
                  >
                    Clear All
                  </button>
                )}
              </div>
            </div>
            {recentAlerts.length === 0 ? (
              <p className="text-[13px] text-slate-500 py-4 text-center">No alerts recorded yet.</p>
            ) : (
              <ul className="flex flex-col gap-2 max-h-56 overflow-y-auto thin-scroll pr-1">
                {recentAlerts.map((a) => {
                  const badge =
                    a.severity === 'error'
                      ? 'border-red-200 bg-red-50 text-red-900'
                      : a.severity === 'warning'
                      ? 'border-amber-200 bg-amber-50 text-amber-900'
                      : 'border-blue-200 bg-blue-50 text-[#0A1E3D]';
                  return (
                    <li
                      key={a.id}
                      className={`rounded-lg border px-3 py-2 flex items-start justify-between gap-2 text-[12px] ${badge}`}
                    >
                      <div>
                        <div className="font-semibold">{a.title}</div>
                        <div className="text-[11px] opacity-85">{a.message}</div>
                      </div>
                      <span className="font-mono text-[10px] shrink-0 opacity-75">
                        {a.created_at?.slice(11, 19)}
                      </span>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        </div>
      </div>

      {/* Uploaded Video Analysis Summary */}
      {videoResult && (
        <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-card flex flex-col gap-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="font-headline text-[16px] font-bold text-[#0A1E3D]">
              Uploaded CCTV Video Processing Summary
            </h3>
            <span className="text-[12px] font-mono text-slate-600">
              Analyzed {videoResult.frames_analyzed} frames ({videoResult.video_fps} FPS) ·{' '}
              {videoResult.total_faces_seen} face detections
            </span>
          </div>

          {videoResult.recognized_students?.length > 0 && (
            <div className="flex flex-wrap gap-2">
              {videoResult.recognized_students.map((st) => (
                <span
                  key={st.student_id}
                  className="px-3 py-1 rounded-full bg-emerald-50 border border-emerald-200 text-emerald-900 text-[12px] font-semibold"
                >
                  {st.name} ({st.student_id}) — {st.confidence}%
                </span>
              ))}
            </div>
          )}

          {videoResult.preview_frames?.length > 0 && (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
              {videoResult.preview_frames.map((src, i) => (
                <img
                  key={i}
                  src={src}
                  alt={`Processed CCTV frame ${i + 1}`}
                  className="rounded-lg border border-slate-200 w-full aspect-video object-cover"
                />
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
