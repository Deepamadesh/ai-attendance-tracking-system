import React from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AuthProvider, useAuth } from './context/AuthContext';
import LoginPage from './pages/LoginPage';
import AdminPortal from './pages/AdminPortal';
import FacultyPortal from './pages/FacultyPortal';
import StudentPortal from './pages/StudentPortal';

function RoleRoute({ allowedRole, children }) {
  const { user, loading } = useAuth();
  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[#F4F7FB] text-[#0A1E3D] font-semibold">
        Loading SmartAttend...
      </div>
    );
  }
  if (!user) return <Navigate to="/login" replace />;
  if (user.role !== allowedRole) return <Navigate to={`/${user.role}`} replace />;
  return children;
}

function HomeRedirect() {
  const { user, loading } = useAuth();
  if (loading) return null;
  if (!user) return <Navigate to="/login" replace />;
  return <Navigate to={`/${user.role}`} replace />;
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route
            path="/admin/*"
            element={
              <RoleRoute allowedRole="admin">
                <AdminPortal />
              </RoleRoute>
            }
          />
          <Route
            path="/faculty/*"
            element={
              <RoleRoute allowedRole="faculty">
                <FacultyPortal />
              </RoleRoute>
            }
          />
          <Route
            path="/student/*"
            element={
              <RoleRoute allowedRole="student">
                <StudentPortal />
              </RoleRoute>
            }
          />
          <Route path="*" element={<HomeRedirect />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}
