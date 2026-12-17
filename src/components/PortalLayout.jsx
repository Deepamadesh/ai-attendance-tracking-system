import React, { useEffect, useState } from 'react';
import { useAuth } from '../context/AuthContext';
import { apiRequest } from '../api/client';

export default function PortalLayout({
  portalTitle,
  portalSubtitle,
  navItems,
  activeTab,
  onTabChange,
  children,
}) {
  const { user, logout } = useAuth();
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [now, setNow] = useState(() => new Date());
  const [backendOnline, setBackendOnline] = useState(true);

  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(timer);
  }, []);

  useEffect(() => {
    let active = true;
    const ping = () => {
      apiRequest('/api/health')
        .then(() => active && setBackendOnline(true))
        .catch(() => active && setBackendOnline(false));
    };
    ping();
    const id = setInterval(ping, 15000);
    return () => {
      active = false;
      clearInterval(id);
    };
  }, []);

  return (
    <div className="min-h-screen flex bg-[#F4F7FB] text-slate-900">
      {/* Mobile Drawer Backdrop */}
      {sidebarOpen && (
        <div
          className="fixed inset-0 z-30 bg-slate-950/50 lg:hidden"
          onClick={() => setSidebarOpen(false)}
        />
      )}

      {/* Navy-Blue Sidebar */}
      <aside
        className={`fixed inset-y-0 left-0 z-40 w-64 max-w-[85vw] bg-[#0A1E3D] text-white flex flex-col justify-between p-5 transition-transform duration-200 lg:static lg:translate-x-0 shrink-0 ${
          sidebarOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="flex flex-col gap-6">
          {/* Brand Header */}
          <div className="flex items-center justify-between gap-3 pb-4 border-b border-white/10">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-lg bg-[#1E4E8C] text-white flex items-center justify-center shadow-sm">
                <span className="material-symbols-outlined text-[22px]">videocam</span>
              </div>
              <div>
                <div className="font-headline text-[17px] font-bold tracking-tight text-white">
                  SmartAttend
                </div>
                <div className="text-[11px] font-medium text-blue-200/80 uppercase tracking-wider">
                  {portalTitle}
                </div>
              </div>
            </div>
            <button
              type="button"
              className="lg:hidden p-1 rounded hover:bg-white/10"
              onClick={() => setSidebarOpen(false)}
              aria-label="Close sidebar"
            >
              <span className="material-symbols-outlined text-[20px]">close</span>
            </button>
          </div>

          {/* Navigation Links */}
          <nav className="flex flex-col gap-1.5" aria-label="Portal Navigation">
            {navItems.map((item) => {
              const isActive = activeTab === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => {
                    onTabChange(item.id);
                    setSidebarOpen(false);
                  }}
                  className={`w-full flex items-center justify-between gap-3 px-3.5 py-2.5 rounded-lg text-left transition-colors ${
                    isActive
                      ? 'bg-white text-[#0A1E3D] font-semibold shadow-sm'
                      : 'text-blue-100/85 hover:bg-white/10 hover:text-white'
                  }`}
                >
                  <span className="flex items-center gap-3">
                    <span className="material-symbols-outlined text-[20px]">{item.icon}</span>
                    <span className="text-[13px]">{item.label}</span>
                  </span>
                  {item.badge > 0 && (
                    <span
                      className={`px-2 py-0.5 rounded-full text-[11px] font-mono font-bold ${
                        isActive ? 'bg-[#0A1E3D] text-white' : 'bg-red-500 text-white'
                      }`}
                    >
                      {item.badge}
                    </span>
                  )}
                </button>
              );
            })}
          </nav>
        </div>

        {/* User Info & Sign Out */}
        <div className="mt-6 pt-4 border-t border-white/10 flex flex-col gap-3">
          <div className="rounded-lg bg-[#0F294E] p-3 border border-white/10">
            <div className="text-[13px] font-semibold text-white truncate">
              {user?.full_name || 'User'}
            </div>
            <div className="text-[11px] text-blue-200/80 font-mono truncate">
              {user?.username} · {user?.role?.toUpperCase()}
            </div>
          </div>
          <button
            type="button"
            onClick={logout}
            className="w-full inline-flex items-center justify-center gap-2 px-3 py-2 rounded-lg bg-white/10 hover:bg-red-600/90 text-white text-[13px] font-semibold transition-colors"
          >
            <span className="material-symbols-outlined text-[18px]">logout</span>
            Sign Out
          </button>
        </div>
      </aside>

      {/* Main Content Area */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Sticky Top Header */}
        <header className="sticky top-0 z-20 bg-white border-b border-slate-200 px-4 md:px-6 py-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={() => setSidebarOpen(true)}
                className="lg:hidden inline-flex items-center justify-center w-10 h-10 rounded-lg border border-slate-200 text-[#0A1E3D]"
                aria-label="Open menu"
              >
                <span className="material-symbols-outlined text-[22px]">menu</span>
              </button>
              <div>
                <h1 className="font-headline text-[18px] font-bold text-[#0A1E3D] leading-tight">
                  {portalTitle}
                </h1>
                <p className="text-[12px] text-slate-500">{portalSubtitle}</p>
              </div>
            </div>

            <div className="flex items-center gap-2 sm:gap-3">
              {/* Live 24-Hour Clock */}
              <div className="flex flex-col items-end px-2.5 sm:px-3 py-1 rounded-lg bg-[#F4F7FB] border border-slate-200">
                <span className="font-mono text-[13px] sm:text-[15px] font-bold tabular-nums text-[#0A1E3D]">
                  {now.toLocaleTimeString('en-GB', { hour12: false })}
                </span>
                <span className="hidden sm:inline text-[11px] font-medium text-slate-500">
                  {now.toLocaleDateString('en-GB', {
                    weekday: 'short',
                    day: '2-digit',
                    month: 'short',
                    year: 'numeric',
                  })}{' '}
                  · 24H
                </span>
              </div>

              {/* Engine Status */}
              <div
                className={`inline-flex items-center gap-1.5 sm:gap-2 px-2.5 sm:px-3 py-1.5 rounded-full text-[11px] sm:text-[12px] font-semibold ${
                  backendOnline
                    ? 'bg-emerald-50 text-emerald-800 border border-emerald-200'
                    : 'bg-red-50 text-red-800 border border-red-200'
                }`}
              >
                <span
                  className={`w-2 h-2 rounded-full ${
                    backendOnline ? 'bg-emerald-600' : 'bg-red-600 animate-pulse'
                  }`}
                />
                <span className="hidden sm:inline">{backendOnline ? 'AI Engine Online' : 'Backend Offline'}</span>
                <span className="sm:hidden">{backendOnline ? 'Online' : 'Offline'}</span>
              </div>
            </div>
          </div>
        </header>

        <main className="flex-1 p-3 sm:p-4 md:p-6 max-w-[1600px] w-full mx-auto">{children}</main>
      </div>
    </div>
  );
}
