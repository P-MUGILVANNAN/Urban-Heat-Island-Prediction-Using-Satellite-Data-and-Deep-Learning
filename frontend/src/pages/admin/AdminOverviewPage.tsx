import { useQuery } from '@tanstack/react-query';
import { api } from '../../services/api';
import { ErrorCard, LoadingCard } from '../../components/StatusBanner';

export function AdminOverviewPage() {
  const { data, isLoading, error } = useQuery({
    queryKey: ['admin-dashboard'],
    queryFn: async () => (await api.get('/admin/dashboard')).data,
  });

  if (isLoading) return <LoadingCard label="Loading admin overview..." />;
  if (error) return <ErrorCard message="Failed to load admin overview." />;

  const kpis = [
    { label: 'Registered Users', value: data.total_users },
    { label: 'Imported Datasets', value: data.total_datasets },
    { label: 'Satellite Scenes', value: data.total_satellite_scenes },
    { label: 'Trained Models', value: data.total_trained_models },
    { label: 'Prediction Jobs', value: data.total_predictions },
    { label: 'Failed Jobs', value: data.failed_jobs },
  ];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-slate-900">Admin Operations Overview</h1>
        <p className="text-xs text-slate-500">Live system telemetry, pipeline counts, and audit activity</p>
      </div>

      <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-6">
        {kpis.map((k) => (
          <div key={k.label} className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="text-xs font-medium text-slate-500">{k.label}</div>
            <div className="mt-1 text-2xl font-bold text-slate-900">{k.value}</div>
          </div>
        ))}
      </div>

      <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <h2 className="mb-3 text-sm font-bold text-slate-900">Recent Audit Activity</h2>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-200 text-slate-500">
              <tr>
                <th className="py-2 pr-3">Action</th>
                <th className="py-2 pr-3">Resource</th>
                <th className="py-2 pr-3">User ID</th>
                <th className="py-2">Timestamp</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {data.recent_activities?.map((a: { id: number; action: string; resource_type: string; resource_id?: string; user_id?: number; created_at: string }) => (
                <tr key={a.id}>
                  <td className="py-2 pr-3 font-mono font-medium text-blue-800">{a.action}</td>
                  <td className="py-2 pr-3">{a.resource_type} #{a.resource_id}</td>
                  <td className="py-2 pr-3">{a.user_id ?? '-'}</td>
                  <td className="py-2">{new Date(a.created_at).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
