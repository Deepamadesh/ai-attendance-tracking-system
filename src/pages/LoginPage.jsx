import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { getApiBaseUrl, setApiBaseUrl } from '../api/client';
import { useAuth } from '../context/AuthContext';

const PORTAL_MODES = [
  {
    role: 'admin',
    label: 'Admin Portal',
    icon: 'admin_panel_settings',
    hint: 'admin / Admin@123',
    desc: 'Manage students, faculty, classrooms, subjects, live cameras, and institutional reports.',
  },
  {
    role: 'faculty',
    label: 'Faculty Portal',
    icon: 'co_present',
    hint: 'fac001 / Faculty@123',
    desc: 'Run live classroom attendance, upload CCTV footage, and manage assigned subject logs.',
  },
  {
    role: 'student',
    label: 'Student Portal',
    icon: 'school',
    hint: '911125104001 / Student@123',
    desc: 'Track personal attendance percentage, subject breakdown, entry/exit times, and alerts.',
  },
];

export default function LoginPage() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [role, setRole] = useState('admin');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [showApiConfig, setShowApiConfig] = useState(false);
  const [apiUrl, setApiUrl] = useState(() => getApiBaseUrl());
  const [apiSavedMsg, setApiSavedMsg] = useState('');

  const selectedMeta = PORTAL_MODES.find((m) => m.role === role);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setSubmitting(true);
    try {
      const user = await login(username, password, role);
      navigate(`/${user.role}`);
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  };

  const fillDemo = (mode) => {
    setRole(mode.role);
    const [u, p] = mode.hint.split(' / ');
    setUsername(u);
    setPassword(p);
    setError('');
  };

  return (
    <div className="min-h-screen bg-[#F4F7FB] flex items-center justify-center p-4">
      <div className="max-w-5xl w-full bg-white rounded-2xl shadow-card border border-slate-200 overflow-hidden grid grid-cols-1 lg:grid-cols-12">
        {/* Left Navy Branding Column */}
        <div className="lg:col-span-5 bg-[#0A1E3D] text-white p-5 sm:p-8 flex flex-col justify-between gap-6 sm:gap-8">
          <div className="flex flex-col gap-5">
            <div className="flex items-center gap-3">
              <div className="w-11 h-11 rounded-xl bg-[#1E4E8C] flex items-center justify-center">
                <span className="material-symbols-outlined text-[24px]">videocam</span>
              </div>
              <div>
                <div className="font-headline text-[22px] font-bold tracking-tight">SmartAttend</div>
                <div className="text-[12px] text-blue-200/85">
                  AI-Based Video Attendance Tracking System
                </div>
              </div>
            </div>

            <div className="pt-2">
              <h2 className="font-headline text-[26px] font-bold leading-snug">
                Automated Multi-Face Classroom Attendance
              </h2>
              <p className="mt-3 text-[13px] text-blue-100/80 leading-relaxed">
                Powered by OpenCV computer vision, multi-frame face tracking, entry &amp; exit
                duration calculation, unknown-person alerts, and role-based academic portals.
              </p>
            </div>
          </div>

          {/* Portal Quick-Fill Demo Credentials */}
          <div className="rounded-xl bg-[#0F294E] border border-white/10 p-4 flex flex-col gap-2.5">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-blue-200">
              Quick Demo Access (Click to Autofill)
            </div>
            {PORTAL_MODES.map((m) => (
              <button
                key={m.role}
                type="button"
                onClick={() => fillDemo(m)}
                className="w-full text-left px-3 py-2 rounded-lg bg-white/5 hover:bg-white/15 border border-white/10 flex flex-wrap items-center justify-between gap-1 text-[12px] transition-colors"
              >
                <span className="font-semibold">{m.label}</span>
                <span className="font-mono text-blue-200 text-[11px] break-all">{m.hint}</span>
              </button>
            ))}
          </div>
        </div>

        {/* Right Login Form Column */}
        <div className="lg:col-span-7 p-5 sm:p-8 md:p-10 flex flex-col justify-center gap-5 sm:gap-6">
          <div>
            <h1 className="font-headline text-[21px] sm:text-[24px] font-bold text-[#0A1E3D]">
              Sign in to {selectedMeta.label}
            </h1>
            <p className="text-[13px] text-slate-500 mt-1">{selectedMeta.desc}</p>
          </div>

          {/* Portal Role Tabs */}
          <div className="grid grid-cols-3 gap-1.5 sm:gap-2 p-1 rounded-xl bg-[#F4F7FB] border border-slate-200">
            {PORTAL_MODES.map((m) => {
              const active = role === m.role;
              return (
                <button
                  key={m.role}
                  type="button"
                  onClick={() => {
                    setRole(m.role);
                    setError('');
                  }}
                  className={`flex flex-col sm:flex-row items-center justify-center gap-1 sm:gap-1.5 py-2 px-1.5 sm:px-2 rounded-lg text-[11px] sm:text-[13px] font-semibold transition-all ${
                    active
                      ? 'bg-[#0F294E] text-white shadow-sm'
                      : 'text-slate-600 hover:text-[#0A1E3D]'
                  }`}
                >
                  <span className="material-symbols-outlined text-[18px]">{m.icon}</span>
                  <span>{m.label.replace(' Portal', '')}</span>
                </button>
              );
            })}
          </div>

          <form onSubmit={handleSubmit} className="flex flex-col gap-4">
            <div>
              <label className="block text-[13px] font-semibold text-slate-700 mb-1.5">
                {role === 'student' ? 'Student ID or Email' : 'Username or Email'}
              </label>
              <input
                type="text"
                required
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder={
                  role === 'student'
                    ? 'e.g. 911125104001'
                    : role === 'faculty'
                    ? 'e.g. fac001'
                    : 'e.g. admin'
                }
                className="w-full rounded-lg border border-slate-300 px-3.5 py-2.5 text-[14px] focus:ring-2 focus:ring-[#0F294E] focus:border-[#0F294E]"
              />
            </div>

            <div>
              <label className="block text-[13px] font-semibold text-slate-700 mb-1.5">
                Password
              </label>
              <input
                type="password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Enter your password"
                className="w-full rounded-lg border border-slate-300 px-3.5 py-2.5 text-[14px] focus:ring-2 focus:ring-[#0F294E] focus:border-[#0F294E]"
              />
            </div>

            {error && (
              <div className="rounded-lg bg-red-50 border border-red-200 px-3.5 py-2.5 text-[13px] text-red-800 flex items-center gap-2">
                <span className="material-symbols-outlined text-[18px]">error</span>
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={submitting}
              className="mt-1 w-full py-3 rounded-lg bg-[#0F294E] hover:bg-[#163A6B] text-white font-semibold text-[14px] transition-colors disabled:opacity-60"
            >
              {submitting ? 'Authenticating...' : `Login to ${selectedMeta.label}`}
            </button>
          </form>

          <div className="pt-2 border-t border-slate-100">
            <button
              type="button"
              onClick={() => setShowApiConfig((v) => !v)}
              className="text-[12px] font-semibold text-[#1E4E8C] hover:underline inline-flex items-center gap-1"
            >
              <span className="material-symbols-outlined text-[15px]">dns</span>
              {showApiConfig ? 'Hide Backend Server URL' : 'Configure Backend Server URL (for Cloud / Vercel)'}
            </button>
            {showApiConfig && (
              <div className="mt-2.5 flex flex-col sm:flex-row gap-2">
                <input
                  type="url"
                  value={apiUrl}
                  onChange={(e) => {
                    setApiUrl(e.target.value);
                    setApiSavedMsg('');
                  }}
                  placeholder="https://your-backend-url (blank = local /api proxy)"
                  className="flex-1 rounded-lg border border-slate-300 px-3 py-1.5 text-[12px] font-mono"
                />
                <button
                  type="button"
                  onClick={() => {
                    setApiBaseUrl(apiUrl);
                    setApiSavedMsg(apiUrl ? `Backend set to ${apiUrl}` : 'Using local /api proxy');
                  }}
                  className="px-3 py-1.5 rounded-lg bg-slate-800 text-white text-[12px] font-semibold shrink-0"
                >
                  Save URL
                </button>
              </div>
            )}
            {apiSavedMsg && (
              <p className="mt-1 text-[11px] text-emerald-700 font-medium">{apiSavedMsg}</p>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
