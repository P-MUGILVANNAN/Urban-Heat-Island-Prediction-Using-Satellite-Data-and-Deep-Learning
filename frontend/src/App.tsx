import React from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AuthProvider, useAuth } from './hooks/useAuth';
import { UserLayout } from './layouts/UserLayout';
import { AdminLayout } from './layouts/AdminLayout';
import { LoginPage } from './pages/auth/LoginPage';
import { RegisterPage } from './pages/auth/RegisterPage';
import { OverviewPage } from './pages/user/OverviewPage';
import { ExplorerPage } from './pages/user/ExplorerPage';
import { PredictionPage } from './pages/user/PredictionPage';
import { HeatmapPage } from './pages/user/HeatmapPage';
import { AnalysisPage } from './pages/user/AnalysisPage';
import { ComparisonPage } from './pages/user/ComparisonPage';
import { ReportsPage } from './pages/user/ReportsPage';
import { ProfilePage } from './pages/user/ProfilePage';
import { AdminOverviewPage } from './pages/admin/AdminOverviewPage';
import { DatasetsPage } from './pages/admin/DatasetsPage';
import { FeaturesPage } from './pages/admin/FeaturesPage';
import { TrainingPage } from './pages/admin/TrainingPage';
import { EvaluationPage } from './pages/admin/EvaluationPage';
import { PredictionsAdminPage } from './pages/admin/PredictionsAdminPage';
import { HotspotsAdminPage } from './pages/admin/HotspotsAdminPage';
import { UsersAdminPage } from './pages/admin/UsersAdminPage';
import { SettingsAdminPage } from './pages/admin/SettingsAdminPage';

const queryClient = new QueryClient();

function ProtectedRoute({ children, requiredRole }: { children: React.ReactNode; requiredRole?: 'admin' | 'user' }) {
  const { user, loading } = useAuth();
  if (loading) {
    return <div className="flex min-h-screen items-center justify-center text-sm text-slate-500">Authenticating...</div>;
  }
  if (!user) return <Navigate to="/login" replace />;
  if (requiredRole === 'admin' && user.role !== 'admin') {
    return <Navigate to="/app/overview" replace />;
  }
  return <>{children}</>;
}

function RootRedirect() {
  const { user, loading } = useAuth();
  if (loading) return null;
  if (!user) return <Navigate to="/login" replace />;
  return <Navigate to={user.role === 'admin' ? '/admin/overview' : '/app/overview'} replace />;
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<RootRedirect />} />
      <Route path="/login" element={<LoginPage />} />
      <Route path="/register" element={<RegisterPage />} />

      {/* User Dashboard Routes */}
      <Route
        path="/app"
        element={
          <ProtectedRoute>
            <UserLayout />
          </ProtectedRoute>
        }
      >
        <Route index element={<Navigate to="overview" replace />} />
        <Route path="overview" element={<OverviewPage />} />
        <Route path="explorer" element={<ExplorerPage />} />
        <Route path="predict" element={<PredictionPage />} />
        <Route path="heatmap" element={<HeatmapPage />} />
        <Route path="analysis" element={<AnalysisPage />} />
        <Route path="comparison" element={<ComparisonPage />} />
        <Route path="reports" element={<ReportsPage />} />
        <Route path="profile" element={<ProfilePage />} />
      </Route>

      {/* Separate Admin Dashboard Routes */}
      <Route
        path="/admin"
        element={
          <ProtectedRoute requiredRole="admin">
            <AdminLayout />
          </ProtectedRoute>
        }
      >
        <Route index element={<Navigate to="overview" replace />} />
        <Route path="overview" element={<AdminOverviewPage />} />
        <Route path="datasets" element={<DatasetsPage />} />
        <Route path="features" element={<FeaturesPage />} />
        <Route path="training" element={<TrainingPage />} />
        <Route path="evaluation" element={<EvaluationPage />} />
        <Route path="predictions" element={<PredictionsAdminPage />} />
        <Route path="hotspots" element={<HotspotsAdminPage />} />
        <Route path="users" element={<UsersAdminPage />} />
        <Route path="settings" element={<SettingsAdminPage />} />
      </Route>

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <BrowserRouter>
          <AppRoutes />
        </BrowserRouter>
      </AuthProvider>
    </QueryClientProvider>
  );
}
