import { useState } from 'react';
import { Link, Outlet, useLocation, useNavigate } from 'react-router-dom';
import {
  BarChart2,
  Cpu,
  Database,
  Flame,
  Layers,
  LogOut,
  Menu,
  Settings,
  ShieldCheck,
  Sparkles,
  Users,
  X,
} from 'lucide-react';
import { useAuth } from '../hooks/useAuth';

const adminNav = [
  { to: '/admin/overview', label: 'Admin Overview', icon: ShieldCheck },
  { to: '/admin/datasets', label: 'Dataset Management', icon: Database },
  { to: '/admin/features', label: 'Feature Processing', icon: Layers },
  { to: '/admin/training', label: 'Model Training', icon: Cpu },
  { to: '/admin/evaluation', label: 'Model Evaluation', icon: BarChart2 },
  { to: '/admin/predictions', label: 'Prediction Management', icon: Sparkles },
  { to: '/admin/hotspots', label: 'Hotspot Analysis', icon: Flame },
  { to: '/admin/users', label: 'User Management', icon: Users },
  { to: '/admin/settings', label: 'System Settings', icon: Settings },
];

export function AdminLayout() {
  const { user, logout } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);

  const handleLogout = async () => {
    await logout();
    navigate('/login');
  };

  return (
    <div className="flex min-h-screen bg-slate-100 text-slate-900">
      <aside
        className={`fixed inset-y-0 left-0 z-40 w-64 transform border-r border-slate-200 bg-white transition-transform lg:static lg:translate-x-0 ${
          open ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="flex h-16 items-center justify-between border-b border-slate-200 bg-blue-950 px-5 text-white">
          <div className="flex items-center gap-2.5">
            <ShieldCheck className="h-6 w-6 text-teal-400" />
            <div>
              <div className="text-sm font-bold">UHI Admin Console</div>
              <div className="text-[11px] text-blue-200">Operations &amp; MLOps</div>
            </div>
          </div>
          <button onClick={() => setOpen(false)} className="rounded p-1 text-blue-200 lg:hidden">
            <X className="h-5 w-5" />
          </button>
        </div>

        <nav className="space-y-1 p-3">
          {adminNav.map((item) => {
            const Icon = item.icon;
            const active = location.pathname === item.to;
            return (
              <Link
                key={item.to}
                to={item.to}
                onClick={() => setOpen(false)}
                className={`flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors ${
                  active
                    ? 'bg-blue-50 text-blue-800'
                    : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'
                }`}
              >
                <Icon className={`h-4 w-4 ${active ? 'text-blue-700' : 'text-slate-400'}`} />
                <span>{item.label}</span>
              </Link>
            );
          })}
        </nav>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-16 items-center justify-between border-b border-slate-200 bg-white px-4 lg:px-8">
          <div className="flex items-center gap-3">
            <button onClick={() => setOpen(true)} className="rounded-lg p-2 text-slate-600 hover:bg-slate-100 lg:hidden">
              <Menu className="h-5 w-5" />
            </button>
            <span className="rounded-full bg-blue-100 px-2.5 py-0.5 text-xs font-semibold text-blue-800">
              Admin Workspace
            </span>
          </div>
          <div className="flex items-center gap-4">
            <div className="hidden text-right sm:block">
              <div className="text-xs font-semibold text-slate-800">{user?.full_name}</div>
              <div className="text-[11px] text-slate-500">Role: {user?.role}</div>
            </div>
            <button
              onClick={handleLogout}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
            >
              <LogOut className="h-3.5 w-3.5" />
              Sign out
            </button>
          </div>
        </header>

        <main className="flex-1 p-4 lg:p-8">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
